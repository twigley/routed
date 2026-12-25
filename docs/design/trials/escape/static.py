"""Count the connections of a board that have no way on the empty board, and say what blocks them.

python static.py BOARD.kicad_pcb [--seconds 300] [--keep all|locked]

No routing. It loads the board as the router does and asks copperway/router/why.py, for each planned connection, if a
way exists past the fixed obstacles (pads, keep-outs, kept copper, board edge, rules). Prints one JSON line."""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))
from parts import hard_parts  # noqa: E402

from copperway.constraints import rules_file  # noqa: E402
from copperway.router import board as bmod, route, why  # noqa: E402


class _Pool:
    """torch.nn.functional with a faster max_pool2d for the pours on a CPU (the same cells)."""

    def __getattr__(self, a):
        return getattr(_F, a)

    def max_pool2d(self, z, k, s=None, pad=0):
        if s == 1 and pad == k // 2 and z.dim() == 3 and z.shape[0] == 1:
            return why.gridmod.widen(z > 0, pad).float()
        return _F.max_pool2d(z, k, s, pad)


_F, route.F = route.F, _Pool()


def load(path: Path, keep: str = "locked"):
    """The board with the rules that `python -m copperway.router.route BOARD OUT` uses."""
    return bmod.load(path, "jlcpcb", keep=keep, rules_file=rules_file.inferred(path), rules_name=rules_file.INFERRED,
                     copper_rules="auto")


def check(path: Path, seconds: float = 300.0, keep: str = "locked") -> dict:
    t0 = time.monotonic()
    b = load(path, keep)
    hard = hard_parts(b)
    r = route.Router(b, b.rules.pitch(), "cpu")
    t1 = time.monotonic()
    x, n, first, where, opens, part = why._Explain(r, t0 + seconds), 0, Counter(), Counter(), Counter(), Counter()
    kind, rows, seen, on_hard = Counter(), [], 0, 0
    is_hard = lambda q: q < len(b.pads) and b.pads[q].fp in hard  # noqa: E731
    try:
        for j in r.jobs:
            ok, p = x.way(j, 2, False)
            seen += 1
            on_hard += any(map(is_hard, j["pads"]))
            if ok:
                continue
            n += 1
            d = x.pocket(j, p)
            q = j["pads"][d["closed_end"]]
            pad = b.pads[q] if q < len(b.pads) else None
            name = pad.ref if pad else "kept copper"
            part[name] += 1
            kind[hard[pad.fp]["kind"] if pad and pad.fp in hard else "other part" if pad else "kept copper"] += 1
            top = d["blocked_by"][0] if d["blocked_by"] else {"kind": "nothing found"}
            first[top["kind"]] += 1
            where[d["where"]] += 1
            o = x.opens_with(j, p)
            opens["+".join(o) if o else str(o)] += 1
            rows.append([r.b.nets[j["net"]], name, pad.num if pad else None, d["pocket_mm"], top.get("name"), o])
    except why._Late:
        pass
    return dict(board=path.stem, jobs=len(r.jobs), checked=seen, complete=seen == len(r.jobs), on_hard=on_hard, no_way=n,
                no_via_spot=len(r.no_job), closed_at=part.most_common(6), closed_kind=dict(kind),
                blocked_by=dict(first), where=dict(where), opens_with=dict(opens.most_common(5)),
                hard=[[h["ref"], h["kind"], h["pads"], h["pitch"]] for h in hard.values()], pitch=r.g.pitch,
                grid=[r.g.L, r.g.H, r.g.W], rules=[b.rules.track, b.rules.clearance, b.rules.via_d],
                from_copper=bool(b.rules.copper), setup_s=round(t1 - t0, 1), total_s=round(time.monotonic() - t0, 1), rows=rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("board", type=Path)
    ap.add_argument("--seconds", type=float, default=300.0)
    ap.add_argument("--keep", choices=bmod.KEEP_MODES, default="locked")
    a = ap.parse_args()
    torch.set_num_threads(4)
    print(json.dumps(check(a.board, a.seconds, a.keep)))
