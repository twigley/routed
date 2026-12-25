"""Question A: which nets do the open connections of saved reports belong to?

    python docs/design/trials/saved_board_counts/nets.py CORPUS=REPORTS [CORPUS=REPORTS ...] [--json FILE]

CORPUS has a folder with the input board for each board, REPORTS a folder <board>/new-<order>.json. A board that is in more
than one set counts once, from the last set. Only the router's own list (open_reasons.connections) counts.
"""
from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path

from copperway.constraints import rules_file
from copperway.router import board as bmod

HELD_OUT = Path(__file__).resolve().parents[2] / "corpus_sets/new_heldout.txt"
BLOCKED = ("congestion", "ripped")
POUR = 0.4  # a pour is large from this share of the board's box: the router's own limit for a plane (board.planes)


def held_out() -> set[str]:
    return set(HELD_OUT.read_text(encoding="utf-8").split())


def load(path: Path) -> bmod.Board:
    return bmod.load(path, "jlcpcb", keep="locked", rules_file=rules_file.inferred(path), rules_name=rules_file.INFERRED,
                     copper_rules="auto")


def pours(b: bmod.Board) -> dict[str, float]:
    """Net -> its largest pour outline, as a share of the board's box."""
    xs = [e[i] for e in b.edges for i in (0, 2)] or [p.x for p in b.pads]
    ys = [e[i] for e in b.edges for i in (1, 3)] or [p.y for p in b.pads]
    area, out = max((max(xs) - min(xs)) * (max(ys) - min(ys)), 1e-9), defaultdict(float)
    for net, _, poly, _ in b.zones:
        a = abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]))) / 2
        out[net] = max(out[net], a / area)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    where, bad = {}, held_out()
    for s in a.sets:
        corpus, reports = map(Path, s.split("="))
        for d in sorted(x for x in reports.iterdir() if x.is_dir()):
            if d.name in bad:
                raise SystemExit(f"{d.name} is held out")
            where[d.name] = corpus / d.name, d
    rows = []
    for name, (corpus, reports) in sorted(where.items()):
        reps = [json.loads(Path(f).read_text(encoding="utf-8")) for f in sorted(glob.glob(str(reports / "new-*.json")))]
        if not any(r["unrouted"] for r in reps):
            rows.append(dict(board=name, orders=len(reps), open=[]))
            continue
        [path] = [p for p in corpus.glob("*.kicad_pcb") if p.name == Path(reps[0]["board"]).name]
        b = load(path)
        pads, pour, plane = Counter(p.net for p in b.pads), pours(b), bmod.planes(b)
        out = []
        for n, r in enumerate(reps, 1):
            for c in r["open_reasons"]["connections"]:
                k = c["net"]
                out.append(dict(order=n, net=k, pads=pads[k], pour=round(pour.get(k, 0.0), 3), plane=k in plane,
                                why=c["category"], where=c.get("where")))
        rows.append(dict(board=name, orders=len(reps), open=out))
    if a.json:
        a.json.write_text(json.dumps(rows), encoding="utf-8")
    table(rows)


def table(rows: list[dict]) -> None:
    def large(o, limit=POUR):
        return o["plane"] or o["pour"] >= limit
    many = lambda o, limit=POUR: o["pads"] >= 3 and not large(o, limit)  # noqa: E731
    print("| Board | Orders | Open | Plane or large pour | Two pads | Three or more pads | Share |\n|---|---|---|---|---|---|---|")
    every = [o for r in rows for o in r["open"]]
    for name, orders, os in [*((r["board"], r["orders"], r["open"]) for r in rows if r["open"]), ("All", "", every)]:
        x, y = sum(map(large, os)), sum(map(many, os))
        print(f"| {name} | {orders} | {len(os)} | {x} | {len(os) - x - y} | {y} | {100 * y / len(os):.0f} % |")
    print("\n| Reason | Open | Plane or large pour | Two pads | Three or more pads | Share |\n|---|---|---|---|---|---|")
    for why, _ in Counter(o["why"] for o in every).most_common():
        os = [o for o in every if o["why"] == why]
        x, y = sum(map(large, os)), sum(map(many, os))
        print(f"| {why} | {len(os)} | {x} | {len(os) - x - y} | {y} | {100 * y / len(os):.0f} % |")
    share = lambda os, limit=POUR: sum(many(o, limit) for o in os) / len(os)  # noqa: E731
    print("\nsensitivity")
    print("first order only:", round(share([o for o in every if o["order"] == 1]), 3), sum(o["order"] == 1 for o in every))
    print("each board has one vote:", round(sum(share(r["open"]) for r in rows if r["open"]) / sum(bool(r["open"]) for r in rows), 3))
    weighted = [(1 / r["orders"], o) for r in rows for o in r["open"]]
    print("mean over orders, summed over boards:", round(sum(w * many(o) for w, o in weighted) / sum(w for w, _ in weighted), 3))
    rest = [o for o in every if not large(o)]
    print("of the open connections without a plane or large pour:", round(share(rest), 3), len(rest))
    for limit in (0.1, 1e-9):
        print(f"pour limit {limit:g}:", round(share(every, limit), 3))
    blocked = [o for o in every if o["why"] in BLOCKED]
    print("congestion and ripped only:", round(share(blocked), 3), len(blocked))
    for r in rows:  # (is one board the whole answer?)
        if r["open"]:
            left = [o for q in rows if q is not r for o in q["open"]]
            print(f"without {r['board']}: {share(left):.3f}")
    print("pads per net:", sorted(Counter(min(o["pads"], 10) for o in every).items()))


if __name__ == "__main__":
    main()
