"""Count the `no_way` connections of a board with other margins, cells and room for wide tracks. No routing, CPU only.

    python count.py BOARD_DIR [--variants base,round,all,fine2,fine4,disc,ideal,exact]      one JSON line

base: the margin of 0.01 mm at every pad. round / all: 0.001 mm at round pads / at all pads. fine2 / fine4: base, and a cell of
1/2 or 1/4 within 2 mm of both ends of each `no_way` connection. disc: base, and round room for wide tracks (DISC cells more than
the exact extra width). ideal: a disc with nothing extra. It accepts too much, so its count is a lower limit for any round room.
exact: base, and a map of its own for each class width, from exact distances."""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "escape"))
from static import load  # noqa: E402  (also the faster pooling)

from copperway.router import escape, grid as gridmod, route, why  # noqa: E402
from copperway.router.grid import FREE, _claim, margin  # noqa: E402

NEAR_MM = 2.0
SLACKS = {"base": lambda p: 0.01, "all": lambda p: 0.001, "round": gridmod.pad_slack}
DISC = 0.75


def job_id(r, j):
    return r.b.nets[j["net"]], tuple(j["pads"])


def closed(r, x=None):
    x = x or why._Explain(r, time.monotonic() + 1e9)
    out = []
    for j in r.jobs:
        ok, p = x.way(j, 2, False)
        if not ok:
            out.append((j, p, bool(r.must[j["net"]]) and x.way(j, 2, False, must=False)[0]))
    return out


# --- round room: why.wide_ok with a disc in place of the square
def disc_ok(extra: dict, more: float):
    def ok(full, e):
        n, R = e + 1, extra[e] + more
        K = torch.as_tensor(np.hypot(*np.mgrid[-n:n + 1, -n:n + 1]) <= R + 1e-9)
        bad = ~torch.nn.functional.pad(full, (n, n, n, n), value=False)
        far = ndimage.distance_transform_edt if n > 6 else None
        out = []
        for layer in bad.numpy():
            if far:  # the same cells: no bad cell within R
                out.append(far(~layer)[n:-n, n:-n] > R + 1e-9)
            else:
                out.append(~ndimage.binary_dilation(layer, structure=K.numpy())[n:-n, n:-n])
        return torch.as_tensor(np.stack(out))
    return ok


def with_disc(r, more):
    """The count with the disc. The nets with one number of added cells can have different exact widths: the largest counts."""
    extra: dict = {}
    for k, m in enumerate(r.must):
        if m:
            extra[m] = max(extra.get(m, 0), (r.b.rules.net_width[r.b.nets[k]] - r.b.rules.track) / 2 / r.g.pitch)
    old, why.wide_ok = why.wide_ok, disc_ok(extra, more)
    try:
        return closed(r)
    finally:
        why.wide_ok = old


class Exact(why._Explain):
    """The room for a wide track from its own map: the exact distance to each obstacle, for the width of the net's class."""
    def __init__(self, r):
        super().__init__(r, time.monotonic() + 1e9)
        self.maps: dict = {}

    def room(self, k):
        """(L, H, W): the owner map for the centre of a track with the width of net k's class."""
        g, b, rules, net = self.g, self.b, self.b.rules, self.b.nets[k]
        key = ci, w = int(g.net_cls[k]), rules.net_width[net]
        if key not in self.maps:
            s = copy.copy(g)
            s.board = gridmod.replace(b, rules=gridmod.replace(rules, track=w))
            s._edge_masks = {}
            ot = s._raster(rules.clr(net), rules.clr_pad(net), *g.vias[ci], rules.clr_smd(net), rules.far(net), rules.firm(net))[0]
            for q, (l, pts, width) in g.escapes.items():
                of = b.pads[q].net
                R = max(rules.clr(net), rules.clr(of), rules.pair("track", "track"), g.far[ci].get(of, 0.0)) + width / 2 + w / 2
                R += margin(g.pitch, R)
                sl, d = g._line(pts, R)
                if sl is not None:
                    _claim(ot[l], sl, d < R, g.net_id[of])
            self.maps[key] = ot
        return self.maps[key]

    def joined(self, j, *a):
        return False if self.r.must[j["net"]] else super().joined(j, *a)

    def masks(self, j, box, level, hard, must=True):
        r, g, k = self.r, self.g, j["net"]
        if not must or not r.must[k]:
            return super().masks(j, box, level, hard, must)
        ok_t, ok_v = super().masks(j, box, level, hard, False)
        at = slice(box[0], box[1]), slice(box[2], box[3])
        o = self.room(k)[(slice(None), *at)]
        fits = (o == FREE) | (o == k) | r._escape(k)[at].numpy()
        return ok_t & fits, ok_v & fits.all(0)


# --- a finer cell near both ends
def fine(r, j, div):
    """Does j open if the maps within NEAR_MM of its ends have a cell of 1/div? The finer map gives more start and end cells
    on the normal grid; the way between them stays on the normal grid (or inside one finer map)."""
    g, k, ends = r.g, j["net"], []
    for n, end in enumerate(("src",) if j.get("via_end") else ("src", "dst")):
        q = j["pads"][n]
        got = window(r, k, q, j[end], div)
        if got is None:
            ends.append(j[end])
            continue
        reach, ok_v, (i0, i1, j0, j1) = got
        if j.get("via_end"):
            area = j["fan"][1] if j["fan"][1] is not None else g.plane_mask[k]
            a = area[i0:i1, j0:j1].numpy().repeat(div, 0).repeat(div, 1)[:ok_v.shape[0], :ok_v.shape[1]]
            if (reach.any(0) & ok_v & a).any():
                return True
        else:  # the other end inside this window
            o = j["dst" if end == "src" else "src"] - [0, i0, j0]
            o = o[(o[:, 1] >= 0) & (o[:, 1] < i1 - i0) & (o[:, 2] >= 0) & (o[:, 2] < j1 - j0)]
            if len(o) and reach[o[:, 0], o[:, 1] * div, o[:, 2] * div].any():
                return True
        c = np.argwhere(reach[:, ::div, ::div]) + [0, i0, j0]
        ends.append(np.concatenate([j[end], c]) if len(c) else j[end])
    j2 = {**j, "src": ends[0], **({} if j.get("via_end") else {"dst": ends[1]})}
    return why._Explain(r, time.monotonic() + 1e9).way(j2, 2, False)[0]


def window(r, k, q, start, div):
    g, b, r0, net = r.g, r.b, r.b.rules, r.b.nets[k]
    if not len(start):
        return None
    n, lo, hi = int(NEAR_MM / g.pitch), start[:, 1:].min(0), start[:, 1:].max(0) + 1
    box = i0, i1, j0, j1 = max(0, int(lo[0]) - n), min(g.H, int(hi[0]) + n), max(0, int(lo[1]) - n), min(g.W, int(hi[1]) + n)
    s = copy.copy(g)
    s.__dict__.pop("_near_masks", None)
    s.pitch, s.x0, s.y0 = g.pitch / div, g.x0 + j0 * g.pitch, g.y0 + i0 * g.pitch
    s.H, s.W = (i1 - i0 - 1) * div + 1, (j1 - j0 - 1) * div + 1
    x1, y1 = s.x0 + s.W * s.pitch, s.y0 + s.H * s.pitch
    reach = max([r0.clearance, r0.hole_clearance, *r0.net_clr.values(), *(a.mm for a in r0.apart)]) + r0.via_d + 1.0
    size = lambda p: math.hypot(p.w, p.h) + reach + p.clearance  # noqa: E731
    near = {p.fp for p in b.pads if s.x0 - size(p) < p.x < x1 + size(p) and s.y0 - size(p) < p.y < y1 + size(p)}
    ci = int(g.net_cls[k])
    vd, vh = g.vias[ci]
    bands = g.__dict__.get("_edge_masks", {}).get(vd)
    s.board = gridmod.replace(b, pads=[p for p in b.pads if p.fp in near], edges=b.edges if bands else [])
    s._edge_masks = {vd: tuple(m[i0:i1, j0:j1].repeat(div, 0).repeat(div, 1)[:s.H, :s.W] for m in bands)} if bands else {}
    ot, on, _, _, ov = s._raster(r0.clr(net), r0.clr_pad(net), vd, vh, r0.clr_smd(net), r0.far(net), r0.firm(net))
    cl = g.classes[ci]
    for e, (l, pts, w) in g.escapes.items():  # the planned escapes, as escape.claim draws them
        of = b.pads[e].net
        c = max(cl, r0.clr(of), r0.pair("track", "track"), g.far[ci].get(of, 0.0))
        cv = max(cl, r0.clr(of), r0.pair("track", "via"), g.far[ci].get(of, 0.0))
        half = margin(s.pitch, cl + r0.track / 2)
        for R, o in ((c + w / 2 + r0.track / 2 + half, ot), (c + w / 2 + r0.neck / 2 + margin(s.pitch, c + r0.neck / 2), on),
                     (max(cv + vd / 2, r0.hole_clearance + vh / 2) + w / 2 + half, ov)):
            xs, ys = [x for x, _ in pts], [y for _, y in pts]
            sl, px, py = s._window(min(xs) - R, min(ys) - R, max(xs) + R, max(ys) + R)
            if sl is not None:
                _claim(o[l], sl, escape._poly_dist(pts, px, py) < R, g.net_id[of])
    vias = gridmod._combine(ov)
    ok_t, ok_v = (on == FREE) | (on == k), (vias == FREE) | (vias == k)
    if r.must[k]:
        e = math.ceil((r0.net_width[net] - r0.track) / 2 / s.pitch - 1e-9)
        zone = r._escape(k)[i0:i1, j0:j1].numpy().repeat(div, 0).repeat(div, 1)[:s.H, :s.W]
        # (beyond the window counts as fitting: the normal grid judges the way on from there)
        fits = ~gridmod.widen(torch.as_tensor(~((ot == FREE) | (ot == k))), e).numpy() | zone
        ok_t, ok_v = ok_t & fits, ok_v & fits.all(0)
    begin = np.zeros_like(ok_t)
    c = start - [0, i0, j0]
    begin[c[:, 0], c[:, 1] * div, c[:, 2] * div] = True
    ok_t |= begin  # (a pad's centre cell that Grid opened stays open)
    if q < len(b.pads) and q not in g.escapes:
        sl, d = s._sdf(b.pads[q], 0.0)
        for l in (b.copper.index(x) for x in b.pads[q].layers) if sl is not None else ():
            begin[l][sl] |= (d <= 0) & ok_t[l][sl]
    return why.flood(ok_t, ok_v, np.argwhere(begin)), ok_v, box


def main(folder: Path, variants):
    path = next(p for p in sorted(folder.glob("*.kicad_pcb")))
    b = load(path)
    out = {"board": folder.name, "pitch": b.rules.pitch(), "rules": [b.rules.track, b.rules.neck, b.rules.clearance]}
    r = base = None
    # (the variants on the base maps first: one set of maps in memory at a time)
    for v in ["base", *sorted((v for v in variants if v != "base"), key=lambda v: v in SLACKS)]:
        t = time.time()
        if v in SLACKS:
            gridmod.pad_slack, r = SLACKS[v], None
            r = route.Router(b, b.rules.pitch(), "cpu")
            shut = closed(r)
        elif v.startswith("fine"):
            shut = [x for x in base if not fine(r, x[0], int(v[4:]))]
        elif v == "exact":
            shut = closed(r, Exact(r))
        else:
            shut = with_disc(r, DISC if v == "disc" else 0.0)
        out[v], ids = len(shut), {job_id(r, x[0]) for x in shut}
        if v == "base":
            base, was = shut, ids
            out.update(connections=len(r.jobs), no_via_spot=len(r.no_job), width=sum(x[2] for x in shut),
                       base_ids=sorted(str((*job_id(r, x[0]), x[2])) for x in shut))
        else:
            out[f"{v}_opened"], out[f"{v}_new"] = sorted(map(str, was - ids)), sorted(map(str, ids - was))
            if v in SLACKS:
                base = None
        out[f"{v}_s"] = round(time.time() - t, 1)
        print(v, len(shut), out[f"{v}_s"], "s", file=sys.stderr, flush=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--variants", default="base,round,all,fine2,fine4,disc,exact")
    a = ap.parse_args()
    torch.set_num_threads(3)
    print(json.dumps(main(a.folder, a.variants.split(","))))
