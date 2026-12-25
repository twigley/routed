"""Do accepted track steps and vias keep the clearance to the pads? Exact distances, and then KiCad's own check.

    python geometry.py BOARD_DIR [--slack round|all|base|control] [--wide square|disc|exact] [--kicad WORK_DIR]      one JSON line

It draws the maps of the router with the given margin at pads and takes every step between two accepted cells beside every
pad. The end points are rounded to 0.1 um, as the router writes them. "gap" is the smallest true distance minus the clearance,
in um: below 0 is an error. --kicad also writes the tightest steps and vias as copper and runs KiCad's DRC: it counts the
clearance errors between this copper and a pad. "control" has a margin of -2 um at round pads: KiCad must complain."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from count import DISC, SLACKS, Exact, disc_ok, load  # noqa: E402

from copperway.router import grid as gridmod, route  # noqa: E402
from copperway.router.grid import Grid, pad_dist  # noqa: E402

STEPS = ((0, 1), (1, 0), (1, 1), (1, -1))
PER_PAD = 6  # the tightest steps and vias of each pad that go to KiCad


def kind(p):
    if p.prims:
        return "custom"
    if p.w == p.h and p.rr >= p.w / 2:
        return "round"
    return "oval" if p.rr >= min(p.w, p.h) / 2 else "rounded" if p.rr else "rectangle"


def seg_gap(p, x0, y0, x1, y1):
    """The distance from segments to the pad: 33 points on each (the distance changes by the step at most; on a cell the
    error is below 0.01 um), and exact for a round pad."""
    if kind(p) == "round":
        vx, vy = x1 - x0, y1 - y0
        t = np.clip(((p.x - x0) * vx + (p.y - y0) * vy) / np.maximum(vx * vx + vy * vy, 1e-18), 0, 1)
        return np.hypot(x0 + t * vx - p.x, y0 + t * vy - p.y) - p.w / 2
    t = np.linspace(0, 1, 33)[:, None]
    return pad_dist(p, x0 + t * (x1 - x0), y0 + t * (y1 - y0)).min(0)


def wide_fits(ok, e, disc=None):
    if e and disc is not None:
        return disc_ok({e: disc}, DISC)(torch.as_tensor(ok[None]), e).numpy()[0]
    return ~gridmod.widen(torch.as_tensor(~ok), e).numpy() if e else ok


def measure(b, g, wide, r_):
    r = b.rules
    exact = Exact(r_) if wide == "exact" else None
    worst: dict = {}
    pick = defaultdict(list)  # class -> [(gap, segment or via)]
    rep = {}
    for k, n in enumerate(b.nets):
        rep.setdefault(int(g.net_cls[k]), []).append(n)
    wides = defaultdict(dict)  # class -> {width: its nets}
    for k, n in enumerate(b.nets):
        if (w := r.net_width.get(n, 0)) > r.track + 1e-9:
            wides[int(g.net_cls[k])].setdefault(w, []).append(n)
    owner_v = g.owner_vs[2].numpy()  # the loosest map of the vias
    for ci, nets in rep.items():
        vd, vh = g.vias[ci]
        maps = [("neck", r.neck, 0, g.owner_n[ci].numpy()), ("track", r.track, 0, g.owner_t[ci].numpy())]
        cells = lambda w: int(np.ceil((w - r.track) / 2 / g.pitch - 1e-9))  # noqa: E731
        maps += [("wide", w, 0 if exact else cells(w), exact.room(g.net_id[some[0]]) if exact else g.owner_t[ci].numpy())
                 for w, some in sorted(wides[ci].items())]
        for q, p in enumerate(b.pads):
            if not p.layers:
                continue
            net = next((n for n in nets if n != p.net), None)
            if net is None:
                continue
            of = r.clr_pad if p.drill else r.clr_smd
            c = r.own(p, r.firm(net)) or max(of(net), of(p.net), r.pair("pad", "track"), r.between(net, p.net, pad=True, smd=not p.drill))
            cv = r.own(p, r.firm(net)) or max(of(net), of(p.net), r.pair("pad", "via"), r.between(net, p.net, pad=True, smd=not p.drill))
            mine, l = g.net_id.get(p.net, -9), b.copper.index(p.layers[0])
            for name, w, e, own in maps:
                me = net if name != "wide" else next((n for n in wides[ci][w] if n != p.net), None)
                if me is None:
                    continue
                ext = max(p.w, p.h) / 2 * 1.42 + c + w / 2 + 3 * g.pitch
                m = e + 1
                sl, _, _ = g._window(p.x - ext - m * g.pitch, p.y - ext - m * g.pitch, p.x + ext + m * g.pitch, p.y + ext + m * g.pitch)
                if sl is None:
                    continue
                o = own[l][sl]
                ok = wide_fits((o != gridmod.BLOCKED) & (o != mine), e, (w - r.track) / 2 / g.pitch if wide == "disc" else None)
                free = o == gridmod.FREE  # (KiCad gets copper of one net: only cells that are free for every net)
                H, W = ok.shape
                for dy, dx in STEPS:
                    a = ok[:H - dy, max(0, -dx):W - max(0, dx)]
                    z = ok[dy:, max(0, dx):W + min(0, dx)]
                    both = a & z
                    if name == "neck" and dy and dx:  # (the search cuts no corner)
                        both &= ok[:H - dy, max(0, dx):W + min(0, dx)] & ok[dy:, max(0, -dx):W - max(0, dx)]
                    i, j = np.nonzero(both)
                    if not len(i):
                        continue
                    j = j + max(0, -dx)
                    xy = [np.round(v, 4) for v in (g.x0 + (j + sl[1].start) * g.pitch, g.y0 + (i + sl[0].start) * g.pitch,
                                                   g.x0 + (j + dx + sl[1].start) * g.pitch, g.y0 + (i + dy + sl[0].start) * g.pitch)]
                    d = np.hypot((xy[0] + xy[2]) / 2 - p.x, (xy[1] + xy[3]) / 2 - p.y)
                    near = d < ext + g.pitch
                    if not near.any():
                        continue
                    xy = [v[near] for v in xy]
                    both = (free[i, j] & free[i + dy, j + dx])[near]
                    gap = seg_gap(p, *xy) - c - w / 2
                    note(worst, (name, kind(p)), gap.min(), len(gap))
                    if name != "wide" or exact:  # (KiCad gets the two base widths, and the wide tracks with their own map)
                        for s in (s for s in np.argsort(gap)[:200] if both[s]):
                            pick[ci].append((q, name, float(gap[s]), (*(float(v[s]) for v in xy), p.layers[0], me, w)))
                            if sum(x[0] == q and x[1] == name for x in pick[ci][-8:]) >= 8:
                                break
            if g.L > 1:
                ext = max(p.w, p.h) / 2 * 1.42 + cv + vd / 2 + 2 * g.pitch
                sl, px, py = g._window(p.x - ext, p.y - ext, p.x + ext, p.y + ext)
                if sl is None:
                    continue
                o = owner_v[ci][sl]
                i, j = np.nonzero((o != gridmod.BLOCKED) & (o != mine))
                if len(i):
                    x, y = np.round(px[0, j], 4), np.round(py[i, 0], 4)
                    gap = pad_dist(p, x, y) - cv - vd / 2
                    note(worst, ("via", kind(p)), gap.min(), len(gap))
                    if (at := np.nonzero(o[i, j] == gridmod.FREE)[0]).size:
                        s = int(at[gap[at].argmin()])
                        pick[ci].append((q, "via", float(gap[s]), (float(x[s]), float(y[s]), net)))
    return worst, pick


def note(worst, key, gap, n):
    old = worst.get(key, (1e9, 0))
    worst[key] = (min(old[0], float(gap)), old[1] + n)


def kicad(b, pick, work, name):
    """One DRC for each net class: the tightest steps and vias as copper of one net of the class."""
    from copperway.verify import drc_kicad
    out = {}
    for ci, items in pick.items():
        per, segs, vias = defaultdict(int), set(), set()
        for q, what, gap, it in sorted(items, key=lambda x: x[2]):
            if gap > 0.015 or per[q] >= PER_PAD:
                continue
            per[q] += 1
            (vias if what == "via" else segs).add(it)
        if not segs and not vias:
            continue
        d = work / f"{b.path.stem}-{name}-{ci}"
        d.mkdir(parents=True, exist_ok=True)
        for ext in (".kicad_pro", ".kicad_dru"):
            if (f := b.path.with_suffix(ext)).is_file():
                (d / f.name).write_bytes(f.read_bytes())
        to = d / b.path.name
        route.write(b.path, to, sorted(segs), sorted(vias), b.rules)
        res = drc_kicad.run_drc(to, timeout=1800, refill=False)
        bad, mask, rest = [], 0, []
        for v in res.violations:
            what = [i["description"] for i in v["items"]]
            mask += v["type"] == "solder_mask_bridge" and any(re.match(r"(Track|Via)", w) for w in what)
            if v["type"] in ("clearance", "shorting_items") and any("pad" in w.lower() for w in what) \
                    and any(re.match(r"(Track|Via)", w) for w in what):
                bad.append([v["description"], *what])
            elif v["type"] == "clearance":  # (the samples ignore pours, drawn copper and each other's nets)
                rest.append([v["description"], *what])
        n = sum(v["type"] == "clearance" for v in res.violations)
        out[ci] = {"tracks": len(segs), "vias": len(vias), "pads": len(per), "pad_errors": len(bad), "clearance_errors": n, "mask_bridges": mask, "first": bad[:3], "others": rest[:3]}
        to.unlink()
    return out


def main(folder, slack, work, wide):
    b = load(next(iter(sorted(folder.glob("*.kicad_pcb")))))
    control = lambda p: -0.002 if kind(p) == "round" else 0.01  # noqa: E731
    gridmod.pad_slack = control if slack == "control" else SLACKS[slack]
    r = route.Router(b, b.rules.pitch(), "cpu") if wide == "exact" else None
    worst, pick = measure(b, r.g if r else Grid(b, b.rules.pitch(), "cpu"), wide, r)
    out = {"board": folder.name, "slack": slack, "wide": wide, "gap_um": {" ".join(k): [round(v * 1000, 2), n] for k, (v, n) in sorted(worst.items())}}
    if work:
        out["kicad"] = kicad(b, pick, work, slack)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--slack", default="round", choices=[*SLACKS, "control"])
    ap.add_argument("--wide", default="square", choices=["square", "disc", "exact"], help="how the room for a wide track is found")
    ap.add_argument("--kicad", type=Path)
    a = ap.parse_args()
    torch.set_num_threads(3)
    print(json.dumps(main(a.folder, a.slack, a.kicad, a.wide)))
