"""Record the GPU search inputs. DRC results are separate evidence about the finished board."""
from __future__ import annotations

from hashlib import sha256
import json

from ..constraints.standards import FABS


def record(r, project, has_project, member, fab, floors, holes, layers, stack):
    rows = r.audit.setdefault("custom_rules", [])
    board_values = {"clearance": r.clearance, "edge_clearance": r.edge, "hole_to_hole": r.hole_to_hole,
                    "hole_clearance": r.hole_clearance}
    for row in rows:
        if row["scope"] == "board":
            row["effective_mm"] = board_values[row["constraint"]]
        elif row["scope"] == "nets":
            row["effective_mm"] = {n: r.clr(n) for n in row["nets"]}
            row["to_pads_mm"] = {n: r.clr_pad(n) for n in row["nets"]}
        elif row["scope"] == "item_pairs":
            row["pairs"] = sorted(set(row["pairs"]))
            row["effective_mm"] = {k: max(r.clearance, r.pair_clr[k]) for k in row["pairs"]}

    profile = None
    if floors:
        revision = sha256(json.dumps(FABS[fab.lower()], sort_keys=True).encode()).hexdigest()
        profile = dict(name=fab, profile_sha256=revision, floors_mm=floors, holes_mm=holes)
    requested = project.get("board", {}).get("design_settings", {}).get("rules", {})
    classes = project.get("net_settings", {}).get("classes", [])
    keys = ("name", "clearance", "track_width", "via_diameter", "via_drill", "diff_pair_gap", "diff_pair_width")
    r.audit.update(
        backend="gpu", copper_layers=layers, outer_copper_mm=stack.get("outer_copper_mm"),
        assumptions=(["Fab profile uses standard copper because outer thickness is missing"]
                     if floors and not stack.get("outer_copper_mm") else []),
        fab=profile, project_present=has_project,
        project_minima_mm={k: v for k, v in requested.items() if k.startswith("min_") and isinstance(v, (float, int))},
        net_classes=[{k: c[k] for k in keys if k in c} for c in classes],
        search_mm=dict(board_values, track=r.track, neck=r.neck,
                       via_diameter=r.via_d, via_drill=r.via_drill, pth_clearance=r.pth_clearance,
                       default_width_target=r.track_wanted or r.track),
        nets={n: dict(classes=sorted(member[n]), clearance_mm=r.clr(n), via_mm=r.via(n), pad_clearance_mm=r.clr_pad(n),
                      class_width_target_mm=r.net_width.get(n), layer_max_mm=r.net_layer_max.get(n, {}))
              for n in sorted(member) if member[n] != {"Default"} or n in r.net_clr or n in r.net_layer_max},
    )
