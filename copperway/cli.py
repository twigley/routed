"""copperway command line."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from contextlib import contextmanager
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
    from .constraints import derive_rules, infer
    got = infer.infer(derive_rules.board_facts(Path(args.board)))
    out = Path(args.output or Path(args.board).with_name("constraints.inferred.yaml"))
    out.write_text("# inferred by copperway: review, edit, rename to constraints.yaml\n"
                   + yaml.safe_dump(got, sort_keys=False), encoding="utf-8")
    low = [k for k, v in got.get("nets", {}).items() if v["confidence"] < derive_rules.LOW_CONFIDENCE]
    res = {"output": str(out), "nets": len(got.get("nets", {})), "diff_pairs": len(got.get("diff_pairs", [])),
           "keepaway": len(got.get("keepaway", [])), "low_confidence": low}
    print(json.dumps(res, indent=2) if args.json else
          f"wrote {out}: {res['nets']} net rules, {res['diff_pairs']} diff pairs, {res['keepaway']} keep-aways; "
          f"{len(low)} low-confidence (see file)")
    return 0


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
        print(f"copperway: {e}", file=sys.stderr)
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
        print(f"copperway import: {args.board} is not a board format that kicad-cli can import "
              f"({', '.join(foreign.FOREIGN_SUFFIXES)}).", file=sys.stderr)
        return 1
    code = _import_foreign(args)
    if code is not None:
        return code
    print(json.dumps({"board": args.board, "report": str(Path(args.output) / "import" / "import_report.json")}, indent=2)
          if args.json else f"Next: copperway auto {args.board} -o {args.output}/routed")
    return 0


def _place(args, out: Path, util: float = 0.5, spread: float = 1.0, seed: int | None = None, frame=None,
           deadline: float | None = None, stop: float | None = None) -> dict:
    from .place.run import place_schematic
    frame = frame or (Path(args.frame) if args.frame else None)
    return place_schematic(Path(args.board), out, frame=frame, copper=args.layers,
                           both_sides=args.both_sides,
                           seed=args.seed if seed is None else seed, util=util, spread=spread, hint=args.hint,
                           fp_board=Path(args.fp_board) if args.fp_board else None, deadline=deadline, stop=stop,
                           fab=_fab_of(args) or "jlcpcb")


PLACE_UTILS = (0.65, 0.55, 0.45)  # part coverage of an auto-sized board: tight first, roomier if routing fails
FRAME_SPREADS = (1.0, 1.6)        # fixed outline: the retry spaces congested parts / fine-pitch ICs out more
GROW_STEPS = (0.1, 0.2)           # explicit --allow-outline-growth only


PLACE_SHARE = 0.4                 # placement may use this share of the time left at the start of an attempt ...
PLACE_CAP_S = 600.0               # ... but never more than this many seconds of optional iterations


def _placement_cutoff(start: float, deadline: float) -> float:
    """When the optional placement iterations stop (a monotonic time). The limit is 40 % of the time left, at most
    600 s, and always leaves a third of the time left (up to 30 s) for a route. A large board then gets a route
    before the budget ends: placement alone took 140 to 415 s of 300 s on the 2026-12-21 baseline."""
    left = deadline - start
    return min(deadline - min(30.0, left / 3), start + min(PLACE_CAP_S, PLACE_SHARE * left))


def _placement_stop(start: float, deadline: float) -> float:
    """When placement must end, with or without a layout (a monotonic time): a sixth of the time left, up to 15 s,
    before the end of the budget. Writing and the KiCad check then still fit."""
    return deadline - min(15.0, max(0.0, deadline - start) / 6)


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
    """Require a passing route, confirmed connectivity, no fab violation and every rule of the rules file."""
    return clean_pass and lab["router_clean"] and lab["fab_ok"] and lab.get("rules_ok", True)


def _placement_problem(log: dict) -> str | None:
    """An unrouted board may have opens, but must have a complete placement and DRC."""
    check = log.get("kicad_check") or {}
    problems = []
    if log.get("unplaced"):
        problems.append("Some parts did not fit: " + ", ".join(log["unplaced"]))
        if log.get("open_edges"):
            from .place.run import open_edges_note
            problems.append(open_edges_note(log["open_edges"]))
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


def _report_placement(log: dict) -> None:
    if note := (log.get("regions") or {}).get("note"):
        print(note, file=sys.stderr)
    counts = (log.get("kicad_check") or {}).get("nonblocking_error_counts")
    if counts:
        detail = ", ".join(f"{k}={n}" for k, n in sorted(counts.items()))
        print(f"KiCad errors that do not block placement ({detail}). Review before fabrication.", file=sys.stderr)


def _auto_schematic(args, result_stream=None) -> int:
    """Schematic in: place, route; if routing is incomplete, re-place roomier: a bigger auto outline, or with a
    frame (fixed outline) more spacing and another seed. Prefer a route that passes the fab checks.
    Otherwise keep the best routing, then the smallest board."""
    import os
    import shutil
    import time
    from . import stop
    from .io.outputs import fresh_attempt, publish_auto, write_summary
    from .progress import run as progress_run
    os.environ["COPPERWAY_REFILL_POURS"] = "1"  # KiCad refills the pours before the DRC (verify/drc_kicad.py)
    out, total = Path(args.output), _seconds(args.budget)
    start = time.monotonic()
    deadline = start + total
    bad = _rules_problems(args)
    if bad:  # checked before placement: a wrong key must not cost a placement
        print("copperway auto: " + "\n".join(bad), file=sys.stderr)
        return 1
    if args.frame and (w := _frame_copper_warning(Path(args.frame))):
        print(w, file=sys.stderr)
    if any(src and Path(src).parent.resolve() == (out / "best").resolve() for src in (args.board, args.frame)):
        print("copperway: the result folder contains an input project. Choose another output folder.", file=sys.stderr)
        return 1
    steps = [(None, s, 0.0) for s in FRAME_SPREADS] if args.frame else [(u, 1.0, 0.0) for u in PLACE_UTILS]
    if args.allow_outline_growth:
        steps += [(None, FRAME_SPREADS[-1], g) for g in GROW_STEPS]
    out.mkdir(parents=True, exist_ok=True)
    tries, best, failure = [], None, None
    for k, (u, spread, grow) in enumerate(steps):
        if time.monotonic() >= deadline or stop.requested():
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
        # Stop the optional placement iterations at the placement share of the remaining time. Legalisation, writing
        # and DRC can use more, but no stage starts new work after the hard limit near the end of the budget.
        cutoff = _placement_cutoff(attempt_start, deadline)
        try:
            with stop.interruptible():
                log = _place(args, d / "placed", u or 0.5, spread, seed=args.seed + k, frame=frame, deadline=cutoff,
                             stop=_placement_stop(attempt_start, deadline))
        except stop.Stopped:  # half a placement is of no use; the best earlier attempt stays
            shutil.rmtree(d, ignore_errors=True)
            break
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            failure = f"Placement failed: {exc}"
            print(failure, file=sys.stderr)
            break
        entry = {"util": u, "spread": spread, "grow": grow, "outline_mm": log["outline_mm"], "placed": log["board"],
                 "outline_delta_mm": delta or [0.0, 0.0], "placement_s": round(time.monotonic() - attempt_start, 3),
                 "placement_limited": log.get("placement_limited", False),
                 "unplaced": log["unplaced"], "no_footprint": log.get("no_footprint", []),
                 "kicad_check": log.get("kicad_check"), **({"regions": log["regions"]} if log.get("regions") else {})}
        tries.append(entry)
        print(f"placed: {log['board']} ({log['outline_mm'][0]} x {log['outline_mm'][1]} mm)")
        _report_placement(log)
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
        try:
            rep = _route_gpu(Path(log["board"]), d / "best", allowance, args.fab, "locked",
                             constraints=constraints, guides=args.guides)
        except RouteStopped as exc:  # a rule that does not fit the placed board: the router printed why
            failure = str(exc)
            break
        except stop.Stopped:  # before the first track
            break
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
                     router="gpu", **lab,
                     open_connections=rep.get("open_connections"), open_reasons=rep.get("open_reasons"),
                     fab=rep.get("fab"), result=rep.get("result"), skipped_rules=rep.get("skipped_rules", []),
                     **({"rules_not_met": rep["rules_not_met"]} if "rules_not_met" in rep else {}))
        print(f"  routed: {_status(lab)} (unrouted {_count(rep)}, DRV {rep['drv']})")
        key = (not entry["clean"], not rep["clean_pass"], rep["unrouted"] or 0, rep["drv"] or 0,
               log["outline_mm"][0] * log["outline_mm"][1])
        if best is None or key < best[0]:
            best = (key, entry, d)
        # (only a rule of the rules file is not met: a new placement would use up the time for a chance)
        if _auto_ok(rep["clean_pass"], {**lab, "rules_ok": True}) or stop.requested():
            break
    now = time.monotonic()
    summary = {"attempts": tries, "best": best[1] if best else None, "budget_s": total,
               "budget_expired": now >= deadline, "attempts_wall_s": round(now - start, 3)}
    if stop.requested():
        summary["stopped"] = stop.info()
    if failure:
        summary["attempt_error"] = failure
    if not best:
        last_problem = tries[-1].get("placement_error") if tries else None
        placed = tries[-1]["placed"] if tries and not last_problem else None
        summary["reason"] = failure or (f"{stop.said(stop.info())} There is no routed board yet." + (
            f" The placed board, without tracks, is {placed}" if placed else "") if stop.requested() else None) or last_problem or (
            "The time budget expired before routing could start. Try a longer budget."
            if now >= deadline else "No routable placement. Check the placement attempts.")
        if last_problem and now >= deadline and not stop.requested():
            summary["reason"] += ". The time budget expired before routing could start."
    if best:  # the same top-level fields as a board run's report (output, unrouted, drv, kicad_cli, router, labels)
        summary.update({k: v for k, v in best[1].items() if k not in ("util", "spread", "grow")},
                       output=str(out / "best" / Path(best[1]["output"]).name))
    if best:
        publish_auto(Path(best[1]["output"]), out, summary)
    else:
        write_summary(out, summary)
    b = summary["best"]
    if b and stop.requested():
        print(_stop_note(summary), file=sys.stderr if args.json else result_stream)
    print(json.dumps(summary, indent=2, default=str) if args.json else
          (f"{_status(b)}: {out / 'best'} ({b['outline_mm'][0]} x {b['outline_mm'][1]} mm, "
           f"unrouted {_count(b)}, DRV {b['drv']}); report: {out / 'report.json'}"
           + ("" if b.get("rules_ok", True) else "\n" + b["result"]["message"]) + _open_hint(b, out) if b else summary["reason"]),
          file=result_stream)
    if stop.requested() and not b and not failure:
        return stop.EXIT
    return 1 if failure and not b else 0 if b and b["clean"] else 2


def _stop_note(rep: dict) -> str:
    """What the user reads first after a stop: which work ended, and how much is open."""
    from .router.chosen import partial
    from .stop import said
    if c := partial(rep):
        return f"{said(rep['stopped'])} {c['open']} connection(s) of the chosen nets are open."
    n = rep.get("unrouted")
    return f"{said(rep['stopped'])} " + ("No connection is open." if n == 0 else f"{_count(rep)} connection(s) are open.")


def _count(rep: dict) -> str:
    """The unrouted count for a message: "at least N" when KiCad stopped counting at its limit."""
    return f"{'at least ' if (rep.get('kicad_cli') or {}).get('unconnected_capped') else ''}{rep.get('unrouted')}"


def _open_hint(rep: dict, out: Path) -> str:
    n = len(rep.get("open_connections") or [])
    more = "at least " if (rep.get("kicad_cli") or {}).get("unconnected_capped") else ""
    return f"\nTo list the {more}{n} open connection(s), run: copperway report {out}" if n else ""


def _checks(rep: dict, profile: str | None = None) -> dict:
    """Check coverage: the KiCad DRC and the fab check, each passed, failed, disabled or unavailable."""
    k = rep.get("kicad_cli") or {}
    drc = "unavailable"
    if k.get("errors") is not None and k.get("unconnected") is not None:
        drc = "failed" if k["errors"] or k["unconnected"] else "passed"
    fab = rep.get("fab") or {}
    practice = rep.get("practice") or {}
    selected = fab.get("profile", practice.get("fab"))
    violations = fab.get("violations", practice.get("must"))
    status = "unavailable"
    if violations:
        status = "failed"
    elif profile == "none" or (profile is None and selected == "none"):
        status = "disabled"
    elif violations == [] and selected and (profile is None or selected == profile):
        status = "passed"
    rules = {"rules_file": "failed" if rep["rules_not_met"] else "passed"} if rep.get("rules_not_met") is not None else {}
    return {"kicad_cli": drc, "fab": status, **rules}


def labels(rep: dict) -> dict:
    """The three result words (docs/design/V5_DECISION.md), connected (no unconnected item),
    router_clean (connected, no DRC violation involving the router's copper), board_clean (connected, no KiCad DRC
    error on the whole board; None when kicad-cli did not run). rules_ok (only with a rules file): every rule of it that
    KiCad does not check is met too. chosen_nets (only if the run left nets out): chosen.summary, for _status."""
    from .router.chosen import partial
    k = rep.get("kicad_cli") or {}
    connected = k.get("unconnected", rep.get("unrouted")) == 0
    failed = rep.get("drc_error")  # the check did not finish: nobody can call the board clean
    return {"connected": connected, "router_clean": connected and not rep.get("drv") and not failed,
            **({"drc_error": failed} if failed else {}),
            "board_clean": (connected and k["errors"] == 0) if "errors" in k else None,
            "fab_ok": not (rep.get("fab") or {}).get("violations"),
            **({"chosen_nets": c} if (c := partial(rep)) else {}),
            **({"rules_ok": not rep["rules_not_met"]} if rep.get("rules_not_met") is not None else {})}


def _status(lab: dict) -> str:
    low = "" if lab.get("fab_ok", True) else "NOT READY TO ORDER (below fab minimums, see the report): "
    fab = lab.get("checks", {}).get("fab")
    if not low and fab in ("disabled", "unavailable"):
        low = f"Fab check {fab}. "
    if lab.get("chosen_nets"):  # never "clean": nets were left out
        from .router.chosen import status
        return low + status(lab)
    if lab.get("drc_error"):
        return low + ("CONNECTED" if lab["connected"] else "INCOMPLETE") + ", NOT CHECKED (KiCad's DRC did not finish)"
    kicad = "no KiCad error" if lab["board_clean"] else "board DRC has errors" if lab["board_clean"] is False else "board DRC not run"
    if not lab.get("rules_ok", True):  # never "clean": the user asked for these rules
        if lab["router_clean"]:
            return low + f"RULES NOT MET ({kicad}, but rules of your rules file are not met)"
        return low + ("CONNECTED, router DRC errors" if lab["connected"] else "INCOMPLETE") + ", RULES NOT MET"
    return low + ("BOARD CLEAN" if lab["board_clean"] else f"ROUTER CLEAN ({kicad})" if lab["router_clean"] else
                  "CONNECTED, router DRC errors" if lab["connected"] else "INCOMPLETE")


def _rules_problems(args) -> list[str]:
    """Problems of the rules file and the guides file, one line each: refused, never silently ignored. The
    board-dependent checks (a pattern that matches no net) come when the router reads the board."""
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
    """--fab, else fab.profile of the rules file; None: the router's default (jlcpcb)."""
    fab, constraints = getattr(args, "fab", None), getattr(args, "constraints", None)  # (`place` has neither option)
    if fab or constraints in (None, "none"):
        return fab
    from .constraints import rules_file
    return rules_file.fab_profile(rules_file.load(Path(constraints)))


def _keep_mode(args) -> str:
    """What the GPU router keeps of a board's tracks and vias: --rip-existing keeps only the locked ones."""
    if args.rip_existing:
        if getattr(args, "keep_tracks", None) == "all":
            raise SystemExit("copperway auto: --rip-existing and --keep-tracks all contradict each other")
        return "locked"
    return getattr(args, "keep_tracks", None) or "all"


def _route_gpu(board: Path, out: Path, budget_s: float, fab: str | None = "jlcpcb", keep: str = "locked",
               constraints: str | None = None, guides: str | None = None, copper_rules: str = "auto", only=(), skip=()) -> dict:
    """Our GPU router (copperway.router.route) on a placed board, in run_auto's report shape. fab None: the rules
    file's fab.profile, else jlcpcb. Raises RouteStopped if the router stopped before routing."""
    from .router import route as groute
    from .router.chosen import partial
    argv = [str(board), str(out), "--budget", str(budget_s), "--plain", "--keep-tracks", keep]
    argv += ["--fab", fab] if fab else []
    argv += ["--constraints", str(constraints)] if constraints is not None else []  # ("none": nothing inferred)
    argv += ["--guides", str(guides)] if guides else []
    argv += ["--rules-from-copper", copper_rules]
    argv += [f"--only-nets={p}" for p in only] + [f"--skip-nets={p}" for p in skip]  # (= : a name can start with -)
    if groute.main(argv) == 1 and not (out / "report.json").exists():
        raise RouteStopped("The router stopped before routing. See the message above.")
    r = json.loads((out / "report.json").read_text())
    drc = r.get("kicad_drc", {})
    # (with nets left out, the router does not know the count of the whole board: only KiCad does)
    unrouted = drc.get("unconnected", None if partial(r) else r["unrouted"])
    return {"clean_pass": unrouted == 0 and not drc.get("routing_errors") and not drc.get("capped_types") and not r.get("drc_error")
            and not partial(r), "unrouted": unrouted,  # (nets left out: never a pass of the whole board)
            **({"chosen_nets": r["chosen_nets"]} if r.get("chosen_nets") else {}),
            **({"drc_error": r["drc_error"]} if r.get("drc_error") else {}),
            "drv": drc.get("routing_errors", 0), "output": str(out / board.name), "kicad_cli": drc, "fab": r.get("fab"),
            "open_connections": r.get("open_connections"), "open_reasons": r.get("open_reasons"), "kept_copper": r.get("kept_copper"),
            "result": r.get("result"), "rule_audit": r.get("rule_audit"), "skipped_rules": r.get("skipped_rules", []),
            **({"small_vias": r["small_vias"]} if r.get("small_vias") else {}),
            "rules_file": r.get("rules_file"), "guides": r.get("guides"),
            **({"rules_not_met": r["rules_file"]["not_met"]} if "not_met" in (r.get("rules_file") or {}) else {}),
            "rules_from_copper": r.get("rules_from_copper"),
            **({"stopped": r["stopped"]} if r.get("stopped") else {}),
            "timing_s": r.get("timing_s"), "total_s": r.get("total_s"), "report": r}


def _cmd_place(args) -> int:
    try:
        log = _place(args, Path(args.output))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}))
        print(f"copperway place: {exc}", file=sys.stderr)
        return 1
    problem = _placement_problem(log)
    _report_placement(log)
    print(json.dumps(log, indent=2) if args.json else
          f"placed: {log['board']} ({log['outline_mm'][0]} x {log['outline_mm'][1]} mm, {log['parts']} parts, "
          f"{len(log['bottom'])} on the bottom, wirelength estimate {log['hpwl_mm']} mm"
          + ")" + (f"\n{problem}" if problem else ""))
    if (log.get("kicad_check") or {}).get("status") not in ("passed", "failed"):
        return 1
    return 2 if problem else 0


def _cmd_auto(args) -> int:
    from .progress import run
    from .stop import guard

    def command():
        with run(_seconds(args.budget)):
            return _auto_streams(args)
    return guard(command)


def _auto_streams(args) -> int:
    from contextlib import redirect_stdout
    if args.json:
        # Placement and the routers also print progress. Reserve stdout for the final result.
        result_stream = sys.stdout
        with redirect_stdout(sys.stderr):
            return _run_auto(args, result_stream)
    return _run_auto(args, sys.stdout)


def _input_problem(board: str) -> str | None:
    """A plain message if the board argument cannot be a board or a schematic, else None."""
    p = Path(board)
    if not p.exists():
        return (f"I cannot find {board}. Check the path. On Windows, paste the path of the file, for example "
                f"C:\\Users\\you\\Documents\\KiCad\\board\\board.kicad_pcb.")
    if p.is_dir():
        return f"{board} is a folder. Give the path of the .kicad_pcb file or the .kicad_sch file in it."
    if p.suffix.lower() == ".kicad_pro":
        return (f"{board} is a KiCad project file. Give the .kicad_pcb file (a board) or the .kicad_sch file "
                f"(a schematic) of the same project.")
    return None


def _run_auto(args, result_stream) -> int:
    import os
    from . import stop
    from .progress import current
    if problem := _input_problem(args.board):
        print(f"copperway auto: {problem}", file=sys.stderr)
        return 1
    if progress := current():  # the next import takes seconds
        progress.stage("placing" if args.board.endswith(".kicad_sch") else "reading", "starting copperway")
    # real boards: KiCad refills the pours before the DRC; set COPPERWAY_REFILL_POURS=0 to keep the old fills
    os.environ.setdefault("COPPERWAY_REFILL_POURS", "1")
    nets = {k: v for k, v in (("only", args.only_nets), ("skip", args.skip_nets)) if v}
    if nets and args.board.endswith(".kicad_sch"):
        print("copperway auto: --only-nets and --skip-nets need a placed board (.kicad_pcb), not a schematic. Place the "
              "parts first with copperway place, then give the placed board.", file=sys.stderr)
        return 1
    if args.board.endswith(".kicad_sch"):
        return _auto_schematic(args, result_stream)
    with stop.interruptible():
        code = _import_foreign(args)
    if code is not None:
        return code
    bad = _rules_problems(args)
    if bad:
        print("copperway auto: " + "\n".join(bad), file=sys.stderr)
        return 1
    import tempfile
    from .io.outputs import check_destination, publish_auto, refuse_overwrite
    keep = _keep_mode(args)  # (before anything is written)
    out, board = Path(args.output), Path(args.board)
    final = out / "best" / board.name
    refuse_overwrite(board, final)
    check_destination(board, final.parent)
    ours = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    with _remove_if_empty(out if ours else None), tempfile.TemporaryDirectory(dir=out, prefix=".auto-") as td:
        try:
            rep = _route_gpu(board, Path(td) / "best", _seconds(args.budget), _fab_of(args), keep,
                             constraints=args.constraints, guides=args.guides,
                             copper_rules=getattr(args, "rules_from_copper", "auto"), **nets)
        except RouteStopped:
            return 1
        src = Path(rep.pop("output"))
        rep.pop("report", None)
        rep = {"router": "gpu", "board": args.board, **rep, **labels(rep), "output": str(final),
               "checks": _checks(rep, args.fab)}
        publish_auto(src, out, rep)
    if rep.get("stopped") and rep["fab_ok"] and rep.get("rules_ok", True):  # (else the message below says it)
        print(_stop_note(rep), file=sys.stderr if args.json else result_stream)
    print(json.dumps(rep, indent=2, default=str) if args.json else
          f"{_status(rep)}: {rep['output']} (unconnected {'unknown' if rep['unrouted'] is None else rep['unrouted']}, router DRC {rep['drv']}); "
          f"report: {out / 'report.json'}"
          + ("" if rep["fab_ok"] and rep.get("rules_ok", True) else "\n" + rep["result"]["message"]) + _open_hint(rep, out),
          file=result_stream)
    return 0 if _auto_ok(rep["clean_pass"], rep) else _failed(rep)


def _failed(rep: dict) -> int:
    """The exit code of a run that is not clean: 3 if only nets that the user left out keep it from that."""
    from .router.chosen import EXIT
    return EXIT if (rep.get("result") or {}).get("chosen_ok") else 2


@contextmanager
def _remove_if_empty(folder: Path | None):
    """After a stop without a result, do not leave an empty output folder."""
    try:
        yield
    except KeyboardInterrupt:
        if folder:
            try:
                folder.rmdir()
            except OSError:  # (not empty)
                pass
        raise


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
                d = (drc_kicad.run_drc(board, save=True, parity=bool(schematic), refill=True, libraries=True)
                     if snapshot else drc_kicad.run_drc(board, libraries=True))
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
                res["kicad_error"] = "Install KiCad 10 or set COPPERWAY_KICAD_CLI."
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            res["kicad_error"] = str(e)
            board = source
        return _verify_snapshot(args, board, res, have_cli)


def _verify_snapshot(args, board, res, have_cli):
    import math
    import subprocess
    if args.critical_nets:
        from .verify.critical import review
        try:
            res["critical_nets"] = review(board, Path(args.critical_nets),
                                          incomplete=res.get("kicad_cli", {}).get("unconnected") != 0)
        except (ValueError, OSError) as e:
            res["critical_error"] = str(e)
    from .verify.si_rules import board_copper
    try:  # our own reader: track segments, vias and track length from the board file
        tracks, vias, layers = board_copper(board)
        res["copper"] = {"copper_layers": layers, "track_segments": len(tracks), "vias": len(vias),
                         "wirelength_mm": round(sum(math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm) for t in tracks), 3)}
    except (OSError, ValueError, IndexError, AttributeError) as e:
        res["copper_error"] = str(e)
    if not have_cli:
        res["kicad_error"] = "No kicad-cli found. Install KiCad 10 or set COPPERWAY_KICAD_CLI."
    from .verify import practice
    if have_cli:
        try:
            res["practice"] = practice.check(board, args.fab)
        except (OSError, RuntimeError, ValueError) as e:
            res["practice_error"] = str(e)
    _verify_rules(args, board, res)
    checks = res["checks"] = _checks(res, args.fab)
    errors = [res[k] for k in ("kicad_error", "practice_error", "critical_error", "rules_error") if k in res]
    if errors:
        for error in errors:
            print(f"copperway verify: {error}", file=sys.stderr)
        rc = 1
    elif args.strict and "rules_note" in res:  # (printed already)
        rc = 1
    elif args.strict and checks["fab"] == "unavailable":
        print("copperway verify: missing result for the selected fab", file=sys.stderr)
        rc = 1
    elif "failed" in (checks["kicad_cli"], res["parity"]["status"], checks.get("rules_file")) \
            or (args.strict and checks["fab"] != "passed"):
        rc = 2
    else:
        rc = 0
    res["ok"] = rc == 0
    print(json.dumps(res, indent=2))
    return rc


def _verify_rules(args, board: Path, res: dict) -> None:
    """The rules file on the board: `-c`, or the one that the run beside the board used (its report.json). Fills
    res["rules_not_met"], or res["rules_error"] / res["rules_note"] if the rules cannot be checked."""
    given = getattr(args, "constraints", None)
    if given == "none":
        return
    run = {}
    if (beside := Path(args.board).resolve().parent / "report.json").is_file():
        try:
            run = json.loads(beside.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    used = run.get("rules_file") or {}
    path = Path(given) if given else Path(used["file"]) if "not_met" in used and used.get("file") else None
    if path is None:
        return
    if not given and not path.is_file():
        res["rules_note"] = f"the run used the rules file {path}, which is not there now: its rules are not checked. Give it with -c"
        print(f"copperway verify: {res['rules_note']}", file=sys.stderr)
        return
    from .constraints import rules_file
    source = Path(run["board"]) if run.get("board") and Path(run["board"]).is_file() else None
    try:
        res["rules_file"] = got = rules_file.check_board(board, path, source)
        res["rules_not_met"] = got["not_met"]
    except (OSError, ValueError, KeyError, IndexError, AttributeError) as e:
        res["rules_error"] = f"the rules file cannot be checked: {e}"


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
    if rep.get("stopped"):
        print(f"stopped: {_stop_note(rep)}")
    print(f"output:  {rep.get('output')}")
    checks = rep.get("checks") or _checks(rep)
    lab = {**labels(rep), "checks": checks}
    vias = _via_count(rep, Path(args.out))
    print(f"result:  {_status(lab)}  unrouted {'unknown' if lab.get('chosen_nets') and rep.get('unrouted') is None else rep.get('unrouted')}  DRV {rep.get('drv')}"
          + (f"  vias {vias}" if vias is not None else ""))
    print(f"checks:  kicad-cli {checks['kicad_cli']}, fab {checks['fab']}"
          + (f", rules file {checks['rules_file']}" if "rules_file" in checks else ""))
    if version := (rep.get("kicad_cli") or {}).get("version"):
        print(f"kicad-cli version: {version}")
    if rep.get("small_vias"):
        print("vias:   ", rep["small_vias"]["message"])
    for warning in rep.get("skipped_rules", []):
        print("rule:   ", warning)
    for ph in rep.get("phases", []):
        print("phase:  ", {k: v for k, v in ph.items() if k not in ("rounds", "warnings", "errors")})
    for f in rep.get("failures", [])[:20]:
        print(f"unrouted: {f.get('net_name', f['net'])} {f['from'][:2]} -> {f['to'][:2]} ({f['suggested_category']})")
    from .verify.opens import counts, listing
    if said := counts(rep.get("open_reasons")):
        print("why:    ", said)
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
    import shutil
    from .io.outputs import fresh_attempt
    from .router import guides as gmod
    from .router import reroute
    src = Path((rep.get("best") or {}).get("output") or rep.get("output") or "")
    if not src.is_file():
        print(f"copperway revise: the routed board of {out} is missing ({src}); route it again with copperway auto",
              file=sys.stderr)
        return 1
    try:
        g = gmod.load(Path(args.guides))
    except gmod.GuidesError as e:
        print(f"copperway revise: {e}", file=sys.stderr)
        return 1
    c = rep.get("chosen_nets") or {}
    if lost := sorted(set(g.get("nets") or {}) & set(c.get("left_out") or ())):  # (their tracks would go for nothing)
        print(f"copperway revise: the run left out {', '.join(lost)}, so it does not route them again. Take them out of "
              "the guides file, or route the board with copperway auto and other --only-nets or --skip-nets.", file=sys.stderr)
        return 1
    nets = {k: c[k] for k in ("only", "skip") if c.get(k)}
    rd = fresh_attempt(out / f"revise-{len(list(out.glob('revise-*')))}")
    stripped = rd / "input" / src.name
    removed = reroute.strip_nets(src, stripped, set(g.get("nets") or {}))
    rf = args.constraints or ((rep.get("rules_file") or (rep.get("best") or {}).get("rules_file") or {}).get("file"))
    if rf and rf != "none" and not Path(rf).is_file():
        rf = None  # (the net-name rules: inferred again)
    fab = args.fab or ((rep.get("fab") or (rep.get("best") or {}).get("fab") or {}).get("profile"))
    try:
        new = _route_gpu(stripped, rd / "best", _seconds(args.budget), fab, "all", constraints=rf, guides=args.guides, **nets)
    except RouteStopped:
        return 1
    except KeyboardInterrupt:  # (the user stopped it: no half-made revision stays)
        shutil.rmtree(rd, ignore_errors=True)
        raise
    if new.get("stopped"):
        print(_stop_note(new))
    before = (rep.get("best") or rep).get("unrouted")
    print(f"{_status({**labels(new), 'checks': _checks(new, fab)})}: {new['output']} (unconnected {new['unrouted']}, "
          f"was {before}; removed {removed} track(s) / via(s) of {len(g.get('nets') or {})} guided net(s)); "
          f"report: {rd / 'best' / 'report.json'}")
    return 0 if new["clean_pass"] and labels(new).get("rules_ok", True) else _failed(new)


def _cmd_revise(args) -> int:
    """Apply a guides patch to a previous run and route again (out/revise-N/)."""
    out = Path(args.out)
    if not (out / "report.json").is_file():
        print(f"copperway revise: {out / 'report.json'} not found. Give the output folder of copperway auto", file=sys.stderr)
        return 1
    rep = json.loads((out / "report.json").read_text())
    from .stop import guard
    return guard(lambda: _gpu_revise(args, out, rep))


def _place_opts(p) -> None:
    p.add_argument("--frame", help="(schematic input) KiCad 10 board with the outline and any pinned parts")
    p.add_argument("--fp-board", help="(schematic input) use footprints from this board before library lookup")
    p.add_argument("--layers", type=int, default=2, help="(schematic input, no frame) copper layers")
    p.add_argument("--both-sides", action="store_true", help="(schematic input) allow parts on the bottom")
    p.add_argument("--hint", action="store_true", help="(with --frame) the frame's layout is a starting point, not "
                   "fixed: locked parts and the outline stay fixed, other parts may move")


def _cmd_ui(args) -> int:
    if args.make_shortcut or args.remove_shortcut:
        from . import launcher
        from .platform_env import is_macos, is_windows, is_wsl
        if args.make_shortcut:
            where = "double-click 'copperway' on the Desktop" if is_wsl() or is_macos() or is_windows() else "find 'copperway' in your application menu"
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
    ap = argparse.ArgumentParser(prog="copperway")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-env", help="check the platform, the torch device, kicad-cli and askiff")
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
    p = sub.add_parser("import", help="import a board from another tool (Altium, Eagle, PADS, Allegro, EasyEDA, gEDA) "
                                      "to a .kicad_pcb with kicad-cli, and check it")
    p.add_argument("board", help="the board file of the other tool")
    p.add_argument("-o", "--output", help="output folder (default: imported); the board goes to <folder>/import/")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_import)
    placement_help = ("For schematic input, missing footprints, unplaced parts, or KiCad conflicts that moving "
                      "a part can resolve block the attempt. Other DRC errors are reported in kicad_check and "
                      "do not block routing. A missing or invalid KiCad check stops placement. "
                      "Pad spacing uses the largest applicable net class clearance from the schematic project.")
    p = sub.add_parser("auto", description=placement_help + " Ctrl+C ends the search early: the run keeps the finished "
                       "tracks, and writes and checks the board (exit 130 if there is no routed board yet). A second "
                       "Ctrl+C ends the run at once.", help="unattended: place (a .kicad_sch), route, check. "
                                    "The command to use")
    p.add_argument("board", help=".kicad_pcb, a .kicad_sch to place and route, or a board of another tool "
                                 "(Altium, Eagle, PADS, Allegro, EasyEDA, gEDA), imported with kicad-cli first")
    # --router gpu: accepted and ignored, so older scripts keep working (the GPU router is the only router)
    p.add_argument("--router", choices=["gpu"], help=argparse.SUPPRESS)
    p.add_argument("--fab", choices=["jlcpcb", "pcbway", "none"],
                   help="the fab whose minimums the routing keeps and the board is checked against (default: fab.profile "
                        "of the rules file, else jlcpcb)")
    _place_opts(p)
    p.add_argument("--allow-outline-growth", action="store_true",
                   help="with --frame --hint, also try enlarging free sides of a rectangular board by 10%% or 20%%")
    p.add_argument("-c", "--constraints", metavar="FILE",
                   help="a rules file (YAML): track widths, currents, voltages, impedances, pairs, length groups, "
                        "keep-aways, via necks. See docs/USER_GUIDE.md. Without it, the router takes only voltage "
                        "clearances from net names (+48V); `-c none` takes none")
    p.add_argument("--guides", metavar="FILE",
                   help="a guides file (YAML): nets to route first or hold, corridors and via regions")
    p.add_argument("-o", "--output", default="out")
    p.add_argument("--budget", default="30m", help="approximate time budget, e.g. 30m. Placement, setup and final "
                                                  "checks can finish after the deadline")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--keep-tracks", choices=["all", "locked"], default=None,
                   help="the existing tracks and vias to keep as they are. all (the default): every one. "
                        "locked: only those locked in KiCad; the router replaces the others. The router routes "
                        "around kept copper and counts the pads it joins as connected")
    p.add_argument("--only-nets", action="append", default=[], metavar="PATTERN",
                   help="(placed board) route only these nets: a net name, with * and ? as wildcards, or class:NAME for "
                        "a net class. Repeat the option for more. All tracks, vias and pours of the other nets stay, "
                        "and the router routes around their tracks and vias. The result never counts as ready to order (exit 3)")
    p.add_argument("--skip-nets", action="append", default=[], metavar="PATTERN",
                   help="(placed board) leave these nets out and route the rest. The patterns and the result are as for "
                        "--only-nets")
    p.add_argument("--rules-from-copper", choices=["auto", "off"], default="auto",
                   help="auto (the default): a board with no project rules (no .kicad_pro or only KiCad's "
                        "defaults, and no -c file) gets its track width, via size and clearance from the tracks and "
                        "vias it already has. off: use the router's defaults (0.25 mm track, 0.6 / 0.3 mm via)")
    p.add_argument("--rip-existing", action="store_true",
                   help="remove the existing tracks and vias first. The router still keeps the locked ones "
                        "(the same as --keep-tracks locked)")
    p.add_argument("--json", action="store_true", help="write one JSON result to stdout and progress to stderr")
    p.set_defaults(fn=_cmd_auto)
    p = sub.add_parser("place", help="schematic -> placed board (no routing)",
                       description=placement_help + " Exit 2 for a blocked placement, 1 for a check failure. "
                       "Exit 0 can still include nonblocking DRC errors.")
    p.add_argument("board", metavar="schematic")
    p.add_argument("-o", "--output", default="placed")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--json", action="store_true")
    _place_opts(p)
    p.set_defaults(fn=_cmd_place)
    p = sub.add_parser("verify", help="kicad-cli DRC + good-practice / fab checks of a board")
    p.add_argument("board")
    p.add_argument("--strict", action="store_true",
                   help="require clean kicad-cli DRC and a passing fab check. --fab none cannot pass")
    p.add_argument("-c", "--constraints", metavar="FILE",
                   help="check the rules of this rules file too (default: the one that the run beside the board used; "
                        "none: do not check them)")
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
    p.add_argument("out", help="the output folder of copperway auto")
    p.add_argument("--guides", required=True)
    p.add_argument("--budget", default="10m")
    p.add_argument("-c", "--constraints", metavar="FILE", help="a rules file (default: the run's)")
    p.add_argument("--fab", choices=["jlcpcb", "pcbway", "none"], help="the fab (default: the run's)")
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(fn=_cmd_revise)
    args = ap.parse_args(argv)
    if getattr(args, "allow_outline_growth", False) and not (args.board.endswith(".kicad_sch") and args.frame and args.hint):
        ap.error("--allow-outline-growth requires schematic input with --frame and --hint")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
