"""Held-out evaluation for experiment 1 (see exp1_parallel.py)."""
import sys, time
import numpy as np
import exp1_parallel as E
from gridrouter import total_cost

def run_jdeg(grid, nets, rng, max_rounds=400, pf0=0.5, pf_mult=1.15, hf=0.3, p_fixed=None):
    """Conflicted nets move with probability 1/(1+degree) (or a fixed p)."""
    N = grid.N; n = len(nets)
    occ = np.zeros(N); hist = np.zeros(N); self_ = np.zeros(N)
    paths = [None]*n; pf = pf0; routes = 0
    base = 1.0 + hist
    for i in range(n):
        paths[i] = grid.route(nets[i][0], nets[i][1], i, base, occ*0, self_, pf); routes += 1
    for p in paths: occ[p] += 1.0
    for rnd in range(1, max_rounds+1):
        over = occ > 1.0
        if not over.any():
            return dict(success=True, depth=rnd, routes=routes, paths=paths)
        hist[over] += hf*(occ[over]-1.0); pf *= pf_mult; base = 1.0 + hist
        conf, adj = E.conflict_sets(paths, occ)
        if p_fixed is None:
            movers = [i for i in conf if rng.random() < 1.0/(1.0+len(adj[i]))]
        else:
            movers = [i for i in conf if rng.random() < p_fixed]
        new = {}
        for i in movers:
            p = paths[i]; self_[p] = 1.0
            new[i] = grid.route(nets[i][0], nets[i][1], i, base, occ, self_, pf)
            self_[p] = 0.0; routes += 1
        for i, q in new.items():
            occ[paths[i]] -= 1.0; occ[q] += 1.0; paths[i] = q
    return dict(success=not (occ > 1.0).any(), depth=max_rounds, routes=routes, paths=paths)

E.METHODS['J-deg'] = lambda g, nets, rng, kw: run_jdeg(g, nets, rng, **kw)
E.METHODS['J-p'] = lambda g, nets, rng, kw: run_jdeg(g, nets, rng, **kw)

R = 1200
CONF = [
 ('GS',     'GS',     dict(pf_mult=2.0, hf=1.0, max_sweeps=150)),
 ('GS-b',   'GS',     dict(pf_mult=1.6, hf=0.4, max_sweeps=150)),
 ('J-all',  'J-all',  dict(pf_mult=1.15, hf=0.3, max_rounds=R)),
 ('J-conf', 'J-conf', dict(pf_mult=1.15, hf=0.3, max_rounds=R)),
 ('J-half', 'J-half', dict(pf_mult=1.15, hf=0.3, max_rounds=R)),
 ('J-p.25', 'J-p',    dict(pf_mult=1.15, hf=0.3, max_rounds=R, p_fixed=0.25)),
 ('J-p.75', 'J-p',    dict(pf_mult=1.15, hf=0.3, max_rounds=R, p_fixed=0.75)),
 ('J-deg',  'J-deg',  dict(pf_mult=1.15, hf=0.3, max_rounds=R)),
 ('MIS',    'MIS',    dict(pf_mult=1.15, hf=0.3, max_rounds=R)),
 ('DAMP',   'DAMP',   dict(pf_mult=1.15, hf=0.3, gamma=0.6, max_rounds=R)),
]
W = H = 40; L = 2
seeds = range(500, 530)
for n in (70, 90, 100, 110):
    print(f"--- {n} nets on {W}x{H}x{L}, {len(seeds)} instances")
    for label, name, kw in CONF:
        if name in ('J-all','J-conf') and n > 90:
            continue
        t = time.time()
        r = E.evaluate(name, kw, W, H, L, n, seeds)
        print(f"{label:7s} succ={r['succ']:.2f} depth={r['depth']:.0f} routes={r['routes']:.0f} "
              f"wl={r['wl']:.0f} vias={r['vias']:.1f} t={time.time()-t:.1f}s", flush=True)
