"""Via necks (`via_necks` in a rules file): a via of another net may hole a bus pour only where enough of the bus
copper is left across it. Both routers use this module (the older one through executor/via_neck.py).

Rule (one entry per bus net):
  net: M1_LS                        # the pour's net
  min_mm: 1.4                       # weighted copper left across the bus at the via (and at +/- probe_mm)
  across: y                         # measure along y (bus runs along x) or x
  weights: {F.Cu: 1.0, In4.Cu: 0.434}  # first layer defines the bus band; others count by copper weight
  probe_mm: 0.3                     # optional
  window: [x0, y0, x1, y1]          # optional (board mm): where the bus is; vias outside are ignored and the
                                    # copper is counted only inside it (parts of the pour that are not the bus)

Copper left at a probe line = (bus run through the via on the first layer, intersected with each layer's fill,
minus every foreign via's antipad) x weight, summed over layers. Fills come from the board as loaded, so refill it
before routing. A zone with no fill on a layer counts its outline there (the router then warns). Same measure as
the OpenESC dual_smd `bus_check`, without its fallback rule.

The GPU router uses `ban`: the grid cells where one more via of another net would break a rule, given the vias that
are there. Two new vias can break a rule together, so the router also checks the routed vias with `bad` and
routes the guilty connections again (route.Router._neck_repair).
"""
from __future__ import annotations

from collections import namedtuple
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MPath

from ..io import sexpr
from .board import _net

STEP = 0.02
REACH = 6.0  # mm searched each way for the bus band
MARGIN = 0.05  # mm: the router's ban keeps this much above min_mm (its samples are not the check's samples)

V = namedtuple("V", "x_mm y_mm diameter_mm net_name")


def _via(v) -> V:
    """A via from the engine (diameter_mm), from verify.si_rules (width_mm) or a tuple (x, y, diameter, net)."""
    if hasattr(v, "diameter_mm"):
        return V(v.x_mm, v.y_mm, v.diameter_mm, v.net_name)
    if hasattr(v, "width_mm"):
        return V(v.x_mm, v.y_mm, v.width_mm, v.net_name)
    return V(float(v[0]), float(v[1]), float(v[2]), v[3])


def zone_fills(board: Path, net: str) -> tuple[dict, dict, float]:
    """({layer: [fill polygons]}, {layer: [outline polygons]}, the zones' pad clearance) of the net's pours."""
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    fills: dict[str, list] = {}
    outlines: dict[str, list] = {}
    clr = 0.0
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    for z in root.children("zone"):
        nn = z.child("net_name")  # KiCad 9 and older: (net 5) (net_name "X"); KiCad 10: (net "X")
        name = sexpr.unquote(nn[1]) if nn is not None and len(nn) > 1 else _net(z, codes)
        if z.child("keepout") is not None or name != net:
            continue
        cp = z.child("connect_pads")
        c = cp.child("clearance") if cp is not None else None
        clr = max(clr, float(c[1]) if c is not None else 0.0)
        for fp in z.children("filled_polygon"):
            pts = [(float(p[1]), float(p[2])) for p in fp.child("pts").children("xy")]
            fills.setdefault(sexpr.unquote(fp.child("layer")[1]), []).append(pts)
        poly = z.child("polygon")
        lay = z.child("layer") or z.child("layers")
        if poly is not None and poly.child("pts") is not None and lay is not None:
            pts = [(float(p[1]), float(p[2])) for p in poly.child("pts").children("xy")]
            for name in (sexpr.unquote(x) for x in lay[1:]):
                outlines.setdefault(name, []).append(pts)
    return fills, outlines, clr


class ViaNecks:
    def __init__(self, board: Path, rules: list[dict]):
        self.rules, self.unfilled = [], []
        for rule in rules:
            fills, outlines, clr = zone_fills(board, rule["net"])
            weights = rule.get("weights") or {next(iter(fills or outlines), "F.Cu"): 1.0}
            polys = {}
            for layer in weights:
                if fills.get(layer):
                    polys[layer] = [MPath(p) for p in fills[layer]]
                elif outlines.get(layer):  # not filled: the outline (no antipads of the old vias cut in)
                    polys[layer] = [MPath(p) for p in outlines[layer]]
                    self.unfilled.append((rule["net"], layer))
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
        vias = [_via(v) for v in vias]
        t = np.arange(at - REACH, at + REACH, STEP)
        pts = np.column_stack([np.full_like(t, along), t] if rule["across_y"] else [t, np.full_like(t, along)])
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

    def _candidates(self, rule, vias):
        """Indices of the foreign vias that the rule judges: in its window and near its bus."""
        first = rule["polys"].get(next(iter(rule["w"])), [])
        if not first:
            return []
        ext = [p.get_extents() for p in first]
        win = rule["window"]
        out = []
        for n, v in enumerate(vias):
            if v.net_name == rule["net"]:
                continue
            if win and not (win[0] <= v.x_mm <= win[2] and win[1] <= v.y_mm <= win[3]):
                continue
            if any(e.x0 - 1 <= v.x_mm <= e.x1 + 1 and e.y0 - 1 <= v.y_mm <= e.y1 + 1 for e in ext):
                out.append(n)
        return out

    def bad(self, vias) -> list[tuple]:
        """[(via index, bus net, copper left)] for each foreign via on a bus that leaves less than min_mm."""
        vias = [_via(v) for v in vias]
        out = []
        for rule in self.rules:
            foreign = [v for v in vias if v.net_name != rule["net"]]
            for n in self._candidates(rule, vias):
                v = vias[n]
                along, at = (v.x_mm, v.y_mm) if rule["across_y"] else (v.y_mm, v.x_mm)
                near = [u for u in foreign if abs((u.x_mm if rule["across_y"] else u.y_mm) - along) < rule["probe"] + 1.0]
                vals = [x for d in (-rule["probe"], 0.0, rule["probe"])
                        if (x := self.left_at(rule, along + d, at, near)) is not None]
                if vals and min(vals) < rule["min"]:
                    out.append((n, rule["net"], round(min(vals), 2)))
        return out

    def violations(self, vias) -> list[tuple]:
        """[(bus net, via net, x, y, copper left)] for foreign vias on a bus that leave less than min_mm."""
        vias = [_via(v) for v in vias]
        return [(net, vias[n].net_name, round(vias[n].x_mm, 2), round(vias[n].y_mm, 2), left)
                for n, net, left in self.bad(vias)]

    # --- the GPU router: where one more via may not go
    def ban(self, rule, x0: float, y0: float, pitch: float, H: int, W: int, vias, diameter: float) -> np.ndarray:
        """(H, W) bool: grid cells (centre x0 + j * pitch, y0 + i * pitch) where a new via of another net, of this
        diameter, would leave less than min_mm + MARGIN of the bus, with `vias` (the foreign vias there) counted."""
        out = np.zeros((H, W), bool)
        layers = list(rule["w"])
        first = rule["polys"].get(layers[0], [])
        if not first:
            return out
        vias = [v for v in (_via(u) for u in vias) if v.net_name != rule["net"]]
        ext = [p.get_extents() for p in first]
        ax0, ay0 = min(e.x0 for e in ext) - 1, min(e.y0 for e in ext) - 1
        ax1, ay1 = max(e.x1 for e in ext) + 1, max(e.y1 for e in ext) + 1
        if rule["window"]:
            wx0, wy0, wx1, wy1 = rule["window"]
            ax0, ay0, ax1, ay1 = max(ax0, wx0), max(ay0, wy0), min(ax1, wx1), min(ay1, wy1)
        if ax0 > ax1 or ay0 > ay1:
            return out
        j0, j1 = max(0, int(np.ceil((ax0 - x0) / pitch))), min(W - 1, int(np.floor((ax1 - x0) / pitch)))
        i0, i1 = max(0, int(np.ceil((ay0 - y0) / pitch))), min(H - 1, int(np.floor((ay1 - y0) / pitch)))
        if j0 > j1 or i0 > i1:
            return out
        xs, ys = x0 + np.arange(j0, j1 + 1) * pitch, y0 + np.arange(i0, i1 + 1) * pitch
        # in the rule's frame: `along` runs with the bus, `at` across it
        along_c, at_c = (xs, ys) if rule["across_y"] else (ys, xs)
        lo_t, hi_t = (ay0, ay1) if rule["across_y"] else (ax0, ax1)
        win_lo, win_hi = (rule["window"][1], rule["window"][3]) if rule["window"] and rule["across_y"] else \
            (rule["window"][0], rule["window"][2]) if rule["window"] else (-np.inf, np.inf)
        t = np.arange(lo_t - 1.0, hi_t + 1.0 + STEP, STEP)
        nt = len(t)
        probes = (-rule["probe"], 0.0, rule["probe"])
        lines = (along_c[:, None] + np.array(probes)[None]).ravel()  # (columns x 3)
        nl = len(lines)
        A = np.repeat(lines, nt)
        T = np.tile(t, nl)
        pts = np.column_stack([A, T] if rule["across_y"] else [T, A])
        fill = {l: self._inside(rule["polys"].get(l, []), pts).reshape(nl, nt) for l in layers}
        holes = np.zeros((nl, nt), bool)
        for v in vias:
            r = v.diameter_mm / 2 + rule["clr"]
            va, vt = (v.x_mm, v.y_mm) if rule["across_y"] else (v.y_mm, v.x_mm)
            dx = lines - va
            hit = np.abs(dx) < r
            if hit.any():
                half = np.sqrt(np.maximum(r * r - dx[hit] ** 2, 0.0))
                holes[hit] |= np.abs(t[None] - vt) < half[:, None]
        B0 = fill[layers[0]] | holes
        idx = np.arange(nt)
        # runstart[k]: first index of the B0 run that holds k (k + 1 if B0[k] is false); runend likewise
        runstart = np.maximum.accumulate(np.where(B0, 0, idx + 1), axis=1)
        runend = np.flip(np.minimum.accumulate(np.flip(np.where(B0, nt - 1, idx - 1), 1), axis=1), 1)
        cum = lambda m: np.concatenate([np.zeros((nl, 1)), np.cumsum(m, 1)], 1)  # noqa: E731
        c_first = cum(fill[layers[0]])
        c_left = sum(float(rule["w"][l]) * cum(fill[l] & ~holes) for l in layers)
        r_new = diameter / 2 + rule["clr"]
        wlo = max(0, int(np.ceil((win_lo - t[0]) / STEP - 1e-9))) if np.isfinite(win_lo) else 0
        whi = min(nt - 1, int(np.floor((win_hi - t[0]) / STEP + 1e-9))) if np.isfinite(win_hi) else nt - 1
        reach = int(round(REACH / STEP))
        iy = np.clip(np.round((at_c - t[0]) / STEP).astype(int), 0, nt - 1)  # the via's sample on each line
        worst = np.full((len(along_c), len(at_c)), np.inf)
        rows = np.arange(len(along_c))
        for p, d in enumerate(probes):
            li = rows * 3 + p  # this probe's line of each column
            c = np.sqrt(r_new * r_new - d * d) if abs(d) < r_new else None
            L = li[:, None]
            if c is not None:
                a = np.clip(np.ceil((at_c - c - t[0]) / STEP - 1e-9).astype(int), 0, nt - 1)[None].repeat(len(li), 0)
                b = np.clip(np.floor((at_c + c - t[0]) / STEP + 1e-9).astype(int), 0, nt - 1)[None].repeat(len(li), 0)
                a, b = np.minimum(a, iy[None]), np.maximum(b, iy[None])
                lo = np.where(a > 0, runstart[L, np.maximum(a - 1, 0)], a)
                lo = np.minimum(lo, a)
                hi = np.where(b < nt - 1, runend[L, np.minimum(b + 1, nt - 1)], b)
                hi = np.maximum(hi, b)
                on = np.ones_like(a, bool)
            else:
                Y = iy[None].repeat(len(li), 0)
                on = B0[L, Y]
                lo, hi = runstart[L, Y], runend[L, Y]
                a = b = None
            lo = np.maximum(lo, iy[None] - reach)
            hi = np.minimum(hi, iy[None] + reach)
            lo, hi = np.maximum(lo, wlo), np.minimum(hi, whi)
            ok = on & (hi >= lo)
            lo1, hi1 = np.clip(lo, 0, nt - 1), np.clip(hi, 0, nt - 1) + 1
            has_first = (c_first[L, hi1] - c_first[L, lo1]) > 0
            left = c_left[L, hi1] - c_left[L, lo1]
            if a is not None:  # the new antipad's samples are not copper
                ca, cb = np.maximum(a, lo1), np.minimum(b + 1, hi1)
                left = left - np.where(cb > ca, c_left[L, np.clip(cb, 0, nt)] - c_left[L, np.clip(ca, 0, nt)], 0.0)
            left = left * STEP
            val = np.where(ok & has_first, left, np.inf)
            worst = np.minimum(worst, val)
        bad = worst < rule["min"] + MARGIN  # (columns, rows) in the rule's frame
        if rule["across_y"]:
            out[i0:i1 + 1, j0:j1 + 1] = bad.T
        else:
            out[i0:i1 + 1, j0:j1 + 1] = bad
        return out
