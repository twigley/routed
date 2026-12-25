"""Route one example board with copperway and record the result. Run with the Python of the Copperway environment:

    python examples/boards/tools/route.py <name> [--budget 5m] [--no-dru | --no-rules]

The script copies the project to a temporary folder, runs `copperway auto`, copies the routed board to
`<name>/routed/` and writes `<name>/result.json`. It does not change the unrouted project.
`--no-dru` leaves the custom rules file out and writes `routed_no_dru/` and `result_no_dru.json`.
`--no-rules` leaves `rules.yaml` out and writes `routed_no_rules/` and `result_no_rules.json`."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent.parent


def main(name, budget=None, no_dru=False, no_rules=False):
    src = HERE / name
    exp = (src / "expected.yaml").read_text(encoding="utf-8") if (src / "expected.yaml").exists() else ""
    m = re.search(r"^budget:\s*(\S+)", exp, re.M)
    budget = budget or (m.group(1) if m else "5m")
    tmp = Path(tempfile.mkdtemp(prefix=f"ex_{name}_"))
    work = tmp / name
    work.mkdir()
    tag = "_no_dru" if no_dru else "_no_rules" if no_rules else ""
    for ext in ("kicad_pcb", "kicad_pro") + (() if no_dru else ("kicad_dru",)):
        if (src / f"{name}.{ext}").exists():
            shutil.copy(src / f"{name}.{ext}", work)
    cmd = [sys.executable, "-m", "copperway.cli", "auto", str(work / f"{name}.kicad_pcb"), "-o", str(tmp / "out"),
           "--budget", budget]
    if (src / "rules.yaml").exists() and not no_rules:
        cmd += ["-c", str(src / "rules.yaml")]
    t0 = time.time()
    r = subprocess.run(cmd, cwd=REPO, env=dict(__import__("os").environ, PYTHONPATH=str(REPO)),
                       capture_output=True, text=True)
    secs = round(time.time() - t0)
    log = r.stdout + r.stderr
    (tmp / "log.txt").write_text(log, encoding="utf-8")
    rep_path = tmp / "out" / "report.json"
    res = dict(board=name, budget=budget, seconds=secs, exit_code=r.returncode, device=f"cpu (laptop, {os.environ.get('NUMBA_NUM_THREADS', '8')} threads)",
               copperway_commit=subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                                              capture_output=True, text=True).stdout.strip())
    m = re.search(r"(\d+) pads, (\d+) nets, (\d+) connections", log)
    if m:
        res.update(pads=int(m.group(1)), nets=int(m.group(2)), connections=int(m.group(3)))
    if rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        kc = rep.get("kicad_cli") or {}
        res.update(unrouted=rep.get("unrouted"), board_clean=rep.get("board_clean"),
                   kicad_unconnected=kc.get("unconnected"), kicad_errors=kc.get("errors"),
                   kicad_routing_errors=kc.get("routing_errors"), kicad_by_type=kc.get("by_type"),
                   message=(rep.get("result") or {}).get("message"), skipped_rules=rep.get("skipped_rules"),
                   open_reasons=(rep.get("open_reasons") or {}).get("by_category"),
                   rules_not_met=rep.get("rules_not_met"),
                   rules_checks=(rep.get("rules_file") or {}).get("checks") if rep.get("rules_file") else None)
        best = tmp / "out" / "best"
        if (best / f"{name}.kicad_pcb").exists():
            dst = src / f"routed{tag}"
            dst.mkdir(exist_ok=True)
            for f in best.glob(f"{name}.kicad_*"):
                if f.suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
                    shutil.copy(f, dst)
    else:
        res["message"] = "no report: " + log[-300:]
    (src / f"result{tag}.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))
    print("log:", tmp / "log.txt")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[a.index("--budget") + 1] if "--budget" in a else None, "--no-dru" in a, "--no-rules" in a)
