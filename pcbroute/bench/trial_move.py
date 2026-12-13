"""Compare one nominated SMD passive nudge against the same unrouted placement. Output is JSON only."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

from matplotlib.path import Path as Polygon
from matplotlib.transforms import Bbox

from ..io import sexpr
from ..place import placer, run
from ..verify import drc_kicad
from . import corpus, suite


def _bounds(fp):
    x, y = zip(*corpus._courtyard(fp))
    return Bbox.from_extents(min(x), min(y), max(x), max(y))


def _placement(board, frame, ref):
    sidecar = board.with_name("placement.json")
    log = json.loads(sidecar.read_text()) if sidecar.exists() else {}
    if frame:
        if ref in run.frame_parts(frame)[0]:
            raise ValueError(f"{ref} is pinned in the original frame")
    elif log.get("frame_checked"):
        raise ValueError("Provide the original --frame for a frame-based placement")
    roles = log.get("roles", {})
    if any(ref in d.get(key, ()) for d in (roles, log) for key in ("edge", "corner", "fixed", "pinned", "anchors")):
        raise ValueError(f"{ref} is protected by the placement")
    if any(ref in pair[:2] for pair in roles.get("apart", ())):
        raise ValueError(f"{ref} has a spacing constraint")
    return max(float(log.get("assembly_gap_mm", 0)), run.CLEAR)


def _nudge(root, ref, dx, dy, gap):
    if not 0.000001 <= math.hypot(dx, dy) <= 1:
        raise ValueError("Choose a nonzero move of at most 1 mm")
    if any(root.children(k) for k in ("segment", "arc", "via")):
        raise ValueError("Use an unrouted placement without tracks or vias")
    fps = root.children("footprint")
    matches = [fp for fp in fps if corpus._ref(fp) == ref]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one footprint for {ref}")
    fp = matches[0]
    uid = fp.child("uuid") or fp.child("tstamp")
    grouped = uid and any(uid[1] in (g.child("members") or []) for g in root.children("group"))
    pads = fp.children("pad")
    if (not re.fullmatch("[RC][0-9]+", ref) or ref in run._locked_refs(root) or corpus.pinned(fp)
            or grouped or fp.child("zone") or "locked" in fp.child("at") or len(pads) != 2
            or any(p[2] != "smd" for p in pads)
            or not re.match(r"(Resistor_SMD:R_|Capacitor_SMD:C_)\d", sexpr.unquote(fp[1]))):
        raise ValueError(f"{ref} is protected or not a supported SMD passive")
    rings = run.edge_loops(root)
    if not rings:
        raise ValueError("Board outline is missing")
    at = fp.child("at")
    old = _bounds(fp)
    at[1:3] = [f"{float(at[1]) + dx:.6f}", f"{float(at[2]) + dy:.6f}"]
    swept = Bbox.union([old, _bounds(fp)])
    inside = swept.padded(placer.EDGE_MARGIN)
    for i, ring in enumerate(rings):
        path = Polygon([*ring, ring[0]])
        if path.intersects_bbox(inside, filled=False) or path.contains_point((inside.x0, inside.y0)) != (i == 0):
            raise ValueError("Move crosses a board edge or cutout")
    padded = swept.padded(gap)
    # Conservative: protect opposite-side parts too, including through holes and escape room.
    for other in fps:
        if other is not fp and padded.overlaps(_bounds(other)):
            raise ValueError(f"Insufficient courtyard gap to {corpus._ref(other)}")
    for kind, _, _, points in run.frame_obstacles(root):
        if kind != "zone" and points and Polygon([*points, points[0]]).intersects_bbox(padded):
            raise ValueError(f"Move intersects {kind}")


def compare(board: Path, ref: str, dx=0.5, dy=0.0, budget=15, frame=None, fab="jlcpcb"):
    if not 1 <= budget <= 60:
        raise ValueError("Use a search budget between 1 and 60 seconds")
    gap = _placement(board, frame, ref)
    root = sexpr.parse(board.read_text(encoding="utf-8-sig"))
    _nudge(root, ref, dx, dy, gap)
    report = dict(ref=ref, delta_mm=[dx, dy], gap_mm=gap, budget_s=budget, fab=fab)
    with tempfile.TemporaryDirectory(prefix="trial-move-") as td:
        inputs = {}
        for arm in ("baseline", "moved"):
            work = Path(td) / arm
            work.mkdir()
            path = drc_kicad.stage_project(board, work)
            if arm == "moved":
                path.write_text(sexpr.dumps(root) + "\n", encoding="utf-8")
            drc = drc_kicad.run_drc(path, refill=True, timeout=90)
            if not all(isinstance(drc.raw.get(k), list) for k in ("violations", "unconnected_items")) or drc.errors:
                raise ValueError(f"{arm}: require complete preflight DRC without errors before routing")
            inputs[arm] = path
        for arm, path in inputs.items():
            out = path.parent / "trial"
            out.mkdir()
            spec = dict(input=str(path), args=["--router", "gpu", "--fab", fab, "--no-agent"], seed=0,
                        budget=f"{budget}s", strict=True, fab=fab, timeout=budget + 90, verify_timeout=90, parity=False)
            row = suite._run(out, spec, os.environ.copy())
            if row.get("error") or not row.get("output") or row.get("verify_exit") not in (0, 2):
                raise RuntimeError(f"{arm}: {row.get('error') or row.get('reason') or 'trial incomplete'}")
            run.check_frame(path, Path(row["output"]), hint=False)
            report[arm] = {k: row.get(k) for k in ("strict", "unrouted", "kicad_errors", "fab", "vias",
                                                   "length_mm", "seconds", "verify_seconds", "device")}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("board", type=Path)
    p.add_argument("--ref", required=True, help="Passive explicitly confirmed movable by the designer")
    p.add_argument("--dx", type=float, default=0.5)
    p.add_argument("--dy", type=float, default=0.0)
    p.add_argument("--frame", type=Path)
    p.add_argument("--budget", type=int, default=15)
    p.add_argument("--fab", choices=("jlcpcb", "pcbway"), default="jlcpcb")
    a = p.parse_args()
    try:
        print(json.dumps(compare(**vars(a)), indent=2))
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
