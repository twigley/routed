"""Experiment 1: what happens to negotiated congestion when all nets move at once?

Compares, on the same random 2-layer grid instances:
  GS      sequential PathFinder (one net at a time, the usual CPU form)
  J-all   every net reroutes in every round against last round's occupancy
  J-conf  only nets in conflict reroute, all at once
  J-half  nets in conflict reroute with probability 0.5
  MIS     nets in conflict draw a random rank; a net moves only if it outranks
          every net that it conflicts with (independent set of the conflict graph)
  DAMP    every net keeps a fractional load (running average of its paths);
          prices come from the summed fractional load
Depth = number of parallel rounds (for GS: number of bbox-disjoint batches).
Work  = number of single-net searches.
"""
import sys
import time
import numpy as np
from gridrouter import Grid, pathfinder, total_cost


def make_instance(W, H, L, n, seed):
    rng = np.random.default_rng(seed)
    g = Grid(W, H, L)
    used = set()
    nets = []
    while len(nets) < n:
        x1, y1 = int(rng.integers(0, W)), int(rng.integers(0, H))
        d = rng.integers(3, max(4, W // 2))
        ang = rng.uniform(0, 2 * np.pi)
        x2 = int(round(x1 + d * np.cos(ang)))
        y2 = int(round(y1 + d * np.sin(ang)))
        if not (0 <= x2 < W and 0 <= y2 < H):
            continue
        if (x1, y1) in used or (x2, y2) in used or (x1, y1) == (x2, y2):
            continue
        used.add((x1, y1))
        used.add((x2, y2))
        i = len(nets)
        a = g.node(x1, y1, 0)
        b = g.node(x2, y2, 0)
        g.owner[a] = i
        g.owner[b] = i
        nets.append((a, b))
    return g, nets


def bbox(grid, p):
    WH = grid.W * grid.H
    x = (p % grid.W)
    y = (p % WH) // grid.W
    return x.min() - 2, x.max() + 2, y.min() - 2, y.max() + 2


def colour_depth(grid, paths, idxs):
    """Greedy number of batches such that bounding boxes in a batch are disjoint."""
    boxes = [bbox(grid, paths[i]) for i in idxs]
    batches = []
    for b in boxes:
        placed = False
        for batch in batches:
            ok = True
            for c in batch:
                if not (b[1] < c[0] or c[1] < b[0] or b[3] < c[2] or c[3] < b[2]):
                    ok = False
                    break
            if ok:
                batch.append(b)
                placed = True
                break
        if not placed:
            batches.append([b])
    return len(batches)


def run_gs(grid, nets, max_sweeps=60, pf0=0.5, pf_mult=1.6, hf=0.4):
    N = grid.N
    n = len(nets)
    occ = np.zeros(N)
    hist = np.zeros(N)
    zero = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    depth = 0
    for it in range(max_sweeps):
        base = 1.0 + hist
        todo = []
        for i in range(n):
            p = paths[i]
            if p is not None:
                if it > 0 and not np.any(occ[p] > 1.0):
                    continue
                todo.append(i)
        if it == 0:
            depth += 1  # first pass is independent: one batch
        else:
            depth += colour_depth(grid, paths, todo)
        for i in (range(n) if it == 0 else todo):
            p = paths[i]
            if p is not None:
                occ[p] -= 1.0
            newp = grid.route(nets[i][0], nets[i][1], i, base, occ, zero, pf)
            routes += 1
            paths[i] = newp
            occ[newp] += 1.0
        over = occ > 1.0
        if not over.any():
            return dict(success=True, depth=depth, routes=routes, sweeps=it + 1, paths=paths)
        hist[over] += hf * (occ[over] - 1.0)
        pf *= pf_mult
    return dict(success=False, depth=depth, routes=routes, sweeps=max_sweeps, paths=paths)


def conflict_sets(paths, occ):
    """Return (list of conflicted nets, adjacency dict)."""
    over_nodes = np.nonzero(occ > 1.0)[0]
    over_set = set(over_nodes.tolist())
    users = {}
    for i, p in enumerate(paths):
        for v in p.tolist():
            if v in over_set:
                users.setdefault(v, []).append(i)
    adj = {}
    for v, us in users.items():
        for a in us:
            s = adj.setdefault(a, set())
            for b in us:
                if a != b:
                    s.add(b)
    return list(adj.keys()), adj


def run_jacobi(grid, nets, mode, rng, max_rounds=400, pf0=0.5, pf_mult=1.15, hf=0.2,
               noise=0.0):
    N = grid.N
    n = len(nets)
    occ = np.zeros(N)
    hist = np.zeros(N)
    self_ = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    nz = None
    if noise > 0:
        nz = rng.random((n, N)) * noise
    # round 0: independent shortest paths
    base = 1.0 + hist
    for i in range(n):
        b = base if nz is None else base + nz[i]
        paths[i] = grid.route(nets[i][0], nets[i][1], i, b, occ * 0, self_, pf)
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
        if mode == 'all':
            movers = list(range(n))
        else:
            conf, adj = conflict_sets(paths, occ)
            if mode == 'conf':
                movers = conf
            elif mode == 'half':
                movers = [i for i in conf if rng.random() < 0.5]
            elif mode == 'mis':
                r = {i: rng.random() for i in conf}
                movers = [i for i in conf if all(r[i] > r[j] for j in adj[i])]
            else:
                raise ValueError(mode)
        newpaths = {}
        for i in movers:
            p = paths[i]
            self_[p] = 1.0
            b = base if nz is None else base + nz[i]
            newpaths[i] = grid.route(nets[i][0], nets[i][1], i, b, occ, self_, pf)
            self_[p] = 0.0
            routes += 1
        for i, q in newpaths.items():
            occ[paths[i]] -= 1.0
            occ[q] += 1.0
            paths[i] = q
    return dict(success=not (occ > 1.0).any(), depth=max_rounds, routes=routes, paths=paths)


def run_damped(grid, nets, rng, max_rounds=400, pf0=0.5, pf_mult=1.15, hf=0.2, gamma=0.5):
    N = grid.N
    n = len(nets)
    load = np.zeros((n, N))
    occ = np.zeros(N)       # fractional
    hard = np.zeros(N)      # occupancy of the latest paths
    hist = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    zero = np.zeros(N)
    base = 1.0 + hist
    for i in range(n):
        paths[i] = grid.route(nets[i][0], nets[i][1], i, base, zero, zero, pf)
        routes += 1
        load[i, paths[i]] = 1.0
        hard[paths[i]] += 1.0
    occ = load.sum(axis=0)
    for rnd in range(1, max_rounds + 1):
        if not (hard > 1.0).any():
            return dict(success=True, depth=rnd, routes=routes, paths=paths)
        over = occ > 1.0
        hist[over] += hf * (occ[over] - 1.0)
        pf *= pf_mult
        base = 1.0 + hist
        new = []
        for i in range(n):
            # skip nets whose latest path is conflict-free and fully committed
            p = paths[i]
            if not np.any(hard[p] > 1.0) and not np.any(occ[p] > 1.0 + 1e-9):
                new.append(None)
                continue
            new.append(grid.route(nets[i][0], nets[i][1], i, base, occ, load[i], pf))
            routes += 1
        for i, q in enumerate(new):
            if q is None:
                continue
            hard[paths[i]] -= 1.0
            hard[q] += 1.0
            paths[i] = q
            load[i] *= (1.0 - gamma)
            load[i, q] += gamma
        occ = load.sum(axis=0)
    return dict(success=not (hard > 1.0).any(), depth=max_rounds, routes=routes, paths=paths)


METHODS = {
    'GS': lambda g, nets, rng, kw: run_gs(g, nets, **kw),
    'J-all': lambda g, nets, rng, kw: run_jacobi(g, nets, 'all', rng, **kw),
    'J-conf': lambda g, nets, rng, kw: run_jacobi(g, nets, 'conf', rng, **kw),
    'J-half': lambda g, nets, rng, kw: run_jacobi(g, nets, 'half', rng, **kw),
    'MIS': lambda g, nets, rng, kw: run_jacobi(g, nets, 'mis', rng, **kw),
    'DAMP': lambda g, nets, rng, kw: run_damped(g, nets, rng, **kw),
}


def evaluate(method, kw, W, H, L, n, seeds):
    res = []
    for s in seeds:
        g, nets = make_instance(W, H, L, n, s)
        rng = np.random.default_rng(1000 + s)
        r = METHODS[method](g, nets, rng, kw)
        wl, vias = total_cost(g, r['paths'])
        res.append((r['success'], r['depth'], r['routes'], wl, vias))
    a = np.array(res, float)
    ok = a[:, 0] > 0
    return dict(succ=ok.mean(),
                depth=np.median(a[ok, 1]) if ok.any() else np.nan,
                routes=np.median(a[ok, 2]) if ok.any() else np.nan,
                wl=a[ok, 3].mean() if ok.any() else np.nan,
                vias=a[ok, 4].mean() if ok.any() else np.nan,
                ok=ok)


if __name__ == '__main__':
    W = H = 40
    L = 2
    phase = sys.argv[1] if len(sys.argv) > 1 else 'tune'
    if phase == 'tune':
        seeds = range(100, 112)
        n = 90
        grids = {
            'GS': [dict(pf_mult=m, hf=h) for m in (1.3, 1.6, 2.0) for h in (0.2, 0.4, 1.0)],
            'J-all': [dict(pf_mult=m, hf=h) for m in (1.05, 1.15, 1.3) for h in (0.1, 0.3)],
            'J-conf': [dict(pf_mult=m, hf=h) for m in (1.05, 1.15, 1.3) for h in (0.1, 0.3)],
            'J-half': [dict(pf_mult=m, hf=h) for m in (1.05, 1.15, 1.3) for h in (0.1, 0.3)],
            'MIS': [dict(pf_mult=m, hf=h) for m in (1.05, 1.15, 1.3) for h in (0.1, 0.3)],
            'DAMP': [dict(pf_mult=m, hf=h, gamma=gm) for m in (1.05, 1.15, 1.3)
                     for h in (0.1, 0.3) for gm in (0.3, 0.6)],
        }
        for name, kws in grids.items():
            for kw in kws:
                t = time.time()
                r = evaluate(name, kw, W, H, L, n, seeds)
                print(f"{name:7s} {str(kw):48s} succ={r['succ']:.2f} depth={r['depth']:.0f} "
                      f"routes={r['routes']:.0f} wl={r['wl']:.0f} vias={r['vias']:.1f} "
                      f"t={time.time()-t:.1f}s", flush=True)
