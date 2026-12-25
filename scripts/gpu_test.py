"""Test the Nvidia path of one PC, on native Windows or in WSL2: does it work, are the tracks right, how fast is it?

    python scripts/gpu_test.py [--quick] [--reference FILE] [--results DIR] [--fresh]
    python scripts/gpu_test.py --pack OUT.zip --corpus CORPUS       # on the development PC: one ZIP with all that a test PC needs

On Windows, scripts/windows_gpu_test.ps1 installs copperway into a new folder and then starts this script.
Each board runs with a fixed number of rounds, so that no time limit decides the result. It runs on the CPU, on the GPU
without the Rust core, and on the GPU with it. The tracks are compared between the runs and with stored results. All
output goes to one folder. The script uploads nothing. A second start skips the steps that passed.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session as ses  # noqa: E402  (the runner with time limits, and the check of one board)

ROUNDS = 3
CORPUS_BOARDS = ("ecu", "bitaxe-ultra", "buspirate5-rev10")  # small, medium, large (4 layers each)
BOARDS_DIR = ROOT / "gpu-test-boards"
REFERENCE = ROOT / "scripts" / "gpu_reference.json"
CORE, PLAIN, TRITON = "Rust core", "plain relaxation (slow)", "Triton scans"


def here() -> str:
    return "windows" if sys.platform == "win32" else "wsl2" if "microsoft" in platform.release().lower() else "linux"


def boards(quick: bool) -> dict[str, Path]:
    out = {**ses.SMALL, **ses.MEDIUM}
    if quick:
        return {k: out[k] for k in ("si", "ecc83")}
    for slug in CORPUS_BOARDS:
        out.update({slug: p for p in sorted((BOARDS_DIR / slug).glob("*.kicad_pcb"))[:1]})
    return out


def find_core(res: Path) -> tuple[str | None, str]:
    """The Rust core of these sources: the installed one, else a wheel for this system. (folder or None, words)."""
    code = "import pcbroute_core as p; print(p.source_hash())"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if r.stdout.strip() == str(ses.source_hash()):
        return "", "installed"
    tag, why = "win_amd64" if sys.platform == "win32" else "manylinux", ["not installed, or built from other sources"]
    for w in [*sorted((ROOT / "wheels").glob(f"pcbroute_core-*{tag}*.whl")), *sorted(ROOT.glob(f"pcbroute_core-*{tag}*.whl"))]:
        bad = ses._unpack_core(w, res / "core-site", res / "core.txt")
        if bad is None:
            return str(res / "core-site"), f"unpacked from {w.name}"
        why.append(bad)
    return None, "; ".join(why)


def plan(quick: bool, core: bool) -> list[dict]:
    py = [sys.executable, "-W", "ignore"]
    S = [dict(id="doctor", cmd=[*py, "-m", "copperway.ui.doctor"], limit=300),
         dict(id="nvidia-smi", cmd=[_smi(), "--query-gpu=name,driver_version,memory.total,clocks.max.sm,power.limit", "--format=csv"], limit=60)]
    if core:
        S.append(dict(id="kernels", child="core-kernels", limit=900))
    S += [dict(id="test_core", cmd=[*py, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "tests/test_core.py", "tests/test_core_load.py"], limit=900),
          dict(id="test_router", cmd=[*py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_router.py", "tests/test_blocked_skip.py"], limit=1800)]
    for name, p in boards(quick).items():
        runs = [("core", "cuda", {}, n) for n in ((1,) if quick else (1, 2, 3))] if core else []
        if sys.platform != "win32":
            runs.append(("triton", "cuda", {"COPPERWAY_CORE": "0"}, 1))
        runs.append(("cpu", "cpu", {}, 1))
        if sys.platform == "win32":  # the path that Windows had until now. Slow: the small boards show it
            if name in ses.SMALL:
                runs.append(("plain", "cuda", {"COPPERWAY_CORE": "0"}, 1))
        S += [dict(id=f"{name}-{mode}-{n}", child="route", board=str(p), name=name, mode=mode, device=dev, env=env, limit=1800)
              for mode, dev, env, n in runs]
    return S


def _smi() -> str:
    import shutil
    return shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"


def judge(rows: list[dict], ref: dict, core_words: str) -> tuple[str, bool]:
    """The summary, and whether everything is as it should be."""
    good, notes, table = True, [], []
    for r in rows:
        if "mode" not in r and r["status"] != "ok":
            good = False
            notes.append(f"FAILED: {r['id']}: {r.get('error', '')}")
    by: dict[str, dict[str, list]] = {}
    for r in rows:
        if "mode" in r:
            by.setdefault(r["name"], {}).setdefault(r["mode"], []).append(r)
    want = {"core": CORE, "triton": TRITON, "plain": PLAIN, "cpu": "CPU"}
    for name, modes in by.items():
        secs, tracks = {}, {}
        for mode, rs in modes.items():
            for r in rs:
                if r["status"] != "ok":
                    if mode == "plain" and r["status"] == "TIME LIMIT":
                        notes.append(f"{name}: the GPU without the core reached the time limit")
                    else:
                        good = False
                        notes.append(f"FAILED: {r['id']}: {r.get('error', '')}")
                elif r["path"] != want[mode]:
                    good = False
                    notes.append(f"FAILED: {r['id']} ran on '{r['path']}', not on '{want[mode]}'")
            ok = [r for r in rs if r["status"] == "ok"]
            if any(r.get("routing_errors") is None for r in ok):
                notes.append(f"{name}, {mode}: KiCad's design rule check did not run, so the tracks can differ a little")
            if ok:
                secs[mode] = statistics.median(r["timing_s"]["route_and_repair"] for r in ok)
                tracks[mode] = {r["tracks"] for r in ok}
        words = []
        if len(tracks.get("core", ())) > 1:
            good = False
            words.append("PROBLEM: the core gives other tracks in each run")
        for other in ("triton", "cpu"):  # (the plain relaxation adds in another order: it may differ)
            if "core" in tracks and other in tracks:
                same = tracks["core"] == tracks[other]
                words.append(f"{'same as' if same else 'DIFFERS from'} {other}")
                good &= same or other == "cpu"
        for src, t in ref.get(name, {}).items():
            if "core" in tracks:
                same = tracks["core"] == {t}
                words.append(f"{'same as' if same else 'DIFFERS from'} {src}")
                good &= same or "cpu" in src
        first = next(iter(modes.values()))[0]
        gain = f"{secs['cpu'] / secs['core']:.1f} x" if "cpu" in secs and "core" in secs else "-"
        cells = [f"{secs[m]:.1f}" if m in secs else "-" for m in ("cpu", "plain", "triton", "core")]
        table.append(f"| {' | '.join([name, str(first.get('open', '-')), *cells, gain, '; '.join(words) or '-'])} |")
    head = "RESULT: OK. The GPU path works and its tracks are right." if good else "RESULT: PROBLEM. See the notes."
    if not any("mode" in r and r["mode"] == "core" for r in rows):
        head, good = f"RESULT: PROBLEM. There is no Rust core for this PC: {core_words}", False
    out = [f"# GPU test: {here()}, {platform.platform()}", "", head, "", f"Commit {ses.commit()}, Rust core: {core_words}, {ROUNDS} rounds for each board.", "",
           "Seconds of routing, without reading, writing and checks (median of the runs):", "",
           "| Board | Open | CPU | GPU without the core | GPU, Triton | GPU, Rust core | CPU / core | Tracks of the core |",
           "|---|---|---|---|---|---|---|---|", *table, "", *[f"- {n}" for n in notes]]
    return "\n".join(out) + "\n", good


def pack(dst: Path, corpus: Path) -> int:
    """The tracked files of HEAD, the wheels of these sources and the corpus boards, in one ZIP with one top folder."""
    top = "copperway-gpu-test/"
    dst.unlink(missing_ok=True)
    subprocess.run(["git", "archive", "--format=zip", f"--prefix={top}", "-o", str(dst.resolve()), "HEAD"], cwd=ROOT, check=True)
    man = {e["slug"]: e["local_pcb"] for e in json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))}
    with zipfile.ZipFile(dst, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(top + "COMMIT.txt", ses.commit() + "\n")
        wheels = {w.name: w for d in (ROOT, ROOT / "wheels") for w in d.glob("pcbroute_core-*.whl")}
        for n, w in wheels.items():
            z.write(w, f"{top}wheels/{n}")
        for slug in CORPUS_BOARDS:
            b = corpus / slug / man[slug]
            for f in (b, *(b.with_suffix(x) for x in (".kicad_pro", ".kicad_dru"))):
                if f.is_file():
                    z.write(f, f"{top}gpu-test-boards/{slug}/{f.name}")
    print(f"{dst}: {dst.stat().st_size / 1e6:.0f} MB, wheels: {', '.join(wheels) or 'NONE'}")
    return 0 if any("win_amd64" in n for n in wheels) and any("manylinux" in n for n in wheels) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="two small boards, one run each: about 5 minutes")
    ap.add_argument("--reference", type=Path, action="append", default=[], help="tracks.json of another run (WSL2, say) to compare with")
    ap.add_argument("--results", type=Path, default=ROOT / "gpu-test-results")
    ap.add_argument("--fresh", action="store_true", help="run the steps that passed before again")
    ap.add_argument("--pack", type=Path, metavar="OUT.zip")
    ap.add_argument("--corpus", type=Path)
    a = ap.parse_args(argv)
    if a.pack:
        return pack(a.pack, a.corpus or ses.CORPUS)
    res = (a.results / here()).resolve()
    res.mkdir(parents=True, exist_ok=True)
    os.environ["COPPERWAY_DEVICE"] = "cuda"  # test the card, also where copperway would choose the CPU
    site, core_words = find_core(res)
    ref: dict[str, dict[str, str]] = {}
    for f in [REFERENCE, *a.reference]:
        for src, tracks in (json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}).items():
            for name, t in tracks.items():
                ref.setdefault(name, {})[src] = t
    steps, rows = plan(a.quick, site is not None), []
    print(f"Rust core: {core_words}\n{len(steps)} steps, results in {res}", flush=True)
    try:
        for i, s in enumerate(steps):
            d = res / s["id"]
            f, key = d / "result.json", f"{ses.commit()} {ses.source_hash()}"
            old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            if old.get("status") == "ok" and old.get("key") == key and not a.fresh:
                rows.append(old)
                continue
            d.mkdir(parents=True, exist_ok=True)
            (d / "log.txt").unlink(missing_ok=True)
            print(f"[{i + 1}/{len(steps)}] {s['id']} ...", flush=True)
            cf, t = d / "child.json", time.monotonic()
            cf.unlink(missing_ok=True)
            cmd = s.get("cmd") or [sys.executable, "-W", "ignore", str(ROOT / "scripts" / "amd_session.py"), "--child", s["child"], str(cf), "--device",
                                   s.get("device", "cuda"), *(["--board", s["board"], "--out", str(d / "out"), "--iters", str(ROUNDS), "--budget", "3000"]
                                                              if "board" in s else [])]
            env = {"PYTHONUTF8": "1", **s.get("env", {})}
            if site:
                env["COPPERWAY_CORE_SITE"] = site
                env["PYTHONPATH"] = os.pathsep.join([site, str(ROOT), os.environ.get("PYTHONPATH", "")])
            code, _ = ses._run(cmd, d / "log.txt", s["limit"], env)
            r = json.loads(cf.read_text(encoding="utf-8")) if cf.is_file() else {"ok": code == 0 and "child" not in s}
            row = {"id": s["id"], "key": key, **{k: s[k] for k in ("name", "mode") if k in s}, **r, "seconds_total": round(time.monotonic() - t, 1),
                   "status": "TIME LIMIT" if code is None else "ok" if r.get("ok") else "FAILED"}
            if row["status"] != "ok":
                row.setdefault("error", f"exit code {code}, see {s['id']}/log.txt" if code is not None else f"stopped after {s['limit']} s")
            f.write_text(json.dumps(row, indent=1), encoding="utf-8")
            rows.append(row)
            print(f"    {row['status']} {row['seconds_total']:.0f} s  {row.get('error', '')}", flush=True)
    except KeyboardInterrupt:
        print("stopped by hand: the results so far are kept")
    text, good = judge(rows, ref, core_words)
    (res / "summary.md").write_text(text, encoding="utf-8")
    for src, mode in ((f"{here()} GPU core", "core"), (f"{here()} cpu", "cpu")):  # for the other system: --reference
        t = {r["name"]: r["tracks"] for r in rows if r.get("mode") == mode and r["status"] == "ok"}
        tf = res / "tracks.json"
        have = json.loads(tf.read_text(encoding="utf-8")) if tf.is_file() and mode == "cpu" else {}
        tf.write_text(json.dumps({**have, **({src: t} if t else {})}, indent=1) + "\n", encoding="utf-8")
    dst = a.results / f"gpu-test-{here()}-{ses.commit()}.zip"
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(res.rglob("*")):
            if p.is_file() and "core-site" not in p.parts:
                z.write(p, p.relative_to(res.parent))
    print(f"\n{text}\nSend back this file: {dst.resolve()}")
    return 0 if good and len(rows) == len(steps) else 1


if __name__ == "__main__":
    sys.exit(main())
