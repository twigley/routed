"""pcbroute command line."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path


def _cmd_check_env(args) -> int:
    from .check_env import run_all
    res = run_all(args.only.split(",") if args.only else None)
    if args.json:
        print(json.dumps(res, indent=2, default=str))
    else:
        for name, r in res["checks"].items():
            mark = "SKIP" if r.get("skipped") else "OK  " if r["ok"] else "WARN" if r.get("optional") else "FAIL"
            detail = r.get("error") or r.get("note") or ", ".join(f"{k}={v}" for k, v in r.items()
                                                 if k not in ("ok", "files", "boards", "trace", "by_type"))
            print(f"[{mark}] {name}: {detail}")
            for row in r.get("boards", []) or r.get("files", []):
                print(f"         {row}")
        print("overall:", "OK" if res["ok"] else "FAIL")
    return 0 if res["ok"] else 1


def _cmd_infer(args) -> int:
    import yaml
    from .constraints import engine, infer
    got = infer.infer(engine.board_facts(Path(args.board)))
    out = Path(args.output or Path(args.board).with_name("constraints.inferred.yaml"))
    out.write_text("# inferred by pcbroute: review, edit, rename to constraints.yaml\n"
                   + yaml.safe_dump(got, sort_keys=False), encoding="utf-8")
    low = [k for k, v in got.get("nets", {}).items() if v["confidence"] < engine.LOW_CONFIDENCE]
    res = {"output": str(out), "nets": len(got.get("nets", {})), "diff_pairs": len(got.get("diff_pairs", [])),
           "keepaway": len(got.get("keepaway", [])), "low_confidence": low}
    print(json.dumps(res, indent=2) if args.json else
          f"wrote {out}: {res['nets']} net rules, {res['diff_pairs']} diff pairs, {res['keepaway']} keep-aways; "
          f"{len(low)} low-confidence (see file)")
    return 0


from .constraints.prepare import prepare as _prepare  # noqa: E402


def _cmd_constraints(args) -> int:
    board, out = Path(args.board), Path(args.output)
    w, rep = _prepare(board, args.constraints, out)
    summary = {"report": str(out / "constraints_report.json"), "netclasses": len(w["netclasses"]),
               "dru_rules": w["dru_rules"], "flagged": len(rep["low_confidence"])}
    print(json.dumps(summary, indent=2) if args.json else
          f"{summary['netclasses']} netclasses, {summary['dru_rules']} custom rules -> {out / 'work'}; "
          f"{summary['flagged']} flagged items in {summary['report']}")
    return 0


def _default_workers() -> int:
    """Physical cores - 1. Candidates are time-boxed and each drives its own engine, so two on one core's
    hyperthreads each get about half the routing done (8 cores / 16 threads: 26 unrouted at 15 workers, 14 at 7)."""
    import glob
    import os
    cores = {Path(c).read_text() for c in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/topology/core_cpus_list")}
    return max(1, (len(cores) or os.cpu_count() or 2) - 1)  # shortcut: sysfs is Linux-only, elsewhere counts threads


def _seconds(s: str) -> float:
    s = s.strip().lower()
    mult = {"s": 1, "m": 60, "h": 3600}.get(s[-1:], None)
    return float(s[:-1]) * mult if mult else float(s)


def _import_foreign(args) -> int | None:
    """If args.board is a board from another tool, import it to <output>/import/ and point args.board at the result.
    Returns an exit code to stop with, or None to go on."""
    from .io import foreign
    if not foreign.is_foreign_board(args.board):
        return None
    try:
        res = foreign.import_board(args.board, Path(args.output) / "import")
    except foreign.BoardImportError as e:
        print(f"pcbroute: {e}", file=sys.stderr)
        return 1
    print(f"Imported {args.board} to {res.board} with kicad-cli.", file=sys.stderr)
    for m in res.warnings:
        print(f"warning: {m}", file=sys.stderr)
    args.board = str(res.board)
    return None


def _cmd_import(args) -> int:
    args.output = args.output or "imported"
    from .io import foreign
    if not foreign.is_foreign_board(args.board):
        print(f"pcbroute import: {args.board} is not a board format that kicad-cli can import "
              f"({', '.join(foreign.FOREIGN_SUFFIXES)}).", file=sys.stderr)
        return 1
    code = _import_foreign(args)
    if code is not None:
        return code
    print(json.dumps({"board": args.board, "report": str(Path(args.output) / "import" / "import_report.json")}, indent=2)
          if args.json else f"Next: pcbroute auto {args.board} -o {args.output}/routed")
    return 0


def _cmd_route(args) -> int:
    import shutil
    from .executor.engine_client import require_engine
    if args.board.endswith(".kicad_sch"):  # was a traceback deep in the router
        print(f"pcbroute route needs a board (.kicad_pcb), but {args.board} is a schematic.\n"
              f"To place the parts and route them in one go, run:  pcbroute auto {args.board} -o out/", file=sys.stderr)
        return 1
    require_engine("pcbroute route (the portfolio router)")
    if (code := _import_foreign(args)) is not None:
        return code
    from . import portfolio
    from .io.splice import splice_copper
    from .verify import drc_kicad
    board, out = Path(args.board).resolve(), Path(args.output)
    from .verify import si_rules
    from .io.splice import refuse_overwrite
    refuse_overwrite(board, out / "best" / board.name, out / "work" / board.name)
    w, crep = _prepare(board, args.constraints, out)
    workers = args.workers or _default_workers()
    k = args.k or workers
    cands = portfolio.run_waves(w["board"], out / "candidates", k=k, workers=workers, seed=args.seed,
                                seconds=_seconds(args.budget), strip=args.rip_existing, planner=args.planner,
                                plan=si_rules.si_plan(crep) or None)
    best = cands[0]
    best_dir = out / "best"
    best_dir.mkdir(parents=True, exist_ok=True)
    final = best_dir / board.name
    if best.get("saved"):
        splice_copper(board, Path(best["saved"]), final)  # user's file + routed copper; original untouched
        shutil.copy(w["pro"], final.with_suffix(".kicad_pro"))
        shutil.copy(w["dru"], final.with_suffix(".kicad_dru"))
    report = {"board": str(board), "output": str(final), "best_engine_board": best.get("saved"),
              "work_board": str(w["board"]), "candidates": [{k2: v for k2, v in c.items() if k2 != "failures"}
                                                                         for c in cands],
              "best": {k2: v for k2, v in best.items() if k2 != "failures"}, "failures": best.get("failures", [])}
    if best.get("saved"):
        report["si"] = si_rules.si_report(Path(best["saved"]), crep, crep.get("stackup", {}))
    if args.verify and final.exists() and drc_kicad.find_kicad_cli():
        d = drc_kicad.run_drc(final, save=True)
        report["kicad_cli"] = {"version": d.kicad_version, "errors": len(d.errors), "unconnected": len(d.unconnected),
                               "clean": d.clean, "by_type": d.by_type(), "agrees_with_engine": d.clean == best["clean_pass"]}
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    summary = {"output": str(final), "clean_pass": best["clean_pass"], "unrouted": best.get("unrouted"),
               "drv": best.get("drv"), "vias": best.get("vias"), "wirelength_mm": best.get("wirelength_mm"),
               "candidates": k, "best_candidate": best["candidate"], "kicad_cli_clean": report.get("kicad_cli", {}).get("clean"),
               "si_ok": report.get("si", {}).get("ok"), "router": "portfolio",
               **labels({**best, "kicad_cli": report.get("kicad_cli")})}
    print(json.dumps(summary, indent=2) if args.json else
          f"{_status(summary)}: {final} (candidate {best['candidate']}/{k}, "
          f"unrouted {best.get('unrouted')}, DRV {best.get('drv')}, vias {best.get('vias')})"
          + (f"; kicad-cli clean={summary['kicad_cli_clean']}" if "kicad_cli" in report else "")
          + (f"; SI rules {'pass' if summary['si_ok'] else 'FAIL (see report.json)'}" if "si" in report else ""))
    return 0 if best["clean_pass"] and report.get("si", {}).get("ok", True) else 2


def _place(args, out: Path, util: float = 0.5, spread: float = 1.0, seed: int | None = None, frame=None,
           deadline: float | None = None) -> dict:
    from .place.run import place_schematic
    frame = frame or (Path(args.frame) if args.frame else None)
    return place_schematic(Path(args.board), out, frame=frame, copper=args.layers,
                           both_sides=args.both_sides, agent=args.agent and not args.rules_only,
                           seed=args.seed if seed is None else seed, util=util, spread=spread, hint=args.hint,
                           fp_board=Path(args.fp_board) if args.fp_board else None, deadline=deadline,
                           fab=(_fab_of(args) or "jlcpcb") if getattr(args, "router", None) == "gpu" else "none")


LEGACY_STEP = "the legacy router is at work. It does not count connections during the run"
PLACE_UTILS = (0.65, 0.55, 0.45)  # part coverage of an auto-sized board: tight first, roomier if routing fails
FRAME_SPREADS = (1.0, 1.6)        # fixed outline: the retry spaces congested parts / fine-pitch ICs out more
GROW_STEPS = (0.1, 0.2)           # explicit --allow-outline-growth only
FRAME_MIN_ROUTE_S = 1200          # a frame retry only if each attempt still gets this long to route (dense boards
                                  # starve when split: dual_smd at 15 min/attempt left 191 unrouted vs 76 at 30 min)


PLACE_SHARE = 0.4                 # placement may use this share of the time left at the start of an attempt ...
PLACE_CAP_S = 600.0               # ... but never more than this many seconds of optional iterations


def _placement_cutoff(start: float, deadline: float) -> float:
    """When the optional placement iterations stop (a monotonic time). The limit is 40 % of the time left, at most
    600 s, and always leaves a third of the time left (up to 30 s) for a route. A large board then gets a route
    before the budget ends: placement alone took 140 to 415 s of 300 s on the 2026-12-21 baseline."""
    left = deadline - start
    return min(deadline - min(30.0, left / 3), start + min(PLACE_CAP_S, PLACE_SHARE * left))


def _frame_copper_warning(frame: Path) -> str | None:
    """Tracks / vias drawn in the --frame board: the GPU router removes every old track and via and routes all
    connections itself, so say so instead of silently dropping the user's hand routing."""
    from .io import sexpr
    heads = [h for h, _, _ in sexpr.top_level_spans(Path(frame).read_text(encoding="utf-8"))]
    t, v = sum(h in ("segment", "arc") for h in heads), heads.count("via")
    if not (t or v):
        return None
    return (f"warning: {frame.name} already has {t} track segment(s) and {v} via(s). The GPU router keeps the locked "
            "ones, removes the others and routes the rest itself, so unlocked hand routing in the frame is not kept. To "
            "keep it, lock it in KiCad, or route the board itself (not the schematic) with --keep-tracks all.")


def _auto_ok(clean_pass: bool, lab: dict) -> bool:
    """Require a passing route, confirmed connectivity and no fab violation."""
    return clean_pass and lab["router_clean"] and lab["fab_ok"]


def _placement_problem(log: dict) -> str | None:
    """An unrouted board may have opens, but must have a complete placement and DRC."""
    check = log.get("kicad_check") or {}
    problems = []
    if log.get("unplaced"):
        problems.append("Some parts did not fit: " + ", ".join(log["unplaced"]))
    if log.get("no_footprint"):
        problems.append("Missing footprints: " + ", ".join(log["no_footprint"]) + ". Set the Footprint field of these "
                        "symbols in the schematic. With --frame, you can also place the part in the frame board")
    counts = check.get("blocking_error_counts", {})
    if counts:
        details = ", ".join(f"{key}={n}" for key, n in sorted(counts.items()))
        problems.append("Placement DRC failed" + (f" ({details})" if details else ""))
    elif check.get("status") not in ("passed", "failed"):
        reason = check.get("error") or check.get("skipped") or "no valid KiCad result"
        problems.append(f"Placement DRC unavailable: {reason}")
    return ". ".join(problems) or None


def _report_other_drc(log: dict) -> None:
    counts = (log.get("kicad_check") or {}).get("nonblocking_error_counts")
    if counts:
        detail = ", ".join(f"{k}={n}" for k, n in sorted(counts.items()))
        print(f"KiCad errors that do not block placement ({detail}). Review before fabrication.", file=sys.stderr)


def _auto_schematic(args, result_stream=None) -> int:
    """Schematic in: place, route; if routing is incomplete, re-place roomier: a bigger auto outline, or with a
    frame (fixed outline) more spacing and another seed. Prefer a route that passes the fab checks.
    Otherwise keep the best routing, then the smallest board."""
    import os
    import time
    from .auto import run_auto
    from .io.outputs import fresh_attempt, publish_auto, write_summary
    from .progress import run as progress_run
    os.environ["PCBROUTE_REFILL_POURS"] = "1"  # our ground pour is refilled after routing (worker.copper_zones)
    out, total = Path(args.output), _seconds(args.budget)
    start = time.monotonic()
    deadline = start + total
    gpu = args.router == "gpu"
    bad = _gpu_unsupported(args, None) if gpu else []
    if bad:  # checked before placement: a wrong key must not cost a placement
        print("pcbroute auto: " + "\n".join(bad), file=sys.stderr)
        return 1
    if gpu and args.frame and (w := _frame_copper_warning(Path(args.frame))):
        print(w, file=sys.stderr)
    if any(src and Path(src).parent.resolve() == (out / "best").resolve() for src in (args.board, args.frame)):
        print("pcbroute: the result folder contains an input project. Choose another output folder.", file=sys.stderr)
        return 1
    steps = [(None, s, 0.0) for s in FRAME_SPREADS] if args.frame else [(u, 1.0, 0.0) for u in PLACE_UTILS]
    if args.allow_outline_growth:
        steps += [(None, FRAME_SPREADS[-1], g) for g in GROW_STEPS]
    if args.frame and not gpu:
        steps = steps[:max(1, int(total // FRAME_MIN_ROUTE_S))]
    out.mkdir(parents=True, exist_ok=True)
    tries, best, failure = [], None, None
    for k, (u, spread, grow) in enumerate(steps):
        if time.monotonic() >= deadline:
            break
        name = f"u{round(u * 100)}" if u else f"framed_s{spread:g}" + (f"_g{round(grow * 100)}" if grow else "")
        d = fresh_attempt(out / name)
        attempt_start = time.monotonic()
        with progress_run(total) as progress:
            progress.attempt, progress.attempts = k + 1, len(steps)
            progress.stage("placing", f"attempt {k + 1} of up to {len(steps)}, reading the schematic and placing the parts")
        frame = delta = None
        if grow:
            from .place.run import grow_frame
            d.mkdir(parents=True, exist_ok=True)
            sides = grow_frame(Path(args.frame), d / "frame.kicad_pcb", grow)
            if sides is None:
                continue  # not a rectangle, or every side holds a connector / switch
            frame = d / "frame.kicad_pcb"
            delta = [round(sides.get(a, 0) + sides.get(b, 0), 6) for a, b in (("l", "r"), ("t", "b"))]
            print(f"trying outline growth: +{delta[0]} x +{delta[1]} mm")
        # Stop the optional placement iterations at the placement share of the remaining time. Always finish
        # legalisation, writing and DRC, even when they run past this soft limit.
        cutoff = _placement_cutoff(attempt_start, deadline)
        try:
            log = _place(args, d / "placed", u or 0.5, spread, seed=args.seed + k, frame=frame, deadline=cutoff)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            failure = f"Placement failed: {exc}"
            print(failure, file=sys.stderr)
            break
        entry = {"util": u, "spread": spread, "grow": grow, "outline_mm": log["outline_mm"], "placed": log["board"],
                 "outline_delta_mm": delta or [0.0, 0.0], "placement_s": round(time.monotonic() - attempt_start, 3),
                 "placement_limited": log.get("placement_limited", False),
                 "unplaced": log["unplaced"], "no_footprint": log.get("no_footprint", []),
                 "kicad_check": log.get("kicad_check")}
        tries.append(entry)
        print(f"placed: {log['board']} ({log['outline_mm'][0]} x {log['outline_mm'][1]} mm)")
        _report_other_drc(log)
        if problem := _placement_problem(log):
            entry["placement_error"] = problem
            print(problem, file=sys.stderr)
            if (log.get("kicad_check") or {}).get("status") not in ("passed", "failed"):
                failure = problem
                break
            if log.get("no_footprint"):
                break  # a new seed cannot supply a footprint
            continue
        constraints = args.constraints
        if constraints and constraints != "none" and log.get("net_renames"):  # rules follow the renamed frame nets
            from .place.run import translate_constraints
            constraints = str(translate_constraints(Path(constraints), log["net_renames"], d / "constraints.yaml"))
        remaining = deadline - time.monotonic()
        allowance = remaining / (len(steps) - k)
        if log.get("placement_limited"):
            allowance = remaining  # no spare time for another full placement
        if allowance <= 0:
            break
        route_start = time.monotonic()
        if gpu:
            try:
                rep = _route_gpu_agent(args, Path(log["board"]), d / "best", allowance, args.fab,
                                       constraints=constraints, guides=args.guides, work=d)
            except RouteStopped as exc:  # a rule that does not fit the placed board: the router printed why
                failure = str(exc)
                break
        else:
            progress.stage("routing", LEGACY_STEP, next="check the board")
            rep = run_auto(Path(log["board"]), d, constraints=constraints, guides_path=args.guides,
                           budget_s=allowance,
                           workers=args.workers or _default_workers(), k=args.k, seed=args.seed,
                           agent=args.agent, agent_rounds=args.agent_rounds, agent_budget_usd=args.agent_budget,
                           model=args.agent_model, planner=args.planner, fab=args.fab)
        entry["route_wall_s"] = round(time.monotonic() - route_start, 3)
        if rep.get("timing_s"):
            entry["timing_s"] = rep["timing_s"]
        if args.frame:
            from .place.run import check_frame
            try:
                check_frame(Path(log["board"]), Path(rep["output"]), hint=False)
            except (OSError, ValueError, RuntimeError) as exc:
                failure = f"Frame verification failed: {exc}"
                entry["frame_error"] = failure
                print(failure, file=sys.stderr)
                break
            entry["frame_checked"] = True
        lab = {**labels(rep), "checks": _checks(rep, args.fab)}
        entry.update(clean=_auto_ok(rep["clean_pass"], lab), unrouted=rep["unrouted"], drv=rep["drv"], output=rep["output"],
                     kicad_cli=rep.get("kicad_cli"), practice=(rep.get("practice") or {}).get("counts"),
                     router="gpu" if gpu else "portfolio", **lab,
                     open_connections=rep.get("open_connections"),
                     fab=rep.get("fab"), result=rep.get("result"), skipped_rules=rep.get("skipped_rules", []),
                     **({"agent": rep["agent"]} if rep.get("agent") else {}))
        print(f"  routed: {_status(lab)} (unrouted {rep['unrouted']}, DRV {rep['drv']})")
        key = (not entry["clean"], not rep["clean_pass"], rep["unrouted"] or 0, rep["drv"] or 0,
               log["outline_mm"][0] * log["outline_mm"][1])
        if best is None or key < best[0]:
            best = (key, entry, d)
        if entry["clean"]:
            break
    now = time.monotonic()
    summary = {"attempts": tries, "best": best[1] if best else None, "budget_s": total,
               "budget_expired": now >= deadline, "attempts_wall_s": round(now - start, 3)}
    if failure:
        summary["attempt_error"] = failure
    if not best:
        last_problem = tries[-1].get("placement_error") if tries else None
        summary["reason"] = failure or last_problem or (
            "The time budget expired before routing could start. Try a longer budget."
            if now >= deadline else "No routable placement. Check the placement attempts.")
        if last_problem and now >= deadline:
            summary["reason"] += ". The time budget expired before routing could start."
    if best:  # the same top-level fields as a board run's report (output, unrouted, drv, kicad_cli, router, labels)
        summary.update({k: v for k, v in best[1].items() if k not in ("util", "spread", "grow")},
                       output=str(out / "best" / Path(best[1]["output"]).name))
    if best:
        publish_auto(Path(best[1]["output"]), out, summary)  # (a Claude round's result is in its own folder)
    else:
        write_summary(out, summary)
    b = summary["best"]
    print(json.dumps(summary, indent=2, default=str) if args.json else
          (f"{_status(b)}: {out / 'best'} ({b['outline_mm'][0]} x {b['outline_mm'][1]} mm, "
           f"unrouted {b['unrouted']}, DRV {b['drv']}); report: {out / 'report.json'}" + _open_hint(b, out) if b else summary["reason"]),
          file=result_stream)
    return 1 if failure and not b else 0 if b and b["clean"] else 2


def _open_hint(rep: dict, out: Path) -> str:
    n = len(rep.get("open_connections") or [])
    return f"\nTo list the {n} open connection(s), run: pcbroute report {out}" if n else ""


def _checks(rep: dict, profile: str | None = None) -> dict:
    """Check coverage. Legacy fab_ok means no known violations, even when a check did not run."""
    k = rep.get("kicad_cli") or {}
    drc = "unavailable"
    if k.get("errors") is not None and k.get("unconnected") is not None:
        drc = "failed" if k["errors"] or k["unconnected"] else "passed"
    fab = rep.get("fab") or {}
    practice = rep.get("practice") or {}
    # The portfolio backend stores a passing fab check only in practice.
    selected = fab.get("profile", practice.get("fab"))
    violations = fab.get("violations", practice.get("must"))
    status = "unavailable"
    if violations:
        status = "failed"
    elif profile == "none" or (profile is None and selected == "none"):
        status = "disabled"
    elif violations == [] and selected and (profile is None or selected == profile):
        status = "passed"
    return {"kicad_cli": drc, "fab": status}


def labels(rep: dict) -> dict:
    """The three result words (docs/design/V5_DECISION.md), the same for every backend: connected (no unconnected item),
    router_clean (connected, no DRC violation involving the router's copper), board_clean (connected, no KiCad DRC
    error on the whole board; None when kicad-cli did not run)."""
    k = rep.get("kicad_cli") or {}
    connected = k.get("unconnected", rep.get("unrouted")) == 0
    return {"connected": connected, "router_clean": connected and not rep.get("drv"),
            "board_clean": (connected and k["errors"] == 0) if "errors" in k else None,
            "fab_ok": not (rep.get("fab") or {}).get("violations")}


def _status(lab: dict) -> str:
    low = "" if lab.get("fab_ok", True) else "NOT READY TO ORDER (below fab minimums, see the report): "
    fab = lab.get("checks", {}).get("fab")
    if not low and fab in ("disabled", "unavailable"):
        low = f"Fab check {fab}. "
    return low + ("BOARD CLEAN" if lab["board_clean"] else "ROUTER CLEAN (board DRC has errors)" if lab["router_clean"]
            and lab["board_clean"] is False else "ROUTER CLEAN (board DRC not run)" if lab["router_clean"] else
            "CONNECTED, router DRC errors" if lab["connected"] else "INCOMPLETE")


def _pick_router(args) -> None:
    """`auto` without --router: our GPU router. It also takes a rules file (-c) and guides; a key that only the older
    router reads is refused with its name, never a silent switch to the older router. An explicit --router is never
    overridden."""
    if not args.router:
        args.router = "gpu"


def _gpu_unsupported(args, board: Path | None) -> list[str]:
    """Problems of the rules file and the guides file for our router, one line each: refused, never silently
    ignored. The board-dependent checks (a pattern that matches no net) come when the router reads the board."""
    from .constraints import rules_file
    from .router import guides as gmod
    bad = []
    try:
        if args.constraints not in (None, "none"):
            rules_file.load(Path(args.constraints))
        if args.guides:
            gmod.load(Path(args.guides))
    except (rules_file.RulesFileError, gmod.GuidesError) as e:
        bad += e.problems
    return bad


class RouteStopped(RuntimeError):
    """The GPU router stopped before routing (a rule that does not fit the board). It printed the reason."""


def _fab_of(args) -> str | None:
    """--fab, else fab.profile of the rules file (as in the older router); None: the router's default (jlcpcb)."""
    if args.fab or args.constraints in (None, "none"):
        return args.fab
    from .constraints import rules_file
    return rules_file.fab_profile(rules_file.load(Path(args.constraints)))


def _keep_mode(args) -> str:
    """What the GPU router keeps of a board's tracks and vias: --rip-existing keeps only the locked ones."""
    if args.rip_existing:
        if getattr(args, "keep_tracks", None) == "all":
            raise SystemExit("pcbroute auto: --rip-existing and --keep-tracks all contradict each other")
        return "locked"
    return getattr(args, "keep_tracks", None) or "all"


def _route_gpu(board: Path, out: Path, budget_s: float, fab: str | None = "jlcpcb", keep: str = "locked",
               constraints: str | None = None, guides: str | None = None) -> dict:
    """Our GPU router (pcbroute.router.route) on a placed board, in run_auto's report shape. fab None: the rules
    file's fab.profile, else jlcpcb. Raises RouteStopped if the router stopped before routing."""
    from .router import route as groute
    argv = [str(board), str(out), "--budget", str(budget_s), "--plain", "--keep-tracks", keep]
    argv += ["--fab", fab] if fab else []
    argv += ["--constraints", str(constraints)] if constraints is not None else []  # ("none": nothing inferred)
    argv += ["--guides", str(guides)] if guides else []
    if groute.main(argv) == 1 and not (out / "report.json").exists():
        raise RouteStopped("The router stopped before routing. See the message above.")
    r = json.loads((out / "report.json").read_text())
    drc = r.get("kicad_drc", {})
    unrouted = drc.get("unconnected", r["unrouted"])
    return {"clean_pass": unrouted == 0 and not drc.get("routing_errors"), "unrouted": unrouted,
            "drv": drc.get("routing_errors", 0), "output": str(out / board.name), "kicad_cli": drc, "fab": r.get("fab"),
            "open_connections": r.get("open_connections"), "kept_copper": r.get("kept_copper"),
            "result": r.get("result"), "rule_audit": r.get("rule_audit"), "skipped_rules": r.get("skipped_rules", []),
            "rules_file": r.get("rules_file"), "guides": r.get("guides"),
            "timing_s": r.get("timing_s"), "total_s": r.get("total_s"), "report": r}


def _route_gpu_agent(args, board: Path, out: Path, budget_s: float, fab: str | None, keep: str = "locked",
                     constraints: str | None = None, guides: str | None = None, work: Path | None = None) -> dict:
    """_route_gpu, then, with --agent, the Claude routing rounds (router/rounds.py): the first route gets half the
    budget, the rounds share the rest. Without the Claude CLI the rounds are skipped with a message."""
    import time
    from .router import guides as gmod
    from .router import rounds
    agent = getattr(args, "agent", False)
    if not agent or not rounds.available():
        if agent:
            print(f"pcbroute: {rounds.NO_CLAUDE}.", file=sys.stderr)
        rep = _route_gpu(board, out, budget_s, fab, keep, constraints=constraints, guides=guides)
        if agent:
            rep["agent"] = {"rounds": [{"skipped": rounds.NO_CLAUDE}], "cost_usd": 0.0}
        return rep
    t0 = time.monotonic()
    first = _route_gpu(board, out, budget_s / 2, fab, keep, constraints=constraints, guides=guides)

    def again(b, o, seconds, gfile):  # the last result again: its other copper is kept as it is
        try:
            return _route_gpu(b, o, seconds, fab, "all", constraints=constraints, guides=str(gfile))
        except RouteStopped as exc:
            return {"clean_pass": False, "unrouted": math.inf, "drv": math.inf, "error": str(exc)}
    res = rounds.run_rounds(first, work or out.parent, again, budget_s - (time.monotonic() - t0),
                            rounds=args.agent_rounds, budget_usd=args.agent_budget, model=args.agent_model,
                            guides=gmod.load(Path(guides)) if guides else None)
    best = res["best"]
    best["agent"] = {"rounds": res["rounds"], "cost_usd": res["cost_usd"]}
    return best


def _cmd_place(args) -> int:
    try:
        log = _place(args, Path(args.output))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}))
        print(f"pcbroute place: {exc}", file=sys.stderr)
        return 1
    problem = _placement_problem(log)
    _report_other_drc(log)
    print(json.dumps(log, indent=2) if args.json else
          f"placed: {log['board']} ({log['outline_mm'][0]} x {log['outline_mm'][1]} mm, {log['parts']} parts, "
          f"{len(log['bottom'])} on the bottom, wirelength estimate {log['hpwl_mm']} mm"
          + ")" + (f"\n{problem}" if problem else ""))
    if (log.get("kicad_check") or {}).get("status") not in ("passed", "failed"):
        return 1
    return 2 if problem else 0


def _cmd_auto(args) -> int:
    from .progress import run
    with run(_seconds(args.budget)):
        return _auto_streams(args)


def _auto_streams(args) -> int:
    from contextlib import redirect_stdout
    if args.json:
        # Placement and the routers also print progress. Reserve stdout for the final result.
        result_stream = sys.stdout
        with redirect_stdout(sys.stderr):
            return _run_auto(args, result_stream)
    return _run_auto(args, sys.stdout)


def _run_auto(args, result_stream) -> int:
    import os
    from .progress import current
    if progress := current():  # the next import takes seconds
        progress.stage("placing" if args.board.endswith(".kicad_sch") else "reading", "starting pcbroute")
    from .auto import run_auto
    _pick_router(args)
    if args.router == "portfolio":  # stop now, before placing or routing anything
        from .executor.engine_client import require_engine
        require_engine("pcbroute auto with the portfolio router")
    # real boards: KiCad refills pours, so stale fills are not obstacles (a placed dual_smd board: 106 unrouted
    # without, 60 with); off is PCBWorld's benchmark protocol, set PCBROUTE_REFILL_POURS=0 to keep it
    os.environ.setdefault("PCBROUTE_REFILL_POURS", "1")
    if args.board.endswith(".kicad_sch"):
        return _auto_schematic(args, result_stream)
    if (code := _import_foreign(args)) is not None:
        return code
    if args.router == "gpu":
        bad = _gpu_unsupported(args, Path(args.board))
        if bad:
            print("pcbroute auto: " + "\n".join(bad), file=sys.stderr)
            return 1
        import tempfile
        from .io.outputs import check_destination, publish_auto
        from .io.splice import refuse_overwrite
        keep = _keep_mode(args)  # (before anything is written)
        out, board = Path(args.output), Path(args.board)
        final = out / "best" / board.name
        refuse_overwrite(board, final)
        check_destination(board, final.parent)
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out, prefix=".auto-") as td:
            try:
                rep = _route_gpu_agent(args, board, Path(td) / "best", _seconds(args.budget), _fab_of(args), keep,
                                       constraints=args.constraints, guides=args.guides, work=out)
            except RouteStopped:
                return 1
            src = Path(rep.pop("output"))
            rep.pop("report", None)
            rep = {"router": "gpu", "board": args.board, **rep, **labels(rep), "output": str(final),
                   "checks": _checks(rep, args.fab)}
            publish_auto(src, out, rep)
        print(json.dumps(rep, indent=2, default=str) if args.json else
              f"{_status(rep)}: {rep['output']} (unconnected {rep['unrouted']}, router DRC {rep['drv']}); "
              f"report: {out / 'report.json'}" + ("" if rep["fab_ok"] else "\n" + rep["result"]["message"]) + _open_hint(rep, out),
              file=result_stream)
        return 0 if _auto_ok(rep["clean_pass"], rep) else 2
    if progress:
        progress.stage("routing", LEGACY_STEP, next="check the board")
    rep = run_auto(Path(args.board), Path(args.output), constraints=args.constraints, guides_path=args.guides,
                   budget_s=_seconds(args.budget), workers=args.workers or _default_workers(),
                   k=args.k, seed=args.seed, agent=args.agent, agent_rounds=args.agent_rounds,
                   agent_budget_usd=args.agent_budget, model=args.agent_model, rip_existing=args.rip_existing,
                   planner=args.planner, fab=args.fab)
    lab = {**labels(rep), "checks": _checks(rep, args.fab)}
    short = {k: rep.get(k) for k in ("output", "clean_pass", "unrouted", "drv", "vias", "agent_cost_usd", "seconds")}
    short.update(router="portfolio", **lab)
    short["kicad_cli_clean"] = rep.get("kicad_cli", {}).get("clean")
    print(json.dumps(short, indent=2) if args.json else
          f"{_status(lab)}: {rep['output']} (unrouted {rep['unrouted']}, "
          f"DRV {rep['drv']}, agent ${rep['agent_cost_usd']}, {rep['seconds']}s); report: {Path(args.output) / 'report.json'}"
          + ("" if lab["fab_ok"] else "\n" + "; ".join(f"{v['source']}: {v['rule']} {v['mm']} < {v['limit']} mm"
                                                       for v in rep["fab"]["violations"])), file=result_stream)
    return 0 if _auto_ok(rep["clean_pass"], lab) else 2


def _cmd_verify(args) -> int:
    import subprocess
    import tempfile
    from .verify import drc_kicad
    source = Path(args.board).resolve()
    schematic = Path(args.schematic).resolve() if args.schematic else None
    res = {"board": str(source), "strict": args.strict, "schematic": str(schematic) if schematic else None,
           "refilled": False, "parity": {"status": "not_requested" if not schematic else "unavailable"}}
    have_cli = drc_kicad.find_kicad_cli()
    snapshot = bool(args.strict or schematic or args.critical_nets)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        try:
            board = drc_kicad.stage_project(source, Path(td), schematic) if snapshot and have_cli else source
            if have_cli:
                d = (drc_kicad.run_drc(board, save=True, parity=bool(schematic), refill=True)
                     if snapshot else drc_kicad.run_drc(board))
                if snapshot and not all(isinstance(d.raw.get(k), list) for k in ("violations", "unconnected_items")):
                    raise ValueError("incomplete KiCad DRC result")
                res["refilled"] = snapshot
                res["kicad_cli"] = {"version": d.kicad_version, "clean": d.clean, "errors": len(d.errors),
                                    "unconnected": len(d.unconnected), "by_type": d.by_type(),
                                    "ignored_checks": d.raw.get("ignored_checks", [])}
                if schematic:
                    items = d.raw.get("schematic_parity")
                    if not isinstance(items, list):
                        raise ValueError("missing KiCad schematic parity result")
                    failed = any(x.get("severity") == "error" for x in items)
                    res["parity"] = {"status": "failed" if failed else "passed", "items": items}
            elif args.strict or schematic:
                res["kicad_error"] = "Install KiCad 10 or set PCBROUTE_KICAD_CLI."
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            res["kicad_error"] = str(e)
            board = source
        return _verify_snapshot(args, board, res, have_cli)


def _verify_snapshot(args, board, res, have_cli):
    import math
    import subprocess
    from .executor.engine_client import engine_installed
    eng = None
    if args.critical_nets:
        from .verify.critical import review
        try:
            res["critical_nets"] = review(board, Path(args.critical_nets),
                                          incomplete=res.get("kicad_cli", {}).get("unconnected") != 0)
        except (ValueError, OSError) as e:
            res["critical_error"] = str(e)
    from .verify.si_rules import board_copper
    try:  # our own reader: what the engine also measured (vias, track length), with or without the engine
        tracks, vias, layers = board_copper(board)
        res["copper"] = {"copper_layers": layers, "track_segments": len(tracks), "vias": len(vias),
                         "wirelength_mm": round(sum(math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm) for t in tracks), 3)}
    except (OSError, ValueError, IndexError, AttributeError) as e:
        res["copper_error"] = str(e)
    if engine_installed():  # optional second opinion (the older router's KiCad 9 engine); kicad-cli above is the check
        import tempfile
        from .executor.worker import evaluate_file
        from .io.downconvert import downconvert_file
        try:
            with tempfile.TemporaryDirectory() as td:  # engine reads KiCad 9: down-convert a copy if needed
                k9 = Path(td) / board.name
                downconvert_file(board, k9)
                for ext in (".kicad_pro", ".kicad_dru"):
                    if board.with_suffix(ext).exists():
                        k9.with_suffix(ext).write_bytes(board.with_suffix(ext).read_bytes())
                eng = evaluate_file(k9, python=sys.executable)
            res["engine"] = {k: eng[k] for k in ("clean_pass", "unrouted", "drv", "drv_by_type", "vias", "wirelength_mm")}
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            res["engine_error"] = str(e)
    else:
        res["engine"] = "not installed (add it with: bash scripts/setup_env.sh --with-engine)"
    if eng and "kicad_cli" in res and res["kicad_cli"]["clean"] != eng["clean_pass"]:
        res["disagreement"] = "engine and kicad-cli disagree: please report (spec §9.2)"
    if not have_cli and eng is None:
        res["kicad_error"] = ("No engine and no kicad-cli found. Install KiCad 10 or add the engine with "
                              "bash scripts/setup_env.sh --with-engine")
    from .verify import practice
    if have_cli or eng is not None:
        try:
            res["practice"] = practice.check(board, args.fab)
        except (OSError, RuntimeError, ValueError) as e:
            res["practice_error"] = str(e)
    checks = res["checks"] = _checks(res, args.fab)
    checks["engine"] = "unavailable" if eng is None else "passed" if eng["clean_pass"] else "failed"
    errors = [res[k] for k in ("kicad_error", "practice_error", "engine_error", "critical_error") if k in res]
    if errors:
        for error in errors:
            print(f"pcbroute verify: {error}", file=sys.stderr)
        rc = 1
    elif args.strict and checks["fab"] == "unavailable":
        print("pcbroute verify: missing result for the selected fab", file=sys.stderr)
        rc = 1
    elif "failed" in (checks["engine"], checks["kicad_cli"], res["parity"]["status"]) or (args.strict and checks["fab"] != "passed"):
        rc = 2
    else:
        rc = 0
    res["ok"] = rc == 0
    print(json.dumps(res, indent=2))
    return rc


def _via_count(rep: dict, folder: Path):
    """The via count of a report: top level, under best, in quality, or in best/report.json. None if unknown."""
    inner = {}
    try:
        inner = json.loads((folder / "best" / "report.json").read_text())
    except (OSError, ValueError):
        pass
    for src in (rep, rep.get("best") or {}, rep.get("quality") or {}, inner, inner.get("quality") or {}):
        if isinstance(src, dict) and src.get("vias") is not None:
            return src["vias"]
    return None


def _cmd_report(args) -> int:
    rep = json.loads((Path(args.out) / "report.json").read_text())
    if args.json:
        print(json.dumps(rep, indent=2))
        return 0
    if "best" in rep and rep["best"] is None:
        print(rep.get("reason") or "Nothing could be placed. Check the placement attempts.")
        return 0
    print(f"output:  {rep.get('output')}")
    checks = rep.get("checks") or _checks(rep)
    lab = {**labels(rep), "checks": checks}
    vias = _via_count(rep, Path(args.out))
    print(f"result:  {_status(lab)}  unrouted {rep.get('unrouted')}  DRV {rep.get('drv')}"
          + (f"  vias {vias}" if vias is not None else ""))
    print(f"checks:  kicad-cli {checks['kicad_cli']}, fab {checks['fab']}")
    if version := (rep.get("kicad_cli") or {}).get("version"):
        print(f"kicad-cli version: {version}")
    for warning in rep.get("skipped_rules", []):
        print("rule:   ", warning)
    for ph in rep.get("phases", []):
        print("phase:  ", {k: v for k, v in ph.items() if k not in ("rounds", "warnings", "errors")})
    for f in rep.get("failures", [])[:20]:
        print(f"unrouted: {f.get('net_name', f['net'])} {f['from'][:2]} -> {f['to'][:2]} ({f['suggested_category']})")
    from .verify.opens import listing
    shown, hidden = listing(rep.get("open_connections"))
    for line in shown:
        print("open:   ", line)
    if hidden:
        print(f"open:    {hidden} more not shown. See open_connections in {Path(args.out) / 'report.json'}")
    for fl in rep.get("placement_flags", []):
        print("flag:   ", fl)
    return 0


def _gpu_revise(args, out: Path, rep: dict) -> int:
    """Route a GPU run's result again with guides: the unlocked tracks and vias of the guided nets go, the other copper
    stays (--keep-tracks all). Writes out/revise-N/ (best/ and report.json)."""
    from .io.outputs import fresh_attempt
    from .router import guides as gmod
    from .router import rounds
    src = Path((rep.get("best") or {}).get("output") or rep.get("output") or "")
    if not src.is_file():
        print(f"pcbroute revise: the routed board of {out} is missing ({src}); route it again with pcbroute auto",
              file=sys.stderr)
        return 1
    try:
        g = gmod.load(Path(args.guides))
    except gmod.GuidesError as e:
        print(f"pcbroute revise: {e}", file=sys.stderr)
        return 1
    rd = fresh_attempt(out / f"revise-{len(list(out.glob('revise-*')))}")
    stripped = rd / "input" / src.name
    removed = rounds.strip_nets(src, stripped, set(g.get("nets") or {}))
    rf = args.constraints or ((rep.get("rules_file") or (rep.get("best") or {}).get("rules_file") or {}).get("file"))
    if rf and rf != "none" and not Path(rf).is_file():
        rf = None  # (the net-name rules: inferred again)
    fab = args.fab or ((rep.get("fab") or (rep.get("best") or {}).get("fab") or {}).get("profile"))
    try:
        new = _route_gpu(stripped, rd / "best", _seconds(args.budget), fab, "all", constraints=rf, guides=args.guides)
    except RouteStopped:
        return 1
    before = (rep.get("best") or rep).get("unrouted")
    print(f"{_status({**labels(new), 'checks': _checks(new, fab)})}: {new['output']} (unconnected {new['unrouted']}, "
          f"was {before}; removed {removed} track(s) / via(s) of {len(g.get('nets') or {})} guided net(s)); "
          f"report: {rd / 'best' / 'report.json'}")
    return 0 if new["clean_pass"] else 2


def _cmd_revise(args) -> int:
    """Apply a guides patch to a previous run and route again (out/revise-N/). A GPU run: the GPU router, no engine.
    A portfolio run: the older router."""
    import shutil
    out = Path(args.out)
    if not (out / "report.json").is_file():
        print(f"pcbroute revise: {out / 'report.json'} not found. Give the output folder of pcbroute auto", file=sys.stderr)
        return 1
    rep = json.loads((out / "report.json").read_text())
    if rep.get("router") == "gpu" or (rep.get("best") or {}).get("router") == "gpu":
        return _gpu_revise(args, out, rep)
    from .executor.engine_client import require_engine
    require_engine("pcbroute revise")
    from . import portfolio
    from .agent import guides as gmod
    from .auto import board_json
    from .io.splice import splice_copper
    if "work_board" not in rep:
        print(f"pcbroute revise: {out} is not a portfolio (PNS) run of a placed board; revise needs one", file=sys.stderr)
        return 1
    work = Path(rep["work_board"])
    base = Path(rep["best_engine_board"])   # previous best routing (KiCad 9 engine copy)
    for ext in (".kicad_pro", ".kicad_dru"):  # the engine reads rules next to the board
        if work.with_suffix(ext).exists():
            shutil.copy(work.with_suffix(ext), base.with_suffix(ext))
    original = Path(rep["board"])
    g = gmod.load(Path(args.guides))
    codes = {n: v["code"] for n, v in board_json(base)["nets"].items()}
    plan, patch, warn = gmod.to_executor(g, codes)
    unroute = sorted({codes[n] for n in (g.get("nets") or {}) if n in codes})  # only the guided nets move
    n = len(list(out.glob("revise-*")))
    rd = out / f"revise-{n}"
    workers = args.workers or _default_workers()
    cands = portfolio.run(base, rd / "candidates", k=args.k or workers, workers=workers, seed=args.seed,
                          seconds=_seconds(args.budget), strip=False, plan=plan, patch=patch, unroute=unroute)
    best = cands[0]
    final = rd / "best" / original.name
    final.parent.mkdir(parents=True, exist_ok=True)
    if best.get("saved"):
        splice_copper(original, Path(best["saved"]), final)
        for ext in (".kicad_pro", ".kicad_dru"):
            shutil.copy(work.with_suffix(ext), final.with_suffix(ext))
    (rd / "report.json").write_text(json.dumps({"board": str(original), "output": str(final), "guides": args.guides,
                                                "warnings": warn, **{k: best.get(k) for k in
                                                ("clean_pass", "unrouted", "drv", "vias", "failures")}}, indent=2,
                                               default=str))
    print(f"{_status(labels(best))}: {final} (unrouted {best.get('unrouted')})"
          + (f"; warnings: {warn}" if warn else ""))
    return 0 if best["clean_pass"] else 2


def _cmd_plan(args) -> int:
    """Interactive planning chat: Claude turns plain-English intent into guides.yaml and constraints.yaml for the GPU
    router. Reads the board file itself (no engine). Without the Claude CLI it writes board.json and stops."""
    import subprocess
    from .agent.planner_agent import SKILL, claude_exe
    from .router import rounds
    board = Path(args.board).resolve()
    d = Path(args.output).resolve()
    d.mkdir(parents=True, exist_ok=True)
    (d / "board.json").write_text(json.dumps(rounds.board_json(board)))
    if not rounds.available():
        print(f"pcbroute plan: wrote {d / 'board.json'}, but the Claude CLI (claude) was not found, so there is no "
              "chat. Install Claude Code, or write guides.yaml yourself (docs/USER_GUIDE.md, Guides).", file=sys.stderr)
        return 1
    prompt = (f"Board: {board.name}. Its nets and pad positions are in {d / 'board.json'}. Ask me how I want it routed "
              f"(priorities, layers, sensitive or high-current nets, keep-aways), then write {d / 'guides.yaml'} "
              f"(guides schema in the pcbroute-plan skill) and {d / 'constraints.yaml'} (pcbroute rules file format). "
              "Afterwards I will run `pcbroute auto` with them.")
    return subprocess.call([claude_exe() or "claude", "--append-system-prompt", SKILL.read_text(encoding="utf-8"),
                            "--add-dir", str(d), prompt], cwd=d)


def _cmd_bench(args) -> int:
    import os
    from .executor.engine_client import require_engine
    require_engine("pcbroute bench")
    from .bench import pcbworld_bench
    if args.board_list:
        os.environ["PCBROUTE_BOARD_LIST"] = str(Path(args.board_list).resolve())
    if args.compare == "freerouting":
        from .bench import freerouting_runner
        f = freerouting_runner.run(args.split, Path(args.output), workers=args.workers or _default_workers(),
                                   limit=args.limit, timeout_s=args.board_seconds, part=args.part)
        print(json.dumps(f, indent=2) if args.json else f"freerouting {f['split']}: CP {f['cp']:.3f} over {f['boards']} boards")
        if args.only_compare:
            return 0
    if args.auto:
        s = pcbworld_bench.run_auto_bench(args.split, Path(args.output), workers=args.workers or _default_workers(),
                                          seed=args.seed, limit=args.limit, part=args.part, budget_s=args.board_seconds,
                                          k=int(args.k.split(",")[-1]), agent=not args.no_agent,
                                          agent_budget_usd=args.agent_budget)
        print(json.dumps(s, indent=2))
        return 0
    if args.revise:
        s = pcbworld_bench.run_revise(args.split, Path(args.output), workers=args.workers or _default_workers(),
                                      seed=args.seed, limit=args.limit, seconds=args.board_seconds, part=args.part,
                                      k=int(args.k.split(",")[-1]), rounds=args.revise, planner=args.planner,
                                      planner_iters=args.planner_iters)
        print(json.dumps(s, indent=2) if args.json else
              f"{s['split']} revise {s['rounds']}x{s['k']}: CP {s['cp']:.3f}, after each round {s['cp_after_round']}, "
              f"wall {s['wall_seconds']}s")
        return 0
    s = pcbworld_bench.run(args.split, Path(args.output), workers=args.workers or _default_workers(),
                           seed=args.seed, limit=args.limit, seconds=args.board_seconds, verify=args.verify,
                           ks=tuple(int(k) for k in args.k.split(",")), part=args.part, planner=args.planner,
                           planner_device=args.planner_device, planner_iters=args.planner_iters,
                           early_stop=args.early_stop)
    print(json.dumps(s, indent=2) if args.json else
          f"{s['split']}: CP@k {s['cp_at_k']} over {s['boards']} boards"
          + "".join(f" ({k} {v:.3f})" for k, v in s.items() if k.startswith("cp_verified"))
          + f", routability {s['routability']:.3f}, DRV/board {s['drv_mean']}, vias/board {s['vias_mean']},"
          f" wall {s['wall_seconds']}s -> {Path(args.output) / s['split']}")
    return 0


def _place_opts(p) -> None:
    p.add_argument("--frame", help="(schematic input) KiCad 10 board with the outline and any pinned parts")
    p.add_argument("--fp-board", help="(schematic input) use footprints from this board before library lookup")
    p.add_argument("--layers", type=int, default=2, help="(schematic input, no frame) copper layers")
    p.add_argument("--both-sides", action="store_true", help="(schematic input) allow parts on the bottom")
    p.add_argument("--rules-only", action="store_true", help="(schematic input) place without the Claude pass")
    p.add_argument("--hint", action="store_true", help="(with --frame) the frame's layout is a starting point, not "
                   "fixed: locked parts and the outline stay fixed, other parts may move")


def _cmd_ui(args) -> int:
    if args.make_shortcut or args.remove_shortcut:
        from . import launcher
        from .platform_env import is_macos, is_windows, is_wsl
        if args.make_shortcut:
            where = "double-click 'pcbroute' on the Desktop" if is_wsl() or is_macos() or is_windows() else "find 'pcbroute' in your application menu"
            print(f"wrote {launcher.make_shortcut(args.dest)}; {where} to start")
        else:
            p = launcher.remove_shortcut(args.dest)
            print(f"removed {p}" if p else "no shortcut found")
        return 0
    from .ui.__main__ import main as ui_main  # lazy: the CLI stays light
    argv = ["--port", str(args.port)] if args.port is not None else []
    return ui_main(argv + (["--no-browser"] if args.no_browser else [])) or 0


def main(argv: list[str] | None = None) -> int:
    from .platform_env import is_windows
    if is_windows():
        from .platform_windows import setup_console
        setup_console()
    ap = argparse.ArgumentParser(prog="pcbroute")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-env", help="verify WSL2, engine, torch device, kicad-cli, askiff")
    p.add_argument("--json", action="store_true")
    p.add_argument("--only", help="comma-separated subset of checks")
    p.set_defaults(fn=_cmd_check_env)
    p = sub.add_parser("ui", help="start the local web page (browser); --make-shortcut adds a Windows Desktop icon (WSL2) or an application-menu entry (native Linux)")
    p.add_argument("--port", type=int)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--make-shortcut", action="store_true", help="write a double-clickable launcher to the Desktop")
    p.add_argument("--remove-shortcut", action="store_true")
    p.add_argument("--dest", help="folder for the launcher (default: the Windows Desktop; native Windows: the Desktop; native Linux: ~/.local/share/applications)")
    p.set_defaults(fn=_cmd_ui)
    p = sub.add_parser("infer-constraints", help="write constraints.inferred.yaml from net names")
    p.add_argument("board")
    p.add_argument("-o", "--output")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_infer)
    p = sub.add_parser("constraints", help="derive rules, write netclasses/.kicad_dru to a working copy")
    p.add_argument("board")
    p.add_argument("-c", "--constraints")
    p.add_argument("-o", "--output", default="out")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_constraints)
    p = sub.add_parser("import", help="import a board from another tool (Altium, Eagle, PADS, Allegro, EasyEDA, gEDA) "
                                      "to a .kicad_pcb with kicad-cli, and check it")
    p.add_argument("board", help="the board file of the other tool")
    p.add_argument("-o", "--output", help="output folder (default: imported); the board goes to <folder>/import/")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_import)
    p = sub.add_parser("route", help="constraints + portfolio routing of a board -> out/best/")
    p.add_argument("board")
    p.add_argument("-c", "--constraints")
    p.add_argument("-o", "--output", default="out")
    p.add_argument("--budget", default="10m", help="per-candidate time budget, e.g. 90s, 10m")
    p.add_argument("--workers", type=int)
    p.add_argument("-k", type=int, help="candidates (default: workers)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--rip-existing", action="store_true", help="remove existing routing first (default: keep + lock it)")
    p.add_argument("--no-planner", dest="planner", action="store_false", help="retries without the global planner")
    p.add_argument("--no-verify", dest="verify", action="store_false", help="skip the kicad-cli check")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_route)
    placement_help = ("For schematic input, missing footprints, unplaced parts, or KiCad conflicts that moving "
                      "a part can resolve block the attempt. Other DRC errors are reported in kicad_check and "
                      "do not block routing. A missing or invalid KiCad check stops placement. "
                      "Pad spacing uses the largest applicable net class clearance from the schematic project.")
    p = sub.add_parser("auto", description=placement_help, help="unattended: constraints, revision, agent escalation, verify (THE default); "
                                    "a .kicad_sch is placed first")
    p.add_argument("board", help=".kicad_pcb, a .kicad_sch to place and route, or a board of another tool "
                                 "(Altium, Eagle, PADS, Allegro, EasyEDA, gEDA), imported with kicad-cli first")
    p.add_argument("--fab", choices=["jlcpcb", "pcbway", "none"],
                   help="the fab whose minimums the routing keeps and the board is checked against (default: fab.profile "
                        "of the rules file, else jlcpcb)")
    _place_opts(p)
    p.add_argument("--allow-outline-growth", action="store_true",
                   help="with --frame --hint, also try enlarging free sides of a rectangular board by 10%% or 20%%")
    p.add_argument("-c", "--constraints", metavar="FILE",
                   help="a rules file (YAML): track widths, currents, voltages, impedances, pairs, length groups, "
                        "keep-aways, via necks. Both routers read it. See docs/USER_GUIDE.md. Without it, both routers take rules "
                        "from net names (the GPU router only voltages: +48V); `-c none` takes none")
    p.add_argument("--guides", metavar="FILE",
                   help="a guides file (YAML): nets to route first or hold, corridors and via regions")
    p.add_argument("-o", "--output", default="out")
    p.add_argument("--budget", default="30m", help="approximate time budget, e.g. 30m. Placement, setup and final "
                                                  "checks can finish after the deadline")
    p.add_argument("--workers", type=int)
    p.add_argument("-k", type=int, help="candidates per round (default: workers)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--agent", action="store_true", help="use Claude: placement hints, and up to --agent-rounds routing "
                   "rounds after the first route if it is incomplete (off by default; needs the claude CLI)")
    p.add_argument("--no-agent", dest="agent", action="store_false")
    p.add_argument("--agent-rounds", type=int, default=5)
    p.add_argument("--agent-budget", type=float, default=1.0, help="USD cap for agent calls (default 1.0)")
    p.add_argument("--agent-model", default="haiku")
    p.add_argument("--keep-tracks", choices=["all", "locked"], default=None,
                   help="GPU router: the existing tracks and vias to keep as they are. all (the default): every one. "
                        "locked: only those locked in KiCad; the router replaces the others. The router routes "
                        "around kept copper and counts the pads it joins as connected")
    p.add_argument("--rip-existing", action="store_true",
                   help="remove the existing tracks and vias first. The GPU router still keeps the locked ones "
                        "(the same as --keep-tracks locked)")
    p.add_argument("--no-planner", dest="planner", action="store_false")
    p.add_argument("--router", choices=["portfolio", "gpu"], default=None,
                   help="gpu (the default): our GPU router (Nvidia, Intel or CPU). portfolio: the older KiCad-engine "
                        "router. The GPU router refuses, by name, the guides keys that it does not use (mode_pref, "
                        "anchors, weights)")
    p.add_argument("--json", action="store_true", help="write one JSON result to stdout and progress to stderr")
    p.set_defaults(fn=_cmd_auto)
    p = sub.add_parser("place", help="schematic -> placed board (no routing)",
                       description=placement_help + " Exit 2 for a blocked placement, 1 for a check failure. "
                       "Exit 0 can still include nonblocking DRC errors.")
    p.add_argument("board", metavar="schematic")
    p.add_argument("-o", "--output", default="placed")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--agent", action="store_true", help="use Claude (placement hints, routing revision); default: rules only")
    p.add_argument("--no-agent", dest="agent", action="store_false")
    p.add_argument("--json", action="store_true")
    _place_opts(p)
    p.set_defaults(fn=_cmd_place)
    p = sub.add_parser("verify", help="engine DRC + kicad-cli DRC + good-practice / fab checks of a board")
    p.add_argument("board")
    p.add_argument("--strict", action="store_true",
                   help="require clean kicad-cli DRC and a passing fab check. --fab none cannot pass")
    p.add_argument("--critical-nets", metavar="FILE", help="JSON file for an advisory critical-net review")
    p.add_argument("--schematic", metavar="FILE", help="check KiCad schematic parity on a refilled project copy")
    p.add_argument("--fab", default="jlcpcb", choices=["jlcpcb", "pcbway", "none"], help="fab whose minimums to check")
    p.set_defaults(fn=_cmd_verify)
    p = sub.add_parser("report", help="summarise an output folder")
    p.add_argument("out")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_report)
    p = sub.add_parser("revise", help="route a previous run again with guides: the guided nets are routed again, "
                                      "the other tracks stay (out/revise-N/)")
    p.add_argument("out", help="the output folder of pcbroute auto")
    p.add_argument("--guides", required=True)
    p.add_argument("--budget", default="10m")
    p.add_argument("-c", "--constraints", metavar="FILE", help="GPU run: a rules file (default: the run's)")
    p.add_argument("--fab", choices=["jlcpcb", "pcbway", "none"], help="GPU run: the fab (default: the run's)")
    p.add_argument("--workers", type=int)
    p.add_argument("-k", type=int)
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(fn=_cmd_revise)
    p = sub.add_parser("plan", help="interactive planning chat with Claude -> guides.yaml / constraints.yaml")
    p.add_argument("board")
    p.add_argument("-o", "--output", default="plan")
    p.set_defaults(fn=_cmd_plan)
    p = sub.add_parser("bench", help="run PCBWorld-Bench splits (D2-A, D3-A/B/C)")
    p.add_argument("--split", required=True, choices=["D2-A", "D3-A", "D3-B", "D3-C"])
    p.add_argument("-o", "--output", default="out/bench")
    p.add_argument("--workers", type=int)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--limit", type=int)
    p.add_argument("--board-seconds", type=float, default=600.0)
    p.add_argument("--verify", action="store_true", help="also check each board's best candidate with kicad-cli")
    p.add_argument("--part", default="test", choices=["test", "train"],
                   help="split part; d3.json 'train' = the full difficulty pool (D3-B: 286 boards)")
    p.add_argument("--k", default="1", help="best-of-k values, e.g. 1,3,5 (runs max(k) candidates per board)")
    p.add_argument("--board-list", help="file of board ids (one per line) to restrict the split to")
    p.add_argument("--auto", action="store_true", help="M6: run `pcbroute auto` per board (board rules only)")
    p.add_argument("--no-agent", action="store_true", help="with --auto: scripted revision only")
    p.add_argument("--agent-budget", type=float, default=0.05, help="with --auto: USD cap per board")
    p.add_argument("--revise", type=int, metavar="R",
                   help="scripted revision (M5): up to R rounds of k candidates per board (k = last --k value)")
    p.add_argument("--early-stop", action="store_true",
                   help="anytime waves: candidate i only for boards still failing (planner: plan only those)")
    p.add_argument("--planner", action="store_true", help="candidates use differentiable-planner plans (M4)")
    p.add_argument("--planner-device", help="xpu | cuda | mps | cpu (default: best available)")
    p.add_argument("--planner-iters", type=int, help="optimiser iterations (default 1000)")
    p.add_argument("--compare", choices=["freerouting"], help="also run a baseline router on the same boards")
    p.add_argument("--only-compare", action="store_true", help="run only the --compare baseline")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_bench)
    args = ap.parse_args(argv)
    if getattr(args, "allow_outline_growth", False) and not (args.board.endswith(".kicad_sch") and args.frame and args.hint):
        ap.error("--allow-outline-growth requires schematic input with --frame and --hint")
    from .executor.engine_client import EngineMissing
    try:
        return args.fn(args)
    except EngineMissing as e:  # safety net: any step that reaches for the engine says so in plain words
        print(f"pcbroute: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
