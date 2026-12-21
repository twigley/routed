"""Guides (`--guides guides.yaml`) for our GPU router.

The file has the schema of the older router's guides (agent/schema_guides.json). Each key is used, mapped to a
router mechanism, or refused with a message that names it:

  version              must be 1
  notes                free text, never used
  nets.<net>.order     the net routes first, lower numbers earlier, before the other nets (not held: the
                       negotiation can move it later)
  nets.<net>.lock_on_success
                       the net routes first and is held once all its connections have a path, as differential
                       pairs are; released only when another connection has no legal way
  nets.<net>.corridors cells outside the net's corridors (each a polygon on one copper layer) cost
                       route.GUIDE_COST (4) times more for that net; within PAD_REACH of its own pads there is no extra cost
  nets.<net>.via_regions
                       a via of the net outside every region (a circle) costs route.GUIDE_COST times more
  nets.<net>.mode_pref, anchors, weights
                       refused: the GPU router has no shove or walk-around mode, and the older router did not use
                       anchors or weights either
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import yaml
from matplotlib.path import Path as MplPath

PAD_REACH = 1.0  # mm
NET_KEYS = {"order", "corridors", "via_regions", "lock_on_success"}
REFUSED = {"mode_pref": "the GPU router has no shove or walk-around mode",
           "anchors": "neither router uses anchors", "weights": "neither router uses weights"}


_POINT = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
# what the planner (Claude, skill pcbroute-plan) may return: the keys above, without the refused ones, so that a
# patch never needs a key the GPU router refuses (`claude --json-schema`; `problems` checks it again)
SCHEMA = {
    "title": "pcbroute guides patch for the GPU router",
    "type": "object", "additionalProperties": False, "required": ["version"],
    "properties": {
        "version": {"const": 1},
        "notes": {"type": "string", "description": "one or two sentences of reasons, never used"},
        "nets": {"type": "object", "description": "keyed by exact KiCad net name", "additionalProperties": {
            "type": "object", "additionalProperties": False, "properties": {
                "order": {"type": "integer", "description": "routes first, lower numbers earlier"},
                "corridors": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["layer", "polygon"],
                    "properties": {"layer": {"type": "string", "pattern": "^(F|B|In[0-9]+)\\.Cu$"},
                                   "polygon": {"type": "array", "minItems": 3, "items": _POINT}}}},
                "via_regions": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["center", "radius"],
                    "properties": {"center": _POINT, "radius": {"type": "number", "exclusiveMinimum": 0}}}},
                "lock_on_success": {"type": "boolean"}}}}}}


def merge(base: dict | None, patch: dict) -> dict:
    """A patch on top of guides: its fields replace the base's, net by net."""
    out = {"version": 1, "nets": {k: dict(v) for k, v in ((base or {}).get("nets") or {}).items()}}
    for net, fields in (patch.get("nets") or {}).items():
        out["nets"].setdefault(net, {}).update(fields)
    return out


class GuidesError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


def _point(p) -> bool:
    return isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                       and math.isfinite(v) for v in p)


def problems(g, name: str = "guides") -> list[str]:
    """Problems that the file has without a board. An empty list means that the GPU router can use it."""
    if not isinstance(g, dict):
        return [f"{name}: expected a mapping with version: 1 and nets"]
    out = [f"{name}: {k}: unknown key. Known keys: nets, notes, version." for k in g if k not in ("version", "notes", "nets")]
    if g.get("version") != 1:
        out.append(f"{name}: version: must be 1")
    nets = g.get("nets") or {}
    if not isinstance(nets, dict):
        return out + [f"{name}: nets: expected a mapping of net names"]
    for net, f in nets.items():
        where = f'nets."{net}"'
        if not isinstance(f, dict):
            out.append(f"{name}: {where}: expected a mapping")
            continue
        for k in f:
            if k in REFUSED:
                out.append(f"{name}: {where}.{k}: {REFUSED[k]}. Remove the key, or use --router portfolio.")
            elif k not in NET_KEYS:
                out.append(f"{name}: {where}.{k}: unknown key. Known keys: {', '.join(sorted(NET_KEYS))}.")
        if "order" in f and (not isinstance(f["order"], int) or isinstance(f["order"], bool)):
            out.append(f"{name}: {where}.order: expected a whole number")
        if "lock_on_success" in f and not isinstance(f["lock_on_success"], bool):
            out.append(f"{name}: {where}.lock_on_success: expected true or false")
        for i, c in enumerate(f.get("corridors") or []):
            ok = isinstance(c, dict) and set(c) == {"layer", "polygon"} and isinstance(c["layer"], str) \
                and c["layer"].endswith(".Cu") and isinstance(c["polygon"], list) and len(c["polygon"]) >= 3 \
                and all(_point(p) for p in c["polygon"])
            if not ok:
                out.append(f"{name}: {where}.corridors[{i}]: expected layer (a copper layer) and polygon (3 or more [x, y])")
        for i, v in enumerate(f.get("via_regions") or []):
            ok = isinstance(v, dict) and set(v) == {"center", "radius"} and _point(v["center"]) \
                and isinstance(v["radius"], (int, float)) and v["radius"] > 0
            if not ok:
                out.append(f"{name}: {where}.via_regions[{i}]: expected center [x, y] and radius above 0")
    return out


def load(path: Path) -> dict:
    path = Path(path)
    try:
        g = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except OSError as e:
        raise GuidesError([f"{path.name}: cannot read the file: {e}"]) from e
    except yaml.YAMLError as e:
        raise GuidesError([f"{path.name}: not valid YAML: {e}"]) from e
    bad = problems(g, path.name)
    if bad:
        raise GuidesError(bad)
    return g


def against_board(g: dict, nets: list[str], copper: list[str], name: str = "guides") -> tuple[list[str], list[str]]:
    """(errors, warnings) of a checked file against a board. A net that the board does not route is a warning, as
    in the older router; a corridor on a layer that the board does not have is an error."""
    errors, warnings = [], []
    for net, f in (g.get("nets") or {}).items():
        if net not in nets:
            warnings.append(f'{name}: nets."{net}": no net of this name with two or more pads; ignored')
            continue
        for i, c in enumerate(f.get("corridors") or []):
            if c["layer"] not in copper:
                errors.append(f'{name}: nets."{net}".corridors[{i}].layer: {c["layer"]} is not a copper layer of the board')
    return errors, warnings


def masks(g: dict, grid, pads, nets: list[str], copper: list[str]):
    """{net index: (L, H, W) bool where the net's tracks cost nothing extra}, {net index: (H, W) bool where its vias
    cost nothing extra}, as numpy arrays. Only nets with corridors or via regions."""
    H, W, p = grid.H, grid.W, grid.pitch
    ii, jj = np.mgrid[0:H, 0:W]
    X, Y = grid.x0 + jj * p, grid.y0 + ii * p
    tracks, vias = {}, {}
    for net, f in (g.get("nets") or {}).items():
        if net not in nets:
            continue
        k = nets.index(net)
        near = np.zeros((H, W), bool)
        for q in pads:
            if q.net == net:
                r = PAD_REACH + max(q.w, q.h) / 2
                near |= (X - q.x) ** 2 + (Y - q.y) ** 2 <= r * r
        if f.get("corridors"):
            m = np.zeros((len(copper), H, W), bool)
            for c in f["corridors"]:
                poly = np.array(c["polygon"], float)
                x0, y0 = poly.min(0)
                x1, y1 = poly.max(0)
                i0, i1 = max(0, int((y0 - grid.y0) / p) - 1), min(H, int((y1 - grid.y0) / p) + 2)
                j0, j1 = max(0, int((x0 - grid.x0) / p) - 1), min(W, int((x1 - grid.x0) / p) + 2)
                if i0 >= i1 or j0 >= j1:
                    continue
                pts = np.stack([X[i0:i1, j0:j1].ravel(), Y[i0:i1, j0:j1].ravel()], 1)
                inside = MplPath(poly).contains_points(pts, radius=p).reshape(i1 - i0, j1 - j0)
                m[copper.index(c["layer"]), i0:i1, j0:j1] |= inside
            tracks[k] = m | near[None]
        if f.get("via_regions"):
            m = near.copy()
            for v in f["via_regions"]:
                (cx, cy), r = v["center"], v["radius"]
                m |= (X - cx) ** 2 + (Y - cy) ** 2 <= r * r
            vias[k] = m
    return tracks, vias


def first(g: dict, nets: list[str]) -> tuple[list[int], set[int]]:
    """(net indices to route first, in order: ordered nets by order, then the other held nets), {held net indices}."""
    f = {n: v for n, v in (g.get("nets") or {}).items() if n in nets}
    ordered = sorted((v["order"], n) for n, v in f.items() if "order" in v)
    held = [n for n, v in sorted(f.items()) if v.get("lock_on_success") and "order" not in v]
    seq = [n for _, n in ordered] + held
    return [nets.index(n) for n in seq], {nets.index(n) for n, v in f.items() if v.get("lock_on_success")}
