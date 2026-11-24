"""Renders for the planner agent (§8): one PNG per copper layer + a connectivity image of the failures."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

from ..executor.engine_client import EngineClient  # noqa: E402
from ..executor.worker import copper_layers  # noqa: E402

LAYER_NAMES = {0: "F.Cu", 2: "B.Cu"}
COLOURS = {0: "#c83737", 2: "#3768c8"}


def _name(l: int) -> str:
    return LAYER_NAMES.get(l, f"In{(l - 4) // 2 + 1}.Cu")


def _base(ax, snap, bbox):
    for e in snap["edges"]:
        ax.plot([e.x1_mm, e.x2_mm], [e.y1_mm, e.y2_mm], color="#c8b400", lw=0.8)
    x0, y0, x1, y1 = bbox
    ax.set_xlim(x0 - 1, x1 + 1)
    ax.set_ylim(y1 + 1, y0 - 1)  # KiCad y grows downwards
    ax.set_aspect("equal")
    ax.grid(True, lw=0.2)


def render(board: Path, out_dir: Path, failures: list[dict] | None = None, python: str | None = None) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with EngineClient(python=python) as eng:
        eng.construct(Path(board).resolve(), engine_seed=0)
        r = eng.r
        snap = {"pads": r.get_pads(), "tracks": r.get_tracks(), "vias": r.get_vias(), "edges": r.get_board_outline()}
        layers = copper_layers(r.get_copper_layer_count())
        bb = r.get_board_bbox()
        names = {p.net_code: p.net_name for p in snap["pads"]}
    bbox = (bb.x_mm, bb.y_mm, bb.x_mm + bb.width_mm, bb.y_mm + bb.height_mm)
    paths = []
    for l in layers:
        fig, ax = plt.subplots(figsize=(10, 10 * max(0.3, bb.height_mm / max(bb.width_mm, 1e-6))))
        _base(ax, snap, bbox)
        col = COLOURS.get(l, "#37a837")
        for p in snap["pads"]:
            if p.layer in (l, -1) or p.pad_type in ("thru_hole", "pth", "npth") or p.layer not in layers:
                ax.add_patch(Rectangle((p.x_mm - p.width_mm / 2, p.y_mm - p.height_mm / 2), p.width_mm, p.height_mm,
                                       color=col, alpha=0.5, lw=0))
        for t in snap["tracks"]:
            if t.layer == l:
                ax.plot([t.x1_mm, t.x2_mm], [t.y1_mm, t.y2_mm], color=col, lw=max(0.5, t.width_mm * 4),
                        solid_capstyle="round")
        for v in snap["vias"]:
            ax.add_patch(Circle((v.x_mm, v.y_mm), v.diameter_mm / 2, color="#555555"))
        ax.set_title(f"{Path(board).name} - {_name(l)} (mm)")
        p = out_dir / f"layer_{_name(l).replace('.', '_')}.png"
        fig.savefig(p, dpi=110, bbox_inches="tight")
        plt.close(fig)
        paths.append(p)
    fig, ax = plt.subplots(figsize=(10, 10 * max(0.3, bb.height_mm / max(bb.width_mm, 1e-6))))
    _base(ax, snap, bbox)
    for p in snap["pads"]:
        ax.add_patch(Rectangle((p.x_mm - p.width_mm / 2, p.y_mm - p.height_mm / 2), p.width_mm, p.height_mm,
                               color="#999999", alpha=0.4, lw=0))
    for t in snap["tracks"]:
        ax.plot([t.x1_mm, t.x2_mm], [t.y1_mm, t.y2_mm], color="#bbbbbb", lw=0.6)
    for i, f in enumerate(failures or []):
        (x1, y1, _), (x2, y2, _) = f["from"], f["to"]
        ax.plot([x1, x2], [y1, y2], color="#e00000", lw=1.5, ls="--")
        cx0, cy0, cx1, cy1 = f["corridor"]
        ax.add_patch(Rectangle((cx0, cy0), cx1 - cx0, cy1 - cy0, fill=False, ec="#e08000", lw=0.8))
        ax.annotate(f"F{i}: {names.get(f['net'], f['net'])}", ((x1 + x2) / 2, (y1 + y2) / 2), color="#e00000", fontsize=7)
    ax.set_title(f"{Path(board).name} - unrouted connections F0..F{max(0, len(failures or []) - 1)} (dashed), corridors (orange)")
    p = out_dir / "connectivity.png"
    fig.savefig(p, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return paths + [p]
