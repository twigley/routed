"""Reference implementation + exactness test: line-sweep shortest paths on an
8-neighbour multi-layer routing grid, checked against Dijkstra.

Conventions (pin these in pcbroute):
  * Integer fixed-point costs (int64). Orthogonal step length 1000, diagonal 1414.
  * Cost of a move u -> v = cell_cost[v] * step_length   ("cost of ENTERING v").
  * Blocked cell: cell_cost == 0 marks blocked (cannot be entered or left).
  * Diagonal corner-cutting is forbidden: a diagonal move is legal only if both
    orthogonal neighbours it passes between are unblocked (same rule in Dijkstra).
  * Via: move (x, y, l) -> (x, y, l') between adjacent layers, cost VIA, legal
    only if both cells are unblocked.

Algorithm: Bellman-Ford-style relaxation where each step relaxes every path that
is a single straight run along one of 4 line families (H, V, D+, D-), in both
directions, via a segmented prefix-min:
    d'[j] = S[j] + min_{k<=j, same segment} (d[k] - S[k]),  S = prefix sum of edge weights
then a via relaxation between layers; repeat until no value changes.
Any 8-connected path is a concatenation of straight runs, so the fixed point is the
exact shortest-path distance (same as Dijkstra).  The padded (lines x maxlen) layout
maps 1:1 to torch.gather / torch.cummin / scatter on a GPU.
"""
import heapq
import numpy as np

ORTHO, DIAG, INF = 1000, 1414, np.int64(1) << 50

# ---------------------------------------------------------------- line families
def line_index_matrix(h, w, family):
    """Padded matrix of flat cell indices for every line of a family (-1 = pad)."""
    idx = np.arange(h * w).reshape(h, w)
    if family == "H":
        lines = [idx[r, :] for r in range(h)]
    elif family == "V":
        lines = [idx[:, c] for c in range(w)]
    elif family == "D+":   # down-right
        lines = [np.diagonal(idx, k) for k in range(-(h - 1), w)]
    elif family == "D-":   # down-left
        f = idx[:, ::-1]
        lines = [np.diagonal(f, k) for k in range(-(h - 1), w)]
    L = max(len(l) for l in lines)
    M = np.full((len(lines), L), -1, dtype=np.int64)
    for i, l in enumerate(lines):
        M[i, : len(l)] = l
    return M

def edge_weights(M, cost_flat, family, h, w):
    """W[i, j] = weight of move M[i, j-1] -> M[i, j]; INF where illegal. W[:,0] = INF."""
    step = ORTHO if family in ("H", "V") else DIAG
    prev, cur = M[:, :-1], M[:, 1:]
    ok = (prev >= 0) & (cur >= 0)
    pc = np.where(prev >= 0, cost_flat[np.maximum(prev, 0)], 0)
    cc = np.where(cur >= 0, cost_flat[np.maximum(cur, 0)], 0)
    ok &= (pc > 0) & (cc > 0)
    if family in ("D+", "D-"):  # forbid corner cutting
        pr, pcol = np.divmod(np.maximum(prev, 0), w)
        cr, ccol = np.divmod(np.maximum(cur, 0), w)
        a = cost_flat[pr * w + ccol]   # (prev row, cur col)
        b = cost_flat[cr * w + pcol]   # (cur row, prev col)
        ok &= (a > 0) & (b > 0)
    W = np.full(M.shape, INF, dtype=np.int64)
    W[:, 1:] = np.where(ok, cc * step, INF)
    return W

def segmented_forward_sweep(D, W):
    """Row-wise: D'[j] = min over k<=j in the same segment of D[k] + sum(W[k+1..j]).
    Segments break where W == INF.  Exact in int64."""
    brk = W >= INF
    Wz = np.where(brk, 0, W)
    S = np.cumsum(Wz, axis=1)
    seg = np.cumsum(brk, axis=1)                       # segment id per position
    # S relative to segment start: subtract S at the segment's first element
    start_S = np.zeros_like(S)
    first = brk.copy()
    start_S[first] = S[first]
    start_S = np.maximum.accumulate(np.where(first, S, -1), axis=1)  # S non-decreasing
    Sloc = S - start_S
    BIG = np.int64(1) << 51                            # > any finite d - Sloc range
    v = np.where(D >= INF, INF, D - Sloc)
    # offset makes later segments dominate earlier ones inside the running min
    v_off = v - seg * BIG
    cm = np.minimum.accumulate(v_off, axis=1) + seg * BIG
    out = np.where(cm >= INF, INF, cm + Sloc)
    return np.minimum(D, out)

def sweep_family(dist_flat, cost_flat, M, W_fwd, W_bwd):
    pad = M < 0
    D = np.where(pad, INF, dist_flat[np.maximum(M, 0)])
    D = segmented_forward_sweep(D, W_fwd)
    Db = segmented_forward_sweep(D[:, ::-1], W_bwd)[:, ::-1]
    D = np.minimum(D, Db)
    new = dist_flat.copy()
    np.minimum.at(new, M[~pad], D[~pad])
    return new

def sweep_shortest_paths(cost, sources, via_cost):
    """cost: (layers, h, w) int64, 0 = blocked. sources: list of (l, y, x)."""
    nl, h, w = cost.shape
    fams = ["H", "V", "D+", "D-"]
    Ms = {f: line_index_matrix(h, w, f) for f in fams}
    pre = []
    for l in range(nl):
        cf = cost[l].ravel()
        per = {}
        for f in fams:
            M = Ms[f]
            Wf = edge_weights(M, cf, f, h, w)
            Mr = M[:, ::-1]
            Wb = edge_weights(np.where(Mr >= 0, Mr, -1), cf, f, h, w)
            per[f] = (M, Wf, Wb)
        pre.append(per)
    dist = np.full((nl, h * w), INF, dtype=np.int64)
    for (l, y, x) in sources:
        dist[l, y * w + x] = 0
    it = 0
    while True:
        it += 1
        old = dist.copy()
        for l in range(nl):
            for f in fams:
                M, Wf, Wb = pre[l][f]
                dist[l] = sweep_family(dist[l], cost[l].ravel(), M, Wf, Wb)
        for l in range(nl - 1):  # via relaxation between adjacent layers
            ok = (cost[l].ravel() > 0) & (cost[l + 1].ravel() > 0)
            a, b = dist[l], dist[l + 1]
            nb = np.where(ok & (a < INF), a + via_cost, INF)
            na = np.where(ok & (b < INF), b + via_cost, INF)
            dist[l + 1] = np.minimum(b, nb)
            dist[l] = np.minimum(a, na)
        if np.array_equal(dist, old):
            return dist.reshape(nl, h, w), it

# ---------------------------------------------------------------- Dijkstra reference
def dijkstra(cost, sources, via_cost):
    nl, h, w = cost.shape
    dist = np.full((nl, h, w), INF, dtype=np.int64)
    pq = []
    for s in sources:
        dist[s] = 0
        heapq.heappush(pq, (0, s))
    moves = [(0, 1, ORTHO), (0, -1, ORTHO), (1, 0, ORTHO), (-1, 0, ORTHO),
             (1, 1, DIAG), (1, -1, DIAG), (-1, 1, DIAG), (-1, -1, DIAG)]
    while pq:
        d, (l, y, x) = heapq.heappop(pq)
        if d > dist[l, y, x]:
            continue
        for dy, dx, step in moves:
            ny, nx = y + dy, x + dx
            if not (0 <= ny < h and 0 <= nx < w) or cost[l, ny, nx] == 0:
                continue
            if dy and dx and (cost[l, y, nx] == 0 or cost[l, ny, x] == 0):
                continue
            nd = d + int(cost[l, ny, nx]) * step
            if nd < dist[l, ny, nx]:
                dist[l, ny, nx] = nd
                heapq.heappush(pq, (nd, (l, ny, nx)))
        for nlay in (l - 1, l + 1):
            if 0 <= nlay < nl and cost[nlay, y, x] > 0:
                nd = d + via_cost
                if nd < dist[nlay, y, x]:
                    dist[nlay, y, x] = nd
                    heapq.heappush(pq, (nd, (nlay, y, x)))
    return dist

if __name__ == "__main__":
    rng = np.random.default_rng(0)
    worst_iters, n = 0, 300
    for t in range(n):
        nl = int(rng.integers(1, 4)); h = int(rng.integers(3, 25)); w = int(rng.integers(3, 25))
        cost = rng.integers(1, 6, size=(nl, h, w)).astype(np.int64)
        cost[rng.random((nl, h, w)) < rng.uniform(0, 0.45)] = 0          # obstacles
        free = np.argwhere(cost > 0)
        if len(free) == 0:
            continue
        srcs = [tuple(free[i]) for i in rng.choice(len(free), size=min(3, len(free)), replace=False)]
        via = int(rng.integers(500, 20000))
        a, it = sweep_shortest_paths(cost, srcs, via)
        b = dijkstra(cost, srcs, via)
        assert np.array_equal(a, b), f"mismatch on case {t}"
        worst_iters = max(worst_iters, it)
    print(f"OK: {n} random multi-layer 8-neighbour cases match Dijkstra exactly; "
          f"max sweep rounds = {worst_iters}")
