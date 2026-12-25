"""Experiment 3b: same as exp3_relax, but start from a placement that simulated annealing
has already made short (pin-to-pin length), so that the gain of the co-relaxation is not
just the repair of a random placement."""
import sys, time
import numpy as np
import exp3_relax as X

def sa_place(parts, nets, W, H, seed, moves=30000):
    rng = np.random.default_rng(seed)
    parts = [p.copy() for p in parts]
    def box(p):
        return p[:,0].min()-2, p[:,0].max()+2, p[:,1].min()-2, p[:,1].max()+2
    def legal(i, p):
        b = box(p)
        if b[0] < 0 or b[2] < 0 or b[1] > W-1 or b[3] > H-1: return False
        for j, q in enumerate(parts):
            if j == i: continue
            c = box(q)
            if not (b[1] < c[0] or c[1] < b[0] or b[3] < c[2] or c[3] < b[2]): return False
        return True
    by_part = {}
    for k, (a, b) in enumerate(nets):
        by_part.setdefault(a[0], []).append(k); by_part.setdefault(b[0], []).append(k)
    def netlen(k):
        a, b = nets[k]
        return np.linalg.norm(parts[a[0]][a[1]] - parts[b[0]][b[1]])
    cost = sum(netlen(k) for k in range(len(nets)))
    T0, T1 = 3.0, 0.05
    for m in range(moves):
        T = T0 * (T1/T0) ** (m/moves)
        i = int(rng.integers(len(parts)))
        if rng.random() < 0.3:
            d = np.array([rng.integers(-12, 13), rng.integers(-12, 13)], float)
        else:
            d = np.array([rng.integers(-2, 3), rng.integers(-2, 3)], float)
        newp = parts[i] + d
        if not legal(i, newp): continue
        ks = by_part.get(i, [])
        old = sum(netlen(k) for k in ks)
        keep = parts[i]; parts[i] = newp
        new = sum(netlen(k) for k in ks)
        if new <= old or rng.random() < np.exp(-(new-old)/T):
            cost += new - old
        else:
            parts[i] = keep
    return parts, cost

def run(seed, W=40, H=40, n_parts=26, n_nets=36, presa=True, verbose=True):
    parts, nets = X.make_board(W, H, n_parts, n_nets, seed)
    if presa:
        parts, c = sa_place(parts, nets, W, H, seed)
    g, r = X.route_board(W, H, parts, nets)
    if not r['success']:
        print(f"seed {seed}: grid router failed on one layer (overuse {r['overuse']})"); return None
    wires = []
    for p in r['paths']:
        pts = np.stack([(p % W).astype(float), (p // W).astype(float)], axis=1)[::-1]
        wires.append(X.resample(pts, X.SPACING))
    for i, (a, b) in enumerate(nets):
        if np.linalg.norm(wires[i][0] - parts[a[0]][a[1]]) > 1e-6: wires[i] = wires[i][::-1].copy()
    lay = X.Layout(parts, nets, wires)
    L0 = lay.total_length(); c0 = lay.check()
    s0 = sum(np.linalg.norm(parts[a[0]][a[1]] - parts[b[0]][b[1]]) for a, b in nets)
    t = time.time(); X.relax(lay, 400); ta = time.time()-t
    L1 = lay.total_length(); c1 = lay.check()
    t = time.time()
    X.relax(lay, 1200, move_parts=True, bounds=(np.array([1.0,1.0]), np.array([W-2.0,H-2.0])))
    X.relax(lay, 200); tb = time.time()-t
    L2 = lay.total_length(); c2 = lay.check()
    s2 = sum(np.linalg.norm(lay.parts[a[0]][a[1]] - lay.parts[b[0]][b[1]]) for a, b in nets)
    moved = np.mean([np.linalg.norm(lay.parts[i].mean(0) - parts[i].mean(0)) for i in range(len(parts))])
    if verbose:
        print(f"seed {seed}: parts={len(parts)} nets={len(nets)} presa={presa} straight0={s0:.1f}")
        print(f"  grid routes      len={L0:7.1f}                 min ww={c0[0]:.2f} wp={c0[1]:.2f} cross={c0[3]}")
        print(f"  wires relaxed    len={L1:7.1f} ({100*(L1/L0-1):+.1f}%)  min ww={c1[0]:.2f} wp={c1[1]:.2f} cross={c1[3]} [{ta:.0f}s]")
        print(f"  parts moved too  len={L2:7.1f} ({100*(L2/L0-1):+.1f}%, {100*(L2/L1-1):+.1f}% vs relaxed)  straight={s2:.1f} "
              f"min ww={c2[0]:.2f} wp={c2[1]:.2f} pp={c2[2]:.2f} cross={c2[3]} mean part move={moved:.1f} [{tb:.0f}s]")
    return dict(L0=L0, L1=L1, L2=L2, c1=c1, c2=c2, s0=s0, s2=s2)

if __name__ == '__main__':
    res = []
    for s in [int(a) for a in sys.argv[1:]] or range(1, 9):
        r = run(s)
        if r: res.append(r)
    if res:
        a = np.array([[r['L0'], r['L1'], r['L2'], r['s0'], r['s2']] for r in res])
        print(f"\n{len(res)} boards: mean len grid={a[:,0].mean():.1f} relaxed={a[:,1].mean():.1f} "
              f"co-relaxed={a[:,2].mean():.1f}; straight before={a[:,3].mean():.1f} after={a[:,4].mean():.1f}")
        print("worst clearances after co-relax: ww=%.3f wp=%.3f pp=%.3f, crossings=%d" % (
            min(r['c2'][0] for r in res), min(r['c2'][1] for r in res), min(r['c2'][2] for r in res),
            sum(r['c2'][3] for r in res)))
