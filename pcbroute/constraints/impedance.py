"""Track impedance: the IPC-2141 closed forms, and our own numerical field solution.

Units: mm and ohm. w track width, h height of the track over its plane, b spacing of the two planes of a stripline,
t copper thickness, er relative permittivity, s edge-to-edge gap of a pair. The stripline track is midway between
its planes.

The simple model (`*_ipc`) gives a width quickly, but only inside a limited range. The accurate model (`*_z0`,
`*_zdiff`) solves the two-dimensional electrostatic problem by the method of moments:

1. A lossless line in the quasi-static limit has Z0 = 1 / (c * sqrt(C * C_air)). C is its capacitance per length.
   C_air is the capacitance of the same conductors without the dielectric.
2. Divide the track surface into flat panels. Each panel has a constant, unknown charge per length.
3. The track potential is 1 V. This gives one linear equation for each panel. Solve them and add the charges.
4. The Green's function contains the planes and the dielectric, so only the track surface has panels.

Green's function of the microstrip. Put a line charge at height a over a slab of thickness h on a plane, and
transform along x. A wave exp(-k y) that comes down on the slab is reflected by the factor
R = (1 - er coth kh) / (1 + er coth kh). With K = (1 - er) / (1 + er) and u = exp(-2kh) this is

    R = (K - u) / (1 - K u) = K - (1 - K^2) * sum over n >= 1 of K^(n-1) u^n

Each u^n moves an image charge down by 2h. Thus the images are K at depth a below the slab surface, and
-(1 - K^2) K^(n-1) at depth a + 2nh. Their sum is -1. For er = 1 only the plane image -1 remains.

Green's function of the stripline. The images repeat with the period 2b. Their sum has the closed form
ln[(cosh(pi x/b) + cos(pi (y+y')/b)) / (cosh(pi x/b) - cos(pi (y-y')/b))] / 2, with y measured from the mid-plane.

A pair in the odd mode has 0 V on its symmetry plane. Each charge thus has a mirror image of the opposite sign, and
Zdiff = 2 * Zodd. docs/design/IMPEDANCE_SOURCES.md gives the sources, the accuracy and the limits.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

C0 = 299792458.0  # m/s
EPS0 = 8.8541878128e-12  # F/m
PANEL_GROWTH = 1.6  # size ratio of adjacent panels; nearer to 1 is finer. See the convergence table in the design note
IMAGE_TOL = 1e-6  # stop the dielectric image series at this charge
MAX_MODEL_DEVIATION = 0.10
# Four-point Gauss-Legendre rule on -1..1, with weights that give the mean
_A, _B = 3 / 7, 2 / 7 * math.sqrt(6 / 5)
GAUSS_NODES = np.array([-math.sqrt(_A + _B), -math.sqrt(_A - _B), math.sqrt(_A - _B), math.sqrt(_A + _B)])
GAUSS_WEIGHTS = np.array([18 - math.sqrt(30), 18 + math.sqrt(30), 18 + math.sqrt(30), 18 - math.sqrt(30)]) / 72


# Simple model: IPC-2141 closed forms

def microstrip_ipc(w: float, h: float, t: float, er: float) -> float:
    return 87 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))


def stripline_ipc(w: float, b: float, t: float, er: float) -> float:
    return 60 / math.sqrt(er) * math.log(1.9 * b / (0.8 * w + t))


def microstrip_diff_ipc(w: float, s: float, h: float, t: float, er: float) -> float:
    return 2 * microstrip_ipc(w, h, t, er) * (1 - 0.48 * math.exp(-0.96 * s / h))


def stripline_diff_ipc(w: float, s: float, b: float, t: float, er: float) -> float:
    return 2 * stripline_ipc(w, b, t, er) * (1 - 0.374 * math.exp(-2.9 * s / b))


def valid_microstrip(w: float, h: float, er: float) -> bool:
    return 0.1 < w / h < 2.0 and 1 < er < 15


def valid_stripline(w: float, b: float, t: float) -> bool:
    return t < b and w / (b - t) < 0.35 and t / b < 0.25


# Accurate model: method of moments

def _graded(length: float, finest: float, coarsest: float, growth: float) -> np.ndarray:
    """Panel edges from 0 to length. The panels are small at both ends, where the charge density has its peaks."""
    half, sizes = length / 2, []
    size, total = min(finest, half), 0.0
    while total < half:
        sizes.append(size)
        total += size
        size = min(size * growth, coarsest)
    edges = np.concatenate([[0.0], np.cumsum(sizes)]) * (half / total)
    return np.concatenate([edges, length - edges[-2::-1]])


def _panels(w: float, t: float, scale: float, growth: float) -> np.ndarray:
    """Panels (x1, y1, x2, y2) on the rectangle 0 <= x <= w, 0 <= y <= t. t = 0 gives one strip."""
    finest = (growth - 1) * (min(w, t) / 8 if t > 1e-4 * w else w / 1000)
    x = _graded(w, finest, scale * (growth - 1), growth)
    flat = np.zeros(len(x) - 1)
    bottom = np.column_stack([x[:-1], flat, x[1:], flat])
    if t <= 0:
        return bottom
    y = _graded(t, finest, scale * (growth - 1), growth)
    zero = np.zeros(len(y) - 1)
    left = np.column_stack([zero, y[:-1], zero, y[1:]])
    return np.vstack([bottom, bottom + [0, t, 0, t], left, left + [w, 0, w, 0]])


def _centres(panels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return (panels[:, 0] + panels[:, 2]) / 2, (panels[:, 1] + panels[:, 3]) / 2


def _log_mean(px, py, panels: np.ndarray) -> np.ndarray:
    """Mean of ln(distance) from each point to each panel, exact. px, py: any shape + (1,); result: shape + (panels,)."""
    x1, y1, x2, y2 = panels.T
    length = np.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    along, off = (px - x1) * ux + (py - y1) * uy, np.abs((py - y1) * ux - (px - x1) * uy)
    far = length - along  # the integral of ln sqrt(v^2 + off^2) for v from -along to far
    tiny = 1e-300
    return (0.5 * (far * np.log(far * far + off * off + tiny) + along * np.log(along * along + off * off + tiny))
            + off * (np.arctan2(far, off) + np.arctan2(along, off))) / length - 1


def _solve(matrix: np.ndarray) -> np.ndarray:
    """Solve matrix * x = 1 by Gauss-Jordan elimination with row pivots.

    This module uses no BLAS or LAPACK call (linalg, @, dot, tensordot). In some environments torch and the numpy BLAS
    load two copies of the OpenMP runtime, and the first BLAS call after `import torch` then stops the process."""
    m = np.column_stack([matrix, np.ones(len(matrix))])
    for i in range(len(matrix)):
        p = i + int(np.argmax(np.abs(m[i:, i])))
        if p != i:
            m[[i, p]] = m[[p, i]]
        row = m[i, i:] / m[i, i]
        m[:, i:] -= m[:, i, None] * row
        m[i, i:] = row
    return m[:, -1]


def _capacitance(matrix: np.ndarray) -> float:
    """C / eps0 of a conductor at 1 V. matrix: 2 pi eps0 * potential at each panel centre of unit charge on each panel."""
    return 2 * math.pi * float(_solve(matrix).sum())


def _z0(c_rel: float, c_air: float) -> float:
    return 1 / (C0 * EPS0 * math.sqrt(c_rel * c_air))


def _check(**dims: float) -> None:
    for name, v in dims.items():
        if not math.isfinite(v) or v < 0 or (v == 0 and name != "t") or (name == "er" and v < 1):
            raise ValueError(f"invalid {name}: {v}")


@lru_cache(maxsize=4096)
def _microstrip(w: float, s: float | None, h: float, t: float, er: float, growth: float = PANEL_GROWTH) -> float:
    panels = _panels(w, t, h, growth)  # y = 0 is the surface of the dielectric
    cx, cy = _centres(panels)
    x, y = cx[:, None], cy[:, None]
    # for a pair, the mirror track of opposite charge is at the left: it sees the point x as the track sees -s - x
    sides = [(x, 1.0)] if s is None else [(x, 1.0), (-s - x, -1.0)]

    def near(height):
        return sum(sign * _log_mean(px, height, panels) for px, sign in sides)

    # an image at depth d sees the point at height y as the track sees a point at height -y - d
    direct, image0, image1 = near(y), near(-y), near(-y - 2 * h)
    air = _capacitance(image1 - direct)
    if er == 1:
        return _z0(air, air)

    k = (1 - er) / (1 + er)
    charges = [k, -(1 - k * k)]
    while abs(charges[-1]) > IMAGE_TOL:
        charges.append(charges[-1] * k)
    charges[-1] += -1 - sum(charges)  # the part that the series leaves out
    far = np.array(charges[2:])[:, None, None]
    # An image at a depth of 4h or more is far from each panel. The mean of ln over a panel with the complex length d,
    # seen from the distance z, is ln z - d^2 / (24 z^2) - ... The next term is below 1e-5.
    d2 = (panels[:, 2] - panels[:, 0]) ** 2 - (panels[:, 3] - panels[:, 1]) ** 2
    dy2 = (y + cy + 2 * h * np.arange(2, len(charges))[:, None, None]) ** 2
    rest = 0.0
    for px, sign in sides:
        dx2 = (px - cx) ** 2
        r2 = dx2 + dy2
        rest = rest + sign * (far * (np.log(r2) / 2 - d2 / 24 * (dx2 - dy2) / (r2 * r2))).sum(0)
    return _z0(_capacitance(-direct - charges[0] * image0 - charges[1] * image1 - rest), air)


@lru_cache(maxsize=4096)
def _stripline(w: float, s: float | None, b: float, t: float, er: float, growth: float = PANEL_GROWTH) -> float:
    panels = _panels(w, t, b / 2, growth) - [0, t / 2, 0, t / 2]  # y = 0 is the mid-plane
    x1, y1, x2, y2 = panels.T
    qx = (x1 + x2)[:, None] / 2 + (x2 - x1)[:, None] / 2 * GAUSS_NODES
    qy = (y1 + y2)[:, None] / 2 + (y2 - y1)[:, None] / 2 * GAUSS_NODES

    def smooth(dx, dy_same, dy_sum):
        """The Green's function without its three nearest charges, which _log_mean integrates exactly."""
        c = np.pi / b
        # cosh(u) - cos(v) = 2 (sinh^2(u/2) + sin^2(v/2)) keeps its accuracy near the charge
        sh = np.sinh(np.minimum(np.abs(c * dx / 2), 300)) ** 2
        num, den = sh + np.cos(c * dy_sum / 2) ** 2, sh + np.sin(c * dy_same / 2) ** 2
        r2 = dx * dx + dy_same ** 2
        up, down = dx * dx + (b - dy_sum) ** 2, dx * dx + (b + dy_sum) ** 2
        return 0.5 * (np.log(num / den) + np.log(r2) - np.log(up) - np.log(down))

    def potential(x, y):
        def one(px):
            rest = (smooth(px[..., None] - qx, y[..., None] - qy, y[..., None] + qy) * GAUSS_WEIGHTS).sum(-1)
            return rest - _log_mean(px, y, panels) + _log_mean(px, b - y, panels) + _log_mean(px, -b - y, panels)
        return one(x) if s is None else one(x) - one(-s - x)

    air = _capacitance(potential(*(c[:, None] for c in _centres(panels))))
    return _z0(er * air, air)


def microstrip_z0(w: float, h: float, t: float, er: float) -> float:
    _check(w=w, h=h, t=t, er=er)
    return _microstrip(w, None, h, t, er)


def microstrip_zdiff(w: float, s: float, h: float, t: float, er: float) -> float:
    _check(w=w, s=s, h=h, t=t, er=er)
    return 2 * _microstrip(w, s, h, t, er)


def stripline_z0(w: float, b: float, t: float, er: float) -> float:
    _check(w=w, b=b, t=t, er=er)
    if t >= b:
        raise ValueError("the copper is thicker than the plane spacing")
    return _stripline(w, None, b, t, er)


def stripline_zdiff(w: float, s: float, b: float, t: float, er: float) -> float:
    _check(w=w, s=s, b=b, t=t, er=er)
    if t >= b:
        raise ValueError("the copper is thicker than the plane spacing")
    return 2 * _stripline(w, s, b, t, er)


# Width for a target

def solve_width(z_target: float, z_of_w, lo: float = 0.01, hi: float = 20.0) -> float:
    """Width at which the decreasing function z_of_w equals z_target, by bisection."""
    if not z_of_w(lo) >= z_target >= z_of_w(hi):
        raise ValueError(f"no width from {lo} to {hi} mm gives {z_target} ohm")
    while hi - lo > 1e-12 * hi:
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            break
        lo, hi = (mid, hi) if z_of_w(mid) > z_target else (lo, mid)
    return (lo + hi) / 2


def width_for_z0(z0: float, kind: str, h: float, t: float, er: float, gap: float | None = None) -> dict:
    """Track width for an impedance from the IPC-2141 form, with a check against the accurate model.

    kind: microstrip, microstrip_diff, stripline or stripline_diff. For a stripline, h is the plane spacing b.
    valid_range is true if the width is inside the IPC-2141 range and the two models agree within 10 %.
    model_deviation is |IPC - accurate| / accurate.
    """
    models = {"microstrip": (microstrip_ipc, microstrip_z0), "stripline": (stripline_ipc, stripline_z0),
              "microstrip_diff": (microstrip_diff_ipc, microstrip_zdiff),
              "stripline_diff": (stripline_diff_ipc, stripline_zdiff)}
    if kind not in models:
        raise ValueError(f"unknown line kind: {kind}")
    if kind.endswith("_diff") and gap is None:
        raise ValueError(f"{kind} needs a gap")
    args = (gap, h, t, er) if kind.endswith("_diff") else (h, t, er)
    simple, accurate = models[kind]
    w = solve_width(z0, lambda x: simple(x, *args))
    exact = accurate(w, *args)
    deviation = abs(simple(w, *args) - exact) / exact
    in_range = valid_microstrip(w, h, er) if kind.startswith("microstrip") else valid_stripline(w, h, t)
    return {"width_mm": w, "valid_range": in_range and deviation <= MAX_MODEL_DEVIATION, "model_deviation": deviation}
