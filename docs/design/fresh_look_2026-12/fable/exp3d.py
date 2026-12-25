"""Experiment 3d: does the co-relaxation still help after the usual flow has done its best?
Tight annealed placement (gap >= 2 cells) -> grid route -> relax wires -> co-relax the parts
-> decompress (parts move only when wires push them) -> settle."""
import sys
import numpy as np
import exp3_relax as X


def sa_place(parts, nets, W, H, seed, margin, moves=30000):
    rng = np.random.default_rng(seed)
    parts = [p.copy() for p in parts]

    def box(p):
        return p[:, 0].min() - margin, p[:, 0].max() + margin, p[:, 1].min() - margin, p[:, 1].max() + margin

    def legal(i, p):
        b = box(p)
        if p[:, 0].min() < 2 or p[:, 1].min() < 2 or p[:, 0].max() > W - 3 or p[:, 1].max() > H - 3:
            return False
        for j, q in enumerate(parts):
            if j == i:
                continue
            c = box(q)
            if not (b[1] < c[0] or c[1] < b[0] or b[3] < c[2] or c[3] < b[2]):
                return False
        return True
    by_part = {}
    for k, (a, b) in enumerate(nets):
        by_part.setdefault(a[0], []).append(k)
        by_part.setdefault(b[0], []).append(k)

    def netlen(k):
        a, b = nets[k]
        return np.linalg.norm(parts[a[0]][a[1]] - parts[b[0]][b[1]])
    T0, T1 = 3.0, 0.05
    for m in range(moves):
        T = T0 * (T1 / T0) ** (m / moves)
        i = int(rng.integers(len(parts)))
        if rng.random() < 0.3:
            d = np.array([rng.integers(-12, 13), rng.integers(-12, 13)], float)
        else:
            d = np.array([rng.integers(-2, 3), rng.integers(-2, 3)], float)
        newp = parts[i] + d
        if not legal(i, newp):
            continue
        ks = by_part.get(i, [])
        old = sum(netlen(k) for k in ks)
        keep = parts[i]
        parts[i] = newp
        new = sum(netlen(k) for k in ks)
        if not (new <= old or rng.random() < np.exp(-(new - old) / T)):
            parts[i] = keep
    return parts


def to_layout(parts, nets, W, H):
    g, r = X.route_board(W, H, parts, nets)
    if not r['success']:
        return None, r
    wires = []
    for p in r['paths']:
        pts = np.stack([(p % W).astype(float), (p // W).astype(float)], axis=1)[::-1]
        wires.append(X.resample(pts, X.SPACING))
    for i, (a, b) in enumerate(nets):
        if np.linalg.norm(wires[i][0] - parts[a[0]][a[1]]) > 1e-6:
            wires[i] = wires[i][::-1].copy()
    return X.Layout(parts, nets, wires), r


if __name__ == '__main__':
    W = H = 40
    rows = []
    tried = 0
    for seed in [int(a) for a in sys.argv[1:]] or range(1, 25):
        tried += 1
        parts0, nets = X.make_board(W, H, 26, 36, seed)
        pb = sa_place(parts0, nets, W, H, seed, margin=0.5)
        lay, r = to_layout(pb, nets, W, H)
        if lay is None:
            continue
        L0 = lay.total_length()
        X.relax(lay, 400)
        L1 = lay.total_length()
        X.relax(lay, 1200, move_parts=True, bounds=(np.array([1.0, 1.0]), np.array([W - 2.0, H - 2.0])))
        X.relax(lay, 300, move_parts=True, part_gain=0.0, proj_iters=8)
        X.relax(lay, 200, proj_iters=8)
        L2 = lay.total_length()
        c = lay.check()
        rows.append((L0, L1, L2, c[0], c[1], c[2], c[3]))
        print(f"seed {seed}: grid {L0:.0f} -> wires relaxed {L1:.0f} -> parts too {L2:.0f} "
              f"({100 * (L2 / L1 - 1):+.1f}%) ww={c[0]:.3f} wp={c[1]:.3f} pp={c[2]:.2f} cross={c[3]}", flush=True)
    a = np.array(rows)
    print(f"\n{len(a)} of {tried} boards route on one layer")
    print(f"mean length: grid {a[:, 0].mean():.1f}, wires relaxed {a[:, 1].mean():.1f} "
          f"({100 * (a[:, 1].sum() / a[:, 0].sum() - 1):+.1f}%), parts too {a[:, 2].mean():.1f} "
          f"({100 * (a[:, 2].sum() / a[:, 1].sum() - 1):+.1f}% more)")
    print(f"worst ww={a[:, 3].min():.3f} wp={a[:, 4].min():.3f} pp={a[:, 5].min():.2f} "
          f"crossings={int(a[:, 6].sum())}")
