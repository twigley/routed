"""Question B: did a via of another net take the last via place of a pad that stayed open?

    python docs/design/trials/saved_board_counts/vias.py route BOARD.kicad_pcb OUT [--budget 2400] [--order 1]
    python docs/design/trials/saved_board_counts/vias.py count OUT [OUT ...] [--json FILE]
    python docs/design/trials/saved_board_counts/vias.py table FILE

route: one run on the CPU with the order of scripts/compare_versions.py. It also saves the finished router as
OUT/router.pkl, because the count needs its maps. count: the questions, on those maps. README.md defines each term.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import runpy
import sys
from collections import Counter
from pathlib import Path

for name in ("OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(name, "4")

from copperway.router import route as R  # noqa: E402  (first: it loads torch in the right order)
import numpy as np  # noqa: E402
import torch  # noqa: E402

from copperway.router import why  # noqa: E402
from copperway.router.grid import pad_dist  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
ESCAPE_MM = 1.0
BLOCKED = ("congestion", "ripped")
TRY = 6  # places that are reserved in turn when the other net looks for another way


# --- one run
def route(board: Path, out: Path, budget: float, order: int) -> int:
    if board.parent.name in set((ROOT / "docs/design/corpus_sets/new_heldout.txt").read_text(encoding="utf-8").split()):
        raise SystemExit("this board is held out")
    explain = why.explain

    def keep(r, *a, **k):
        got = explain(r, *a, **k)
        s = copy.copy(r)
        s.locked, s._e, s.on_batch = set(), None, None
        out.mkdir(parents=True, exist_ok=True)
        with (out / "router.pkl").open("wb") as f:
            pickle.dump((s, got), f, protocol=5)
        return got
    why.explain = keep
    child = runpy.run_path(str(ROOT / "scripts/compare_versions.py"))["child"]
    return child(order, 0, [str(board), str(out), "--budget", str(budget), "--device", "cpu", "--no-drc", "--plain"])


def load(out: Path):
    with (out / "router.pkl").open("rb") as f:
        r, reasons = pickle.load(f)
    p = r.g.pitch
    r._e = lambda x: (x + 0.01 + p * p / (4 * x)) / p  # (as in Router.__init__)
    return r, reasons


# --- the via places of a pad
class Places:
    def __init__(self, r):
        self.r, self.x = r, why._Explain(r, float("inf"))

    def of(self, j, q: int, level: int, hard: bool) -> np.ndarray:
        """The via places of pad q for connection j: cells (n, 2) within ESCAPE_MM of the pad's copper where j's via may
        stand, and that a track reaches from the pad without leaving that zone. hard: around the other nets' copper."""
        r, g = self.r, self.r.g
        cells, n = g.pad_cells[q], int(ESCAPE_MM / g.pitch) + 2
        box = (max(0, int(cells[:, 1].min()) - n), min(g.H, int(cells[:, 1].max()) + n + 1),
               max(0, int(cells[:, 2].min()) - n), min(g.W, int(cells[:, 2].max()) + n + 1))
        ok_t, ok_v = self.x.masks(j, box, level, hard)
        ii, jj = np.mgrid[box[0]:box[1], box[2]:box[3]]
        xs, ys = g.x0 + jj * g.pitch, g.y0 + ii * g.pitch
        p = r.b.pads[q] if q < len(r.b.pads) else None
        far = pad_dist(p, xs, ys) if p else np.hypot(xs - r.where[q][0], ys - r.where[q][1])
        if q in g.escapes:  # a fine pin: its connections start at the end of a fixed stub, often 1 mm away
            for _, a, c in cells:
                far = np.minimum(far, np.hypot(ii - a, jj - c) * g.pitch)
        zone = far <= ESCAPE_MM
        got = why.region(why.regions(ok_t & zone, np.zeros_like(ok_v)), cells - [0, box[0], box[2]])
        if j.get("via_end"):  # the via has to stand in the pour
            ok_v = ok_v & g.plane_mask[j["net"]][box[0]:box[1], box[2]:box[3]].cpu().numpy()
        return np.argwhere(got.any(0) & ok_v & zone) + [box[0], box[2]]


class Without:
    """The board without some connections, or without only their vias (vias=True: their tracks stay)."""

    def __init__(self, r, jobs, vias: bool = False):
        self.r, self.jobs, self.vias, self.was = r, jobs, vias, [(j, dict(j)) for j in jobs]

    def __enter__(self):
        for j in self.jobs:
            j.pop("_foot", None)
            if self.vias:
                j["_vias"] = (j["path"], np.zeros((0, 3), int))
            else:
                j["path"] = None
        self.r._refresh({j["net"] for j in self.jobs})

    def __exit__(self, *_):
        for j, old in self.was:
            j.clear()
            j.update(old)
        self.r._refresh({j["net"] for j in self.jobs})


def footprint(r, j, at) -> tuple:
    """What a via of j at cell `at` keeps from other nets (as Router._job_foot): flat track cells, flat via cells."""
    g, o, out = r.g, r._offs(j), []
    for off, layers in ((o["track_via"], g.L), (o["via_via"], 1)):
        ij = off.cpu() + torch.as_tensor(np.asarray(at))
        ij = ij[(ij[:, 0] >= 0) & (ij[:, 0] < g.H) & (ij[:, 1] >= 0) & (ij[:, 1] < g.W)]
        flat = ij[:, 0] * g.W + ij[:, 1]
        out.append((torch.arange(layers)[:, None] * g.H * g.W + flat[None]).reshape(-1))
    return tuple(out)


def other_way(r, movers, j, places) -> dict | None:
    """Do the connections `movers` (taken out of the board) all find a legal way with one of `places` reserved for a via of
    j? Then also: does j find a legal way after that? The board is as before at the end."""
    pick = places[np.linspace(0, len(places) - 1, min(len(places), TRY)).astype(int)]
    best = None
    for at in pick:
        kept = [(m, dict(m)) for m in [*movers, j]]
        foot = footprint(r, j, at)
        for m in movers:
            m["path"] = None
            m.pop("_foot", None)
        r._refresh({m["net"] for m in movers})
        r._count(j["net"], foot, 1.0)
        try:
            ok = True
            for m in movers:
                m["end"] = dict(m.get("end") or {})
                ok = ok and r._legal_way(m, 0.0, True)
                r._refresh({m["net"]})
            new = [v[1:].tolist() for m in movers for v in r._vias(m)] if ok else []
            r._count(j["net"], foot, -1.0)
            foot = None
            closes = False
            if ok:
                j["end"] = dict(j.get("end") or {})
                closes = r._legal_way(j, 0.0, True)
        finally:
            if foot is not None:
                r._count(j["net"], foot, -1.0)
            for m, old in kept:
                m.clear()
                m.update(old)
            r._refresh({m["net"] for m, _ in kept})
        if ok and (best is None or closes and not best["closes"]):
            best = dict(at=at.tolist(), new_vias=new, closes=closes)
        if best and best["closes"]:
            break
    return best


def blocked_ends(r, j) -> tuple[list[int], list | None]:
    """The pads of j that other nets block: as why._Explain.contested, but for each end of the path with the least overlap.
    An end is blocked if a contested cell lies within ESCAPE_MM of it. Also the first contested cell (x, y), to compare."""
    old = dict(j)
    try:
        r.route_batch([j], 1000.0)
        if (path := j["path"]) is None:
            return [], None
        (i0, _, j0, _), via = j["win"], r._vias(j)
        t, v = (x.cpu().numpy() for x in r._others(j["net"], j["win"]))
        bad = np.concatenate([path[t[path[:, 0], path[:, 1] - i0, path[:, 2] - j0] > 0], via[v[via[:, 1] - i0, via[:, 2] - j0] > 0]])
        tips = [(j["pads"][0], path[0])] + ([] if j.get("via_end") else [(j["pads"][1], path[-1])])
        near = [q for q, tip in tips if len(bad) and np.hypot(*(bad[:, 1:] - tip[1:]).T).min() * r.g.pitch <= ESCAPE_MM]
        return near, [round(float(x), 3) for x in r.g.xy(int(bad[0, 1]), int(bad[0, 2]))] if len(bad) else None
    finally:
        j.clear()
        j.update(old)


# --- one pad
def pad_row(r, P: Places, j, q: int, level: int) -> dict:
    g, b = r.g, r.b
    out = dict(pad=q, name=f"{b.pads[q].ref}.{b.pads[q].num}" if q < len(b.pads) else "track end", xy=[round(v, 3) for v in r.where[q]])
    out["fixed"] = len(P.of(j, q, level, False))
    out["now"] = len(P.of(j, q, level, True))
    if out["now"] or not out["fixed"]:
        return out
    # the routed vias of other nets whose footprint can reach the zone
    reach = ESCAPE_MM + 3.5
    i, c = g.cell(*r.where[q])
    size = max(b.pads[q].w, b.pads[q].h) / 2 if q < len(b.pads) else 0.0
    near: dict[int, list] = {}
    who = {}
    for o in r.jobs:
        if o["net"] == j["net"] or o["path"] is None:
            continue
        v = r._vias(o)
        v = v[np.hypot(v[:, 1] - i, v[:, 2] - c) * g.pitch <= reach + size] if len(v) else v
        if len(v):
            near.setdefault(o["net"], []).append(o)
            who[id(o)] = v
    every = [o for os in near.values() for o in os]
    with Without(r, every, vias=True):
        out["all_vias_out"] = len(P.of(j, q, level, True))
    with Without(r, every):
        out["all_via_connections_out"] = len(P.of(j, q, level, True))
    out["takers"] = []
    if not out["all_via_connections_out"]:
        return out
    for o in every:  # one connection with a via, then all of one net
        out["takers"] += taker(r, P, j, q, level, [o], who)
    if not out["takers"]:
        for os in near.values():
            if len(os) > 1:
                out["takers"] += taker(r, P, j, q, level, os, who)
    return out


def taker(r, P, j, q, level, movers, who) -> list[dict]:
    """The row of a net whose via(s) took the last place: without `movers`, places come back that their vias covered."""
    g = r.g
    with Without(r, movers, vias=True):
        only = P.of(j, q, level, True)
    with Without(r, movers):
        back = P.of(j, q, level, True)
    if not len(back):
        return []
    # places that a via of theirs covers: not free while the vias stand and the tracks are away
    covered = np.zeros(len(back), bool)
    kern = [r._offs(m) for m in movers]
    grow = r.grow[g.net_cls[j["net"]]] + r._via_cells(j)
    for m, o in zip(movers, kern):
        off = {tuple(x) for x in o["via_via"].cpu().numpy().tolist()}
        n = max(abs(x) for t in off for x in t) + 1
        table = np.zeros((2 * n + 1, 2 * n + 1), bool)
        for a, c in off:
            table[a + n, c + n] = True
        if grow > 0:
            table = np.pad(table, grow)
            table = R._box_max(torch.as_tensor(table[None].astype(np.float32)), grow)[0].numpy() > 0
            n += grow
        for _, vi, vj in who[id(m)]:
            d = back - [vi, vj]
            ok = (np.abs(d) <= n).all(1)
            covered[ok] |= table[d[ok, 0] + n, d[ok, 1] + n]
    if not covered.any():
        return []
    vias = [[*(round(float(x), 3) for x in g.xy(int(v[1]), int(v[2])))] for m in movers for v in who[id(m)]]
    row = dict(net=r.b.nets[movers[0]["net"]], connections=len(movers), vias=vias, back=len(back), by_via=int(covered.sum()),
               via_alone=len(only), place=[round(float(x), 3) for x in g.xy(*(int(x) for x in back[covered][0]))])
    way = other_way(r, movers, j, back[covered])
    if way:
        way["at"] = [round(float(x), 3) for x in g.xy(*way["at"])]
        way["new_vias"] = [[round(float(x), 3) for x in g.xy(*v)] for v in way["new_vias"]]
    row["other_way"] = way
    return [row]


def count(outs: list[Path]) -> list[dict]:
    rows = []
    for out in outs:
        r, reasons = load(out)
        P, open_ = Places(r), [j for j in r.jobs if j["path"] is None]
        before = float(r.occ_t.sum()), float(r.occ_v.sum())
        for n, (j, c) in enumerate(zip(open_, reasons["connections"])):
            if c["category"] not in BLOCKED:
                continue
            row = dict(board=out.name, connection=n, net=c["net"], why=c["category"], where=c.get("where"), at=c.get("at"), via=r._via_size(j),
                       rules=dict(clr={x: r.b.rules.clr(x) for x in ["", *r.b.nets]}, hole=r.b.rules.hole_clearance,
                                  hole_to_hole=r.b.rules.hole_to_hole), levels={})
            qs = list(dict.fromkeys(j["pads"]))
            row["blocked_ends"], row["first"] = blocked_ends(r, j)
            for level in (2, 0):
                row["levels"][level] = [pad_row(r, P, j, q, level) for q in qs]
            rows.append(row)
            print(json.dumps({k: v for k, v in row.items() if k != "rules"}), flush=True)
        assert (float(r.occ_t.sum()), float(r.occ_v.sum())) == before, "the count changed the board"
    return rows


# --- the answers
def verdict(row: dict, level, both_ends: bool = False) -> dict[str, bool]:
    pads = [p for p in row["levels"][str(level)] if both_ends or p["pad"] in row["blocked_ends"]]
    t = [x for p in pads for x in p.get("takers", [])]
    return dict(none_left=any(p["fixed"] and not p["now"] for p in pads), any_via=any(p.get("all_via_connections_out") for p in pads),
                last=bool(t), alone=any(x["via_alone"] for x in t), both=any(x["other_way"] for x in t),
                closes=any(x["other_way"] and x["other_way"]["closes"] for x in t))


def table(rows: list[dict]) -> None:
    for level, both in ((2, False), (2, True), (0, False), (0, True)):
        print(f"\nvia level {level}, {'both ends' if both else 'the blocked end'}\n\n| Board | Blocked by other nets | At a pad | No place left | A via is in the way | One net's via took the last | Its via alone | "
              "It had another place | The connection then closes |\n|---|---|---|---|---|---|---|---|---|")
        boards = list(dict.fromkeys(r["board"] for r in rows))
        for name in [*boards, "All"]:
            mine = [r for r in rows if name in (r["board"], "All")]
            at = [r for r in mine if r["where"] == "pad escape"]
            c = Counter(k for r in at for k, v in verdict(r, level, both).items() if v)
            print("|", " | ".join(str(x) for x in (name, len(mine), len(at), *(c[k] for k in ("none_left", "any_via", "last", "alone", "both", "closes")))), "|")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("route", "count", "table"))
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--budget", type=float, default=2400.0)
    ap.add_argument("--order", type=int, default=1)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    if a.mode == "route":
        sys.exit(route(a.paths[0].resolve(), a.paths[1].resolve(), a.budget, a.order))
    if a.mode == "count":
        found = json.loads(json.dumps(count(a.paths)))
        if a.json:
            a.json.write_text(json.dumps(found), encoding="utf-8")
    else:
        found = json.loads(a.paths[0].read_text(encoding="utf-8"))
    table(found)
