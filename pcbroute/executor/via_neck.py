"""Via neck rule: a via of another net may hole a bus pour only where enough bus copper is left across it.

Rule (constraints YAML `via_necks:`; one entry per bus net):
  net: M1_LS                        # the pour's net
  min_mm: 1.4                       # weighted copper left across the bus at the via (and at +/- probe_mm)
  across: y                         # measure along y (bus runs along x) or x
  weights: {F.Cu: 1.0, In4.Cu: 0.434}  # first layer defines the bus band; others count by copper weight
  probe_mm: 0.3                     # optional
  window: [x0, y0, x1, y1]          # optional (board mm): where the bus is; vias outside are ignored and the
                                    # copper is counted only inside it (parts of the pour that are not the bus)

Copper left at a probe line = (bus run through the via on the first layer, intersected with each layer's fill,
minus every foreign via's antipad) x weight, summed over layers. Fills come from the board as loaded, so it
must be refilled before routing. Same measure as the OpenESC dual_smd `bus_check`, without its fallback rule.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from matplotlib.path import Path as MPath

from ..io import sexpr

STEP = 0.02
REACH = 6.0  # mm searched each way for the bus band


class ViaNecks:
    def __init__(self, board: Path, rules: list[dict]):
        root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
        self.rules = []
        for rule in rules:
            polys: dict[str, list[MPath]] = {}
            clr = 0.0
            for z in root.children("zone"):
                nn = z.child("net_name")
                if z.child("keepout") is not None or nn is None or sexpr.unquote(nn[1]) != rule["net"]:
                    continue
                cp = z.child("connect_pads")
                c = cp.child("clearance") if cp is not None else None
                clr = max(clr, float(c[1]) if c is not None else 0.0)
                for fp in z.children("filled_polygon"):
                    pts = [(float(p[1]), float(p[2])) for p in fp.child("pts").children("xy")]
                    polys.setdefault(sexpr.unquote(fp.child("layer")[1]), []).append(MPath(pts))
            weights = rule.get("weights") or {next(iter(polys), "F.Cu"): 1.0}
            self.rules.append({"net": rule["net"], "min": float(rule["min_mm"]), "across_y": rule.get("across", "y") == "y",
                               "probe": float(rule.get("probe_mm", 0.3)), "w": weights, "polys": polys, "clr": clr,
                               "window": rule.get("window")})

    def _inside(self, polys, pts) -> np.ndarray:
        m = np.zeros(len(pts), bool)
        for p in polys:
            m |= p.contains_points(pts)
        return m

    def left_at(self, rule, along: float, at: float, vias) -> float | None:
        """Copper left across the bus on the probe line `along` (x for an x-running bus), through `at`.
        None if `at` is not on the bus there."""
        t = np.arange(at - REACH, at + REACH, STEP)
        xy = lambda: np.column_stack([np.full_like(t, along), t] if rule["across_y"] else [t, np.full_like(t, along)])  # noqa: E731
        pts = xy()
        layers = list(rule["w"])
        holes = np.zeros(len(t), bool)
        for v in vias:  # shortcut: every via is treated as through (holes every layer); fine for through-only boards
            r = v.diameter_mm / 2 + rule["clr"]
            holes |= np.hypot(pts[:, 0] - v.x_mm, pts[:, 1] - v.y_mm) < r
        first = self._inside(rule["polys"].get(layers[0], []), pts)
        band = first | holes  # antipads already cut into a refilled pour still belong to the bus run
        i = int(round((at - t[0]) / STEP))
        if not band[i]:
            return None
        lo, hi = i, i  # the contiguous bus run through the via
        while lo > 0 and band[lo - 1]:
            lo -= 1
        while hi < len(band) - 1 and band[hi + 1]:
            hi += 1
        sel = np.zeros(len(t), bool)
        sel[lo:hi + 1] = True
        if rule["window"]:
            x0, y0, x1, y1 = rule["window"]
            sel &= (pts[:, 1] >= y0) & (pts[:, 1] <= y1) if rule["across_y"] else (pts[:, 0] >= x0) & (pts[:, 0] <= x1)
        if not (sel & first).any():
            return None  # the run is only antipads: the via is off the bus
        left = 0.0
        for layer in layers:
            on = sel & ~holes & self._inside(rule["polys"].get(layer, []), pts)
            left += on.sum() * STEP * float(rule["w"][layer])
        return left

    def violations(self, vias) -> list[tuple]:
        """[(bus net, via net, x, y, copper left)] for foreign vias on a bus that leave less than min_mm."""
        out = []
        for rule in self.rules:
            first = rule["polys"].get(next(iter(rule["w"])), [])
            foreign = [v for v in vias if v.net_name != rule["net"]]
            if not first or not foreign:
                continue
            ext = [p.get_extents() for p in first]
            win = rule["window"]
            for v in foreign:
                if win and not (win[0] <= v.x_mm <= win[2] and win[1] <= v.y_mm <= win[3]):
                    continue
                if not any(e.x0 - 1 <= v.x_mm <= e.x1 + 1 and e.y0 - 1 <= v.y_mm <= e.y1 + 1 for e in ext):
                    continue
                along, at = (v.x_mm, v.y_mm) if rule["across_y"] else (v.y_mm, v.x_mm)
                near = [u for u in foreign if abs((u.x_mm if rule["across_y"] else u.y_mm) - along) < rule["probe"] + 1.0]
                vals = [x for d in (-rule["probe"], 0.0, rule["probe"])
                        if (x := self.left_at(rule, along + d, at, near)) is not None]
                if vals and min(vals) < rule["min"]:
                    out.append((rule["net"], v.net_name, round(v.x_mm, 2), round(v.y_mm, 2), round(min(vals), 2)))
        return out
