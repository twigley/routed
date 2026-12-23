"""The table and the decision of the pair width trial: PYTHONPATH=NEW python summary.py OUT [--set short|full|smoke]

It counts the pairs whose two nets have a class width that is wider than the normal track. The four points are in README.md."""
from __future__ import annotations

import argparse
import json
import statistics as st
from collections import Counter
from pathlib import Path

import pcbroute.router.route  # noqa: F401  (first: it loads torch in the right order)
from pcbroute.router import board as bmod
from pcbroute.router.quality import _pairs
from pcbroute.verify import si_rules

from run import RUNS, boards


def share(board: Path) -> float:
    """Coupled length / copper of the pairs with a class width. A half without a track counts as not coupled."""
    b = bmod.load(board)
    r = b.rules
    pairs = [x for x in _pairs(b.nets) if all(r.net_width.get(n, 0.0) > r.track + 1e-9 for n in x)]
    tracks, _, _ = si_rules.board_copper(board)
    hit = whole = 0.0
    for p, n in pairs:
        P, N = ([t for t in tracks if t.net_name == x] for x in (p, n))
        gap = r.pair_gap.get(p) or r.clr(p)
        hit += si_rules._coupled(P, N, gap) + si_rules._coupled(N, P, gap)
        whole += sum(map(si_rules.seg_len, P + N))
    return hit / whole if whole else 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--set", choices=("short", "full", "smoke"), default="short", dest="which")
    a = ap.parse_args()
    runs = RUNS[2:4] if a.which == "smoke" else RUNS
    rows, missing = {}, []
    for group in ("wide", "narrow"):
        for b in boards(a.which, group):
            for v in ("old", "new"):
                for kind, s in runs:
                    d = a.out / b / f"{v}-{kind}-{s}"
                    if not d.with_suffix(".json").exists():
                        missing.append(d.name)
                        continue
                    k = json.loads((d / "report.json").read_text(encoding="utf-8")).get("kicad_drc")
                    if not k:
                        missing.append(f"{b}/{d.name} (no KiCad check)")
                        continue
                    rows.setdefault((group, b), {}).setdefault(v, []).append(
                        {"share": share(d / f"{b}.kicad_pcb"), "open": k["unconnected"], "errors": k["routing_errors"],
                         "types": k.get("routing_by_type") or {}})
    if missing:
        print("NOT COMPLETE, so there is no decision. Missing:", ", ".join(missing))
        return 2
    col = lambda r, key: [x[key] for x in r]  # noqa: E731
    spread = lambda v: max(v) - min(v)  # noqa: E731
    bad = []
    print("| Board | Added cells | Share old | Share new | Open old | Open new | Errors old | Errors new |\n|---|---|---|---|---|---|---|---|")
    for (group, b), r in rows.items():
        o, n = r["old"], r["new"]
        f = lambda v: f"{st.mean(v):.2f} ({min(v):.2f} to {max(v):.2f})"  # noqa: E731
        print(f"| `{b}` | {'3 or more' if group == 'wide' else '1 or 2'} | {f(col(o, 'share'))} | {f(col(n, 'share'))} | "
              + " | ".join(", ".join(map(str, col(x, key))) for key in ("open", "errors") for x in (o, n)) + " |")
        if st.mean(col(n, "share")) < st.mean(col(o, "share")) - spread(col(o, "share")):
            bad.append(f"point 1: {b} is less coupled")
        for key, point in (("open", 2), ("errors", 3)):
            if st.mean(col(n, key)) > st.mean(col(o, key)) + spread(col(o, key)) + 1e-9:
                bad.append(f"point {point}: {b} has more {'open connections' if key == 'open' else 'routing errors'}")
        types = [sum((Counter(x["types"]) for x in y), Counter()) for y in (o, n)]
        if new := set(types[1]) - set(types[0]):
            bad.append(f"point 3: {b} has a new kind of routing error: {', '.join(sorted(new))}")
    mean = {(g, v): st.mean(st.mean(col(r[v], "share")) for (x, _), r in rows.items() if x == g)
            for g in {g for g, _ in rows} for v in ("old", "new")}
    for (g, v), m in sorted(mean.items()):
        print(f"mean share, {g}, {v}: {m:.3f}")
    if mean["wide", "new"] <= mean["wide", "old"]:
        bad.append("point 1: the mean share of the boards with 3 or more added cells does not rise")
    for key, point in (("open", 2), ("errors", 3)):
        old, new = ([sum(r[v][i][key] for r in rows.values()) for i in range(len(runs))] for v in ("old", "new"))
        print(f"sum over the boards, {key}: old {old}, new {new}")
        if st.mean(new) > st.mean(old) + spread(old) + 1e-9:
            bad.append(f"point {point}: the sum over the boards rises")
    for b, stage in json.loads((a.out / "stages.json").read_text()).items():
        if stage:
            bad.append(f"point 4: {b} has no pair class width and differs from: {stage}")
    print("\nNOT KEPT:\n- " + "\n- ".join(bad) if bad else "\nKEPT: all four points hold")
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(main())
