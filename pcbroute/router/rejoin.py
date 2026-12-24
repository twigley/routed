"""Join what KiCad finds open on the written board although the router has a path for it.

The router counts a connection as done when its path exists. On the written board KiCad can still find the net in
pieces: other tracks cut its pour into islands, a kept via that held it is gone, or a copper shape of the net has no
track to it. `jobs` reads the copper and the filled pours back, finds the pieces of each such net, and routes one more
track between them, around everything on the board. The caller keeps the tracks only if KiCad agrees."""
from __future__ import annotations

import math
import re
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from matplotlib.path import Path as MplPath
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree

from . import grid as gridmod
from .grid import FREE, pad_dist

MARGIN = 4.0  # mm around the nearest points of two pieces that the search may use at first
GROW = 2  # how often the search area grows when it holds no way


def _to_segments(P, S) -> np.ndarray:
    """(n, m) distances from the points P to the segments S (x1, y1, x2, y2)."""
    P, S = np.asarray(P, float).reshape(-1, 2), np.asarray(S, float).reshape(-1, 4)
    v = S[:, 2:] - S[:, :2]
    t = np.clip(((P[:, None] - S[None, :, :2]) * v).sum(-1) / np.maximum((v * v).sum(-1), 1e-18), 0, 1)
    return np.hypot(*np.moveaxis(P[:, None] - S[None, :, :2] - t[..., None] * v, -1, 0))


def pieces(b, net: str, tracks, vias, fills) -> list[dict]:
    """The separate copper pieces of a net: [{"pads": [index], "tracks": [...], "vias": [...], "fills": [(layer,
    path)], "shapes": [(layer, polygon)]}], the one with the most items first. A pour island that holds no pad, via,
    track or shape of the net is not a piece: KiCad does not count it."""
    li = {n: k for k, n in enumerate(b.copper)}
    P = [q for q, p in enumerate(b.pads) if p.net == net and p.layers]
    T = [t for t in tracks if t[6] == net]
    V = [v for v in vias if v[3] == net]
    F = [(l, path) for l, fs in fills.items() for n, path in fs if n == net]
    S = [(li[lay], MplPath(poly)) for lay, poly, _, nets in b.copper_shapes if nets == (net,) and len(poly) >= 3]
    at = np.cumsum([0, len(P), len(T), len(V), len(F), len(S)])
    parent = list(range(at[-1]))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(i, j):
        parent[root(i)] = root(j)

    ends = np.array([t[:4] for t in T], float).reshape(-1, 4)
    pts = np.concatenate([ends[:, :2], ends[:, 2:]])  # the start of each track, then the end of each
    tl = np.array([t[5] for t in T], int)
    tw = np.array([t[4] for t in T], float)
    vp = np.array([v[:2] for v in V], float).reshape(-1, 2)
    n = len(T)
    if n:
        d = _to_segments(pts, ends)
        for i, j in zip(*np.nonzero((d <= tw[None] / 2) & (np.tile(tl, 2)[:, None] == tl[None]))):
            join(at[1] + i % n, at[1] + j)
    for i, v in enumerate(V):
        if n:
            for j in np.nonzero((np.hypot(*(pts - vp[i]).T) <= v[2] / 2).reshape(2, -1).any(0)
                                | (_to_segments(vp[i:i + 1], ends)[0] <= tw / 2))[0]:
                join(at[2] + i, at[1] + j)
        for j in np.nonzero(np.hypot(*(vp - vp[i]).T) < 1e-3)[0]:
            join(at[2] + i, at[2] + j)
    for i, q in enumerate(P):
        p = b.pads[q]
        on = {li[x] for x in p.layers}
        if n:
            hit = (pad_dist(p, pts[:, 0], pts[:, 1]) <= 0).reshape(2, -1).any(0)
            for j in np.nonzero(hit & np.isin(tl, list(on)))[0]:
                join(at[0] + i, at[1] + j)
        if len(vp):
            for j in np.nonzero(pad_dist(p, vp[:, 0], vp[:, 1]) <= 0)[0]:
                join(at[0] + i, at[2] + j)
        for j, o in enumerate(P[:i]):  # pads drawn over each other (a tab in parts)
            if on & {li[x] for x in b.pads[o].layers} and (pad_dist(p, np.float64(b.pads[o].x), np.float64(b.pads[o].y)) <= 0
                                                           or pad_dist(b.pads[o], np.float64(p.x), np.float64(p.y)) <= 0):
                join(at[0] + i, at[0] + j)
    solid = [(at[3] + i, l, path, True) for i, (l, path) in enumerate(F)] + \
            [(at[4] + i, l, path, False) for i, (l, path) in enumerate(S)]
    for me, l, path, pour in solid:
        if n:
            mid = (ends[:, :2] + ends[:, 2:]) / 2
            inside = path.contains_points(np.concatenate([pts, mid])).reshape(3, -1).any(0)
            for j in np.nonzero(inside & (tl == l))[0]:
                join(me, at[1] + j)
        if len(vp):
            for j in np.nonzero(path.contains_points(vp))[0]:
                join(me, at[2] + j)
        for i, q in enumerate(P):  # (a solid pad lies in the pour; the spokes of a thermal one end on it)
            p = b.pads[q]
            if b.copper[l] in p.layers and (path.contains_point((p.x, p.y)) or pad_dist(p, *path.vertices.T).min() <= 0):
                join(me, at[0] + i)
    out: dict = {}
    for i in range(at[-1]):
        c = out.setdefault(root(i), {"pads": [], "tracks": [], "vias": [], "fills": [], "shapes": []})
        kind = int(np.searchsorted(at, i, "right")) - 1
        c[("pads", "tracks", "vias", "fills", "shapes")[kind]].append((P, T, V, F, S)[kind][i - at[kind]])
    held = [c for c in out.values() if c["pads"] or c["tracks"] or c["vias"] or c["shapes"]]
    return sorted(held, key=lambda c: -sum(map(len, c.values())))


def _inside(g, path) -> tuple:
    """The grid cells inside a polygon: (first row, first column, mask of its box). Drawn, not tested point by point: a
    ground pour has thousands of corners and covers a million cells."""
    ij = (path.vertices - (g.x0, g.y0)) / g.pitch  # (column, row)
    lo = np.maximum(np.floor(ij.min(0)).astype(int) - 1, 0)
    size = np.maximum(np.minimum(np.ceil(ij.max(0)).astype(int) + 2, (g.W, g.H)) - lo, 1)
    im = Image.new("1", tuple(int(x) for x in size))
    ImageDraw.Draw(im).polygon([tuple(p) for p in (ij - lo)], fill=1)
    return int(lo[1]), int(lo[0]), np.array(im)


def _cells(r, k: int, c: dict, cache: dict | None = None) -> np.ndarray:
    """The grid cells (layer, i, j) of a piece where a track of net k may start or end. cache: the pour cells found
    before, by the id of their outline."""
    g = r.g
    own = g.owner_n[g.net_cls[k]]
    out = [g.pad_cells[q] for q in c["pads"]]
    for x1, y1, x2, y2, _, l, _ in c["tracks"]:
        t = np.linspace(0, 1, int(math.dist((x1, y1), (x2, y2)) / g.pitch * 2) + 2)
        out.append(np.stack([np.full(len(t), l), np.rint((y1 + t * (y2 - y1) - g.y0) / g.pitch),
                             np.rint((x1 + t * (x2 - x1) - g.x0) / g.pitch)], 1))
    for x, y, _, _ in c["vias"]:
        i, j = g.cell(x, y)
        out.append(np.array([(l, i, j) for l in range(g.L)]))
    half = gridmod._disk_np(r.b.rules.track / 2 / g.pitch)
    for l, path in c["fills"] + c["shapes"]:  # half a track inside the copper, else anywhere on it
        found = None if cache is None else cache.get(id(path))
        if found is None:
            i0, j0, m = _inside(g, path)
            deep = ndimage.binary_erosion(m, half)
            ii, jj = np.nonzero(deep if deep.any() else m)
            found = np.stack([np.full(len(ii), l), ii + i0, jj + j0], 1)
            if cache is not None:
                cache[id(path)] = found
        out.append(found)
    a = np.concatenate([np.asarray(o).reshape(-1, 3) for o in out]).astype(np.int64)
    a = a[(a[:, 1] >= 0) & (a[:, 1] < g.H) & (a[:, 2] >= 0) & (a[:, 2] < g.W)]
    o = own[a[:, 0], a[:, 1], a[:, 2]].cpu().numpy()
    return np.unique(a[(o == FREE) | (o == k)], axis=0)


def jobs(r, board: Path, unconnected: list[dict], budget_s: float) -> list[dict]:
    """New connections of router r, routed and added to it, for the nets that KiCad lists in `unconnected` more often
    than the router itself has them open. `board` is the written board with its pours filled. The caller takes back
    what does not help (drop)."""
    from ..verify.opens import open_connections
    from .quality import _copper
    b, g, end = r.b, r.g, time.monotonic() + budget_s
    seen = Counter(row["net"] for row in open_connections(unconnected))
    left = Counter(b.nets[j["net"]] for j in r.jobs if j["path"] is None)
    nets = [n for n in sorted(seen, key=str) if n in g.net_id and seen[n] > left[n]]
    if not nets:
        return []
    copper = _copper(board, b)
    new = []
    gridmod.DEADLINE = end
    try:
        for net in nets:
            k = g.net_id[net]
            parts = [cells for c in pieces(b, net, *copper) if len(cells := _cells(r, k, c))]
            while len(parts) > 1 and time.monotonic() < end:
                src = parts.pop()  # the smallest piece, to the nearest cell of any other
                others = np.concatenate(parts)
                j = _route(r, k, src, others)
                if j is None:
                    continue
                new.append(j)
                last = j["path"][-1]
                for i, c in enumerate(parts):
                    if (c == last).all(1).any():
                        parts[i] = np.concatenate([c, src, j["path"]])
                        break
    finally:
        gridmod.DEADLINE = None
    return new


def pocket_vias(r, board: Path, errors: list[dict], budget_s: float) -> list[dict]:
    """New connections of router r for the starved thermals in `errors` whose pad ends on a pocket of the pour: an
    island that holds no other pad, via or track. KiCad does not count spokes to such an island. Each one goes from the
    island to other copper of the net, most often as one via to the pour on another layer."""
    from .quality import _copper
    b, g, end = r.b, r.g, time.monotonic() + budget_s
    todo = starved(b, errors)
    if not todo:
        return []
    tracks, vias, fills = _copper(board, b)
    new, done, cache = [], set(), {}  # (done: islands that have theirs; two pads can stand on the same one)
    gridmod.DEADLINE = end
    try:
        for q, l in todo:
            p, k = b.pads[q], g.net_id.get(b.pads[q].net)
            if k is None or time.monotonic() > end:
                continue
            mine = [f for f in fills.get(l, []) if f[0] == p.net]
            for _, path in mine:
                if id(path) in done or pad_dist(p, *path.vertices.T).min() > 0:
                    continue  # no spoke of this pad ends on it
                inside = path.contains_points
                ends = [t for t in tracks if t[6] == p.net and t[5] == l and inside([t[:2], t[2:4]]).any()
                        and (pad_dist(p, np.array([t[0], t[2]]), np.array([t[1], t[3]])) > 0).any()]
                on = [v for v in vias if v[3] == p.net and inside([v[:2]])[0]]
                other = [o for o in b.pads if o is not p and o.net == p.net and b.copper[l] in o.layers
                         and (inside([(o.x, o.y)])[0] or pad_dist(o, *path.vertices.T).min() <= 0)]
                if ends or on or other:
                    continue
                here = {"pads": [], "tracks": [], "vias": [], "fills": [(l, path)], "shapes": []}
                rest = {"pads": [], "shapes": [], "tracks": [t for t in tracks if t[6] == p.net],
                        "vias": [v for v in vias if v[3] == p.net],
                        "fills": [(m, f) for m, fs in fills.items() for n, f in fs if n == p.net and f is not path]}
                src, dst = _cells(r, k, here, cache), _cells(r, k, rest, cache)
                far = lambda c: c[pad_dist(p, g.x0 + c[:, 2] * g.pitch, g.y0 + c[:, 1] * g.pitch) > 0]  # noqa: E731
                src, dst = far(src), far(dst)  # (a track to the pad itself adds no second item to the island)
                if not len(src) or not len(dst):
                    continue
                tht = g.tht
                try:  # a through-hole pad is a free way to the other side, but this one is what the island hangs on
                    g.tht = torch.where(tht == k, FREE, tht)
                    j = _route(r, k, src, dst)
                finally:
                    g.tht = tht
                if j is not None:
                    new.append(j)
                    done.add(id(path))
    finally:
        gridmod.DEADLINE = None
    return new


def starved(b, errors: list[dict]) -> list[tuple[int, int]]:
    """(pad index, layer index) of each starved thermal in `errors`."""
    out = []
    for v in errors:
        m = re.search(r"layer ([^;)]+)", v.get("description", "")) if v.get("type") == "starved_thermal" else None
        for i in v.get("items", []) if m else ():
            if i.get("description", "").startswith("Zone"):
                continue
            layer, at = b.copper_layer(m[1]), (i["pos"]["x"], i["pos"]["y"])
            q = next((q for q, p in enumerate(b.pads) if layer in p.layers and
                      math.dist((p.x + p.hole_off[0], p.y + p.hole_off[1]), at) < 0.01), None)
            if q is not None:
                out.append((q, b.copper.index(layer)))
    return out


def _route(r, k: int, src, dst) -> dict | None:
    """A legal track from the cells src to the cells dst around everything routed, as a new connection of r."""
    g = r.g
    d, at = cKDTree(dst[:, 1:]).query(src[:, 1:])
    a = int(np.argmin(d))
    box = np.stack([src[a, 1:], dst[at[a], 1:]])
    m = int(MARGIN / g.pitch)
    win = (max(0, int(box[:, 0].min()) - m), min(g.H, int(box[:, 0].max()) + m + 1),
           max(0, int(box[:, 1].min()) - m), min(g.W, int(box[:, 1].max()) + m + 1))
    pads = [q for q, p in enumerate(r.b.pads) if p.net == r.b.nets[k]]
    q = min(pads, key=lambda q: math.dist(g.cell(r.b.pads[q].x, r.b.pads[q].y), src[a, 1:]))
    j = {"net": k, "win": win, "pads": (q, q), "path": None, "rejoin": True}

    def attempt():
        i0, i1, j0, j1 = j["win"]
        near = lambda c: c[(c[:, 1] >= i0) & (c[:, 1] < i1) & (c[:, 2] >= j0) & (c[:, 2] < j1)]  # noqa: E731
        j["src"], j["dst"] = near(src), near(dst)
        r.route_batch([j], 1000.0, hard=True)
        return j["path"] is not None

    r.jobs.append(j)
    r.by_net.setdefault(k, []).append(j)
    while not (ok := attempt()) and r._grow(j, GROW):
        pass
    while not ok and r._loosen(j, 1):
        ok = attempt()
    if not ok:
        drop(r, [j])
        return None
    r._refresh({k})
    return j


def drop(r, new: list[dict]) -> None:
    """Take connections that `jobs` added out of the router again."""
    ids = {id(j) for j in new}
    r.jobs = [j for j in r.jobs if id(j) not in ids]
    for k in {j["net"] for j in new}:
        r.by_net[k] = [j for j in r.by_net[k] if id(j) not in ids]
    r._refresh({j["net"] for j in new})
    if r.small is not None:  # (items() had counted them: a smaller via under one of theirs has its own size again)
        r.b.rules.via_at = r.small.at(r)


def stitching(fits, kept) -> list:
    """The kept stitching vias once more past `fits` (route.stitching_that_fits) for the new tracks. A via that had
    already moved keeps its place in the input board at the end of its entry: `write` finds it by that."""
    came = {tuple(v[:2]): v[6] for v in kept if len(v) > 6}
    out = []
    for v in fits([v[:6] for v in kept]):
        old = v[6] if len(v) > 6 else v[:2]
        out.append((*v[:6], came[tuple(old)]) if tuple(old) in came else v)
    return out
