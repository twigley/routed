"""How did the designer connect the pads where our router finds no way?

    python docs/design/trials/designer_copper/study.py WORK/BOARD > cases.jsonl

No routing. WORK/BOARD is a folder that drc.py made. For each closed end of each `no_way` connection, one JSON line: the
designer's copper near the pad, what KiCad says about it, and which rules of our model refuse it. README.md has the terms.
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "escape"))
from static import load  # noqa: E402

from copperway.io import sexpr, teardrop  # noqa: E402
from copperway.router import board as bmod, route, why  # noqa: E402
from copperway.router.grid import Grid, margin, pad_dist  # noqa: E402

NEAR = 1.5  # mm beside the pad (or the end of our pocket) in which copper counts as its way out
STEP = 0.02


def closed_ends(r, x, j) -> list[tuple[int, dict]]:
    """[(pad, pocket)] of the ends of j that fixed obstacles close, or of both ends if each has its own open area."""
    out = []
    ok, p = x.way(j, 2, False)
    if ok:
        return out
    out.append((j["pads"][0 if p["end"] == "src" else 1], p))
    if not j.get("via_end"):
        i = {**j, "src": j["dst"], "dst": j["src"], "pads": j["pads"][::-1]}
        _, p2 = x.way(i, 2, False)
        q = i["pads"][0 if p2["end"] == "src" else 1]
        if q != out[0][0]:
            out.append((q, p2))
    return out


def fills(path: Path, b) -> dict[str, list]:
    """net -> [(layer, points)] of the pours as the file has them filled, and of the teardrops."""
    root, out = sexpr.parse(path.read_text(encoding="utf-8")), defaultdict(list)
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    for z in root.children("zone"):
        name = z.child("net_name")
        net = sexpr.unquote(name[1]) if name is not None else bmod._net(z, codes)
        kind = "teardrop" if teardrop.is_teardrop(z) else "pour"
        for f in z.children("filled_polygon"):
            lay = f.child("layer")
            lay = sexpr.unquote(lay[1]) if lay is not None else bmod._layers(z.child("layer") or z.child("layers"), b.copper)[0]
            out[net].append((lay, np.array(bmod._pts(f.child("pts"))), kind))
    return out


def line_points(pts):
    out = [np.array(pts[0], float)[None]]
    for a, c in zip(pts, pts[1:]):
        n = max(2, int(math.dist(a, c) / STEP) + 1)
        out.append(np.array(a) + np.linspace(0, 1, n)[:, None] * (np.array(c) - a))
    return np.concatenate(out)


def way_out(b, all_, poured, q) -> tuple[list, list]:
    """(tracks and vias of the pad's net that hang together with the pad within NEAR, the pours that touch the pad)."""
    p = b.pads[q]
    mine = [it for it in all_.kept if it.net == p.net and it.kind != "generated"]
    P = [line_points(it.pts) if it.kind == "track" else np.array(it.pts, float) for it in mine]
    d = [pad_dist(p, a[:, 0], a[:, 1]) for a in P]
    near = [i for i in range(len(mine)) if d[i].min() - mine[i].width / 2 <= NEAR]
    got = [i for i in near if d[i].min() <= mine[i].width / 2 + 1e-3 and set(mine[i].layers) & set(p.layers)]
    seen, todo = set(got), list(got)
    while todo:
        i = todo.pop()
        for o in near:
            if o in seen or not set(mine[i].layers) & set(mine[o].layers):
                continue
            A, C = P[i], P[o]
            reach = (mine[i].width + mine[o].width) / 2
            if np.hypot(A[:, None, 0] - C[None, :, 0], A[:, None, 1] - C[None, :, 1]).min() <= reach:
                seen.add(o)
                todo.append(o)
    from matplotlib.path import Path as MplPath
    a = np.linspace(-0.5, 0.5, 21)
    lx, ly = (v.ravel() for v in np.meshgrid(a * p.w, a * p.h))
    t = math.radians(p.angle)  # (as pad_dist: the pad's frame to the board's)
    X, Y = p.x + math.cos(t) * lx + math.sin(t) * ly, p.y - math.sin(t) * lx + math.cos(t) * ly
    on = pad_dist(p, X, Y) <= 0
    pours = []
    for lay, pts, kind in poured.get(p.net, []):
        if lay in p.layers and len(pts) > 2:
            share = MplPath(pts).contains_points(np.stack([X[on], Y[on]], 1)).mean()
            edge = pad_dist(p, *line_points([*pts, pts[0]]).T).min()  # (spokes and pours that touch the rim)
            if share > 0 or edge <= 0:
                pours.append(dict(layer=lay, kind=kind, share=round(float(share), 2)))
    return [(mine[i], P[i][d[i] <= NEAR], d[i][d[i] <= NEAR]) for i in sorted(seen, key=lambda i: d[i].min())], pours


class Ours:
    """Our rules, item by item, with exact distances: what refuses a piece of copper? As in Grid._raster."""

    def __init__(self, r, plain):
        self.r, self.b, self.g, self.R, self.plain = r, r.b, r.g, r.b.rules, plain  # plain: the rules without a fab

    def source(self, net, p, c, kind):
        """The rule that gives the clearance c between `net` and pad p for a track or a via."""
        R, smd = self.R, not p.drill
        of = R.clr_smd if smd else R.clr_pad
        if own := R.own(p, R.firm(net)):
            return f"own clearance of the pad or footprint {own:g}"
        if R.between(net, p.net, pad=True, smd=smd) >= c - 1e-9:
            return f"custom rule between two groups of nets {c:g}"
        if R.pair("pad", kind) >= c - 1e-9:
            return f"custom rule pad/{kind} {c:g}"
        plain = max((self.plain.clr_smd if smd else self.plain.clr_pad)(n) for n in (net, p.net))
        if plain < c - 1e-9:
            return f"fab or voltage guess {c:g} (project {plain:g})"
        who = net if of(net) >= of(p.net) else p.net
        base = "net class" if who in R.net_clr else "Default"
        return f"{base} clearance {c:g}"

    def pads(self, net, X, Y, layers, half, kind, drill=0.0):
        """[(what, source, gap, need)]: other nets' pads nearer than our rules allow to copper of half width `half`."""
        R, out = self.R, []
        for p in self.b.pads:
            if p.net == net and net or abs(p.x - X[0]) > 12 or abs(p.y - Y[0]) > 12:
                continue
            on = bool(set(layers) & set(p.layers)) or bool(p.drill)
            if on and p.layers:
                of = R.clr_pad if p.drill else R.clr_smd
                c = R.own(p, R.firm(net)) or max(of(net), of(p.net), R.pair("pad", kind), R.between(net, p.net, pad=True, smd=not p.drill))
                gap = float(pad_dist(p, X, Y).min()) - half
                if gap < c - 1e-6:
                    out.append((f"{p.ref}.{p.num} [{p.net}]", self.source(net, p, c, kind), gap, c))
                if kind == "via" and (g := float(pad_dist(p, X, Y).min()) - drill / 2) < R.hole_clearance - 1e-6:
                    out.append((f"{p.ref}.{p.num} [{p.net}]", f"via hole to copper {R.hole_clearance:g} (project {self.plain.hole_clearance:g})", g, R.hole_clearance))
            if p.drill:
                h = float(Grid.hole_dist(p, X, Y).min())
                c = max(R.hole_clearance, p.clearance, 0 if p.npth else R.pth_clearance)
                if h - half < c - 1e-6:
                    out.append((f"hole of {p.ref}.{p.num} [{p.net}]", f"hole clearance {c:g} (project {self.plain.hole_clearance:g})", h - half, c))
                if kind == "via" and h - drill / 2 < R.hole_to_hole - 1e-6:
                    out.append((f"hole of {p.ref}.{p.num}", f"hole to hole {R.hole_to_hole:g} (project {self.plain.hole_to_hole:g})", h - drill / 2, R.hole_to_hole))
        return out

    def rest(self, net, X, Y, layers, half, kind, drill=0.0):
        """The same for keep-outs, the board edge, drawn copper, mask openings, the design's vias in pads and kept copper."""
        R, b, out = self.R, self.b, []
        dist = lambda poly: np.where(bmod.MplPath(poly).contains_points(np.stack([X, Y], 1)), -1.0, why._line_dist([*poly, poly[0]], X, Y))  # noqa: E731
        for lays, no_t, no_v, poly in b.keepouts:
            if (no_t if kind == "track" else no_v) and set(lays) & set(layers) and len(poly) > 2 and (d := float(dist(poly).min())) < half:
                out.append(("keep-out", f"keep-out for {kind}s", d - half, 0.0))
        if b.edges:
            e = np.array(b.edges)
            d = min(float(why._line_dist([a[:2], a[2:]], X, Y).min()) for a in e)
            if d - half < R.edge - 1e-6:
                out.append(("board edge", f"board edge {R.edge:g} (project {self.plain.edge:g})", d - half, R.edge))
        for n, (lay, poly, sw, nets) in enumerate(b.copper_shapes):
            if lay in layers and len(poly) > 2 and why.gridmod.shape_net(b, n) != net:
                c = max(R.clr(net), R.clearance)
                d = float(dist(poly).min()) - sw / 2 - half
                if d < c - 1e-6:
                    out.append((f"drawn copper {','.join(nets)}", f"drawn copper {c:g}", d, c))
        for side, poly, sw, nets in b.mask_openings:
            lay = b.copper[0 if side == "F" else -1]
            if (lay in layers or kind == "via") and len(poly) > 2 and not (nets and net in nets):
                c = R.mask_exp + R.mask_web
                d = float(dist(poly).min()) - sw / 2 - half
                if d < c - 1e-6:
                    out.append((f"mask opening {side}", f"mask opening {c:g}", d, c))
        for x, y, size, hole, vnet, in_pad in b.kept_vias:
            if in_pad and vnet != net:
                c = max(R.clr(net), R.clr(vnet), R.between(net, vnet), R.pair("via", kind))
                d = float(np.hypot(X - x, Y - y).min()) - size / 2 - half
                if d < c - 1e-6:
                    out.append((f"via in a pad [{vnet}]", f"clearance to a kept via {c:g}", d, c))
        for it in b.kept:
            if it.net != net and it.kind != "generated" and set(it.layers) & set(layers):
                c = max(R.clr(net), R.clr(it.net), R.between(net, it.net), R.pair(it.kind, kind))
                d = float(why._line_dist(it.pts, X, Y).min()) - it.width / 2 - half
                if d < c - 1e-6:
                    out.append((f"locked {it.kind} [{it.net}]", f"clearance to locked copper {c:g}", d, c))
        return out

    def refuse(self, net, item, pts) -> dict:
        """What refuses a track or via of the designer: with its own size, and with the size that our router uses."""
        X, Y, R = pts[:, 0], pts[:, 1], self.R
        row = lambda v: [dict(what=a, rule=s, gap=round(g, 4), need=round(c, 4)) for a, s, g, c in v]  # noqa: E731
        if item.kind == "track":
            must = R.net_width.get(net, 0.0)
            own, ours = item.width, R.neck
            out = dict(kind="track", layer=item.layers[0], width=item.width, our_width=ours, class_width=must, uid=item.uid,
                       own=row(self.pads(net, X, Y, item.layers, own / 2, "track") + self.rest(net, X, Y, item.layers, own / 2, "track")),
                       ours=row(self.pads(net, X, Y, item.layers, ours / 2, "track") + self.rest(net, X, Y, item.layers, ours / 2, "track")))
            if own < ours - 1e-6:
                out["thin"] = f"track {own:g} below our narrowest {ours:g} (project {self.plain.neck:g})"
        else:
            d, h = R.via(net)
            on = lambda p: any(q.net == net and not q.drill and pad_dist(q, X, Y)[0] <= 0 for q in p)  # noqa: E731
            out = dict(kind="via", layers=[item.layers[0], item.layers[-1]], size=item.width, drill=item.drill, our_size=[d, h], uid=item.uid,
                       at=[round(float(X[0]), 4), round(float(Y[0]), 4)], in_pad=on(self.b.pads),
                       own=row(self.pads(net, X, Y, self.b.copper, item.width / 2, "via", item.drill)
                               + self.rest(net, X, Y, self.b.copper, item.width / 2, "via", item.drill)),
                       ours=row(self.pads(net, X, Y, self.b.copper, d / 2, "via", h) + self.rest(net, X, Y, self.b.copper, d / 2, "via", h)))
            low = R.via_least or R.via_min
            if item.width < low[0] - 1e-6 or item.drill < low[1] - 1e-6 or (item.width - item.drill) / 2 < low[2] - 1e-6:
                out["thin"] = f"via {item.width:g}/{item.drill:g} below our least {low[0]:g}/{low[1]:g}, ring {low[2]:g}"
            if len(item.layers) < len(self.b.copper):
                out["blind"] = True
        return out

    def cells(self, net, item, pts, level=2) -> float:
        """The share of the points whose nearest cell our map lets the item pass."""
        g = self.g
        k, i, j = g.net_id[net], *(np.round((pts[:, n] - o) / g.pitch).astype(int) for n, o in ((1, g.y0), (0, g.x0)))
        ci = g.net_cls[k]
        o = g.owner_n[ci, self.b.copper.index(item.layers[0])][i, j] if item.kind == "track" else g.owner_vs[level][ci][i, j]
        return round(float(((o == -1) | (o == k)).float().mean()), 3)


def main(folder: Path):
    torch.set_num_threads(4)
    t0 = time.time()
    path = next(folder.glob("*.kicad_pcb"))
    b = load(path)
    r = route.Router(b, b.rules.pitch(), "cpu")
    x = why._Explain(r, time.monotonic() + 1e9)
    all_ = bmod.load(path, None, keep="all")
    ours, poured = Ours(r, all_.rules), fills(path, b)
    drc = json.loads((folder / "drc.json").read_text(encoding="utf-8"))
    hits = defaultdict(list)
    for v in drc["violations"]:
        for it in v["items"]:
            hits[it["uuid"]].append(v)
    pad_uid = pad_uids(path)
    n = 0
    print(f"{folder.name}: {len(r.jobs)} connections, no via place {len(r.no_job)}, rules {b.rules}", file=sys.stderr)
    for num, j in enumerate(r.jobs):
        for end, (q, p) in enumerate(closed_ends(r, x, j)):
            n += end == 0
            pad = b.pads[q] if q < len(b.pads) else None
            d = x.pocket({**j, "pads": (q, q)}, {**p})
            row = dict(board=folder.name, connection=num, net=b.nets[j["net"]], end=end, pads=[name(b, a) for a in j["pads"]],
                       pad=name(b, q), xy=[round(v, 4) for v in r.where[q]], via_end=bool(j.get("via_end")), must=int(r.must[j["net"]]),
                       pocket_mm=d["pocket_mm"], blocked_by=d["blocked_by"][:4], opens_with=x.opens_with({**j, "pads": (q, q)}, p),
                       width_only=bool(r.must[j["net"]]) and bool(x.way(j, 2, False, must=False)[0]))
            if pad:
                items, pours = way_out(b, all_, poured, q)
                row.update(size=[pad.w, pad.h], layers=list(pad.layers), drill=pad.drill, own_clearance=pad.clearance, pours=pours, items=[])
                for it, pts, dd in items:
                    if len(pts):
                        row["items"].append({**ours.refuse(b.nets[j["net"]], it, pts), "passes": ours.cells(b.nets[j["net"]], it, pts),
                                             "from_pad": round(float(dd.min()), 3), "to": round(float(dd.max()), 3),
                                             "kicad": [said(v) for v in hits.get(it.uid, [])]})
                row["kicad_pad"] = [said(v) for v in hits.get(pad_uid.get((pad.ref, pad.num, round(pad.x, 2), round(pad.y, 2)), ""), [])]
            print(json.dumps(row), flush=True)
    print(f"{folder.name}: no way {n}, {time.time() - t0:.0f} s", file=sys.stderr)


def said(v) -> dict:
    return dict(type=v["type"], severity=v["severity"], excluded=bool(v.get("excluded")), text=v["description"][:160],
                items=[i["description"][:60] for i in v["items"]])


def name(b, q) -> str:
    return f"{b.pads[q].ref}.{b.pads[q].num}" if q < len(b.pads) else "kept copper"


def pad_uids(path: Path) -> dict:
    """(part, pad, x, y) -> uuid."""
    root, out = sexpr.parse(path.read_text(encoding="utf-8")), {}
    copper = [sexpr.unquote(c[1]) for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")]
    for fp in root.children("footprint"):
        ref = next((sexpr.unquote(p[2]) for p in fp.children("property") if sexpr.unquote(p[1]) == "Reference"),
                   next((sexpr.unquote(t[2]) for t in fp.children("fp_text") if t[1] == "reference"), ""))
        for p in fp.children("pad"):
            if (pd := bmod._pad(fp, p, {}, copper, ref)) is not None:
                out[(ref, pd.num, round(pd.x, 2), round(pd.y, 2))] = bmod._uid(p)
    return out


if __name__ == "__main__":
    main(Path(sys.argv[1]))
