"""Experiment 2: which cheap number, computed from a placement alone, predicts how hard the
board is to route on two layers?

For each netlist we make many legal placements of very different quality, compute proxies,
then route each placement with the same sequential negotiated-congestion router.
Proxies:
  hpwl      sum of pin-to-pin Manhattan lengths (all nets have 2 pins)
  cross     number of pairs of straight pin-to-pin lines that cross
  rudy      mean of the worst 5 % of cells of a bounding-box demand map
  probe0    cells used by more than one net when every net takes its own shortest route
            on the real 2-layer grid, with no prices (one parallel round)
  probe3    over-used cells after 3 router sweeps
Outcome:
  difficulty = sweeps needed (or 60 + cells still over-used when the router fails)
  cost       = wire length + 3 * vias of the finished board
"""
import sys
import time
import numpy as np
from scipy.stats import spearmanr
from gridrouter import Grid, pathfinder, total_cost

SHAPES = [[(0, 0), (2, 0)],
          [(0, 0), (2, 0), (0, 2), (2, 2)],
          [(0, 0), (2, 0), (4, 0), (6, 0), (0, 4), (2, 4), (4, 4), (6, 4)]]
PROBS = [0.45, 0.25, 0.30]


def rot(shape, r):
    pts = np.array(shape, float)
    if r % 2 == 1:
        pts = pts[:, ::-1].copy()
    return pts


def make_netlist(W, H, n_parts, n_nets, seed):
    """Parts, and 2-pin nets with a locality structure taken from a hidden reference placement."""
    rng = np.random.default_rng(seed)
    shapes = [SHAPES[rng.choice(len(SHAPES), p=PROBS)] for _ in range(n_parts)]
    ref = random_placement(shapes, W, H, rng, margin=0.5)
    centres = np.array([p.mean(axis=0) for p in ref])
    pin_list = [(pi, k) for pi, p in enumerate(ref) for k in range(len(p))]
    free = set(range(len(pin_list)))
    nets = []
    tries = 0
    while len(nets) < n_nets and tries < 50000 and len(free) >= 2:
        tries += 1
        a = int(rng.choice(list(free)))
        pa = pin_list[a]
        d = np.linalg.norm(centres - centres[pa[0]], axis=1)
        w = np.exp(-d / 7.0)
        w[pa[0]] = 0
        q = int(rng.choice(n_parts, p=w / w.sum()))
        cand = [i for i in free if pin_list[i][0] == q]
        if not cand:
            continue
        b = int(rng.choice(cand))
        free.discard(a)
        free.discard(b)
        nets.append((pa, pin_list[b]))
    return shapes, nets


def boxes_overlap(b, c):
    return not (b[1] < c[0] or c[1] < b[0] or b[3] < c[2] or c[3] < b[2])


def box_of(p, m):
    return (p[:, 0].min() - m, p[:, 0].max() + m, p[:, 1].min() - m, p[:, 1].max() + m)


def inside(p, W, H):
    return p[:, 0].min() >= 2 and p[:, 1].min() >= 2 and p[:, 0].max() <= W - 3 and p[:, 1].max() <= H - 3


def random_placement(shapes, W, H, rng, margin):
    """Random sequential packing, large parts first; restarts when it jams."""
    order = sorted(range(len(shapes)), key=lambda i: -len(shapes[i]))
    for attempt in range(200):
        parts = [None] * len(shapes)
        boxes = []
        ok = True
        for i in order:
            sh = shapes[i]
            for t in range(600):
                p = rot(sh, int(rng.integers(2))) + np.array([rng.integers(2, W - 3), rng.integers(2, H - 3)], float)
                if not inside(p, W, H):
                    continue
                b = box_of(p, margin)
                if any(boxes_overlap(b, c) for c in boxes):
                    continue
                parts[i] = p
                boxes.append(b)
                break
            else:
                ok = False
                break
        if ok:
            return parts
    raise RuntimeError('cannot pack the parts')


def seg_cross_count(P, Q, p, q):
    """How many of the segments P[i]-Q[i] properly cross the segment p-q."""
    def orient(ax, ay, bx, by, cx, cy):
        return np.sign((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))
    o1 = orient(P[:, 0], P[:, 1], Q[:, 0], Q[:, 1], p[0], p[1])
    o2 = orient(P[:, 0], P[:, 1], Q[:, 0], Q[:, 1], q[0], q[1])
    o3 = orient(p[0], p[1], q[0], q[1], P[:, 0], P[:, 1])
    o4 = orient(p[0], p[1], q[0], q[1], Q[:, 0], Q[:, 1])
    return int(np.sum((o1 * o2 < 0) & (o3 * o4 < 0)))


def pins_of(parts, nets):
    P = np.array([parts[a[0]][a[1]] for a, b in nets])
    Q = np.array([parts[b[0]][b[1]] for a, b in nets])
    return P, Q


def hpwl(parts, nets):
    P, Q = pins_of(parts, nets)
    return float(np.abs(P - Q).sum())


def crossings(parts, nets):
    P, Q = pins_of(parts, nets)
    c = 0
    for k in range(len(nets)):
        c += seg_cross_count(P[k + 1:], Q[k + 1:], P[k], Q[k])
    return c


def rudy(parts, nets, W, H):
    P, Q = pins_of(parts, nets)
    m = np.zeros((H, W))
    for a, b in zip(P, Q):
        x0, x1 = int(min(a[0], b[0])), int(max(a[0], b[0])) + 1
        y0, y1 = int(min(a[1], b[1])), int(max(a[1], b[1])) + 1
        w, h = x1 - x0, y1 - y0
        m[y0:y1, x0:x1] += (w + h) / (w * h)
    v = np.sort(m.ravel())[::-1]
    return float(v[:max(1, len(v) // 20)].mean())


def sa(shapes, nets, W, H, rng, moves, margin, lam):
    parts = random_placement(shapes, W, H, rng, margin)
    if moves == 0:
        return parts
    by_part = {}
    for k, (a, b) in enumerate(nets):
        by_part.setdefault(a[0], []).append(k)
        by_part.setdefault(b[0], []).append(k)
    boxes = [box_of(p, margin) for p in parts]

    def local_cost(ks):
        P, Q = pins_of(parts, nets)
        c = sum(np.abs(P[k] - Q[k]).sum() for k in ks)
        if lam > 0:
            for k in ks:
                c += lam * seg_cross_count(P, Q, P[k], Q[k])
        return c
    T0, T1 = 4.0, 0.1
    for m in range(moves):
        T = T0 * (T1 / T0) ** (m / moves)
        i = int(rng.integers(len(parts)))
        u = rng.random()
        if u < 0.2:
            newp = rot(shapes[i], int(rng.integers(2))) + parts[i].min(axis=0)
        elif u < 0.5:
            newp = parts[i] + np.array([rng.integers(-14, 15), rng.integers(-14, 15)], float)
        else:
            newp = parts[i] + np.array([rng.integers(-2, 3), rng.integers(-2, 3)], float)
        if not inside(newp, W, H):
            continue
        b = box_of(newp, margin)
        if any(boxes_overlap(b, c) for j, c in enumerate(boxes) if j != i):
            continue
        ks = by_part.get(i, [])
        old = local_cost(ks)
        keep = parts[i]
        parts[i] = newp
        new = local_cost(ks)
        if new <= old or rng.random() < np.exp(-(new - old) / T):
            boxes[i] = b
        else:
            parts[i] = keep
    return parts


def build_grid(parts, nets, W, H):
    g = Grid(W, H, 2)
    for p in parts:
        for k in range(len(p)):
            g.owner[g.node(int(p[k, 0]), int(p[k, 1]), 0)] = -2
    gn = []
    for i, (a, b) in enumerate(nets):
        na = g.node(int(parts[a[0]][a[1], 0]), int(parts[a[0]][a[1], 1]), 0)
        nb = g.node(int(parts[b[0]][b[1], 0]), int(parts[b[0]][b[1], 1]), 0)
        g.owner[na] = i
        g.owner[nb] = i
        gn.append((na, nb))
    return g, gn


def probe(parts, nets, W, H, sweeps):
    g, gn = build_grid(parts, nets, W, H)
    if sweeps == 0:
        occ = np.zeros(g.N)
        zero = np.zeros(g.N)
        base = np.ones(g.N)
        for i, (a, b) in enumerate(gn):
            occ[g.route(a, b, i, base, zero, zero, 0.0)] += 1
        return int((occ > 1).sum())
    r = pathfinder(g, gn, max_sweeps=sweeps, pf_mult=1.6, hf=0.4)
    return 0 if r['success'] else r['overuse']


def route_full(parts, nets, W, H):
    g, gn = build_grid(parts, nets, W, H)
    r = pathfinder(g, gn, max_sweeps=60, pf_mult=1.6, hf=0.4)
    wl, vias = total_cost(g, r['paths'])
    diff = r['sweeps'] if r['success'] else 60 + r['overuse']
    return r['success'], diff, wl + 3 * vias, vias


if __name__ == '__main__':
    W = H = 40
    n_parts, n_nets = 40, 76
    n_netlists = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    per = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    allrows = []
    for nl in range(n_netlists):
        shapes, nets = make_netlist(W, H, n_parts, n_nets, 10 + nl)
        rng = np.random.default_rng(900 + nl)
        rows = []
        t = time.time()
        for c in range(per):
            moves = [300, 1000, 3000, 8000, 20000, 40000][c % 6]
            lam = [0.0, 0.0, 3.0][(c // 6) % 3]
            margin = 0.5
            parts = sa(shapes, nets, W, H, rng, moves, margin, lam)
            px = (hpwl(parts, nets), crossings(parts, nets), rudy(parts, nets, W, H),
                  probe(parts, nets, W, H, 0), probe(parts, nets, W, H, 3))
            ok, diff, cost, vias = route_full(parts, nets, W, H)
            rows.append(px + (ok, diff, cost, vias, moves, lam, margin))
        a = np.array(rows, float)
        allrows.append(a)
        names = ['hpwl', 'cross', 'rudy', 'probe0', 'probe3']
        print(f"netlist {nl}: {len(nets)} nets, {per} placements, routed {int(a[:,5].sum())}/{per}  [{time.time()-t:.0f}s]")
        ok = a[:, 5] > 0
        for j, nm in enumerate(names):
            r1 = spearmanr(a[:, j], a[:, 6]).statistic
            r2 = spearmanr(a[ok, j], a[ok, 7]).statistic if ok.sum() > 5 else np.nan
            r3 = spearmanr(a[ok, j], a[ok, 8]).statistic if ok.sum() > 5 else np.nan
            print(f"   {nm:7s} rank corr. with difficulty {r1:+.2f}   with final cost {r2:+.2f}   with vias {r3:+.2f}")
        # choose the best 5 of the population by each proxy
        for j, nm in enumerate(names):
            idx = np.argsort(a[:, j], kind='stable')[:5]
            print(f"   best 5 by {nm:7s}: routed {int(a[idx,5].sum())}/5, mean difficulty {a[idx,6].mean():.1f}, "
                  f"mean cost {a[idx,7].mean():.0f}")
        idx = np.argsort(a[:, 6] * 1e6 + a[:, 7])[:5]
        print(f"   true best 5       : routed {int(a[idx,5].sum())}/5, mean difficulty {a[idx,6].mean():.1f}, "
              f"mean cost {a[idx,7].mean():.0f}", flush=True)
    np.save('exp2_rows.npy', np.concatenate(allrows))
    # within the good placements only (those that an annealer would hand over)
    print("\nOnly placements from long annealing runs (moves >= 8000):")
    for nl, a in enumerate(allrows):
        m = a[:, 9] >= 8000
        b = a[m]
        ok = b[:, 5] > 0
        out = []
        for j, nm in enumerate(['hpwl', 'cross', 'rudy', 'probe0', 'probe3']):
            out.append(f"{nm} {spearmanr(b[:, j], b[:, 6]).statistic:+.2f}")
        print(f"   netlist {nl}: n={m.sum()} routed {int(ok.sum())}; rank corr. with difficulty: " + ', '.join(out))
