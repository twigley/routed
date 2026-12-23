"""Our own common count on a filled board, with KiCad's Python (pcbnew) only as the reader. count.py BOARD INPUT -> one JSON line.
Pads, tracks, vias and each island of a pour are nodes. Two nodes of a net join when their copper touches on a layer."""
import sys, json, math
import pcbnew
from collections import Counter, defaultdict
def load(p): return pcbnew.LoadBoard(p)
b, inp = load(sys.argv[1]), load(sys.argv[2])
mm = pcbnew.ToMM
cu = [l for l in b.GetEnabledLayers().Seq() if pcbnew.IsCopperLayer(l)]
nets = defaultdict(lambda: {"pads": [], "wires": [], "isl": []})
for p in b.GetPads():
    if p.GetNetCode() > 0 and p.IsOnCopperLayer() and p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH: nets[p.GetNetname()]["pads"].append(p)
tracks = list(b.GetTracks())
for t in tracks: nets[t.GetNetname()]["wires"].append(t)
for z in b.Zones():
    if z.GetIsRuleArea() or z.GetNetCode() <= 0: continue
    for l in cu:
        if not z.IsOnLayer(l): continue
        ps = z.GetFilledPolysList(l)
        for i in range(ps.OutlineCount()):
            q = pcbnew.SHAPE_POLY_SET(); q.AddOutline(ps.Outline(i)); nets[z.GetNetname()]["isl"].append((l, q, q.BBox()))
need = opened = whole = multi = 0; open_nets = []
for name, n in nets.items():
    if len(n["pads"]) < 2: continue
    multi += 1; need += len(n["pads"]) - 1
    items = n["pads"] + n["wires"]; N = len(items); par = list(range(N + len(n["isl"])))
    def find(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    boxes = [i.GetBoundingBox() for i in items]
    for l in cu:
        on = [k for k in range(N) if items[k].IsOnLayer(l)]
        shp = {k: items[k].GetEffectiveShape(l) for k in on}
        on.sort(key=lambda k: boxes[k].GetLeft())
        live = []
        for k in on:
            live = [j for j in live if boxes[j].GetRight() >= boxes[k].GetLeft()]
            for j in live:
                if find(j) != find(k) and boxes[j].Intersects(boxes[k]) and shp[j].Collide(shp[k], 1000): par[find(j)] = find(k)
            live.append(k)
        for m, (zl, q, bb) in enumerate(n["isl"]):
            if zl != l: continue
            for k in on:
                if find(k) != find(N + m) and bb.Intersects(boxes[k]) and q.Collide(shp[k], 1000): par[find(k)] = find(N + m)
    for m, (zl, q, bb) in enumerate(n["isl"]):   # two pours of one net that touch
        for o in range(m):
            z2, q2, b2 = n["isl"][o]
            if z2 == zl and find(N + m) != find(N + o) and bb.Intersects(b2) and q.Collide(q2, 1000): par[find(N + o)] = find(N + m)
    g = len({find(k) for k in range(len(n["pads"]))})
    opened += g - 1; whole += g == 1
    if g > 1:
        by = defaultdict(list)
        for k, p in enumerate(n["pads"]): by[find(k)].append(p.GetParentFootprint().GetReference() + "." + p.GetNumber())
        open_nets.append([name, g - 1, [v[:3] for v in sorted(by.values(), key=len)[:4]]])
vias = [t for t in tracks if t.Type() == pcbnew.PCB_VIA_T]; wires = [t for t in tracks if t.Type() != pcbnew.PCB_VIA_T]
pos = {f.m_Uuid.AsString(): f for f in inp.GetFootprints()}
moved = [f.GetReference() for f in b.GetFootprints() if (o := pos.get(f.m_Uuid.AsString())) is None or
         math.hypot(mm(o.GetPosition().x - f.GetPosition().x), mm(o.GetPosition().y - f.GetPosition().y)) > .001 or abs(o.GetOrientationDegrees() - f.GetOrientationDegrees()) > .01]
print("COUNT " + json.dumps(dict(nets=multi, nets_whole=whole, connections=need, open=opened, kicad_ratsnest=b.GetConnectivity().GetUnconnectedCount(False), open_nets=sorted(open_nets, key=lambda x: -x[1])[:40],
  vias=len(vias), segments=len(wires), length_mm=round(sum(mm(t.GetLength()) for t in wires), 1), min_track=min((mm(t.GetWidth()) for t in wires), default=None),
  tracks_by_width=Counter(str(round(mm(t.GetWidth()), 3)) for t in wires).most_common(8), min_via=min((mm(v.GetWidth(pcbnew.F_Cu)) for v in vias), default=None),
  min_drill=min((mm(v.GetDrillValue()) for v in vias), default=None), footprints=len(list(b.GetFootprints())), moved=len(moved), moved_refs=moved[:30])))
