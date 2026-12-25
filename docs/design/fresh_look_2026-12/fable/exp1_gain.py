"""Experiment 1b: who should move in a parallel round?

Every net in conflict computes its best new route (one batched search on a GPU).
Then only some of them take the new route:
  J-half    each with probability 0.5                       (from exp1)
  MIS-rand  a net moves if its random rank beats all nets it conflicts with (from exp1)
  MIS-gain  a net moves if its GAIN (old cost - new cost, at the present prices) beats all
            nets it conflicts with: the net that can leave most cheaply leaves
  MIS-loss  the opposite rule as a control: the net with the smallest gain moves
Depth = rounds. Every round costs one search for each net in conflict.
"""
import sys
import time
import numpy as np
import exp1_parallel as E
from gridrouter import total_cost


def path_cost(grid, p, base, occ_others, pf):
    """Cost of path p (array of nodes, any direction) at the given prices."""
    WH = grid.W * grid.H
    c = float(np.sum(base[p] * (1.0 + pf * np.maximum(0.0, occ_others[p]))))
    vias = int(np.sum((p[1:] // WH) != (p[:-1] // WH)))
    return c + grid.via_cost * vias


def run_rank(grid, nets, mode, rng, max_rounds=1200, pf0=0.5, pf_mult=1.15, hf=0.3):
    N = grid.N
    n = len(nets)
    occ = np.zeros(N)
    hist = np.zeros(N)
    self_ = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    base = 1.0 + hist
    for i in range(n):
        paths[i] = grid.route(nets[i][0], nets[i][1], i, base, occ * 0, self_, pf)
        routes += 1
    for p in paths:
        occ[p] += 1.0
    for rnd in range(1, max_rounds + 1):
        over = occ > 1.0
        if not over.any():
            return dict(success=True, depth=rnd, routes=routes, paths=paths)
        hist[over] += hf * (occ[over] - 1.0)
        pf *= pf_mult
        base = 1.0 + hist
        conf, adj = E.conflict_sets(paths, occ)
        new = {}
        gain = {}
        for i in conf:
            p = paths[i]
            self_[p] = 1.0
            q = grid.route(nets[i][0], nets[i][1], i, base, occ, self_, pf)
            routes += 1
            others = occ - self_
            gain[i] = path_cost(grid, p, base, others, pf) - path_cost(grid, q, base, others, pf)
            self_[p] = 0.0
            new[i] = q
        if mode == 'half':
            movers = [i for i in conf if rng.random() < 0.5]
        else:
            if mode == 'rand':
                r = {i: rng.random() for i in conf}
            elif mode == 'gain':
                r = {i: gain[i] + 1e-6 * rng.random() for i in conf}
            elif mode == 'loss':
                r = {i: -gain[i] + 1e-6 * rng.random() for i in conf}
            elif mode == 'mix':
                # random rank weighted by gain: large gains usually win, but not always
                r = {i: (gain[i] + 0.5) * rng.random() for i in conf}
            movers = [i for i in conf if all(r[i] > r[j] for j in adj[i])]
        for i in movers:
            occ[paths[i]] -= 1.0
            occ[new[i]] += 1.0
            paths[i] = new[i]
    return dict(success=not (occ > 1.0).any(), depth=max_rounds, routes=routes, paths=paths)


if __name__ == '__main__':
    W = H = 40
    L = 2
    seeds = range(500, 530)
    # The control rule 'loss' is very slow to converge: it gets a small round budget.
    plan = [(90, ('half', 'rand', 'gain')), (100, ('half', 'rand', 'gain')),
            (110, ('half', 'rand', 'gain')), (90, ('loss',))]
    if len(sys.argv) > 1 and sys.argv[1] == 'mix':
        plan = [(90, ('mix',)), (100, ('mix',)), (110, ('mix',))]
    for n, modes in plan:
        print(f"--- {n} nets on {W}x{H}x{L}, {len(seeds)} instances")
        for mode in modes:
            t = time.time()
            res = []
            for s in seeds:
                g, nets = E.make_instance(W, H, L, n, s)
                rng = np.random.default_rng(1000 + s)
                r = run_rank(g, nets, mode, rng, max_rounds=300 if mode == 'loss' else 1200)
                wl, vias = total_cost(g, r['paths'])
                res.append((r['success'], r['depth'], r['routes'], wl, vias))
            a = np.array(res, float)
            ok = a[:, 0] > 0
            print(f"{mode:5s} succ={ok.mean():.2f} depth={np.median(a[ok,1]):.0f} "
                  f"routes={np.median(a[ok,2]):.0f} wl={a[ok,3].mean():.0f} vias={a[ok,4].mean():.1f} "
                  f"t={time.time()-t:.1f}s", flush=True)
