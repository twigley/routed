"""Experimental local pin access on the GPU router's grid, evaluated on CPU before routing.

Run python -m pcbroute.place.pin_access placed.kicad_pcb [--fab jlcpcb] [--routed routed.kicad_pcb].
An exit reaches one routing pitch (width + clearance) beyond the pad or a strict through-via site.
This probes individual pins independently. It cannot establish joint routability, electrical
performance or whether an existing pour already connects a pad. Existing tracks are ignored.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from scipy import ndimage

from ..io import sexpr
from ..router import board
from ..router.grid import FREE, Grid


def _pad_info(path: Path):
    """Router pad order. Preserve UUIDs for KiCad DRC and flag shapes the raster approximates."""
    root = sexpr.parse(path.read_text(encoding="utf-8"))
    for fp in root.children("footprint"):
        for p in fp.children("pad"):
            uid = p.child("uuid") or p.child("tstamp")
            yield sexpr.unquote(uid[1]) if uid else None, p[3], p.child("chamfer") is not None


def _probe(g: Grid, q: int) -> dict:
    p, r = g.board.pads[q], g.board.rules
    k = g.net_id[p.net]
    cls = g.net_cls[k]
    reach = r.track + r.clr(p.net)
    sl, d = g._sdf(p, max(reach, r.via_d / 2 + r.clr(p.net)) + g.pitch)
    sites = g.owner_v[cls][sl].numpy()
    via = (sites == FREE) | (sites == k)
    starts = g.pad_cells[q]
    # Four-way connectivity also covers any diagonal with no corner cutting.
    layers, vias = [], []
    for layer in np.unique(starts[:, 0]):
        cells = starts[starts[:, 0] == layer, 1:]
        local = cells - [sl[0].start, sl[1].start]
        seed = np.zeros(d.shape, bool)
        seed[local[:, 0], local[:, 1]] = True
        own = g.owner_n[cls, layer][sl].numpy()
        free = (own == FREE) | (own == k)
        connected = ndimage.binary_propagation(seed & free, mask=free)
        if (connected & (d >= reach)).any():
            layers.append(g.board.copper[layer])
        if g.L > 1 and (connected & via).any():
            vias.append(g.board.copper[layer])
    return {"status": "access" if layers or vias else "blocked", "track_exit_layers": layers,
            "via_access_layers": vias, "reach_mm": round(reach, 6), "clearance_mm": r.clr(p.net)}


def diagnose(path: Path, fab: str = "none") -> dict:
    b = board.load(path, fab)
    r = b.rules
    pitch = min(0.1, max(0.025, round((r.track + r.clearance) / 8, 3)))
    g = Grid(b, pitch) if b.nets else None
    pins = []
    for q, (p, (uid, shape, chamfer)) in enumerate(zip(b.pads, _pad_info(path), strict=True)):
        if not p.layers or g is None or p.net not in g.net_id:
            continue
        if shape not in ("rect", "roundrect", "circle", "oval") or chamfer:
            result = {"status": "unknown", "reason": "unsupported_shape", "shape": shape}
        elif q in g.escapes:
            result = {"status": "access", "exact_escape": True,
                      "track_exit_layers": [b.copper[g.escapes[q][0]]]}
        else:
            result = _probe(g, q)
        pins.append({"ref": p.ref, "pad": p.num, "net": p.net, "uuid": uid,
                     "xy_mm": [round(p.x, 5), round(p.y, 5)], **result})
    counts = Counter(row["status"] for row in pins)
    return {"status": "complete", "model": "local_grid", "fab": fab, "pitch_mm": pitch,
            "track_mm": r.track, "neck_mm": r.neck, "via_diameter_mm": r.via_d,
            "via_drill_mm": r.via_drill, "skipped_rules": r.skipped,
            "counts": {key: counts[key] for key in ("access", "blocked", "unknown")}, "pins": pins}


def compare(report: dict, routed: Path) -> dict:
    """Compare against unconnected pad endpoints only. KiCad may name tracks or vias instead."""
    from ..verify.drc_kicad import run_drc
    ids = {uid for uid, _, _ in _pad_info(routed) if uid}
    drc = run_drc(routed)
    missing = {item.get("uuid") for gap in drc.unconnected for item in gap.get("items", [])} & ids
    matched = [p for p in report["pins"] if p["uuid"] in ids]
    return {"kicad_version": drc.kicad_version, "unconnected_items": len(drc.unconnected),
            "matched_pads": len(matched), "unmatched_pads": len(report["pins"]) - len(matched),
            "matched_by_status": dict(Counter(p["status"] for p in matched)),
            "unconnected_by_status": dict(Counter(p["status"] for p in matched if p["uuid"] in missing))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--fab", choices=("none", "jlcpcb", "pcbway"), default="none")
    parser.add_argument("--routed", type=Path, help="same placement with tracks, for comparison with KiCad DRC")
    args = parser.parse_args()
    report = diagnose(args.board, args.fab)
    if args.routed:
        report["comparison"] = compare(report, args.routed)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
