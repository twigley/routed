"""Route quality beyond DRC, read from any routed .kicad_pcb (ours, the designer's, FreeRouting's), so all three
are scored the same way. DRC says a board is legal; this says how well it is routed:

  pairs      differential pairs (by name): share of their length run side by side, and P / N length mismatch
  reference  share of signal track length with a pour on an adjacent copper layer (an unbroken return path),
             and the share of signal length run on plane layers
  power      power-net width against the designer's for the net (min(1, ours / theirs), length-weighted; needs
             the designer's widths); decoupling:
             copper path from each capacitor's supply pad to the nearest IC pin of that supply
  groups     numbered buses (D0, D1, ...): length skew
  shape      segments per 10 mm, short segments, corners sharper than 90 degrees

Pours count as copper: the board should be filled (our DRC step refills and saves it).
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MplPath
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from ..constraints.infer import _leaf, is_power
from ..io import sexpr
from . import board as bmod
from .grid import pad_dist

STEP = 0.25  # mm between samples along a track
PAIRS = [("_P", "_N"), ("+", "-"), ("DP", "DN"), ("DP", "DM")]
NOT_PAIR = re.compile(r"GND|BAT|VIN|VOUT|PWR|VBUS|VCC|VDD|MOT", re.I)
# `X+` / `X-` also names speakers, LEDs, heaters and charge-pump caps: a signal pair only by these names
SIGNAL_PM = re.compile(r"USB|ETH|LVDS|MIPI|CSI|DSI|HDMI|TMDS|PCIE|SATA|SFI|SGMII|MDI|CLK|DQS|AUX|PHY|OSC|XTAL|[TR]X|"
                       r"(?<![A-Z])(CK|CAN|DP|XU|PE[RT]|[TR]D)(?![A-Z])|TP(IN|OUT)|(?<![A-Z])[UH]?D\d*[_.]?[+-]$", re.I)
GND = re.compile(r"GND|VSS", re.I)


def _power(net: str) -> bool:
    return bool(is_power(_leaf(net)) or GND.search(_leaf(net)))


def _copper(path: Path, b: bmod.Board):
    """Tracks (x1, y1, x2, y2, width, layer index, net) - arcs as two chords -, vias (x, y, size, net), filled
    polygons {layer index: [(net, MplPath)]}."""
    root = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    li = {n: k for k, n in enumerate(b.copper)}
    xy = lambda n, k: (float(n.child(k)[1]), float(n.child(k)[2]))  # noqa: E731
    tracks = []
    for s in root.children("segment") + root.children("arc"):
        lay = sexpr.unquote(s.child("layer")[1])
        if lay not in li:
            continue
        pts = [xy(s, "start")] + ([xy(s, "mid")] if s.child("mid") is not None else []) + [xy(s, "end")]
        for a, e in zip(pts, pts[1:]):
            tracks.append((*a, *e, float(s.child("width")[1]), li[lay], bmod._net(s, codes)))
    vias = [(*xy(v, "at"), float(v.child("size")[1]), bmod._net(v, codes)) for v in root.children("via")]
    fills = defaultdict(list)
    for z in root.children("zone"):
        nn = z.child("net_name")
        net = sexpr.unquote(nn[1]) if nn is not None else bmod._net(z, codes)
        for f in z.children("filled_polygon"):
            lay = sexpr.unquote(f.child("layer")[1])
            pts = bmod._pts(f.child("pts"))
            if lay in li and len(pts) >= 3:
                fills[li[lay]].append((net, MplPath(np.array(pts))))
    return tracks, vias, fills


def _samples(tracks):
    """Points every ~STEP mm along each track: (x, y, length each stands for, track index)."""
    out = []
    for k, (x1, y1, x2, y2, *_rest) in enumerate(tracks):
        L = math.hypot(x2 - x1, y2 - y1)
        n = max(1, int(L / STEP))
        t = (np.arange(n) + 0.5) / n
        out.append(np.stack([x1 + t * (x2 - x1), y1 + t * (y2 - y1), np.full(n, L / n), np.full(n, k)], 1))
    return np.concatenate(out) if out else np.zeros((0, 4))


def _inside(path, P):
    """path.contains_points(P) (P: (n, 2)), asked only for the points inside the path's box: a pour is small beside
    the board, and the test costs time for each point and outline vertex."""
    out = np.zeros(len(P), bool)
    v = path.vertices
    if len(P) and len(v):
        lo, hi = v.min(0) - 1e-9, v.max(0) + 1e-9
        near = np.flatnonzero(np.all((P >= lo) & (P <= hi), 1))
        if len(near):
            out[near] = path.contains_points(P[near])
    return out


def _pt_seg(P, S):
    """Distance from points P (n, 2) to segments S (m, 4): (n, m)."""
    a, v = S[None, :, :2], (S[:, 2:4] - S[:, :2])[None]
    w = P[:, None, :] - a
    t = np.clip((w * v).sum(-1) / np.maximum((v * v).sum(-1), 1e-18), 0, 1)
    return np.hypot(*np.moveaxis(w - t[..., None] * v, -1, 0))


def _pairs(nets):
    s, out = set(nets), []
    for n in sorted(s):
        for p, q in PAIRS:
            if n.endswith(p) and (m := n[: -len(p)] + q) in s and not NOT_PAIR.search(_leaf(n)) \
                    and (p != "+" or SIGNAL_PM.search(_leaf(n))):
                out.append((n, m))
    return out


def pair_lengths(b, p: str, n: str, tracks, vias, series: bool = False) -> tuple[float, float]:
    """Each pair net's copper length between the two parts both connect (pad centre to pad centre, a part's pads on
    the net averaged; the longest such span where they share more parts): the length a signal travels, without the
    side branches (a second connector pin, a pull-up). Sharing fewer than two parts: each net's whole copper.
    series: two parts, one in each net (USB series resistors), count as one shared part. Only the check of the rules
    file asks for it: the length tuning does not (docs/design/PAIR_COUPLING.md)."""
    parts = [{x.fp for x in b.pads if x.net == net} for net in (p, n)]
    both = sorted(parts[0] & parts[1])
    own = [s - set(both) for s in parts]
    twin = {}  # the part of p's net -> the part in its place in n's net
    if series and len(both) == 1 and len(own[0]) == len(own[1]) == 1:
        twin = {(p, "series"): own[0].pop(), (n, "series"): own[1].pop()}
        both.append("series")
    pads = lambda net, f: [q for q, x in enumerate(b.pads) if x.net == net and x.fp == twin.get((net, f), f)]
    spans = []
    if len(both) >= 2:
        D = []
        for net in (p, n):
            g, ids = _net_graph(b, net, tracks, vias, {}, centre=True)
            d = {f: dijkstra(g, indices=[ids[("pad", q)] for q in pads(net, f)]) for f in both}
            D.append({(f, h): float(np.mean(d[f][:, [ids[("pad", q)] for q in pads(net, h)]]))
                      for i, f in enumerate(both) for h in both[i + 1:]})
        spans = [(D[0][k], D[1][k]) for k in D[0] if np.isfinite(D[0][k] + D[1][k])]
    whole = lambda net: sum(math.dist(t[:2], t[2:4]) for t in tracks if t[6] == net)
    return max(spans, key=sum) if spans else (whole(p), whole(n))


def score(path: Path, designer_width: dict | None = None) -> dict:
    b = bmod.load(Path(path))
    tracks, vias, fills = _copper(path, b)
    if not tracks:
        return {"tracks": 0}
    T = np.array([t[:6] for t in tracks], float)
    nets = np.array([t[6] for t in tracks], object)
    seglen = np.hypot(T[:, 2] - T[:, 0], T[:, 3] - T[:, 1])
    S = _samples(tracks)
    sk = S[:, 3].astype(int)
    out: dict = {"length_mm": round(float(seglen.sum()), 1), "vias": len(vias)}

    # pairs: a P sample is coupled if an N track on its layer is within a pair gap (edge to edge)
    cut = max(0.3, 2.5 * b.rules.clearance)
    rows = []
    for p, n in _pairs(b.nets):
        ip, iN = np.nonzero(nets == p)[0], np.nonzero(nets == n)[0]
        if not len(ip) or not len(iN):
            continue
        m = np.isin(sk, ip)
        Pp, k = S[m], sk[m]
        d = _pt_seg(Pp[:, :2], T[iN, :4]) - (T[k, 4][:, None] + T[iN, 4][None]) / 2
        d[T[k, 5][:, None] != T[iN, 5][None]] = np.inf
        near = max(cut, b.rules.pair_gap.get(p, 0.0) + 0.15)  # (a class may ask for a wide gap)
        lp, ln = pair_lengths(b, p, n, tracks, vias)
        rows.append((float((Pp[:, 2] * (d.min(1) <= near)).sum() / Pp[:, 2].sum()), abs(lp - ln)))
    if rows:
        out["pairs"] = {"n": len(rows), "coupled": round(float(np.mean([r[0] for r in rows])), 3),
                        "mismatch_mm": round(float(np.mean([r[1] for r in rows])), 2),
                        "worst_mismatch_mm": round(float(max(r[1] for r in rows)), 2)}

    # reference: signal samples with a pour (another net's) on an adjacent copper layer
    sig = np.array([not _power(n) for n in nets])
    planes = {b.copper.index(l) for v in bmod.planes(b).values() for l, _, _ in v}
    ms = sig[sk]
    ref = np.zeros(len(S), bool)
    for lay in range(len(b.copper)):
        here = ms & (T[sk, 5] == lay)
        for adj in (lay - 1, lay + 1):
            for net, poly in fills.get(adj, []):
                q = here & ~ref
                if q.any():
                    ref[q] = _inside(poly, S[q, :2]) & (nets[sk[q]] != net)
    w = S[:, 2]
    out["reference"] = {"covered": round(float((w * ref)[ms].sum() / max(w[ms].sum(), 1e-9)), 3),
                        "on_plane_layers": round(float(seglen[sig & np.isin(T[:, 5], list(planes))].sum() / max(seglen[sig].sum(), 1e-9)), 3)}

    # power: narrower than the designer ran it; decoupling paths
    pw = np.array([_power(n) for n in nets])
    if designer_width:  # our width over the designer's for that net, capped at 1, length-weighted over power copper
        ratio = np.array([min(1.0, t[4] / designer_width[t[6]]) if designer_width.get(t[6]) else 1.0 for t in tracks])
        out["power_width_ratio"] = round(float((seglen * ratio)[pw].sum() / max(seglen[pw].sum(), 1e-9)), 3)
    wmax = defaultdict(float)
    for t in tracks:
        wmax[t[6]] = max(wmax[t[6]], t[4])
    if pw.any():  # share of power copper pinched to under 0.6 x the width the same net runs elsewhere
        thin = np.array([t[4] < 0.6 * wmax[t[6]] for t in tracks])
        out["power_narrow_share"] = round(float(seglen[pw & thin].sum() / max(seglen[pw].sum(), 1e-9)), 3)
    out.update(_via_counts(b, T, nets, vias))
    dec = _decoupling(b, tracks, vias, fills)
    if dec:
        out["decoupling_mm"] = {"n": len(dec), "median": round(float(np.median(dec)), 2),
                                "over_10": int(sum(d > 10 for d in dec))}

    # buses: same name + index, at least 4 members, all routed
    per_net = defaultdict(float)
    for L, n in zip(seglen, nets):
        per_net[n] += L
    groups = defaultdict(list)
    for n in per_net:
        if (m := re.match(r"^(.*?\D)(\d+)$", n)) and not _power(n) and not n.startswith("Net-("):
            groups[m[1]].append(per_net[n])
    skews = [max(v) - min(v) for v in groups.values() if len(v) >= 4]
    if skews:
        out["bus_skew_mm"] = {"n": len(skews), "median": round(float(np.median(skews)), 2)}

    # shape: how many pieces, how many tiny, how many sharp corners
    ends = defaultdict(list)
    for k, t in enumerate(tracks):
        for (x, y), (ox, oy) in (((t[0], t[1]), (t[2], t[3])), ((t[2], t[3]), (t[0], t[1]))):
            ends[(round(x, 4), round(y, 4), t[5], t[6])].append((ox - x, oy - y))
    sharp = 0
    for v in ends.values():
        if len(v) == 2:
            (ax, ay), (bx, by) = v
            na, nb = math.hypot(ax, ay), math.hypot(bx, by)
            if na > 1e-9 and nb > 1e-9 and (ax * bx + ay * by) / (na * nb) > 1e-6:  # < 90 degrees between the arms
                sharp += 1
    total = float(seglen.sum())
    out["shape"] = {"segments_per_10mm": round(len(tracks) / max(total / 10, 1e-9), 2),
                    "short_share": round(float((seglen < 2 * T[:, 4]).mean()), 3),
                    "sharp_per_100mm": round(sharp / max(total / 100, 1e-9), 2)}
    return out


def _via_counts(b, T, nets, vias) -> dict:
    """vias_in_smd_pad: via centre inside an SMD pad of its net (solder wicks into it, unless it is a thermal pad);
    vias_without_track: no track of the net ends on the via (stitching / thermal / plane vias)."""
    smd = defaultdict(list)
    for p in b.pads:
        if not p.drill:
            smd[p.net].append(p)
    by_net = defaultdict(list)  # the vias of each net: all the tests of a net's pads and track ends in one go
    for x, y, size, net in vias:
        by_net[net].append((x, y, size))
    in_pad = lone = 0
    for net, vs in by_net.items():
        X, Y, size = np.array(vs, float).T
        hit = np.zeros(len(vs), bool)
        for p in smd.get(net, []):
            hit |= pad_dist(p, X, Y) <= 0
        in_pad += int(hit.sum())
        ends = T[nets == net][:, :4].reshape(-1, 2)
        for a in range(0, len(vs), 256):  # (in chunks: a plane net has many vias and track ends)
            d = np.hypot(ends[None, :, 0] - X[a:a + 256, None], ends[None, :, 1] - Y[a:a + 256, None])
            lone += int((~(d <= size[a:a + 256, None] / 2).any(1)).sum())
    return {"vias_in_smd_pad": int(in_pad), "vias_without_track": int(lone)}


def _decoupling(b, tracks, vias, fills, reach=15.0) -> list[float]:
    """Per decoupling capacitor (2 pads: a supply and ground): copper path length from its supply pad to the
    nearest IC pin (a footprint with 8+ pads) of that supply within `reach` mm; pours of the net conduct."""
    want = decoupling_pairs(b, reach)
    out = []
    for net in {b.pads[s].net for s, _ in want}:
        g, ids = _net_graph(b, net, tracks, vias, fills)
        for s, t in want:
            if b.pads[s].net == net and ("pad", s) in ids and ("pad", t) in ids:
                d = dijkstra(g, indices=ids[("pad", s)])[ids[("pad", t)]]
                if np.isfinite(d):
                    out.append(float(d))
    return out


def decoupling_pairs(b, reach=15.0) -> list[tuple[int, int]]:
    """(cap supply pad, IC pin pad) per decoupling capacitor: a 2-pad C* part between a supply and ground, and the
    nearest pin of an 8+ pad footprint on that supply within `reach` mm."""
    by_fp = defaultdict(list)
    for q, p in enumerate(b.pads):
        by_fp[p.fp].append(q)
    ics = {f for f, qs in by_fp.items() if len(qs) >= 8}
    want = []
    for f, qs in by_fp.items():
        if len(qs) != 2 or not b.pads[qs[0]].ref.upper().startswith("C"):
            continue
        a, c = (b.pads[q] for q in qs)
        for s, g in ((a, c), (c, a)):
            if s.net and GND.search(_leaf(g.net)) and not GND.search(_leaf(s.net)):
                pins = [q for q in range(len(b.pads)) if b.pads[q].net == s.net and b.pads[q].fp in ics]
                near = min(pins, key=lambda q: math.dist((s.x, s.y), (b.pads[q].x, b.pads[q].y)), default=None)
                if near is not None and math.dist((s.x, s.y), (b.pads[near].x, b.pads[near].y)) <= reach:
                    want.append((qs[0] if s is a else qs[1], near))
    return want


def _net_graph(b, net, tracks, vias, fills, centre: bool = False):
    """One net's copper as a graph: track ends, vias and pads; tracks by length, anything touching a pad or a
    via joins it at 0, a track end on another track splits it, items in one of the net's pours join by distance.
    centre: a pad instead joins every track over it by the way along the track to its centre (lengths, not reach)."""
    li = {n: k for k, n in enumerate(b.copper)}
    T = [t for t in tracks if t[6] == net]
    V = [v for v in vias if v[3] == net]
    P = [q for q, p in enumerate(b.pads) if p.net == net]
    ids: dict = {}
    pos, lay = [], []  # node position, layer (-1: all layers)

    def node(key, x, y, l):
        if key not in ids:
            ids[key] = len(pos)
            pos.append((x, y))
            lay.append(l)
        return ids[key]
    E, tn = [], []  # edges; each track's two end nodes
    for k, (x1, y1, x2, y2, w, l, _) in enumerate(T):
        a, e = node(("end", round(x1, 4), round(y1, 4), l), x1, y1, l), node(("end", round(x2, 4), round(y2, 4), l), x2, y2, l)
        tn.append((a, e))
        E.append((a, e, math.hypot(x2 - x1, y2 - y1)))
    for k, (x, y, size, _) in enumerate(V):
        node(("via", k), x, y, -1)
    for q in P:
        p = b.pads[q]
        node(("pad", q), p.x, p.y, -1 if p.drill else li.get(p.layers[0], -2) if p.layers else -2)
    X = np.array(pos)
    L = np.array(lay)
    ends = [(i, key) for key, i in ids.items() if key[0] == "end"]
    TA, TL = np.array([t[:4] for t in T], float).reshape(-1, 4), np.array([t[5] for t in T], int)
    for i, key in ends:  # a track end in a pad / via, or on another track
        x, y, l = pos[i][0], pos[i][1], key[3]
        for q in () if centre else P:
            p = b.pads[q]
            if (p.drill or b.copper[l] in p.layers) and float(pad_dist(p, np.array(x), np.array(y))) <= 0.05:
                E.append((i, ids[("pad", q)], 0.0))
        for k, (vx, vy, size, _) in enumerate(V):
            if math.hypot(vx - x, vy - y) <= size / 2:
                E.append((i, ids[("via", k)], 0.0))
        for k in np.nonzero((TL == l) & (_pt_seg(np.array([[x, y]]), TA)[0] < 1e-3))[0]:
            x1, y1, x2, y2 = TA[k]
            E.append((i, tn[k][0], math.hypot(x - x1, y - y1)))
            E.append((i, tn[k][1], math.hypot(x - x2, y - y2)))
    for q in P if centre else ():
        p = b.pads[q]
        for (x1, y1, x2, y2), l, (a, e) in zip(TA, TL, tn):
            if not (p.drill or b.copper[l] in p.layers):
                continue
            dx, dy = x2 - x1, y2 - y1
            t = min(1.0, max(0.0, ((p.x - x1) * dx + (p.y - y1) * dy) / max(dx * dx + dy * dy, 1e-18)))
            x, y = x1 + t * dx, y1 + t * dy
            if float(pad_dist(p, np.array(x), np.array(y))) <= 0.05:
                for i, end in ((a, (x1, y1)), (e, (x2, y2))):
                    E.append((i, ids[("pad", q)], math.dist(end, (x, y)) + math.dist((x, y), (p.x, p.y))))
    for l, polys in fills.items():  # the net's pours: nodes inside one join by straight distance (nearest few)
        on = np.nonzero((L == l) | (L == -1))[0]
        for n, poly in polys:
            if n != net or not len(on):
                continue
            inside = on[_inside(poly, X[on])]
            if len(inside) < 2:
                continue
            D = np.hypot(*(X[inside][:, None] - X[inside][None]).transpose(2, 0, 1))
            for r, i in enumerate(inside):
                for c in np.argsort(D[r])[1:9]:
                    E.append((i, inside[c], float(D[r, c])))
    best: dict = {}  # COO sums duplicate entries (a track's own ends lie "on" it): keep the shortest edge per pair
    for a, e, d in E:
        if a != e:
            k = (min(a, e), max(a, e))
            best[k] = min(d, best.get(k, d))
    if not best:
        return coo_matrix((len(pos), len(pos))).tocsr(), ids
    a, e, d = map(np.array, zip(*[(*k, v) for k, v in best.items()]))
    d = np.maximum(d, 1e-9)  # (0 means no edge in a sparse graph)
    g = coo_matrix((np.concatenate([d, d]), (np.concatenate([a, e]), np.concatenate([e, a]))), shape=(len(pos), len(pos)))
    return g.tocsr(), ids
