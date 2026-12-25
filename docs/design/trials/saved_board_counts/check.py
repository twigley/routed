"""Look at cases of vias.py on the written board file, without the router's maps.

    python docs/design/trials/saved_board_counts/check.py OUT CASES.json CONNECTION [LEVEL]

It reads pads, tracks and vias from OUT/*.kicad_pcb with its own small parser. For each point within 1 mm of a pad (every
0.05 mm) it lists the copper that stands too close to a via there. A point counts for a net if only that net's tracks and
vias are too close, and at least one of them is a via. It does not ask if a track reaches the point. Pads count as
rectangles, so it is a little strict at round corners.
"""
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

STEP = 0.05


def tree(text):
    """The S-expressions as nested lists."""
    stack = [[]]
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)', text):
        if m[2] == "(":
            stack.append([])
        elif m[2] == ")":
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(m[1] if m[1] is not None else m[3])
    return stack[0][0]


def get(node, name):
    return next((x for x in node if isinstance(x, list) and x and x[0] == name), None)


def copper(path):
    root = tree(path.read_text(encoding="utf-8"))
    names = {x[1]: x[2] for x in root if x[0] == "net" and len(x) > 2}
    net = lambda n: names.get(n[-1], n[-1]) if n else ""  # noqa: E731
    pads, tracks, vias = [], [], []
    for x in root:
        if x[0] == "segment":
            tracks.append((*map(float, get(x, "start")[1:3]), *map(float, get(x, "end")[1:3]), float(get(x, "width")[1]), get(x, "layer")[1], net(get(x, "net"))))
        elif x[0] == "via":
            vias.append((*map(float, get(x, "at")[1:3]), float(get(x, "size")[1]), float(get(x, "drill")[1]), net(get(x, "net"))))
        elif x[0] in ("footprint", "module"):
            fx, fy, *a = map(float, get(x, "at")[1:])
            t = math.radians(a[0] if a else 0)
            ref = next((p[2] for p in x if isinstance(p, list) and p[:2] in (["property", "Reference"], ["fp_text", "reference"])), "")
            for p in (p for p in x if isinstance(p, list) and p[0] == "pad"):
                lx, ly, *a = map(float, get(p, "at")[1:4])
                w, h = map(float, get(p, "size")[1:3])
                drill = [float(v) for v in (get(p, "drill") or [])[1:] if isinstance(v, str) and v != "oval"]
                pads.append((fx + lx * math.cos(t) + ly * math.sin(t), fy - lx * math.sin(t) + ly * math.cos(t), w, h,
                             math.radians(a[0] if a else 0), p[3], max(drill, default=0), net(get(p, "net")), f"{ref}.{p[1]}"))
    return pads, tracks, vias


def to_pad(p, X, Y):
    x, y, w, h, a, shape, *_ = p
    dx, dy = X - x, Y - y
    lx, ly = math.cos(a) * dx - math.sin(a) * dy, math.sin(a) * dx + math.cos(a) * dy
    r = min(w, h) / 2 if shape in ("circle", "oval") else 0
    return np.hypot(np.maximum(abs(lx) - w / 2 + r, 0), np.maximum(abs(ly) - h / 2 + r, 0)) - r


def to_line(t, X, Y):
    vx, vy = t[2] - t[0], t[3] - t[1]
    s = np.clip(((X - t[0]) * vx + (Y - t[1]) * vy) / max(vx * vx + vy * vy, 1e-12), 0, 1)
    return np.hypot(X - t[0] - s * vx, Y - t[1] - s * vy) - t[4] / 2


def slack(x, y, d, h, net, items, rule) -> tuple:
    """(room in mm, copper) of the copper of another net that is nearest to breaking a rule for a via of `net` at (x, y)."""
    pads, tracks, vias = items
    clr = lambda o: max(rule["clr"].get(net, 0), rule["clr"].get(o, 0))  # noqa: E731
    X, Y, out = np.array([x]), np.array([y]), [(9.0, "nothing")]
    for p in pads:
        if p[7] != net:
            out.append((float(to_pad(p, X, Y)[0]) - max(clr(p[7]) + d / 2, rule["hole"] + h / 2), f"pad {p[8]}"))
    for t in tracks:
        if t[-1] != net:
            out.append((float(to_line(t, X, Y)[0]) - max(clr(t[-1]) + d / 2, rule["hole"] + h / 2), f"track {t[-1]}"))
    for v in vias:
        if v[-1] != net:
            c = math.dist((x, y), v[:2])
            out.append((min(c - v[2] / 2 - d / 2 - clr(v[-1]), c - v[3] / 2 - h / 2 - rule["hole_to_hole"]), f"via {v[-1]}"))
    m = min(out)
    return round(m[0], 3), m[1]


def main():
    out, cases, n = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), int(sys.argv[3])
    level = sys.argv[4] if len(sys.argv) > 4 else "2"
    row = next(r for r in cases if r["board"] == out.name and r["connection"] == n)
    pads, tracks, vias = copper(next(out.glob("*.kicad_pcb")))
    net, (d, h), rule = row["net"], row["via"], row["rules"]
    clr = lambda o: max(rule["clr"].get(net, 0), rule["clr"].get(o, 0))  # noqa: E731
    print(f"{out.name} {n}: {net}, {row['why']}, via {d}/{h}, clearance {clr('')}")
    for want in row["levels"][level]:
        if want["pad"] not in row["blocked_ends"]:
            continue
        me = min((p for p in pads if p[8] == want["name"]), key=lambda p: math.dist(p[:2], want["xy"]), default=None)
        if me is None:
            print("  ", want["name"], "is not a pad")
            continue
        r = 1 + math.hypot(me[2], me[3]) / 2
        X, Y = np.meshgrid(np.arange(me[0] - r, me[0] + r, STEP), np.arange(me[1] - r, me[1] + r, STEP))
        keep = to_pad(me, X, Y) <= 1
        X, Y = X[keep], Y[keep]
        fixed, who = np.zeros(len(X), bool), [dict() for _ in X]
        for p in pads:
            if p[7] != net:
                fixed |= to_pad(p, X, Y) < max(clr(p[7]) + d / 2, rule["hole"] + h / 2)
            if p[6]:
                fixed |= np.hypot(X - p[0], Y - p[1]) < p[6] / 2 + h / 2 + rule["hole_to_hole"]
        for items, kind in ((tracks, "track"), (vias, "via")):
            for t in items:
                if t[-1] == net and kind == "track":
                    continue
                if t[-1] == net:
                    bad = np.hypot(X - t[0], Y - t[1]) < t[3] / 2 + h / 2 + rule["hole_to_hole"]
                elif kind == "track":
                    bad = to_line(t, X, Y) < max(clr(t[-1]) + d / 2, rule["hole"] + h / 2)
                else:
                    c = np.hypot(X - t[0], Y - t[1])
                    bad = (c < t[2] / 2 + d / 2 + clr(t[-1])) | (c < t[3] / 2 + h / 2 + rule["hole_to_hole"])
                for i in np.nonzero(bad)[0]:
                    who[i].setdefault(t[-1], set()).add(kind)
        left = [i for i in range(len(X)) if not fixed[i]]
        one = Counter(next(iter(who[i])) for i in left if len(who[i]) == 1 and "via" in next(iter(who[i].values())))
        print(f"   {want['name']} at ({me[0]:.3f}, {me[1]:.3f}): {len(left)} of {len(X)} points clear of pads, "
              f"{sum(not who[i] for i in left)} clear of all. Router: {want['fixed']} and {want['now']} places")
        print(f"      only one net in the way, with a via: {dict(one)}; with tracks only: "
              f"{dict(Counter(next(iter(who[i])) for i in left if len(who[i]) == 1 and next(iter(who[i].values())) == {'track'}))}")
        print(f"      nets in the way at the point with the fewest: {min((len(who[i]) for i in left), default=None)}; "
              f"router's list: {[(t['net'], t['vias'], t['place'], t['other_way'] and t['other_way']['new_vias']) for t in want.get('takers', [])]}")
        for t in want.get("takers", []):
            x, y = t["place"]
            i = int(np.hypot(X - x, Y - y).argmin())
            print(f"      at ({X[i]:.3f}, {Y[i]:.3f}), next to the place ({x}, {y}): pads {'too close' if fixed[i] else 'clear'}, {who[i]}")
            if t["other_way"]:
                old = min((v for v in vias if v[-1] == t["net"]), key=lambda v: math.dist(v[:2], t["vias"][0]))
                a = t["other_way"]["at"]
                for v in t["other_way"]["new_vias"]:
                    gap = math.dist(v, a) - old[2] / 2 - d / 2 - clr(t["net"])
                    print(f"      its new via at {tuple(v)}: {gap:.3f} mm to spare to the reserved place {tuple(a)}, "
                          f"nearest other copper {slack(*v, old[2], old[3], t['net'], (pads, tracks, vias), rule)}")


if __name__ == "__main__":
    main()
