"""Experiment 4: decide the crossings first, then let the cell router fill in the detail.

Plan: draw every net as a straight line between its two pins. Two nets whose lines cross
should not be on the same layer. Choose the set of nets that goes to layer 1 (each pays two
vias, because all pins are on layer 0) so that few crossing pairs stay on one layer.
This is a small max-cut-like problem; a greedy local search solves it in milliseconds.
The plan is then given to the normal sequential router as a soft layer preference for each
net (the other layer costs BETA times more). Nothing else changes.
"""
import sys
import time
import numpy as np
import exp1_parallel as E
from gridrouter import total_cost


def crossing_graph(grid, nets):
    W = grid.W
    WH = grid.W * grid.H
    P = np.array([[(a % WH) % W, (a % WH) // W] for a, b in nets], float)
    Q = np.array([[(b % WH) % W, (b % WH) // W] for a, b in nets], float)
    n = len(nets)
    adj = [[] for _ in range(n)]

    def orient(a, b, c):
        return np.sign((b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0]))
    for i in range(n):
        o1 = orient(P[i + 1:], Q[i + 1:], P[i][None])
        o2 = orient(P[i + 1:], Q[i + 1:], Q[i][None])
        o3 = orient(P[i][None], Q[i][None], P[i + 1:])
        o4 = orient(P[i][None], Q[i][None], Q[i + 1:])
        for j in np.nonzero((o1 * o2 < 0) & (o3 * o4 < 0))[0]:
            adj[i].append(i + 1 + int(j))
            adj[i + 1 + int(j)].append(i)
    return adj


def plan_layers(adj, mu, rng, restarts=10):
    """Minimise (crossing pairs on the same layer) + mu * (nets on layer 1)."""
    n = len(adj)
    best = None
    for r in range(restarts):
        lay = np.zeros(n, int) if r == 0 else rng.integers(0, 2, n)
        improved = True
        while improved:
            improved = False
            for i in rng.permutation(n):
                same = sum(1 for j in adj[i] if lay[j] == lay[i])
                diff = len(adj[i]) - same
                # flipping i: same-layer crossings change from 'same' to 'diff'
                delta = (diff - same) + mu * (1 if lay[i] == 0 else -1)
                if delta < -1e-9:
                    lay[i] ^= 1
                    improved = True
        cost = sum(1 for i in range(n) for j in adj[i] if j > i and lay[i] == lay[j]) + mu * lay.sum()
        if best is None or cost < best[0]:
            best = (cost, lay.copy())
    return best[1]


def run_gs_bias(grid, nets, pref, beta, max_sweeps=150, pf0=0.5, pf_mult=2.0, hf=1.0):
    N = grid.N
    n = len(nets)
    WH = grid.W * grid.H
    mult = [np.ones(N), np.ones(N)]
    mult[0][WH:] = beta      # nets that prefer layer 0 pay more on layer 1
    mult[1][:WH] = beta
    occ = np.zeros(N)
    hist = np.zeros(N)
    zero = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    for it in range(max_sweeps):
        base = 1.0 + hist
        for i in range(n):
            p = paths[i]
            if p is not None:
                if it > 0 and not np.any(occ[p] > 1.0):
                    continue
                occ[p] -= 1.0
            b = base if pref is None else base * mult[pref[i]]
            newp = grid.route(nets[i][0], nets[i][1], i, b, occ, zero, pf)
            routes += 1
            paths[i] = newp
            occ[newp] += 1.0
        over = occ > 1.0
        if not over.any():
            return dict(success=True, sweeps=it + 1, routes=routes, paths=paths)
        hist[over] += hf * (occ[over] - 1.0)
        pf *= pf_mult
    return dict(success=False, sweeps=max_sweeps, routes=routes, paths=paths)


if __name__ == '__main__':
    W = H = 40
    L = 2
    seeds = range(500, 530)
    for n in (90, 100, 110):
        print(f"--- {n} nets on {W}x{H}x{L}, {len(seeds)} instances")
        configs = [('no plan', None, 1.0, 0.0)]
        for mu in (0.5, 1.5):
            for beta in (1.3, 2.0):
                configs.append((f'plan mu={mu} beta={beta}', 'plan', beta, mu))
        configs.append(('random plan beta=1.3', 'random', 1.3, 0.0))
        for label, kind, beta, mu in configs:
            res = []
            t = time.time()
            for s in seeds:
                g, nets = E.make_instance(W, H, L, n, s)
                rng = np.random.default_rng(77 + s)
                pref = None
                same = 0
                if kind == 'plan':
                    adj = crossing_graph(g, nets)
                    pref = plan_layers(adj, mu, rng)
                    same = sum(1 for i in range(n) for j in adj[i] if j > i and pref[i] == pref[j])
                elif kind == 'random':
                    pref = rng.integers(0, 2, n)
                r = run_gs_bias(g, nets, pref, beta)
                wl, vias = total_cost(g, r['paths'])
                res.append((r['success'], r['sweeps'], r['routes'], wl, vias,
                            0 if pref is None else int(np.sum(pref)), same))
            a = np.array(res, float)
            ok = a[:, 0] > 0
            print(f"{label:24s} succ={ok.mean():.2f} sweeps={np.median(a[ok,1]):.0f} routes={np.median(a[ok,2]):.0f} "
                  f"wl={a[ok,3].mean():.0f} vias={a[ok,4].mean():.1f} cost={np.mean(a[ok,3]+3*a[ok,4]):.0f} "
                  f"nets on layer 1={a[:,5].mean():.0f} same-layer crossings left={a[:,6].mean():.0f} "
                  f"t={time.time()-t:.1f}s", flush=True)
