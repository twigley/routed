"""Opt-in placement trials. Geometry checks and the final route still decide acceptance."""
from __future__ import annotations

import math
import os
import time

import numpy as np


def enabled(name):
    return os.environ.get("PCBROUTE_PLACE_" + name) == "1"


def capacity(problem, shape, step, layers, pitch):
    """Available fraction of candidate tracks per bin, estimated on a 4x4 subgrid.

    The caller already discounts plane layers. Reserve pad copper and frame obstacles
    once per affected layer, including overlapping obstructions and board cutouts.
    """
    from .placer import pad_boxes

    x0, y0, x1, y1 = problem.outline
    h, w = shape
    k = 4
    unit = step / k
    xs = x0 + (np.arange(w * k) + 0.5) * unit
    ys = y0 + (np.arange(h * k) + 0.5) * unit
    points = np.stack(np.meshgrid(xs, ys), axis=-1).reshape(-1, 2)
    valid = (points[:, 0] <= x1) & (points[:, 1] <= y1)
    if problem.shape:
        valid &= problem.shape[0].contains_points(points)
        for hole in problem.shape[1:]:
            valid &= ~hole.contains_points(points)
    free = np.tile(valid.reshape(h*k, w*k), (layers, 1, 1))

    def sides(bottom):
        return slice(None) if bottom is None else (-1 if bottom else 0)

    for side, polygon, _, _ in problem.obst:
        free[sides(side)] &= ~polygon.contains_points(points).reshape(h*k, w*k)
    for it in problem.items:
        available = free[sides(None if it.fp.tht else it.bottom)]
        for a, b, c, d in pad_boxes(it, it.x, it.y):
            left, right = np.searchsorted(xs, [a - pitch / 2, c + pitch / 2])
            top, bottom = np.searchsorted(ys, [b - pitch / 2, d + pitch / 2])
            available[..., top:bottom, left:right] = False
    # Keep the denominator finite even when a bin contains only pad copper.
    return np.maximum(free.reshape(layers, h, k, w, k).mean(axis=(0, 2, 4)), 1 / (layers * k * k))


def targets(problem, align, power):
    """Associate movable pads with signal mates or declared supply outputs."""
    result = {}
    for (_, pins), net in zip(problem.nets, problem._net_names):
        if net.startswith("\0") or net in problem.roles.ground:
            continue
        if net in problem.roles.power:
            if not power:
                continue
            sources = []
            for j, pad in pins:
                part = problem.nl.parts.get(problem.items[j].ref)
                if part and part.pins.get(pad, ("", "", ""))[1] == "power_out":
                    sources.append((j, pad))
            if not sources:
                sources = [(j, p) for j, p in pins if problem.items[j].fixed and problem.items[j].kind == "connector"]
            for i, pad in pins:
                if (i, pad) in sources:
                    continue
                choices = [(j, p) for j, p in sources if j != i]
                if choices:
                    j, p = min(choices, key=lambda q: math.dist(problem.pin_xy(i, pad), problem.pin_xy(*q)))
                    result.setdefault(i, []).append((pad, j, p, "power"))
        elif align and len(pins) == 2 and pins[0][0] != pins[1][0]:
            for (i, pad), (j, p) in (pins, pins[::-1]):
                result.setdefault(i, []).append((pad, j, p, "align"))
    return result


def refine(problem, assembly_gap, deadline):
    """One legal move per free part, at most 1 mm. Keep protected spacing and allow
    at most 5% extra local wire cost. These are experimental weights, not rules.
    """
    from .placer import _occ

    links = targets(problem, enabled("ALIGN"), enabled("POWER_ANCHORS"))
    floors = problem._spacing_floors(assembly_gap)
    moved = 0
    for i, goals in links.items():
        if deadline is not None and time.monotonic() >= deadline:
            break
        it = problem.items[i]
        if it.fixed or it.hold or it.anchor or it.ref in problem.roles.edge | problem.roles.corner:
            continue
        home = it.x, it.y
        others = [_occ(q) for j, q in enumerate(problem.items) if i != j]
        cost = problem.cost_of_moving(i)
        initial = cost()
        vectors = []
        moves = set()
        for pad, j, other, kind in goals:
            x, y = problem.pin_xy(i, pad)
            a, b = problem.pin_xy(j, other)
            dx, dy = a - x, b - y
            vectors.append((dx, dy, kind))
            if kind == "align":
                moves.add((dx, 0) if abs(dx) <= abs(dy) else (0, dy))
            else:
                # Leave room for rounding both axes to the 0.05 mm placement grid.
                scale = max(1, math.hypot(dx, dy) / 0.95)
                moves.add((dx / scale, dy / scale))

        def penalty(x, y):
            return sum(0.75 * math.hypot(a - x, b - y) if kind == "power"
                       else min(abs(a - x), abs(b - y)) for a, b, kind in vectors)

        best, pos = initial + penalty(0, 0), home
        for dx, dy in sorted(moves):
            x, y = round((home[0] + dx) * 20) / 20, round((home[1] + dy) * 20) / 20
            if math.dist(home, (x, y)) > 1.000001 or not problem._free(it, x, y, others):
                continue
            it.x, it.y = x, y
            wire = cost()
            score = wire + penalty(x - home[0], y - home[1])
            if score < best - 1e-6 and wire <= initial * 1.05 and problem._spacing_ok(i, floors):
                best, pos = score, (x, y)
        it.x, it.y = pos
        moved += pos != home
    return moved
