"""render.py <record dir> <out.mp4> [--gif out.gif]: the demo animation from record.py's place.json / route.json and
the routed board. Floorplan -> parts flow on and settle (solve, legalise, refine, tidy) -> routing rounds ->
the final routed board."""
import argparse
import glob
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import animation  # noqa: E402
from matplotlib.collections import LineCollection, PolyCollection  # noqa: E402

from copperway.io import sexpr  # noqa: E402
from copperway.place.placer import local_to_board  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("rec", type=Path)
ap.add_argument("out", type=Path)
ap.add_argument("--gif", type=Path)
ap.add_argument("--fps", type=int, default=30)
a = ap.parse_args()

BG, BOARD, EDGE = "#0d1117", "#0f2a1c", "#d8c27a"
FIXED, OURS, PAD = "#e0a030", "#2bb3a3", "#c9d1d9"
CU = {0: "#e05050", 1: "#4f7fe0"}  # F.Cu, B.Cu (KiCad-like)
P = json.loads((a.rec / "place.json").read_text())
R = json.loads((a.rec / "route.json").read_text())
parts, outline = P["parts"], P["outline"]
pinned = set(P["pinned"])
xs = [p[0] for lp in outline for p in lp]
ys = [p[1] for lp in outline for p in lp]
X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
W, H = X1 - X0, Y1 - Y0

# nets and pad positions (footprint frame) from the placed board
pdir = next(a.rec.glob("*/placement.json")).parent  # the placed board (not routed/), next to its placement record
placed = [f for f in glob.glob(str(pdir / "*.kicad_pcb")) if "frame" not in Path(f).name][0]
pads = {}  # ref -> [(local x, y, net)]
for f in sexpr.parse(Path(placed).read_text()).children("footprint"):
    ref = next((sexpr.unquote(p[2]) for p in f.children("property") if sexpr.unquote(p[1]) == "Reference"), "")
    for pd in f.children("pad"):
        n = pd.child("net")
        if n is not None and pd.child("at") is not None:
            pads.setdefault(ref, []).append((float(pd.child("at")[1]), float(pd.child("at")[2]), sexpr.unquote(n[-1])))
net_pads: dict = {}
for ref, ps in pads.items():
    for k, (_, _, n) in enumerate(ps):
        net_pads.setdefault(n, []).append((ref, k))
big = {n for n, v in net_pads.items() if len(v) > 12}  # ground / supply: left to the pour, no airwires

# the parts bin: tool-placed parts start in a grid right of the board
free = [r for r in parts if r not in pinned and r in P["final"]]
cols = max(1, int(math.ceil(math.sqrt(len(free) * 0.6))))
step = max(4.0, max(max(parts[r]["box"][2] - parts[r]["box"][0], parts[r]["box"][3] - parts[r]["box"][1]) for r in free) + 1.5)
bin_xy = {r: [X1 + 8 + (k % cols) * step, Y0 + 4 + (k // cols) * step, 0.0, False] for k, r in enumerate(free)}
BX1 = X1 + 8 + cols * step

# keyframes: (caption, {ref: [x, y, rot, bottom]}, hold frames)
start = {r: (P["final"][r] if r in pinned or r not in bin_xy else bin_xy[r]) for r in P["final"]}
keys = [("Your floorplan: connectors, ICs, LEDs and logos placed by the designer", start, 45)]
solve = [f for f in P["frames"] if f["stage"] == "solve"]
keep = solve[:: max(1, len(solve) // 40)]
label = {"solve": "Placing: parts pulled toward what they connect to", "macro_search": "Placing: big parts find their spot",
         "legalize": "Placing: snapped to legal, non-overlapping spots", "refine": "Placing: each part nudged to its best spot",
         "tidy": "Placing: small parts lined up in rows"}
for f in P["frames"]:
    if f["stage"] == "solve" and f not in keep:
        continue
    xy = {r: v for r, v in f["xy"].items()}
    for r in P["final"]:
        xy.setdefault(r, P["final"][r])
    keys.append((label.get(f["stage"], f["stage"]), xy, 1 if f["stage"] == "solve" else 12))
keys.append(("Placed: every part on the board", P["final"], 30))

fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=BG)
ax = fig.add_axes([0.02, 0.06, 0.96, 0.84], facecolor=BG)
ax.set_aspect("equal")
ax.axis("off")
pad = 3
ax.set_xlim(X0 - pad, max(BX1, X1) + pad)
ax.set_ylim(Y1 + pad, Y0 - pad)
title = fig.text(0.03, 0.94, "", color="white", fontsize=17, fontweight="bold", family="DejaVu Sans")
sub = fig.text(0.03, 0.905, "", color="#9aa4ae", fontsize=12, family="DejaVu Sans")
for lp in outline[:1]:
    ax.fill([p[0] for p in lp], [p[1] for p in lp], color=BOARD, zorder=0)
for lp in outline:
    ax.plot([p[0] for p in lp] + [lp[0][0]], [p[1] for p in lp] + [lp[0][1]], color=EDGE, lw=1.2, zorder=1)
bodies = PolyCollection([], zorder=2, linewidths=0.8)
padc = PolyCollection([], zorder=4, facecolors=PAD, linewidths=0)
air = LineCollection([], colors="#8ab4f8", linewidths=0.5, alpha=0.55, zorder=5)
tracks = {L: LineCollection([], colors=c, linewidths=1.4, zorder=3, capstyle="round", alpha=0.95) for L, c in CU.items()}
for c in (bodies, padc, air, *tracks.values()):
    ax.add_collection(c)
vias = ax.scatter([], [], s=7, c="#d0d0d0", zorder=4)
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
fig.legend(handles=[Patch(facecolor=FIXED + "55", edgecolor=FIXED, label="placed by you (connectors, ICs, LEDs, logos)"),
                    Patch(facecolor=OURS + "99", edgecolor=OURS, label="placed by copperway"),
                    Line2D([], [], color="#8ab4f8", lw=1, label="connections still to wire (airwires)"),
                    Line2D([], [], color=CU[0], lw=2, label="copper, top layer"),
                    Line2D([], [], color=CU[1], lw=2, label="copper, bottom layer")],
           loc="lower right", bbox_to_anchor=(0.985, 0.08), frameon=False, labelcolor="#c9d1d9", fontsize=11)


def world(ref, lx, ly, pose):
    dx, dy = local_to_board(lx, ly, pose[2], pose[3])
    return pose[0] + dx, pose[1] + dy


def draw_parts(xy):
    polys, cols_, edges, pp = [], [], [], []
    for ref, pose in xy.items():
        if ref not in parts:
            continue
        x0, y0, x1, y1 = parts[ref]["box"]
        polys.append([world(ref, u, v, pose) for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
        c = FIXED if ref in pinned else OURS
        cols_.append(c + ("30" if ref in pinned else "40" if pose[3] else "99"))
        edges.append(c)
        for px, py, _ in pads.get(ref, []):
            cx, cy = world(ref, px, py, pose)
            s = 0.35
            pp.append([(cx - s, cy - s), (cx + s, cy - s), (cx + s, cy + s), (cx - s, cy + s)])
    bodies.set_verts(polys)
    bodies.set_facecolors(cols_)
    bodies.set_edgecolors(edges)
    padc.set_verts(pp)
    segs = []
    for n, members in net_pads.items():
        if n in big or len(members) < 2 or not n:
            continue
        pts = [world(r, pads[r][k][0], pads[r][k][1], xy[r]) for r, k in members if r in xy]
        done = [pts[0]]  # a cheap spanning tree: each pad to the nearest already-joined pad
        for p in pts[1:]:
            q = min(done, key=lambda d: (d[0] - p[0]) ** 2 + (d[1] - p[1]) ** 2)
            segs.append([q, p])
            done.append(p)
    air.set_segments(segs)


def lerp(a_, b_, t):
    out = {}
    for r, pa in a_.items():
        pb = b_.get(r, pa)
        e = t * t * (3 - 2 * t)  # ease in / out
        out[r] = [pa[0] + (pb[0] - pa[0]) * e, pa[1] + (pb[1] - pa[1]) * e, pb[2] if t > 0.5 else pa[2], pb[3] if t > 0.5 else pa[3]]
    return out


frames = []  # each: callable drawing that frame
cap_place = "1  Placement"
frames += [("Step 1 of 2 - Placement", keys[0][0], keys[0][1])] * keys[0][2]
fly = 30  # bin -> first solve snapshot
for k in range(1, len(keys)):
    prev, cur = keys[k - 1][1], keys[k][1]
    n = fly if k == 1 else (3 if keys[k][2] == 1 else 14)
    for i in range(n):
        frames.append(("Step 1 of 2 - Placement", keys[k][0], lerp(prev, cur, (i + 1) / n)))
    frames += [("Step 1 of 2 - Placement", keys[k][0], cur)] * keys[k][2]

# routing
routed = glob.glob(str(a.rec / "routed" / "*.kicad_pcb"))[0]
rep = json.loads((a.rec / "routed" / "report.json").read_text())
unconn = (rep.get("kicad_drc") or {}).get("unconnected", rep.get("unrouted"))
errs = (rep.get("kicad_drc") or {}).get("errors")
final_tracks, final_vias = {0: [], 1: []}, []
for s_ in sexpr.parse(Path(routed).read_text()).children():
    if s_.head == "segment":
        L = 0 if sexpr.unquote(s_.child("layer")[1]) == "F.Cu" else 1
        final_tracks[L].append([(float(s_.child("start")[1]), float(s_.child("start")[2])),
                                (float(s_.child("end")[1]), float(s_.child("end")[2]))])
    elif s_.head == "via":
        final_vias.append((float(s_.child("at")[1]), float(s_.child("at")[2])))
rounds = R["rounds"]
stats = rep.get("rounds") or []
for k, rd in enumerate(rounds):
    segs = {0: [], 1: []}
    for path in rd["paths"]:
        for (l1, x1, y1), (l2, x2, y2) in zip(path, path[1:]):
            if l1 == l2:
                segs[min(l1, 1)].append([(x1, y1), (x2, y2)])
    st = stats[k] if k < len(stats) else {}
    sub_ = (f"Round {k + 1}: every connection gets a path; {st.get('conflicted', '?')} of {rd['jobs']} still overlap "
            f"another net and are re-routed")
    frames += [("Step 2 of 2 - Routing", sub_, P["final"], segs)] * (6 if k < 20 else 2)
done_msg = f"Routed: {unconn} unconnected" + (f", {errs} DRC errors" if errs is not None else "") + \
           (" - 100 % routed" if unconn == 0 else "")
pj = json.loads(next(a.rec.glob("*/placement.json")).read_text())
done_msg += f"   |   placed in {pj.get('seconds', '?')} s, routed in {rep.get('seconds', '?')} s on one GPU"
frames += [("Finished board", done_msg, P["final"], final_tracks, final_vias)] * 150


def show(i):
    f = frames[i]
    title.set_text(f[0])
    sub.set_text(f[1])
    draw_parts(f[2])
    segs = f[3] if len(f) > 3 else {0: [], 1: []}
    for L in (0, 1):
        tracks[L].set_segments(segs.get(L, []))
    air.set_visible(len(f) == 3)
    vias.set_offsets(f[4] if len(f) > 4 else [[math.nan, math.nan]])
    return []


anim = animation.FuncAnimation(fig, show, frames=len(frames), blit=False)
print("frames", len(frames), "seconds", round(len(frames) / a.fps, 1))
anim.save(str(a.out), writer=animation.FFMpegWriter(fps=a.fps, bitrate=4000))
if a.gif:
    fig.set_size_inches(9.6, 5.4)
    anim.save(str(a.gif), writer=animation.PillowWriter(fps=15))
print("wrote", a.out, a.gif or "")
