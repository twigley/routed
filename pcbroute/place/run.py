"""Schematic -> placed KiCad 10 board (M9 placement pre-pass): netlist, footprints, roles, placement, board file."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
from pathlib import Path

from ..io import sexpr
from . import board, footprints, function, netlist, placer


def upgrade_frame(frame: Path, out_dir: Path) -> Path:
    """Older frames (KiCad 9 and before) -> a KiCad 10 copy via kicad-cli pcb upgrade; the user's file is not touched."""
    from ..io.kicad_pcb import format_version
    from ..verify.drc_kicad import _arg_path, find_kicad_cli
    ver, _ = format_version(frame)
    if ver is not None and ver >= int(board.K10_VERSION):
        return frame
    cli = find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli (KiCad 10) is needed to upgrade an older frame board")
    dst = out_dir / ("frame_" + Path(frame).name)
    shutil.copy(frame, dst)
    subprocess.run([cli, "pcb", "upgrade", "--force", _arg_path(cli, dst)], capture_output=True, timeout=300)
    return dst


def edge_loops(root) -> list[list[tuple[float, float]]]:
    """Edge.Cuts drawings chained into closed loops (lines, arcs, rects, polygons, circles), largest first."""
    from .footprints import _arc
    segs: list[list[tuple[float, float]]] = []
    for g in root.children():
        lay = g.child("layer")
        if not (g.head and g.head.startswith("gr_") and lay is not None and sexpr.unquote(lay[1]) == "Edge.Cuts"):
            continue
        pt = {h: (float(c[1]), float(c[2])) for h in ("start", "end", "mid", "center") if (c := g.child(h)) is not None}
        if g.head == "gr_line":
            segs.append([pt["start"], pt["end"]])
        elif g.head == "gr_arc":
            segs.append(_arc(pt["start"], pt["mid"], pt["end"]))
        elif g.head == "gr_rect":
            (x0, y0), (x1, y1) = pt["start"], pt["end"]
            segs.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
        elif g.head == "gr_circle":
            (cx, cy), (ex, ey) = pt["center"], pt["end"]
            r = ((ex - cx) ** 2 + (ey - cy) ** 2) ** 0.5
            segs.append([(cx + r * math.cos(2 * math.pi * k / 48), cy + r * math.sin(2 * math.pi * k / 48)) for k in range(49)])
        elif g.head == "gr_poly" and g.child("pts") is not None:
            ps = [(float(q[1]), float(q[2])) for q in g.child("pts").children("xy")]
            segs.append(ps + ps[:1])
    loops = []
    close = lambda a, b: abs(a[0] - b[0]) < 1e-3 and abs(a[1] - b[1]) < 1e-3  # noqa: E731
    while segs:
        loop = segs.pop(0)
        grown = True
        while grown and not close(loop[0], loop[-1]):
            grown = False
            for k, sg in enumerate(segs):
                if close(loop[-1], sg[0]):
                    loop += sg[1:]
                elif close(loop[-1], sg[-1]):
                    loop += sg[-2::-1]
                else:
                    continue
                segs.pop(k)
                grown = True
                break
        loops.append(loop)
    area = lambda lp: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(lp, lp[1:] + lp[:1]))) / 2  # noqa: E731
    return sorted(loops, key=area, reverse=True)


def frame_parts(frame: Path) -> tuple[dict, tuple[float, float, float, float], int, list]:
    """Pinned parts (ref -> x, y, rot, bottom), outline bbox, copper layer count and outline loops of a frame."""
    root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
    pinned = {}
    for f in root.children("footprint"):
        ref = next((sexpr.unquote(p[2]) for p in f.children("property") if sexpr.unquote(p[1]) == "Reference"), "")
        at = f.child("at")
        pinned[ref] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0,
                       sexpr.unquote(f.child("layer")[1]) == "B.Cu")
    loops = edge_loops(root)
    if not loops:
        raise ValueError(f"{frame}: no Edge.Cuts outline")
    xs, ys = [p[0] for p in loops[0]], [p[1] for p in loops[0]]
    copper = sum(1 for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
    return pinned, (min(xs), min(ys), max(xs), max(ys)), copper, loops


def _refill_and_check(board_path: Path) -> dict:
    """KiCad 10 fills the pour (and re-saves the board in its own writer), then reports placement problems:
    courtyard overlaps, footprints that differ from their library, schematic parity."""
    from collections import Counter
    from ..verify.drc_kicad import _arg_path, find_kicad_cli
    cli = find_kicad_cli()
    if not cli:
        return {"skipped": "kicad-cli not found (pour not filled)"}
    rep = board_path.with_suffix(".drc.json")
    subprocess.run([cli, "pcb", "drc", "--refill-zones", "--save-board", "--schematic-parity", "--format", "json",
                    "--severity-all", "-o", _arg_path(cli, rep), _arg_path(cli, board_path)], capture_output=True, timeout=600)
    if not rep.exists():
        return {"error": "kicad-cli drc failed"}
    j = json.loads(rep.read_text(encoding="utf-8"))
    placement = ("courtyards_overlap", "lib_footprint_mismatch", "pth_inside_courtyard", "npth_inside_courtyard",
                 "copper_edge_clearance", "silk_overlap", "silk_over_copper", "silk_edge_clearance")
    return {"placement_issues": dict(Counter(v["type"] for v in j["violations"] if v["type"] in placement)),
            "schematic_parity": dict(Counter(v["type"] for v in j.get("schematic_parity", [])))}


def place_schematic(sch: Path, out_dir: Path, frame: Path | None = None, copper: int = 2, both_sides: bool = False,
                    agent: bool = True, seed: int = 0, iters: int = 1500, agent_budget_usd: float = 0.1,
                    util: float = 0.5) -> dict:
    t0 = time.monotonic()
    sch, out_dir = Path(sch).resolve(), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nl = netlist.from_schematic(sch, out_dir / "netlist")
    libs = footprints.lib_dirs(sch.parent)
    roles = function.derive(nl)
    log: dict = {"schematic": str(sch), "parts": len(nl.parts), "nets": len(nl.nets)}
    if agent:
        from . import agent as pagent
        a = pagent.refine(nl, roles, out_dir / "agent", budget_usd=agent_budget_usd)
        log["agent"] = {k: a[k] for k in ("ok", "cost_usd", "error") if k in a}
    pinned, outline, loops = {}, None, None
    if frame:
        frame = upgrade_frame(Path(frame), out_dir)
        pinned, outline, copper, loops = frame_parts(frame)
    items, skipped = [], []
    for ref, p in sorted(nl.parts.items()):
        if not p.footprint:
            skipped.append(ref)
            continue
        it = placer.Item(ref, footprints.load(p.footprint, libs), roles.kind[ref])
        it.may_flip = both_sides and not it.fp.tht and it.kind not in ("connector", "mount")
        if ref in pinned:
            it.x, it.y, it.rot, it.bottom = pinned[ref]
            it.fixed = True
        items.append(it)
    res = placer.place(items, nl, roles, outline, both_sides, seed=seed, iters=iters, util=util, shape=loops)
    dst = out_dir / (sch.stem + ".kicad_pcb")
    gnd = max(roles.ground, key=lambda n: len(nl.nets[n]), default=None)
    board.write(dst, items, nl.parts, res["outline"], copper, frame, pour_net=gnd)
    pro = sch.with_suffix(".kicad_pro")
    if pro.exists():
        shutil.copy(pro, dst.with_suffix(".kicad_pro"))
    log["kicad_check"] = _refill_and_check(dst)
    x0, y0, x1, y1 = res["outline"]
    log.update(board=str(dst), outline_mm=[round(x1 - x0, 2), round(y1 - y0, 2)], hpwl_mm=res["hpwl_mm"],
               refs_hidden=res["refs_hidden"],
               unplaced=res["failed"], no_footprint=skipped, bottom=sorted(it.ref for it in items if it.bottom),
               roles={"edge": sorted(roles.edge), "corner": sorted(roles.corner), "owners": len(roles.owner),
                      "blocks": roles.blocks, "apart": roles.apart, "notes": roles.notes},
               seconds=round(time.monotonic() - t0, 1))
    (out_dir / "placement.json").write_text(json.dumps(log, indent=2))
    return log
