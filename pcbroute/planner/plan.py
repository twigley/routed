"""Board -> K diverse plans (§6.3). One planner process (owning the GPU) plans; workers execute plain-data plans.

A plan = {"hints": {edge_key: {"waypoints": [(x, y, layer_id)], "corridor": (x0, y0, x1, y1)}},
          "order": [net codes, most congested first], "restart": m, ...}
Corridors are soft: the executor's A* penalises leaving them, it never forbids it.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from ..executor.engine_client import EngineClient
from ..executor.worker import UNSELECTED, copper_layers, edge_key
from . import candidates as cmod
from . import diffplan, gcell


def _hint(g: gcell.GCellGrid, c: cmod.Candidate, e, layers: list[int]) -> dict:
    s, t = (e.x1_mm, e.y1_mm), (e.x2_mm, e.y2_mm)
    pts = [s] + [g.center(*p) for p in c.corners[1:-1]] + [t]
    lay = [layers[l] for l in c.seg_layers]
    if e.layer1 != UNSELECTED:
        lay[0] = e.layer1           # SMD start: leave on the pad's layer, change at the first bend
    if e.layer2 != UNSELECTED:
        lay[-1] = e.layer2
    wps = [(pts[0][0], pts[0][1], lay[0])]
    for i, p in enumerate(pts[1:], start=1):
        prev_layer = lay[i - 1]
        wps.append((p[0], p[1], prev_layer))
        if i < len(lay) and lay[i] != prev_layer:
            wps.append((p[0], p[1], lay[i]))            # via at this bend
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"waypoints": [tuple(round(v, 4) for v in w[:2]) + (int(w[2]),) for w in wps],
            "corridor": (min(xs) - g.size, min(ys) - g.size, max(xs) + g.size, max(ys) + g.size)}


def plan_board(board: Path, restarts: int = 8, seed: int = 0, hp: diffplan.Hyper | None = None,
               device: str | None = None, strip: bool = True, gcell_mm: float = 1.0, python: str | None = None,
               history: list | None = None) -> dict:
    """history: [(round, (x0, y0, x1, y1)), ...] failure regions from earlier revision rounds (§6.6)."""
    t0 = time.monotonic()
    with EngineClient(python=python) as eng:
        eng.construct(Path(board).resolve(), engine_seed=seed)
        r = eng.r
        existing = sorted({t.net_code for t in r.get_tracks()} | {v.net_code for v in r.get_vias()})
        if strip and existing:
            r.delete_routing_of_nets(existing)
        r.build_connectivity()
        edges = r.get_ratsnest()
        layers = copper_layers(r.get_copper_layer_count())
        snap = {"pads": r.get_pads(), "tracks": r.get_tracks(), "vias": r.get_vias(), "edges": r.get_board_outline()}
        bb = r.get_board_bbox()
        dflt = r.get_design_rules().default_netclass
    bbox = (bb.x_mm, bb.y_mm, bb.x_mm + bb.width_mm, bb.y_mm + bb.height_mm)
    g = gcell.build(snap, layers, bbox, dflt.track_width_mm + dflt.clearance_mm, size=gcell_mm)
    li = {l: k for k, l in enumerate(layers)}
    cands = [cmod.build(g, (e.x1_mm, e.y1_mm), (e.x2_mm, e.y2_mm),
                        None if e.layer1 == UNSELECTED else [li[e.layer1]],
                        None if e.layer2 == UNSELECTED else [li[e.layer2]]) for e in edges]
    t_build = time.monotonic() - t0
    from ..revise.history import accumulate
    hist = None
    for rnd, region in history or []:
        hist = accumulate(g, hist, [region], rnd)
    prob = diffplan.Problem.build(cands, g.capacities(), hist)
    res = diffplan.optimise(prob, restarts=restarts, seed=seed, hp=hp, device=device)
    cap = g.capacities()
    plans = []
    for m in range(restarts):
        hints, cong = {}, {}
        util = res["demand"][m] / np.maximum(cap, 1e-3)
        for c_idx, e in enumerate(edges):
            cand = cands[c_idx][int(res["choice"][m, c_idx])]
            hints[repr(edge_key(e))] = _hint(g, cand, e, layers)
            score = float(util[cand.edges].max()) if cand.edges else 0.0
            cong[e.net_code] = max(cong.get(e.net_code, 0.0), score)
        plans.append({"restart": m, "hints": hints, "order": sorted(cong, key=lambda n: (-cong[n], n)),
                      "overflow_edges": int(res["overflow_edges"][m]), "exp_vias": float(res["vias"][m]),
                      "exp_wl_mm": float(res["wl_mm"][m])})
    return {"plans": plans, "connections": len(edges), "gcells": (g.ny, g.nx, len(layers)),
            "candidates_mean": float(np.mean([len(c) for c in cands])) if cands else 0.0,
            "device": res["device"], "optimise_seconds": res["seconds"], "build_seconds": round(t_build, 3),
            "loss_history": res["loss_history"], "hyper": res["hyper"]}


DEFAULT_SIZES = (0.5, 2.0, 1.0)  # mixed gcell sizes beat any single size on the 62 hard D3-B boards (M4 report)


def plan_mixed(board: Path, restarts: int, seed: int = 0, hp: diffplan.Hyper | None = None,
               sizes=DEFAULT_SIZES, device: str | None = "cpu", strip: bool = True, python: str | None = None,
               history: list | None = None) -> list[dict]:
    """`restarts` plans; plan i uses gcell size sizes[i % len(sizes)] (one batched optimisation per size)."""
    sizes = list(sizes)
    t0 = time.monotonic()
    by_size = {}
    for size in dict.fromkeys(sizes):
        need = sum(1 for i in range(restarts) if sizes[i % len(sizes)] == size)
        if need == 0:   # fewer restarts than sizes
            continue
        out = plan_board(board, restarts=need, seed=seed, hp=hp, device=device, strip=strip, gcell_mm=size,
                         python=python, history=history)
        for pl in out["plans"]:
            pl["gcell_mm"] = size
        by_size[size] = out["plans"]
    plans = [by_size[sizes[i % len(sizes)]].pop(0) for i in range(restarts)]
    for pl in plans:
        pl["plan_seconds"] = round(time.monotonic() - t0, 2)
    return plans
