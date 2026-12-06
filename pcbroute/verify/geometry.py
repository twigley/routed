"""Routed-board geometry checks beyond DRC: acute corners, Y joins, per-net slack (copper length / spanning tree)."""
import itertools
import math
import statistics
from pathlib import Path

TOL = 0.01  # mm, points closer than this are the same point


def key(p):
    return (round(p[0] / TOL), round(p[1] / TOL))


def ang(u, v):  # angle between two directions, degrees
    a = math.hypot(*u) * math.hypot(*v)
    return 180.0 if a == 0 else math.degrees(math.acos(max(-1, min(1, (u[0] * v[0] + u[1] * v[1]) / a))))


def merge(segs):
    """segs: [(p, q)] one net, one layer. Join collinear runs that meet at a degree-2 point."""
    segs = [list(s) for s in segs]
    again = True
    while again:
        again = False
        ends = {}
        for i, s in enumerate(segs):
            for j in (0, 1):
                ends.setdefault(key(s[j]), []).append((i, j))
        for lst in ends.values():
            if len(lst) != 2 or lst[0][0] == lst[1][0]:
                continue
            (i, a), (j, b) = lst
            si, sj = segs[i], segs[j]
            u = (si[1 - a][0] - si[a][0], si[1 - a][1] - si[a][1])
            v = (sj[1 - b][0] - sj[b][0], sj[1 - b][1] - sj[b][1])
            if ang(u, v) > 179.0:  # straight on
                segs[i] = [si[1 - a], sj[1 - b]]
                segs.pop(j)
                again = True
                break
    return [tuple(map(tuple, s)) for s in segs]


def corners(segs, minlen=0.1):
    """-> (acute corners, Y joins) for the segments of one net on one layer."""
    segs = [s for s in merge(segs) if math.dist(*s) >= minlen]
    ends = {}
    for p, q in segs:
        ends.setdefault(key(p), []).append((p, q))
        ends.setdefault(key(q), []).append((q, p))
    acute = y = 0
    for k, lst in ends.items():
        pt = lst[0][0]
        dirs = [(o[0] - pt[0], o[1] - pt[1]) for _, o in lst]
        # a segment passing through this point (a T / Y landing on a middle) adds both halves
        for p, q in segs:
            if key(p) != k and key(q) != k and _on(pt, p, q):
                dirs += [(p[0] - pt[0], p[1] - pt[1]), (q[0] - pt[0], q[1] - pt[1])]
        if len(dirs) == 2 and ang(*dirs) < 89.0:
            acute += 1
        elif len(dirs) >= 3 and any(ang(a, b) < 89.0 for a, b in itertools.combinations(dirs, 2)):
            y += 1
    return acute, y


def _on(pt, p, q):
    d = math.dist(p, q)
    if d == 0:
        return False
    t = ((pt[0] - p[0]) * (q[0] - p[0]) + (pt[1] - p[1]) * (q[1] - p[1])) / d**2
    return 0 < t < 1 and math.dist(pt, (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))) < TOL


def emst(pts):
    """Euclidean minimum spanning tree length (Prim)."""
    if len(pts) < 2:
        return 0.0
    inn, tot = {0}, 0.0
    d = [math.dist(pts[0], p) for p in pts]
    for _ in range(len(pts) - 1):
        j = min((i for i in range(len(pts)) if i not in inn), key=lambda i: d[i])
        tot += d[j]
        inn.add(j)
        d = [min(d[i], math.dist(pts[j], pts[i])) for i in range(len(pts))]
    return tot


def arc_pts(s, m, e):
    """Circle through three points as a polyline with chords of <= ~5 degrees."""
    ax, ay = s
    bx, by = m
    cx, cy = e
    D = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(D) < 1e-12:
        return [s, e]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / D
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / D
    a0, a1, a2 = (math.atan2(p[1] - uy, p[0] - ux) for p in (s, m, e))
    two = 2 * math.pi
    ccw = ((a1 - a0) % two) < ((a2 - a0) % two)
    sweep = (a2 - a0) % two if ccw else -((a0 - a2) % two)
    r = math.dist((ux, uy), s)
    n = max(2, int(abs(sweep) / math.radians(5)) + 1)
    return [(ux + r * math.cos(a0 + sweep * i / n), uy + r * math.sin(a0 + sweep * i / n)) for i in range(n + 1)]


def read_copper(path):
    from ..io import sexpr
    root = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    pt = lambda n, k: (float(n.child(k)[1]), float(n.child(k)[2]))  # noqa: E731
    out = {}  # (net, layer) -> segments
    for s in root.children("segment") + root.children("arc"):
        n = s.child("net")
        net = codes.get(n[1], sexpr.unquote(n[1])) if n is not None and len(n) > 1 else ""
        lay = sexpr.unquote(s.child("layer")[1])
        q = [pt(s, "start"), pt(s, "end")] if s.head == "segment" else arc_pts(pt(s, "start"), pt(s, "mid"), pt(s, "end"))
        out.setdefault((net, lay), []).extend(zip(q, q[1:]))
    return out


def geometry(path) -> dict:
    """Geometry metrics of a .kicad_pcb. sharp_per_100mm = (acute corners + Y joins) per 100 mm of copper."""
    from ..router import board as bmod
    cu = read_copper(path)
    acute = y = 0
    for segs in cu.values():
        a, b = corners(segs)
        acute += a
        y += b
    b = bmod.load(Path(path))
    pour = {z[0] for z in b.zones}
    length = {}
    for (net, _), segs in cu.items():
        length[net] = length.get(net, 0.0) + sum(math.dist(*s) for s in segs)
    bynet = {}
    for p in b.pads:
        if p.net and not p.npth:
            bynet.setdefault(p.net, []).append((p.x, p.y))
    sl = {}
    for net, pts in bynet.items():
        if net in pour or len(pts) < 2 or net not in length:
            continue
        t = emst(pts)
        if t > 0:
            sl[net] = length[net] / t
    v = sorted(sl.values())
    worst = sorted(sl.items(), key=lambda kv: -kv[1])[:5]
    total = sum(length.values())
    return {"acute_corners": acute, "y_joins": y, "sharp_per_100mm": round(100 * (acute + y) / total, 2) if total else 0.0,
            "segments": sum(len(s) for s in cu.values()), "slack_median": round(statistics.median(v), 2) if v else None,
            "slack_worst5": [(n, round(x, 2)) for n, x in worst], "slack_nets": len(v)}
