"""Published numbers: IPC-2221B conductor spacing by voltage and the fabs' standard (no extra cost) minimums.

Sources (read 2026-11-29, re-checked 2026-12-10): IPC-2221B Table 6-1 as reproduced by protoexpress.com (single source); the fabs'
capability pages jlcpcb.com/capabilities/pcb-capabilities and pcbway.com/capabilities.html.
"""
from __future__ import annotations

# IPC-2221B Table 6-1, B2: external conductors, uncoated, sea level to 3050 m. [(up to V, mm)]
# shortcut: B2 on every layer (inner layers only need B1) and no A6 component-lead column; per-layer DRU rules
# if a high-voltage board needs the inner-layer room
IPC2221B_B2 = [[15, 0.1], [30, 0.1], [50, 0.6], [100, 0.6], [150, 0.6], [170, 1.25], [250, 1.25], [300, 1.25],
               [500, 2.5]]
IPC2221B_B2_PER_V = 0.005  # above 500 V: 2.5 mm + 0.005 mm per volt over 500


def ipc2221b_b2(volts: float) -> float:
    v = abs(volts)
    if v > 500:
        return round(2.5 + IPC2221B_B2_PER_V * (v - 500), 3)
    return next(mm for top, mm in IPC2221B_B2 if v <= top)


# Fab minimums in mm. Keys match KiCad's board setup (.kicad_pro board.design_settings.rules), so they can be
# written there as floors that the router and DRC both honour. "cheap_vias": (min drill, min pad) pairs that cost nothing extra.
FABS = {
    "jlcpcb": {  # 1 oz; multilayer 0.09/0.09, 2 oz 0.16 (1-2 layer) / 0.15 (multilayer)
        "source": "https://jlcpcb.com/capabilities/pcb-capabilities/",
        "assembly_source": "https://jlcpcb.com/help/article/minimum-spacing-for-smd-components",
        "feature_rules_checked": "2026-12-13",
        "2": {"min_track_width": 0.10, "min_clearance": 0.10},
        "multi": {"min_track_width": 0.09, "min_clearance": 0.09},
        "2oz": {"2": 0.16, "multi": 0.15},
        "all": {"min_through_hole_diameter": 0.15, "min_via_diameter": 0.25, "min_via_annular_width": 0.05,
                "min_hole_to_hole": 0.2, "min_copper_edge_clearance": 0.2, "min_text_height": 1.0,
                "min_text_thickness": 0.15, "min_silk_clearance": 0.15},
        "cheap_vias": [(0.3, 0.0), (0.2, 0.45)],  # 0.2-0.25 mm holes are cheap only with a >= 0.45 mm pad
        # "Via hole to Track", "PTH to Track", "NPTH to Track", "Pad Hole-to-Hole Spacing", "PTH annular ring" (1 oz abs. min)
        "holes": {"via_hole_to_track": 0.2, "pth_to_track": 0.28, "npth_to_track": 0.2, "pad_hole_to_hole": 0.45},
        "pth_ring": {"2": 0.18, "multi": 0.15},
        "pth_ring_2oz": 0.254,
        "pth_recommended_1oz": {"2": 0.25, "multi": 0.20},
        "smd_pad_gap": 0.15,  # SMD pads on different nets, separate from track spacing
        # Pad spacing needed for a bridge, not the finished mask web width.
        "mask_pad_gap": {"1oz": {"green/red/yellow/blue/purple": 0.10, "black/white": 0.13},
                         "2oz": {"any colour": 0.20}},
        # JLCPCB's assembly recommendations (2026-09-09). Upper triangle in mm.
        "assembly": {
            "packages": ["0201", "0402", "0603", "0805", "1206", "QFN", "QFP", "SOIC", "SOT", "BGA"],
            "spacing": [
                [0.15, 0.15, 0.18, 0.18, 0.25, 1, 0.5, 0.4, 0.2, 1],
                [0.15, 0.18, 0.18, 0.25, 1, 0.5, 0.4, 0.2, 1],
                [0.18, 0.18, 0.25, 1, 0.5, 0.4, 0.2, 1],
                [0.18, 0.25, 1, 0.5, 0.4, 0.2, 1],
                [0.35, 1, 0.5, 0.4, 0.2, 1],
                [1, 1, 1, 1, 1.5],
                [1.25, 1.25, 1, 1.5],
                [0.5, 0.4, 1],
                [0.4, 1],
                [2],
            ],
        },
    },
    "pcbway": {  # standard table, 1-14 layers
        "source": "https://www.pcbway.com/capabilities.html",
        "feature_rules_checked": "2026-12-13",
        # Normal-process column, green solder mask bridge row. Published in mil.
        "mask_web": {"1oz": {"green": 0.1016, "variegated/black": 0.1143}, "2oz": {"green": 0.127}},
        "2": {"min_track_width": 0.10, "min_clearance": 0.10},
        "multi": {"min_track_width": 0.10, "min_clearance": 0.10},
        "2oz": {},
        # via pad not listed: 0.15 mm hole + 2 x the 0.15 mm minimum ring
        "all": {"min_through_hole_diameter": 0.15, "min_via_annular_width": 0.15, "min_via_diameter": 0.45,
                "min_hole_to_hole": 0.28, "min_copper_edge_clearance": 0.25, "min_text_height": 0.8,
                "min_text_thickness": 0.15},
        "cheap_vias": [(0.2, 0.0)],  # holes under 0.2 mm: extra charge
        # pad holes 16 mil (capability page); hole to track from their KiCad rules download (PCB_Design_Rule_Check.html)
        "holes": {"via_hole_to_track": 0.254, "pth_to_track": 0.33, "npth_to_track": 0.254, "pad_hole_to_hole": 0.41},
        "pth_ring": {"2": 0.25, "multi": 0.25},  # component holes, 1 oz, advanced table (10 mil) and their KiCad rules
    },
}


def fab_floors(name: str, copper_layers: int, outer_copper_mm: float | None = None) -> dict:
    """The fab's minimums for this board, as KiCad board-setup rule values."""
    f = FABS[name.lower()]
    kind = "2" if copper_layers <= 2 else "multi"
    out = {**f[kind], **f["all"]}
    if outer_copper_mm and outer_copper_mm >= 0.06 and kind in f["2oz"]:  # 2 oz = 0.07 mm
        out["min_track_width"] = out["min_clearance"] = f["2oz"][kind]
    return out


def fab_holes(name: str, copper_layers: int, outer_copper_mm: float | None = None) -> dict:
    """Feature limits with no global KiCad board-setup key. A PTH ring is not a via ring."""
    f = FABS[name.lower()]
    ring = f["pth_ring"]["2" if copper_layers <= 2 else "multi"]
    if outer_copper_mm and outer_copper_mm >= 0.06:
        ring = f.get("pth_ring_2oz", ring)
    return {**f["holes"], "pth_ring": ring, **({"smd_pad_gap": f["smd_pad_gap"]} if "smd_pad_gap" in f else {})}


def via_costs_extra(name: str, drill: float, diameter: float) -> bool:
    return not any(drill >= d - 1e-6 and diameter >= p - 1e-6 for d, p in FABS[name.lower()]["cheap_vias"])
