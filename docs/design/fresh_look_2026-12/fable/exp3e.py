"""Experiment 3e: 'route with small rules, then grow the rules'.

Boards where the grid router fails at the true pitch on one layer, but finds routes on a grid
of half the pitch (tracks then run 0.5 apart and 0.5 from pads: this breaks the true rules,
which need 0.8 and 0.9, but no two nets share a cell and no two nets cross).
Then the relaxation grows the clearances from 55 % to 100 % of the true rules.
  fixed parts   : only the wires may move
  movable parts : wires push the parts apart where they need room
A board passes when no wires cross and all clearances reach the true rule (within the
1.5 % error of the node spacing).
"""
import os
import sys
import numpy as np
import exp3_relax as X
from exp3d import sa_place
from gridrouter import Grid, pathfinder


def route_scaled(W, H, parts, nets, k):
    """Route on a grid with k cells per unit. Returns wires in board units or None."""
    Wk, Hk = (W - 1) * k + 1, (H - 1) * k + 1
    g = Grid(Wk, Hk, 1)
    for p in parts:
        for j in range(len(p)):
            g.owner[g.node(int(p[j, 0]) * k, int(p[j, 1]) * k)] = -2
    gn = []
    for i, (a, b) in enumerate(nets):
        na = g.node(int(parts[a[0]][a[1], 0]) * k, int(parts[a[0]][a[1], 1]) * k)
        nb = g.node(int(parts[b[0]][b[1], 0]) * k, int(parts[b[0]][b[1], 1]) * k)
        g.owner[na] = i
        g.owner[nb] = i
        gn.append((na, nb))
    r = pathfinder(g, gn, max_sweeps=80, pf_mult=1.6, hf=0.4)
    if not r['success']:
        return None
    wires = []
    for i, p in enumerate(r['paths']):
        pts = np.stack([(p % Wk).astype(float), (p // Wk).astype(float)], axis=1)[::-1] / k
        w = X.resample(pts, X.SPACING)
        a = nets[i][0]
        if np.linalg.norm(w[0] - parts[a[0]][a[1]]) > 1e-6:
            w = w[::-1].copy()
        wires.append(w)
    return wires


def passes(c):
    return c[3] == 0 and c[0] >= X.D_WW * 0.985 and c[1] >= X.D_WP * 0.985 and c[2] >= X.D_PP


def grow(parts, nets, wires, W, H, movable):
    lay = X.Layout(parts, nets, wires)
    R = 1500
    ramp = lambda r: min(1.0, 0.55 + 0.45 * r / (0.7 * R))
    X.relax(lay, R, move_parts=movable, part_gain=0.0, scale_fn=ramp, proj_iters=6, part_share=0.3,
            bounds=(np.array([1.0, 1.0]), np.array([W - 2.0, H - 2.0])))
    X.relax(lay, 300, move_parts=movable, part_gain=0.0, proj_iters=8, part_share=0.3,
            bounds=(np.array([1.0, 1.0]), np.array([W - 2.0, H - 2.0])))
    X.relax(lay, 200, proj_iters=8)
    c = lay.check()
    moved = np.mean([np.linalg.norm(lay.parts[i].mean(0) - parts[i].mean(0)) for i in range(len(parts))])
    mx = np.max([np.linalg.norm(lay.parts[i].mean(0) - parts[i].mean(0)) for i in range(len(parts))])
    return c, moved, mx, lay


if __name__ == '__main__':
    W = H = 40
    seeds = [int(a) for a in sys.argv[1:]] or range(1, 41)
    n_full = n_half = n_fix = n_mov = 0
    tried = 0
    for seed in seeds:
        parts0, nets = X.make_board(W, H, 26, 36, seed)
        parts = sa_place(parts0, nets, W, H, seed, margin=float(os.environ.get('MARGIN', '0.5')))
        tried += 1
        if route_scaled(W, H, parts, nets, 1) is not None:
            n_full += 1
            continue
        wires = route_scaled(W, H, parts, nets, 2)
        if wires is None:
            print(f"seed {seed}: fails at full and at half pitch (most likely the nets must cross)", flush=True)
            continue
        n_half += 1
        cf, _, _, _ = grow(parts, nets, wires, W, H, movable=False)
        cm, moved, mx, _ = grow(parts, nets, wires, W, H, movable=True)
        n_fix += passes(cf)
        n_mov += passes(cm)
        print(f"seed {seed}: half pitch routes. fixed parts: ww={cf[0]:.3f} wp={cf[1]:.3f} cross={cf[3]} "
              f"{'PASS' if passes(cf) else 'fail'} | movable parts: ww={cm[0]:.3f} wp={cm[1]:.3f} pp={cm[2]:.2f} "
              f"cross={cm[3]} mean move={moved:.2f} max move={mx:.2f} {'PASS' if passes(cm) else 'fail'}", flush=True)
    print(f"\n{tried} boards: {n_full} route at the true pitch; of the other {tried - n_full}, {n_half} route at half pitch")
    print(f"of those {n_half}: rules reached with fixed parts {n_fix}, with movable parts {n_mov}")
