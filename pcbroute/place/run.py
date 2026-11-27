"""Schematic -> placed KiCad 10 board (M9 placement pre-pass): netlist, footprints, roles, placement, board file."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from ..io import sexpr
from . import board, footprints, function, netlist, placer


def frame_parts(frame: Path) -> tuple[dict[str, tuple[float, float, float, bool]], tuple[float, float, float, float], int]:
    """Pinned parts (ref -> x, y, rot, bottom), outline bbox and copper layer count of a frame board."""
    root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
    pinned = {}
    for f in root.children("footprint"):
        ref = next((sexpr.unquote(p[2]) for p in f.children("property") if sexpr.unquote(p[1]) == "Reference"), "")
        at = f.child("at")
        pinned[ref] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0,
                       sexpr.unquote(f.child("layer")[1]) == "B.Cu")
    xs, ys = [], []
    for g in root.children():
        lay = g.child("layer")
        if g.head and g.head.startswith("gr_") and lay is not None and sexpr.unquote(lay[1]) == "Edge.Cuts":
            for h in ("start", "end", "mid", "center"):
                c = g.child(h)
                if c is not None:
                    xs.append(float(c[1]))
                    ys.append(float(c[2]))
            if g.child("pts") is not None:
                for p in g.child("pts").children("xy"):
                    xs.append(float(p[1]))
                    ys.append(float(p[2]))
    if not xs:
        raise ValueError(f"{frame}: no Edge.Cuts outline")
    copper = sum(1 for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
    # shortcut: placement uses the outline's bounding box; concave outlines need keep-outs in the frame
    return pinned, (min(xs), min(ys), max(xs), max(ys)), copper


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
                 "copper_edge_clearance", "silk_overlap")
    return {"placement_issues": dict(Counter(v["type"] for v in j["violations"] if v["type"] in placement)),
            "schematic_parity": dict(Counter(v["type"] for v in j.get("schematic_parity", [])))}


def place_schematic(sch: Path, out_dir: Path, frame: Path | None = None, copper: int = 2, both_sides: bool = False,
                    agent: bool = True, seed: int = 0, iters: int = 1500, agent_budget_usd: float = 0.1) -> dict:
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
    pinned, outline = {}, None
    if frame:
        pinned, outline, copper = frame_parts(frame)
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
    res = placer.place(items, nl, roles, outline, both_sides, seed=seed, iters=iters)
    dst = out_dir / (sch.stem + ".kicad_pcb")
    gnd = max(roles.ground, key=lambda n: len(nl.nets[n]), default=None)
    board.write(dst, items, nl.parts, res["outline"], copper, frame, pour_net=gnd)
    pro = sch.with_suffix(".kicad_pro")
    if pro.exists():
        shutil.copy(pro, dst.with_suffix(".kicad_pro"))
    log["kicad_check"] = _refill_and_check(dst)
    x0, y0, x1, y1 = res["outline"]
    log.update(board=str(dst), outline_mm=[round(x1 - x0, 2), round(y1 - y0, 2)], hpwl_mm=res["hpwl_mm"],
               unplaced=res["failed"], no_footprint=skipped, bottom=sorted(it.ref for it in items if it.bottom),
               roles={"edge": sorted(roles.edge), "corner": sorted(roles.corner), "owners": len(roles.owner),
                      "blocks": roles.blocks, "apart": roles.apart, "notes": roles.notes},
               seconds=round(time.monotonic() - t0, 1))
    (out_dir / "placement.json").write_text(json.dumps(log, indent=2))
    return log
