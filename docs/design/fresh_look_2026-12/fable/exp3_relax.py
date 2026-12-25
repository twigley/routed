"""Experiment 3: relax all routed wires at once as taut strings under clearance rules,
then let the parts move too, while every route keeps its topology.

Single layer, continuous plane. Unit = grid pitch of the router that makes the start routes.
Rules: track width TW, clearance CL, round pads of radius PR.
  wire centre to wire centre (other net)  >= TW + CL
  wire centre to pad centre (other net)   >= PR + CL + TW/2
  pad centre to pad centre (other part)   >= 2*PR + CL
Method: position-based dynamics. Each round: pull every inner wire node toward the middle of
its two neighbours (tension), then project out the clearance violations, with a step limit so
that no node can jump across another wire or a pad.
"""
import sys
import time
import numpy as np
from scipy.spatial import cKDTree
from numba import njit
from gridrouter import Grid, pathfinder

TW, CL, PR = 0.4, 0.4, 0.3
D_WW = TW + CL
D_WP = PR + CL + TW / 2
D_PP = 2 * PR + CL
SPACING = 0.25
STEP_MAX = 0.15


# ---------- instance: parts with pins on a grid, 2-pin nets, routed on one layer ----------
def make_board(W, H, n_parts, n_nets, seed):
    rng = np.random.default_rng(seed)
    shapes = [[(0, 0), (2, 0)], [(0, 0), (0, 2)],                          # 2-pin parts
              [(0, 0), (2, 0), (0, 2), (2, 2)],                            # 4-pin part
              [(0, 0), (2, 0), (4, 0), (6, 0), (0, 4), (2, 4), (4, 4), (6, 4)]]  # 8-pin part
    probs = [0.3, 0.3, 0.25, 0.15]
    occ = np.zeros((H, W), bool)
    parts = []   # list of arrays of pin coordinates
    tries = 0
    while len(parts) < n_parts and tries < 5000:
        tries += 1
        sh = shapes[rng.choice(len(shapes), p=probs)]
        x0, y0 = int(rng.integers(2, W - 9)), int(rng.integers(2, H - 7))
        pins = [(x0 + dx, y0 + dy) for dx, dy in sh]
        xs = [p[0] for p in pins]
        ys = [p[1] for p in pins]
        xa, xb, ya, yb = min(xs) - 2, max(xs) + 3, min(ys) - 2, max(ys) + 3
        if xa < 0 or ya < 0 or xb > W or yb > H or occ[ya:yb, xa:xb].any():
            continue
        occ[ya:yb, xa:xb] = True
        parts.append(np.array(pins, float))
    pin_list = [(pi, k) for pi, p in enumerate(parts) for k in range(len(p))]
    centres = np.array([p.mean(axis=0) for p in parts])
    free = set(range(len(pin_list)))
    nets = []
    tries = 0
    while len(nets) < n_nets and tries < 20000 and len(free) >= 2:
        tries += 1
        a = int(rng.choice(list(free)))
        pa = pin_list[a]
        # prefer near parts
        d = np.linalg.norm(centres - centres[pa[0]], axis=1)
        d[pa[0]] = 1e9
        w = np.exp(-d / 8.0)
        w[pa[0]] = 0
        if w.sum() <= 0:
            continue
        q = int(rng.choice(len(parts), p=w / w.sum()))
        cand = [i for i in free if pin_list[i][0] == q]
        if not cand:
            continue
        b = int(rng.choice(cand))
        free.discard(a)
        free.discard(b)
        nets.append((pa, pin_list[b]))
    return parts, nets


def route_board(W, H, parts, nets):
    g = Grid(W, H, 1)
    # every pin cell is blocked for other nets; unconnected pins are blocked for all
    for pi, p in enumerate(parts):
        for k in range(len(p)):
            g.owner[g.node(int(p[k, 0]), int(p[k, 1]))] = -2
    gnets = []
    for i, ((pa, ka), (pb, kb)) in enumerate(nets):
        a = g.node(int(parts[pa][ka, 0]), int(parts[pa][ka, 1]))
        b = g.node(int(parts[pb][kb, 0]), int(parts[pb][kb, 1]))
        g.owner[a] = i
        g.owner[b] = i
        gnets.append((a, b))
    r = pathfinder(g, gnets, max_sweeps=80, pf_mult=1.6, hf=0.4)
    return g, r


# ---------- wires as node chains ----------
def resample(pts, spacing):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    L = seg.sum()
    n = max(2, int(np.ceil(L / spacing)) + 1)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, L, n)
    x = np.interp(t, s, pts[:, 0])
    y = np.interp(t, s, pts[:, 1])
    return np.stack([x, y], axis=1)


def length_of(w):
    return float(np.linalg.norm(np.diff(w, axis=0), axis=1).sum())


@njit(cache=True)
def seg_seg_dist(p1, p2, q1, q2):
    # distance between two segments in 2D (0 when they cross)
    def cross(ax, ay, bx, by):
        return ax * by - ay * bx
    d1x, d1y = p2[0] - p1[0], p2[1] - p1[1]
    d2x, d2y = q2[0] - q1[0], q2[1] - q1[1]
    den = cross(d1x, d1y, d2x, d2y)
    if abs(den) > 1e-12:
        t = cross(q1[0] - p1[0], q1[1] - p1[1], d2x, d2y) / den
        u = cross(q1[0] - p1[0], q1[1] - p1[1], d1x, d1y) / den
        if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
            return 0.0
    best = 1e18
    for k in range(4):
        if k == 0:
            px, py, ax, ay, bx, by = p1[0], p1[1], q1[0], q1[1], q2[0], q2[1]
        elif k == 1:
            px, py, ax, ay, bx, by = p2[0], p2[1], q1[0], q1[1], q2[0], q2[1]
        elif k == 2:
            px, py, ax, ay, bx, by = q1[0], q1[1], p1[0], p1[1], p2[0], p2[1]
        else:
            px, py, ax, ay, bx, by = q2[0], q2[1], p1[0], p1[1], p2[0], p2[1]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        t = 0.0
        if l2 > 0:
            t = ((px - ax) * vx + (py - ay) * vy) / l2
            t = min(1.0, max(0.0, t))
        dx, dy = px - (ax + t * vx), py - (ay + t * vy)
        d = (dx * dx + dy * dy) ** 0.5
        if d < best:
            best = d
    return best


@njit(cache=True)
def exact_check(X, net, first, pads, padnet):
    """Exact minimum distances: wire segment to wire segment (other net), wire segment to pad
    centre (other net). Also counts crossings between wires of different nets."""
    n = X.shape[0]
    min_ww = 1e18
    min_wp = 1e18
    crossings = 0
    for i in range(n - 1):
        if first[i + 1]:
            continue
        for j in range(i + 1, n - 1):
            if first[j + 1] or net[i] == net[j]:
                continue
            if abs(X[i, 0] - X[j, 0]) > 3.0 or abs(X[i, 1] - X[j, 1]) > 3.0:
                continue
            d = seg_seg_dist(X[i], X[i + 1], X[j], X[j + 1])
            if d == 0.0:
                crossings += 1
            if d < min_ww:
                min_ww = d
        for k in range(pads.shape[0]):
            if padnet[k] == net[i]:
                continue
            if abs(X[i, 0] - pads[k, 0]) > 3.0 or abs(X[i, 1] - pads[k, 1]) > 3.0:
                continue
            d = seg_seg_dist(X[i], X[i + 1], pads[k], pads[k])
            if d < min_wp:
                min_wp = d
    return min_ww, min_wp, crossings


class Layout:
    def __init__(self, parts, nets, wires):
        self.parts = [p.copy() for p in parts]
        self.nets = nets
        self.wires = [w.copy() for w in wires]
        self.npart = len(parts)
        self._flatten_pads()

    def _flatten_pads(self):
        pads, padpart, padnet = [], [], []
        pin_net = {}
        for i, (a, b) in enumerate(self.nets):
            pin_net[a] = i
            pin_net[b] = i
        for pi, p in enumerate(self.parts):
            for k in range(len(p)):
                pads.append(p[k])
                padpart.append(pi)
                padnet.append(pin_net.get((pi, k), -1))
        self.pads = np.array(pads)
        self.padpart = np.array(padpart)
        self.padnet = np.array(padnet)
        self.pad_index = {}
        j = 0
        for pi, p in enumerate(self.parts):
            for k in range(len(p)):
                self.pad_index[(pi, k)] = j
                j += 1

    def flat(self):
        X = np.concatenate(self.wires)
        net = np.concatenate([np.full(len(w), i) for i, w in enumerate(self.wires)])
        first = np.zeros(len(X), bool)
        idx = np.cumsum([0] + [len(w) for w in self.wires])
        first[idx[:-1]] = True
        return X, net, first, idx

    def total_length(self):
        return sum(length_of(w) for w in self.wires)

    def check(self):
        X, net, first, _ = self.flat()
        ww, wp, cr = exact_check(X, net.astype(np.int64), first, self.pads,
                                 self.padnet.astype(np.int64))
        # pad to pad between different parts
        t = cKDTree(self.pads)
        pp = 1e18
        for a, b in t.query_pairs(3.0):
            if self.padpart[a] != self.padpart[b]:
                pp = min(pp, float(np.linalg.norm(self.pads[a] - self.pads[b])))
        return ww, wp, pp, cr


def relax(lay, rounds, move_parts=False, part_gain=0.02, bounds=None, log_every=0, proj_iters=4,
          scale_fn=None, part_share=0.2):
    """Position-based relaxation. Returns history of (round, length, max move).
    scale_fn(round) scales the wire clearances (used to grow the rules from small to full)."""
    hist = []
    for r in range(rounds):
        s_rule = 1.0 if scale_fn is None else scale_fn(r)
        D_WW = globals()['D_WW'] * s_rule
        D_WP = globals()['D_WP'] * s_rule
        if r % 5 == 0:
            lay.wires = [resample(w, SPACING) for w in lay.wires]
        X, net, first, idx = lay.flat()
        n = len(X)
        last = np.zeros(n, bool)
        last[idx[1:] - 1] = True
        inner = ~(first | last)
        X0 = X.copy()
        # 1. tension: move inner nodes toward the middle of their neighbours
        mid = np.zeros_like(X)
        mid[1:-1] = 0.5 * (X[:-2] + X[2:])
        X[inner] += 0.5 * (mid[inner] - X[inner])
        # 2. parts feel the tension of their wires (optional)
        pads = lay.pads
        dpart = np.zeros((lay.npart, 2))
        if move_parts:
            for i, (a, b) in enumerate(lay.nets):
                w = lay.wires[i]
                for pin, p0, p1 in ((a, w[0], w[min(3, len(w) - 1)]), (b, w[-1], w[max(-4, -len(w))])):
                    v = p1 - p0
                    nv = np.linalg.norm(v)
                    if nv > 1e-9:
                        dpart[pin[0]] += part_gain * v / nv
        # 3. project constraints
        for it in range(proj_iters):
            corr = np.zeros_like(X)
            cnt = np.zeros(n)
            tree = cKDTree(X)
            pairs = tree.query_pairs(D_WW, output_type='ndarray')
            if len(pairs):
                a, b = pairs[:, 0], pairs[:, 1]
                m = net[a] != net[b]
                a, b = a[m], b[m]
                d = X[a] - X[b]
                dist = np.linalg.norm(d, axis=1)
                dist = np.maximum(dist, 1e-9)
                push = (D_WW - dist)[:, None] * d / dist[:, None] * 0.5
                np.add.at(corr, a, push)
                np.add.at(corr, b, -push)
                np.add.at(cnt, a, 1)
                np.add.at(cnt, b, 1)
            # wire nodes against pads of other nets
            ptree = cKDTree(pads + dpart[lay.padpart])
            ppos = pads + dpart[lay.padpart]
            lists = ptree.query_ball_point(X, D_WP)
            for i, ls in enumerate(lists):
                for k in ls:
                    if lay.padnet[k] == net[i]:
                        continue
                    d = X[i] - ppos[k]
                    dist = max(np.linalg.norm(d), 1e-9)
                    push = (D_WP - dist) * d / dist
                    if move_parts:
                        corr[i] += (1.0 - part_share) * push
                        dpart[lay.padpart[k]] -= part_share * push / max(1, len(ls))
                    else:
                        corr[i] += push
                    cnt[i] += 1
            if move_parts:
                # pads of different parts keep their distance; parts stay on the board
                for a, b in ptree.query_pairs(D_PP + 0.6):
                    pa, pb = lay.padpart[a], lay.padpart[b]
                    if pa == pb:
                        continue
                    d = ppos[a] - ppos[b]
                    dist = max(np.linalg.norm(d), 1e-9)
                    lim = D_PP + 0.6   # keep a body margin between parts
                    if dist < lim:
                        push = (lim - dist) * d / dist * 0.25
                        dpart[pa] += push
                        dpart[pb] -= push
            cnt = np.maximum(cnt, 1)
            X[inner] += (corr / cnt[:, None])[inner]
        # 4. step limit (no node may move far in one round: keeps the topology)
        if move_parts:
            nd = np.linalg.norm(dpart, axis=1)
            scale = np.minimum(1.0, 0.05 / np.maximum(nd, 1e-12))
            dpart *= scale[:, None]
            if bounds is not None:
                for pi in range(lay.npart):
                    p = lay.parts[pi] + dpart[pi]
                    lo = p.min(axis=0)
                    hi = p.max(axis=0)
                    dpart[pi] += np.maximum(0, bounds[0] - lo) - np.maximum(0, hi - bounds[1])
            for pi in range(lay.npart):
                lay.parts[pi] += dpart[pi]
            lay._flatten_pads()
            # wire ends follow their pads
            for i, (a, b) in enumerate(lay.nets):
                X[idx[i]] = lay.pads[lay.pad_index[a]]
                X[idx[i + 1] - 1] = lay.pads[lay.pad_index[b]]
        dX = X - X0
        nd = np.linalg.norm(dX, axis=1)
        scale = np.minimum(1.0, STEP_MAX / np.maximum(nd, 1e-12))
        endmask = first | last
        scale[endmask] = 1.0
        X = X0 + dX * scale[:, None]
        lay.wires = [X[idx[i]:idx[i + 1]].copy() for i in range(len(lay.wires))]
        mv = float(nd[inner].max()) if inner.any() else 0.0
        if log_every and (r % log_every == 0 or r == rounds - 1):
            hist.append((r, lay.total_length(), mv))
    return hist


def run(seed, W=40, H=40, n_parts=22, n_nets=30, rounds_a=400, rounds_b=1200, verbose=True):
    parts, nets = make_board(W, H, n_parts, n_nets, seed)
    g, r = route_board(W, H, parts, nets)
    if not r['success']:
        return None
    wires = []
    for p in r['paths']:
        x = (p % W).astype(float)
        y = (p // W).astype(float)
        pts = np.stack([x, y], axis=1)[::-1]
        wires.append(resample(pts, SPACING))
    # make sure the wire starts at net pin a
    for i, (a, b) in enumerate(nets):
        pa = parts[a[0]][a[1]]
        if np.linalg.norm(wires[i][0] - pa) > 1e-6:
            wires[i] = wires[i][::-1].copy()
    lay = Layout(parts, nets, wires)
    L0 = lay.total_length()
    straight = sum(np.linalg.norm(parts[a[0]][a[1]] - parts[b[0]][b[1]]) for a, b in nets)
    c0 = lay.check()
    t = time.time()
    relax(lay, rounds_a)
    ta = time.time() - t
    L1 = lay.total_length()
    c1 = lay.check()
    t = time.time()
    relax(lay, rounds_b, move_parts=True, bounds=(np.array([1.0, 1.0]), np.array([W - 2.0, H - 2.0])))
    relax(lay, 200)   # settle the wires with the parts fixed
    tb = time.time() - t
    L2 = lay.total_length()
    c2 = lay.check()
    straight2 = sum(np.linalg.norm(lay.parts[a[0]][a[1]] - lay.parts[b[0]][b[1]]) for a, b in nets)
    nodes = sum(len(w) for w in lay.wires)
    if verbose:
        print(f"seed {seed}: parts={len(parts)} nets={len(nets)} nodes={nodes}")
        print(f"  grid routes        len={L0:7.1f}  (pin-to-pin straight {straight:6.1f})  "
              f"min ww={c0[0]:.2f} wp={c0[1]:.2f} pp={c0[2]:.2f} cross={c0[3]}")
        print(f"  wires relaxed      len={L1:7.1f}  ({100*(L1/L0-1):+.1f}%)  "
              f"min ww={c1[0]:.2f} wp={c1[1]:.2f} cross={c1[3]}  [{ta:.1f}s]")
        print(f"  parts also moved   len={L2:7.1f}  ({100*(L2/L0-1):+.1f}%)  (straight {straight2:6.1f})  "
              f"min ww={c2[0]:.2f} wp={c2[1]:.2f} pp={c2[2]:.2f} cross={c2[3]}  [{tb:.1f}s]")
    return dict(L0=L0, L1=L1, L2=L2, c0=c0, c1=c1, c2=c2, straight=straight, straight2=straight2,
                lay=lay, parts0=parts, nets=nets)


if __name__ == '__main__':
    print(f"rules: need wire-wire >= {D_WW:.2f}, wire-pad >= {D_WP:.2f}, pad-pad >= {D_PP:.2f}")
    seeds = [int(s) for s in sys.argv[1:]] or [1, 2, 3]
    for s in seeds:
        run(s)
