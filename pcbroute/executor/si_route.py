"""SI-aware routing on top of PNS waypoints (§6.7). The engine binding exposes neither PNS's diff-pair router nor
its meander tuner, so:
  diff pairs  P routes first; N follows P's path offset by (width + gap) toward N's side -> coupled tracks
  length      shorter group members are re-routed through a perpendicular detour sized to the missing length,
              iterated a few times because PNS reshapes the detour (45-degree corners, walkaround)
"""
from __future__ import annotations

import math


def polyline(tracks, start: tuple[float, float]) -> list[tuple[float, float]]:
    """Order a net's segments into a path beginning nearest `start` (2-pin nets; branches are ignored)."""
    segs = [((t.x1_mm, t.y1_mm), (t.x2_mm, t.y2_mm)) for t in tracks]
    if not segs:
        return []
    key = lambda p: (round(p[0], 3), round(p[1], 3))  # noqa: E731
    adj: dict = {}
    for a, b in segs:
        adj.setdefault(key(a), []).append(b)
        adj.setdefault(key(b), []).append(a)
    cur = min((p for s in segs for p in s), key=lambda p: math.hypot(p[0] - start[0], p[1] - start[1]))
    path, seen = [cur], {key(cur)}
    while True:
        nxt = [p for p in adj.get(key(path[-1]), []) if key(p) not in seen]
        if not nxt:
            return path
        path.append(nxt[0])
        seen.add(key(nxt[0]))


def offset_polyline(path: list[tuple[float, float]], d: float) -> list[tuple[float, float]]:
    """Parallel polyline at signed distance d (left of travel direction for d > 0), mitered joints."""
    if len(path) < 2:
        return list(path)
    normals = []
    for (x1, y1), (x2, y2) in zip(path, path[1:]):
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        normals.append((-(y2 - y1) / L, (x2 - x1) / L))
    out = []
    for i, (x, y) in enumerate(path):
        if i == 0:
            nx, ny = normals[0]
            s = 1.0
        elif i == len(path) - 1:
            nx, ny = normals[-1]
            s = 1.0
        else:
            ax, ay = normals[i - 1]
            bx, by = normals[i]
            nx, ny = ax + bx, ay + by
            L = math.hypot(nx, ny) or 1.0
            nx, ny = nx / L, ny / L
            s = 1.0 / max(0.5, nx * ax + ny * ay)  # miter scale 1/cos(theta/2), capped
        out.append((x + d * s * nx, y + d * s * ny))
    return out


def side(path, point) -> float:
    """+1 if `point` is left of the path's first segment, else -1."""
    (x1, y1), (x2, y2) = path[0], path[1]
    return 1.0 if (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1) > 0 else -1.0


def follower_waypoints(p_tracks, p_start, n_start, n_end, pitch: float, layer: int) -> list[tuple[float, float, int]]:
    """Waypoints for N: its own pads at the ends, P's path offset by `pitch` in between."""
    path = polyline(p_tracks, p_start)
    if len(path) < 2:
        return []
    off = offset_polyline(path, side(path, n_start) * pitch)
    inner = off[1:-1] if len(off) > 2 else []
    # drop guide points that fall right next to the pads (escape is the router's job)
    inner = [p for p in inner if math.hypot(p[0] - n_start[0], p[1] - n_start[1]) > pitch * 2
             and math.hypot(p[0] - n_end[0], p[1] - n_end[1]) > pitch * 2]
    return [(n_start[0], n_start[1], layer)] + [(x, y, layer) for x, y in inner] + [(n_end[0], n_end[1], layer)]


def detour_waypoints(a, b, extra: float, sign: float, layer: int, amp: float = 1.0,
                     pitch: float = 1.5) -> list[tuple[float, float, int]]:
    """Meander between pads a and b on one side of the a->b line: m rectangular bumps of height A and width
    `pitch`, spaced `pitch` apart, centred on the run. Each bump adds 2A, so m = ceil(extra / 2amp) and
    A = extra / 2m. Returns [] if the run is too short for the bumps."""
    (ax, ay), (bx, by) = a, b
    L = math.hypot(bx - ax, by - ay)
    if L == 0 or extra <= 0:
        return []
    ux, uy = (bx - ax) / L, (by - ay) / L
    nx, ny = -uy * sign, ux * sign
    m = max(1, math.ceil(extra / (2 * amp)))
    A = extra / (2 * m)
    span = (2 * m - 1) * pitch
    margin = 2 * pitch
    if span > L - 2 * margin:
        return []
    s0 = (L - span) / 2
    pts = [(ax, ay)]
    for j in range(m):
        s1 = s0 + 2 * j * pitch
        for s_, h in ((s1, 0.0), (s1, A), (s1 + pitch, A), (s1 + pitch, 0.0)):
            pts.append((ax + ux * s_ + nx * h, ay + uy * s_ + ny * h))
    pts.append((bx, by))
    return [(x, y, layer) for x, y in pts]
