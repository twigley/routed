"""The table and the decision of the pair trial: PYTHONPATH=NEW python summary.py OUT [--smoke]. The rule is in README.md."""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path

import copperway.router.route  # noqa: F401  (first: it loads torch in the right order)
from copperway.router import board as bmod
from copperway.router.quality import _pairs
from copperway.verify import si_rules

from run import CFG, ORDERS


def pairs(board: Path, open_nets: set) -> tuple[float, float | None]:
    """(coupled length / copper of all pairs, mean length difference in mm). A half without a track counts as not coupled.
    The difference leaves out a pair with an open connection; None: no pair is left."""
    b = bmod.load(board)
    todo = [(p, n, b.rules.pair_gap.get(p) or b.rules.clr(p)) for p, n in _pairs(b.nets)]
    tracks, vias, _ = si_rules.board_copper(board)
    spans = si_rules.pair_spans(board, tracks, vias, todo)
    hit = whole = 0.0
    apart = []
    for p, n, gap in todo:
        P, N = ([t for t in tracks if t.net_name == x] for x in (p, n))
        hit += si_rules._coupled(P, N, gap) + si_rules._coupled(N, P, gap)
        whole += sum(map(si_rules.seg_len, P + N))
        if P and N and not {p, n} & open_nets:
            apart.append(abs(spans[p, n][0] - spans[p, n][1]))
    return hit / whole if whole else 0.0, st.mean(apart) if apart else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    boards, orders = (["rp2040_4layer"], ORDERS[:1]) if a.smoke else (CFG["measure"], ORDERS)
    rows, missing = {}, []
    for b in boards:
        for v in ("old", "new"):
            for s in orders:
                d = a.out / b / f"{v}-{s}"
                rep = json.loads((d / "report.json").read_text(encoding="utf-8")) if d.with_suffix(".json").exists() else {}
                k = rep.get("kicad_drc")
                if not k:
                    missing.append(f"{b}/{d.name}")
                    continue
                gone = {c.get("net") for c in (rep.get("open_reasons") or {}).get("connections") or []}
                x, y = pairs(d / f"{b}.kicad_pcb", gone)
                rows.setdefault(b, {}).setdefault(v, []).append(
                    {"share": x, "apart": y, "open": k["unconnected"], "errors": k["routing_errors"], "types": set(k.get("routing_by_type") or {})})
    if missing or not (a.out / "stages.json").exists():
        print("NOT COMPLETE, so there is no decision. Missing:", ", ".join(missing) or "stages.json")
        return 2
    col = lambda r, key: [x[key] for x in r if x[key] is not None]  # noqa: E731
    mean = lambda v: st.mean(v) if v else None  # noqa: E731
    bad, rise, both = [], [], {"share": [], "apart": []}
    print("| Board | Share old | Share new | Apart old (mm) | Apart new (mm) | Open old | Open new | Errors old | Errors new |\n" + "|---" * 9 + "|")
    for b, r in rows.items():
        o, n = r["old"], r["new"]
        f = lambda v: f"{st.mean(v):.2f} ({min(v):.2f} to {max(v):.2f})" if v else "pair open"  # noqa: E731
        print(f"| `{b}` | " + " | ".join(f(col(x, key)) for key in ("share", "apart") for x in (o, n)) + " | "
              + " | ".join(", ".join(map(str, col(x, key))) for key in ("open", "errors") for x in (o, n)) + " |")
        for key, m in both.items():
            pair = mean(col(o, key)), mean(col(n, key))
            if None not in pair:
                m.append(pair)
        up = 0
        for key, what in (("open", "open connections"), ("errors", "routing errors")):
            was, now = col(o, key), col(n, key)
            more, limit = st.mean(now) - st.mean(was), max(max(was) - min(was), 0.5)
            up = max(up, more)
            if more > limit + 1e-9:
                bad.append(f"{b}: {more:.1f} more {what} in the mean, the limit is {limit:g}")
        if up > 1e-9:
            rise.append(b)
        if new := set().union(*(x["types"] for x in n)) - set().union(*(x["types"] for x in o)):
            bad.append(f"{b}: a new kind of routing error: {', '.join(sorted(new))}")
    (so, sn), (do, dn) = ([st.mean(x) for x in zip(*both[key])] or [0.0, 0.0] for key in ("share", "apart"))
    print(f"\nMean over the boards: share {so:.3f} old, {sn:.3f} new. Length difference {do:.3f} mm old, {dn:.3f} mm new.")
    if sn <= so and dn >= do:
        bad.append("neither the share nor the length difference gets better")
    if len(rise) > 1:
        bad.append(f"{len(rise)} boards have more open connections or routing errors: {', '.join(rise)}")
    bad += [f"{b}: it cannot change, but the stages differ at: {x}" for b, x in json.loads((a.out / "stages.json").read_text()).items() if x]
    print("\nNOT KEPT:\n- " + "\n- ".join(bad) if bad else "\nKEPT: the rule holds")
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(main())
