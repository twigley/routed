"""Experiment 3c: fair comparison for the co-relaxation.
 A  loose annealed placement (gap >= 5 cells) -> grid route -> relax wires -> co-relax parts
 B  tight annealed placement (gap >= 2 cells) -> grid route -> relax wires   (usual flow)
Also: does a last 'decompress' phase (parts move only when wires push them) remove the
small clearance errors that the co-relaxation leaves?"""
import sys, time
import numpy as np
import exp3_relax as X
import exp3b as B

def sa_place(parts, nets, W, H, seed, margin, moves=30000):
    rng = np.random.default_rng(seed)
    parts = [p.copy() for p in parts]
    def box(p): return p[:,0].min()-margin, p[:,0].max()+margin, p[:,1].min()-margin, p[:,1].max()+margin
    def legal(i, p):
        b = box(p)
        if p[:,0].min() < 2 or p[:,1].min() < 2 or p[:,0].max() > W-3 or p[:,1].max() > H-3: return False
        for j, q in enumerate(parts):
            if j == i: continue
            c = box(q)
            if not (b[1] < c[0] or c[1] < b[0] or b[3] < c[2] or c[3] < b[2]): return False
        return True
    by_part = {}
    for k, (a, b) in enumerate(nets):
        by_part.setdefault(a[0], []).append(k); by_part.setdefault(b[0], []).append(k)
    def netlen(k):
        a, b = nets[k]; return np.linalg.norm(parts[a[0]][a[1]] - parts[b[0]][b[1]])
    T0, T1 = 3.0, 0.05
    for m in range(moves):
        T = T0 * (T1/T0) ** (m/moves)
        i = int(rng.integers(len(parts)))
        d = np.array([rng.integers(-12, 13), rng.integers(-12, 13)], float) if rng.random() < 0.3 \
            else np.array([rng.integers(-2, 3), rng.integers(-2, 3)], float)
        newp = parts[i] + d
        if not legal(i, newp): continue
        ks = by_part.get(i, [])
        old = sum(netlen(k) for k in ks); keep = parts[i]; parts[i] = newp
        new = sum(netlen(k) for k in ks)
        if not (new <= old or rng.random() < np.exp(-(new-old)/T)): parts[i] = keep
    return parts

def to_layout(parts, nets, W, H):
    g, r = X.route_board(W, H, parts, nets)
    if not r['success']: return None, r
    wires = []
    for p in r['paths']:
        pts = np.stack([(p % W).astype(float), (p // W).astype(float)], axis=1)[::-1]
        wires.append(X.resample(pts, X.SPACING))
    for i, (a, b) in enumerate(nets):
        if np.linalg.norm(wires[i][0] - parts[a[0]][a[1]]) > 1e-6: wires[i] = wires[i][::-1].copy()
    return X.Layout(parts, nets, wires), r

W = H = 40
rows = []
for seed in [int(a) for a in sys.argv[1:]] or range(1, 13):
    parts0, nets = X.make_board(W, H, 26, 36, seed)
    out = [seed]
    # A: loose + co-relax
    pa = sa_place(parts0, nets, W, H, seed, margin=2.0)
    la, ra = to_layout(pa, nets, W, H)
    if la is None:
        out += ['A: no route'] ; LA = None
    else:
        X.relax(la, 400); L1 = la.total_length()
        X.relax(la, 1200, move_parts=True, bounds=(np.array([1.0,1.0]), np.array([W-2.0,H-2.0])))
        X.relax(la, 200); c_before = la.check()
        X.relax(la, 300, move_parts=True, part_gain=0.0, proj_iters=8)   # decompress
        X.relax(la, 200, proj_iters=8); c_after = la.check()
        LA = la.total_length()
        out += [f"A: relaxed {L1:.0f} -> co-relaxed {LA:.0f}  clear before decompress ww={c_before[0]:.3f} wp={c_before[1]:.3f}"
                f" after ww={c_after[0]:.3f} wp={c_after[1]:.3f} pp={c_after[2]:.2f} cross={c_after[3]}"]
    # B: tight placement, usual flow
    pb = sa_place(parts0, nets, W, H, seed, margin=0.5)
    lb, rb = to_layout(pb, nets, W, H)
    if lb is None:
        out += [f"B: tight placement does NOT route on one layer (overuse {rb['overuse']})"]; LB = None
    else:
        X.relax(lb, 400); LB = lb.total_length(); cb = lb.check()
        out += [f"B: tight placement routes, relaxed len {LB:.0f} ww={cb[0]:.3f} wp={cb[1]:.3f}"]
    rows.append((seed, LA, LB))
    print(out[0], '|', out[1]); print('   |', out[2], flush=True)
okA = [r for r in rows if r[1] is not None]; okB = [r for r in rows if r[2] is not None]
both = [r for r in rows if r[1] is not None and r[2] is not None]
print(f"\nA routed {len(okA)}/{len(rows)}, B routed {len(okB)}/{len(rows)}")
if both:
    print(f"on the {len(both)} boards that both flows finish: mean len A={np.mean([r[1] for r in both]):.1f} B={np.mean([r[2] for r in both]):.1f}")
