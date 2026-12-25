"""Run copperway auto under a reproducible case, variant and seed matrix.

python -m copperway.bench.suite suite.yaml results [--dry-run] [--variants base] [--seeds 0]
See docs/design/BENCHMARK_PROTOCOL.md for the result schema and resume policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

from ..platform_env import kicad_demo_dirs
from ..verify.drc_kicad import kicad_cli_version


def _metrics(r: dict) -> dict:
    k = r.get("kicad_cli") or {}
    fab = r.get("fab") or {}
    checks = r.get("checks") or {}
    practice = r.get("practice") or {}
    unplaced = len(r.get("unplaced") or [])
    fab_state = checks.get("fab")
    if fab.get("violations") or practice.get("must") or r.get("fab_ok") is False:
        fab_state = "failed"
    elif not fab_state and fab.get("profile") and fab.get("violations") == []:
        fab_state = "disabled" if fab["profile"] == "none" else "passed"
    u = k.get("unconnected", r.get("unrouted"))
    drv = r.get("drv")
    # Historical reports have only clean_pass. Never treat it as proof of a strict pass.
    clean = bool(r.get("clean", r.get("clean_pass", False))) and not (u or drv or unplaced)
    clean &= r.get("router_clean") is not False and fab_state not in ("failed", "unavailable") and not r.get("rules_not_met")
    board_clean = r.get("board_clean")
    if "errors" in k and u is not None:
        board_clean = k["errors"] == 0 and u == 0
    w, h = r.get("outline_mm") or (None, None)
    return dict(unrouted=u, drv=drv, clean=clean, unplaced=unplaced,
                connected=u == 0 if u is not None else None, router_clean=r.get("router_clean"),
                board_clean=board_clean, fab=fab_state, kicad_errors=k.get("errors"),
                area_mm2=round(w * h, 1) if w and h else None, util=r.get("util"),
                frame_checked=r.get("frame_checked"), outline_delta_mm=r.get("outline_delta_mm"),
                placement_s=r.get("placement_s"), route_wall_s=r.get("route_wall_s"),
                practice=practice.get("counts", practice) or None)


def outcome(out: Path) -> dict:
    """Read auto's selected result, first attempt and original failure evidence."""
    r = json.loads((out / "report.json").read_text())
    attempts = r.get("attempts")
    best = r if attempts is None else r.get("best") or {}
    first = best if not attempts else attempts[0]
    row = _metrics(best)
    row.update(first=_metrics(first), attempts=len(attempts) if attempts is not None else 1,
               budget_expired=r.get("budget_expired"), reason=r.get("reason") or r.get("attempt_error"),
               output=r.get("output") or best.get("output"))
    if not best and attempts:
        row["unplaced"] = min(len(a.get("unplaced", [])) for a in attempts)
    detail = out / "best" / "report.json"
    if detail.is_file():
        raw = json.loads(detail.read_text())
        row.update(device=raw.get("device"), vias=raw.get("vias"), length_mm=(raw.get("quality") or {}).get("length_mm"),
                   input_checked=(raw.get("kicad_drc") or {}).get("input_checked"))
    return row


def summarise(rows: list[dict]) -> str:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["case"], r["variant"]), []).append(r)
    lines = ["| case | variant | runs | unrouted mean | sd | min | max | clean | board mm^2 | must / should | "
             "first clean | strict | no count | wall mean s |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (case, var), rs in sorted(groups.items()):
        pr = [r["practice"] for r in rs if r.get("practice") and {"must", "should"} <= r["practice"].keys()]
        prc = f"{statistics.mean(p['must'] for p in pr):.1f} / {statistics.mean(p['should'] for p in pr):.1f}" if pr else "-"
        u = [r["unrouted"] for r in rs if r.get("unrouted") is not None]
        a = [r["area_mm2"] for r in rs if r.get("area_mm2")]
        secs = [r["seconds"] for r in rs if r.get("seconds") is not None]
        values = (f"{statistics.mean(u):.1f} | {statistics.stdev(u) if len(u) > 1 else 0:.1f} | "
                  f"{min(u)} | {max(u)}" if u else "- | - | - | -")
        n = len(rs)
        area = f"{statistics.mean(a):.0f}" if a else "-"
        strict = f"{sum(r.get('strict') is True for r in rs)}/{n}" if any(r.get('strict_requested') for r in rs) else "-"
        lines.append(f"| {case} | {var} | {n} | {values} | {sum(bool(r.get('clean')) for r in rs)}/{n} | "
                     f"{area} | {prc} | {sum(bool((r.get('first') or {}).get('clean')) for r in rs)}/{n} | "
                     f"{strict} | {n-len(u)} | {round(statistics.mean(secs), 2) if secs else '-'} |")
    return "\n".join(lines + _pairs(rows)) + "\n"


def _pairs(rows: list[dict]) -> list[str]:
    """Compare on identical boards and seeds. Never reward short partial routes."""
    fixed = {(r.get("split"), r["case"], r.get("seed")): r for r in rows if r["variant"] == "fixed"}
    groups = {}
    for row in rows:
        key = row.get("split"), row["case"], row.get("seed")
        if key in fixed and row["variant"] != "fixed":
            groups.setdefault((key[0], row["variant"]), []).append((fixed[key], row))
    if not groups:
        return []
    lines = ["", "### Matched comparisons against fixed placement",
             "", "| Split | Arm | Boards | Seed pairs | Strict wins / losses | Both pass | Mean length change (mm) | Mean via change |",
             "|---|---|---|---|---|---|---|---|"]
    for (split, arm), pairs in groups.items():
        boards = len({a["case"] for a, _ in pairs})
        complete = [(a, b) for a, b in pairs if a.get("strict") and b.get("strict")]
        wins = sum(b.get("strict") is True and not a.get("strict") for a, b in pairs)
        losses = sum(a.get("strict") is True and not b.get("strict") for a, b in pairs)
        changes = []
        for field in ("length_mm", "vias"):
            values = [b[field] - a[field] for a, b in complete if a.get(field) is not None and b.get(field) is not None]
            changes.append(f"{statistics.mean(values):+.2f}" if values else "-")
        lines.append(f"| {split} | {arm} | {boards} | {len(pairs)} | {wins} / {losses} | {len(complete)} | "
                     f"{changes[0]} | {changes[1]} |")
    return lines


def _hash(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"


def _source():
    package = Path(__file__).resolve().parents[1]
    root = package.parent
    git = shutil.which("git")
    rev = subprocess.run([git, "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip() if git else ""
    files = list(package.rglob("*.py"))
    for pat in ("*.rs", "*.cu", "*.toml"):
        files += [p for p in (root / "rust").rglob(pat) if "target" not in p.parts]
    return dict(revision=rev, source_hash=_hash({str(p.relative_to(root)): _digest(p) for p in files}),
                python=sys.version, platform=platform.platform(), machine=platform.node(), kicad=kicad_cli_version())


def _inputs(inp, args, extra):
    files = {Path(inp), *(Path(p) for p in extra)}
    for arg in args:
        p = Path(arg.split("=", 1)[-1])
        if p.is_file():
            files.add(p)
    for p in list(files):
        if p.suffix in {".kicad_sch", ".kicad_pcb"}:
            files.update(p.with_suffix(ext) for ext in (".kicad_pro", ".kicad_dru"))
        if p.suffix == ".kicad_sch":
            files.update(p.parent.glob("*.kicad_sch"))
            files.update(p.parent.glob("*.kicad_sym"))
            files.update(p.parent.glob("*.pretty/*.kicad_mod"))
            files.update(p.parent / table for table in ("sym-lib-table", "fp-lib-table"))
    return {str(p.resolve()): _digest(p) for p in files}


def _verify(out, row, env, spec):
    if not row.get("output"):
        return
    cmd = [sys.executable, "-P", "-m", "copperway.cli", "verify", row["output"], "--strict", "--fab", spec["fab"]]
    if spec["parity"] and spec["input"].endswith(".kicad_sch"):
        cmd.extend(["--schematic", spec["input"]])
    t = time.monotonic()
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=spec["verify_timeout"])
    row["verify_seconds"] = round(time.monotonic() - t, 3)
    (out / "verify.json").write_text(p.stdout)
    (out / "verify.log").write_text(p.stderr)
    row["verify_exit"] = p.returncode
    ev = json.loads(p.stdout)
    row["verify_checks"] = checks = ev.get("checks", {})
    row["parity"] = ev.get("parity", {}).get("status")
    row["strict"] = (p.returncode == 0 and row["exit"] == 0 and row["clean"] and
                     checks.get("kicad_cli") == checks.get("fab") == "passed" and ev.get("ok") is True)


def _run(out, spec, env):
    cmd = [sys.executable, "-P", "-m", "copperway.cli", "auto", spec["input"], "-o", str(out),
           "--seed", str(spec["seed"]), "--budget", spec["budget"], *spec["args"]]
    row = dict(clean=False, strict=None, strict_requested=spec["strict"], unrouted=None, exit=None)
    t = time.monotonic()
    phase = "auto"
    try:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[2]), env.get("PYTHONPATH")]))
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=spec["timeout"])
        row.update(exit=p.returncode, seconds=round(time.monotonic() - t, 3))
        (out / "run.log").write_text(p.stdout + p.stderr)
        row.update(outcome(out))
        row["clean"] &= p.returncode == 0
        if p.returncode not in (0, 2):
            row["error"] = f"auto exited {p.returncode}"
        if spec["strict"]:
            phase = "verify"
            _verify(out, row, env, spec)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        row["error"] = f"{phase}: {type(e).__name__}: {e}"
        if isinstance(e, subprocess.TimeoutExpired):
            row["timeout"] = phase
            (out / f"{phase}-timeout.log").write_bytes((e.stdout or b"") + (e.stderr or b""))
    row.setdefault("seconds", round(time.monotonic() - t, 3))
    return row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--variants", nargs="+")
    parser.add_argument("--seeds", nargs="+", type=int)
    parser.add_argument("--cases", nargs="+")
    opts = parser.parse_args(argv)
    os.environ.setdefault("KICAD_DEMOS", next((str(d) for d in kicad_demo_dirs() if Path(d).exists()), ""))
    cfg = yaml.safe_load(opts.suite.read_text())
    out = opts.out.resolve()
    res = out / "results.jsonl"
    done = {r["id"]: r for r in map(json.loads, res.read_text().splitlines()) if "id" in r} if res.exists() else {}
    source = _source()
    rows = []
    selected = set()
    for seed in opts.seeds or cfg.get("seeds", [0]):
        for case in cfg["cases"]:
            if opts.cases and case["name"] not in opts.cases:
                continue
            for var in cfg.get("variants", [{"name": "base"}]):
                if opts.variants and var["name"] not in opts.variants:
                    continue
                if var.get("cases") and case["name"] not in var["cases"]:
                    continue
                if seed not in var.get("seeds", [seed]):
                    continue
                inp = os.path.expandvars(case["input"])
                if var.get("schematic_only") and not inp.endswith(".kicad_sch"):
                    continue
                extra = [os.path.expandvars(s) for s in case.get("files", [])]
                arm = case.get("variant_args", {}).get(var["name"], [])
                args = [os.path.expandvars(str(a)) for a in [*case.get("args", []), *arm, *var.get("args", [])]]
                env = {**os.environ, **{k: str(v) for k, v in {**case.get("env", {}), **var.get("env", {})}.items()}}
                profile = "jlcpcb"
                for i, arg in enumerate(args):
                    if arg.startswith("--fab="):
                        profile = arg.split("=", 1)[1]
                    elif arg == "--fab" and i + 1 < len(args):
                        profile = args[i+1]
                flags = {k: v for k, v in env.items() if k.startswith("COPPERWAY_") or k in
                         {"OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "CUDA_VISIBLE_DEVICES",
                          "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES"}}
                spec = dict(case=case["name"], variant=var["name"], seed=seed, split=case.get("split", "development"),
                            budget=case.get("budget", "15m"), input=inp, args=args, fab=profile, source=source,
                            files=_inputs(inp, args, extra), env_hash=_hash(flags), strict=cfg.get("strict", True),
                            switches={k: v for k, v in flags.items() if k.startswith("COPPERWAY_PLACE_")},
                            parity=cfg.get("parity", False),
                            timeout=case.get("timeout", cfg.get("timeout")), verify_timeout=cfg.get("verify_timeout", 600))
                key = _hash(spec)
                if key in selected:
                    parser.error("Duplicate benchmark run in suite")
                selected.add(key)
                print(case["name"], var["name"], seed, key[:12], flush=True)
                if opts.dry_run:
                    continue
                if key in done:
                    rows.append(done[key])
                    continue
                out.mkdir(parents=True, exist_ok=True)
                run = Path(tempfile.mkdtemp(dir=out, prefix=key[:12] + "-"))
                (run / "manifest.json").write_text(json.dumps(spec, indent=2))
                row = _run(run, spec, env)
                row.update(id=key, case=spec["case"], variant=spec["variant"], seed=seed, split=spec["split"], run=str(run))
                with res.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                rows.append(row)
                print("  ->", row, flush=True)
    if not selected:
        parser.error("No matching runs")
    if not opts.dry_run:
        (out / "summary.md").write_text(summarise(rows))
        print(summarise(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
