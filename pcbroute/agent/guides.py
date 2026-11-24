"""guides.yaml (§8): load + validate, and turn guides into what the executor consumes.

Mapping (per net; net names are exact KiCad names):
  order            -> routed first, in ascending `order`
  mode_pref shove  -> shove before walkaround for every connection of the net
  corridors        -> waypoints through the corridor centroids (layer per corridor) + one soft corridor (bbox)
  via_regions      -> where a layer change between consecutive corridors places its via
  lock_on_success  -> net locked (immovable, never ripped up) once fully routed
shortcut: `anchors` and `weights` are validated but not used yet; wire them when a guide needs them.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import jsonschema
import yaml

SCHEMA = json.loads((Path(__file__).parent / "schema_guides.json").read_text())
LAYER_IDS = {"F.Cu": 0, "B.Cu": 2}


def layer_id(name: str) -> int:
    return LAYER_IDS[name] if name in LAYER_IDS else 4 + 2 * (int(name[2:-3]) - 1)  # In<n>.Cu, KiCad 9 ids


def validate(g: dict) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in jsonschema.Draft202012Validator(SCHEMA).iter_errors(g)]


def load(path: Path) -> dict:
    g = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    errs = validate(g)
    if errs:
        raise ValueError("invalid guides: " + "; ".join(errs[:10]))
    return g


def merge(base: dict, patch: dict) -> dict:
    """Patch fields override base fields per net (an agent/human patch on top of the planner's guides)."""
    out = {"version": 1, "nets": {k: dict(v) for k, v in (base.get("nets") or {}).items()}}
    for net, fields in (patch.get("nets") or {}).items():
        out["nets"].setdefault(net, {}).update(fields)
    return out


def _centroid(poly):
    return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))


def to_executor(g: dict, net_codes: dict[str, int]) -> tuple[dict, dict, list[str]]:
    """-> (plan additions {"net_hints": {code: {...}}}, patch {order_first, net_mode, lock_on_success}, warnings)."""
    plan, patch, warn = {"net_hints": {}}, {"order_first": [], "net_mode": {}, "lock_on_success": []}, []
    ordered = []
    for name, f in (g.get("nets") or {}).items():
        code = net_codes.get(name)
        if code is None:
            warn.append(f"guides: unknown net {name!r}")
            continue
        if "order" in f:
            ordered.append((f["order"], code))
        if f.get("mode_pref") == "shove":
            patch["net_mode"][code] = "shove"
        if f.get("lock_on_success"):
            patch["lock_on_success"].append(code)
        if f.get("corridors"):
            pts = []
            for i, c in enumerate(f["corridors"]):
                cx, cy = _centroid(c["polygon"])
                lid = layer_id(c["layer"])
                if pts and pts[-1][2] != lid:  # layer change: via in the nearest via region, else at this centroid
                    vr = min(f.get("via_regions") or [], default=None,
                             key=lambda v: math.hypot(v["center"][0] - cx, v["center"][1] - cy))
                    vx, vy = (vr["center"] if vr else (cx, cy))
                    pts += [(vx, vy, pts[-1][2]), (vx, vy, lid)]
                pts.append((cx, cy, lid))
            allp = [p for c in f["corridors"] for p in c["polygon"]]
            plan["net_hints"][code] = {"waypoints": pts,
                                       "via_regions": [tuple(v["center"]) for v in f.get("via_regions") or []],
                                       "corridor": (min(p[0] for p in allp), min(p[1] for p in allp),
                                                    max(p[0] for p in allp), max(p[1] for p in allp))}
    patch["order_first"] = [c for _, c in sorted(ordered)]
    return plan, patch, warn


def edge_hint(net_hint: dict, e) -> dict:
    """Net-level guide -> hint for one connection: start pad, corridor waypoints, target pad."""
    wps = [tuple(w) for w in net_hint["waypoints"]]
    first, last = wps[0][2], wps[-1][2]
    ls = e.layer1 if e.layer1 >= 0 else first     # SMD pads fix the end layers; THT (-2) takes the corridor's
    lt = e.layer2 if e.layer2 >= 0 else last
    vias = net_hint.get("via_regions") or []

    def near(x, y, default):  # the guide's via region closest to a pad, else the corridor point
        return min(vias, key=lambda v: math.hypot(v[0] - x, v[1] - y)) if vias else default

    if ls != first:  # pad layer -> corridor layer: via next to the start pad (or at the first corridor)
        vx, vy = near(e.x1_mm, e.y1_mm, wps[0][:2])
        wps = [(vx, vy, ls), (vx, vy, first)] + wps
    if lt != last:   # corridor layer -> pad layer: via next to the target pad (or at the last corridor)
        vx, vy = near(e.x2_mm, e.y2_mm, wps[-1][:2])
        wps = wps + [(vx, vy, last), (vx, vy, lt)]
    x0, y0, x1, y1 = net_hint["corridor"]
    return {"waypoints": [(e.x1_mm, e.y1_mm, ls)] + wps + [(e.x2_mm, e.y2_mm, lt)],
            "corridor": (min(x0, e.x1_mm, e.x2_mm), min(y0, e.y1_mm, e.y2_mm),
                         max(x1, e.x1_mm, e.x2_mm), max(y1, e.y1_mm, e.y2_mm))}
