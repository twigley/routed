"""frames3d.py <record dir> <out dir> [--fps 15] [--only N,N]: write one real KiCad board per animation frame
(placement: the placed board with the tool's parts moved to each snapshot, starting in a parts bin right of the
board; routing: the placed board plus that round's tracks; end: the routed board) and a captions.json."""
import argparse
import glob
import json
import math
from pathlib import Path

from copperway.io import sexpr
from copperway.place.run import edge_loops

ap = argparse.ArgumentParser()
ap.add_argument("rec", type=Path)
ap.add_argument("out", type=Path)
ap.add_argument("--only", default="")
a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
P = json.loads((a.rec / "place.json").read_text())
R = json.loads((a.rec / "route.json").read_text())
rep = json.loads((a.rec / "routed" / "report.json").read_text())
pinned = set(P["pinned"])
pdir = next(a.rec.glob("*/placement.json")).parent  # the placed board sits next to its placement record
placed = [f for f in glob.glob(str(pdir / "*.kicad_pcb")) if "frame" not in Path(f).name][0]
routed = glob.glob(str(a.rec / "routed" / "*.kicad_pcb"))[0]
root = sexpr.parse(Path(placed).read_text())
for z in root.children("zone"):  # the pour was filled round the final spots: show it unfilled while parts move
    for fp in z.children("filled_polygon"):
        z.remove(fp)
fps = {}
for f in root.children("footprint"):
    ref = next((sexpr.unquote(p[2]) for p in f.children("property") if sexpr.unquote(p[1]) == "Reference"), "")
    fps[ref] = f
outline = [p for lp in edge_loops(root) for p in lp]
X0, X1 = min(p[0] for p in outline), max(p[0] for p in outline)
Y0, Y1 = min(p[1] for p in outline), max(p[1] for p in outline)

# parts bin: the tool's parts in a grid right of the board, in their final orientation
free = [r for r in P["final"] if r not in pinned and r in fps and r in P["parts"]]
cols = max(1, round(math.sqrt(len(free) * 0.5)))
step = 5.0
bin_xy = {r: (X1 + 10 + (k % cols) * step, Y0 + 5 + (k // cols) * step) for k, r in enumerate(free)}


def pose_map(xy):
    return {r: (v[0], v[1]) for r, v in xy.items() if r in free}


def ease(t):
    return t * t * (3 - 2 * t)


def lerp(p, q, t):
    return {r: (p[r][0] + (q.get(r, p[r])[0] - p[r][0]) * ease(t), p[r][1] + (q.get(r, p[r])[1] - p[r][1]) * ease(t)) for r in p}


label = {"solve": "Placing: parts pulled toward what they connect to",
         "legalize": "Placing: snapped to legal, non-overlapping spots",
         "refine": "Placing: each part nudged to its best spot", "tidy": "Placing: small parts lined up in rows"}
keys = [("Your floorplan: connectors, ICs, LEDs and logos placed by you", dict(bin_xy), 30)]
solve = [f for f in P["frames"] if f["stage"] == "solve"]
keep = solve[:: max(1, len(solve) // 30)]
for f in P["frames"]:
    if f["stage"] == "solve" and f not in keep:
        continue
    keys.append((label.get(f["stage"], f["stage"]), pose_map(f["xy"]), 0 if f["stage"] == "solve" else 8))
keys.append(("Placed: every part on the board", pose_map(P["final"]), 10))

frames = []  # (title, caption, kind, data)
frames += [("Step 1 of 2 - Placement", keys[0][0], "place", keys[0][1])] * keys[0][2]
for k in range(1, len(keys)):
    n = 20 if k == 1 else (2 if keys[k][2] == 0 else 6)
    for i in range(n):
        frames.append(("Step 1 of 2 - Placement", keys[k][0], "place", lerp(keys[k - 1][1], keys[k][1], (i + 1) / n)))
    frames += [("Step 1 of 2 - Placement", keys[k][0], "place", keys[k][1])] * keys[k][2]
ZOOM_PLACE, ZOOM_ROUTE = 0.7, 0.98
zooms = [ZOOM_PLACE] * len(frames)
for i in range(16):  # the bin is empty: close in on the board before routing
    frames.append(("Step 1 of 2 - Placement", keys[-1][0], "place", keys[-1][1]))
    zooms.append(ZOOM_PLACE + (ZOOM_ROUTE - ZOOM_PLACE) * ease((i + 1) / 16))
stats = rep.get("rounds") or []
show = list(range(min(20, len(R["rounds"])))) + list(range(20, len(R["rounds"]), 4))
for k in show:
    st = stats[k] if k < len(stats) else {}
    cap = f"Round {k + 1}: every connection gets a path; {st.get('conflicted', '?')} of {R['rounds'][k]['jobs']} still overlap another net and are re-routed"
    frames += [("Step 2 of 2 - Routing", cap, "route", k)] * (3 if k < 20 else 1)
k_drc = rep.get("kicad_drc") or {}
pj = json.loads(next(a.rec.glob("*/placement.json")).read_text())
done = (f"{k_drc.get('unconnected')} unconnected, {k_drc.get('errors')} DRC errors - 100 % routed   |   placed in "
        f"{pj.get('seconds')} s, routed in {rep.get('seconds')} s on one GPU")
frames += [("Finished board", done, "final", None)] * 45
zooms += [ZOOM_ROUTE] * (len(frames) - len(zooms))

final_xy = pose_map(P["final"])


def write(i, kind, data):
    dst = a.out / f"f{i:04d}.kicad_pcb"
    if kind == "final":
        dst.write_text(Path(routed).read_text())
        return dst
    xy = data if kind == "place" else final_xy
    for r, (x, y) in xy.items():
        at = fps[r].child("at")
        at[1], at[2] = f"{x:.4f}", f"{y:.4f}"
    extra = []
    if kind == "route":
        for path in R["rounds"][data]["paths"]:
            for (l1, x1, y1), (l2, x2, y2) in zip(path, path[1:]):
                lay = "F.Cu" if min(l1, 1) == 0 else "B.Cu"
                if l1 == l2:
                    extra.append(f'(segment (start {x1} {y1}) (end {x2} {y2}) (width 0.2) (layer "{lay}") (net 0))')
                else:
                    extra.append(f'(via (at {x1} {y1}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 0))')
    text = sexpr.dumps(root)
    if extra:
        text = text[:text.rstrip().rfind(")")] + "\n".join(extra) + "\n)\n"
    dst.write_text(text)
    return dst


# overlays (board mm): airwires while placing, each round's tracks while routing, the final tracks at the end
from copperway.place.placer import local_to_board  # noqa: E402
pads = {}
for r, f in fps.items():
    for pd in f.children("pad"):
        n = pd.child("net")
        if n is not None and pd.child("at") is not None and sexpr.unquote(n[-1]):
            pads.setdefault(r, []).append((float(pd.child("at")[1]), float(pd.child("at")[2]), sexpr.unquote(n[-1])))
nets = {}
for r, ps in pads.items():
    for k, (_, _, n) in enumerate(ps):
        nets.setdefault(n, []).append((r, k))
big = {n for n, v in nets.items() if len(v) > 12}  # ground / supply: poured, no airwires


def airwires(xy):
    def world(r, k):
        at = fps[r].child("at")
        x, y = xy.get(r, (float(at[1]), float(at[2])))
        rot = float(at[3]) if len(at) > 3 else 0.0
        dx, dy = local_to_board(pads[r][k][0], pads[r][k][1], rot, sexpr.unquote(fps[r].child("layer")[1]) == "B.Cu")
        return (round(x + dx, 3), round(y + dy, 3))
    segs = []
    for n, m in nets.items():
        if n in big or len(m) < 2:
            continue
        pts = [world(r, k) for r, k in m]
        done_ = [pts[0]]
        for q in pts[1:]:
            p_ = min(done_, key=lambda d: (d[0] - q[0]) ** 2 + (d[1] - q[1]) ** 2)
            segs.append([p_, q])
            done_.append(q)
    return segs


def tracks_of_round(k):
    segs = []
    for path in R["rounds"][k]["paths"]:
        for (l1, x1, y1), (l2, x2, y2) in zip(path, path[1:]):
            if l1 == l2:
                segs.append([min(l1, 1), x1, y1, x2, y2])
    return segs


final_tracks = []
for s_ in sexpr.parse(Path(routed).read_text()).children("segment"):
    final_tracks.append([0 if sexpr.unquote(s_.child("layer")[1]) == "F.Cu" else 1, float(s_.child("start")[1]),
                         float(s_.child("start")[2]), float(s_.child("end")[1]), float(s_.child("end")[2])])
overlays = {}
only = {int(x) for x in a.only.split(",") if x}
uniq = {}  # identical consecutive frames share one board / render
caps = []
for i, (t, c, kind, data) in enumerate(frames):
    key = (kind, json.dumps(data, sort_keys=True) if kind == "place" else data)
    if key not in uniq and (not only or i in only):
        uniq[key] = write(len(uniq), kind, data).name
    ok = f"{kind}:{key[1] if kind != 'place' else uniq.get(key)}"
    if ok not in overlays:
        overlays[ok] = ({"air": airwires(data)} if kind == "place" else {"tracks": tracks_of_round(data)} if kind == "route"
                        else {"tracks": final_tracks})
    caps.append({"title": t, "caption": c, "board": uniq.get(key), "zoom": round(zooms[i], 3), "overlay": ok, "kind": kind})
(a.out / "captions.json").write_text(json.dumps(caps))
(a.out / "overlays.json").write_text(json.dumps({"centre": [(X0 + X1) / 2, (Y0 + Y1) / 2], "board_w": X1 - X0,
                                                 "overlays": overlays}))
print("frames", len(frames), "boards", len(uniq))
