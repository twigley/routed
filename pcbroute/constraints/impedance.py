"""Trace impedance: IPC-2141 closed forms (used for synthesis) plus KiCad PCB Calculator's
Hammerstad-Jensen microstrip and Wheeler stripline (ported from pcb_calculator/transline, used as the
cross-check). Lengths in mm. Each synthesis result carries a validity flag for its formula's range.
"""
from __future__ import annotations

import math

ZF0 = 376.730313668  # free-space wave impedance (ohm)


# --- IPC-2141 ---------------------------------------------------------------------------------------
def microstrip_ipc(w: float, h: float, t: float, er: float) -> float:
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))


def stripline_ipc(w: float, b: float, t: float, er: float) -> float:
    """Symmetric stripline, b = plane-to-plane dielectric thickness."""
    return 60.0 / math.sqrt(er) * math.log(1.9 * b / (0.8 * w + t))


def microstrip_diff_ipc(w: float, s: float, h: float, t: float, er: float) -> float:
    return 2 * microstrip_ipc(w, h, t, er) * (1 - 0.48 * math.exp(-0.96 * s / h))


def stripline_diff_ipc(w: float, s: float, b: float, t: float, er: float) -> float:
    return 2 * stripline_ipc(w, b, t, er) * (1 - 0.347 * math.exp(-2.9 * s / b))


def valid_microstrip(w: float, h: float, er: float) -> bool:
    return 0.1 <= w / h <= 2.0 and 1.0 <= er <= 15.0


def valid_stripline(w: float, b: float, t: float) -> bool:
    return w / (b - t) < 0.35 and t / b < 0.25


# --- KiCad PCB Calculator (reference) ------------------------------------------------------------
def microstrip_hj(w: float, h: float, t: float, er: float) -> float:
    """Hammerstad-Jensen static Z0, no cover, no dispersion (KiCad MICROSTRIP::microstrip_Z0)."""
    def z0_h(u):
        f = 6.0 + (2 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
        return ZF0 / (2 * math.pi) * math.log(f / u + math.sqrt(1 + 4 / (u * u)))

    def du(u, th, e):
        if th <= 0:
            return 0.0
        d = th / math.pi * math.log(1 + 4 * math.e * math.tanh(math.sqrt(6.517 * u)) ** 2 / th)
        return 0.5 * d * (1 + 1 / math.cosh(math.sqrt(e - 1)))

    u, th = w / h, t / h
    u_r = u + du(u, th, er)
    a = 1 + math.log((u_r ** 4 + u_r ** 2 / 2704) / (u_r ** 4 + 0.432)) / 49 + math.log(1 + u_r ** 3 / 5929.741) / 18.7
    b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
    q = (1 + 10 / u_r) ** (-a * b) - (2 * math.log(2) / math.pi) * th / math.sqrt(u_r)
    er_eff_t = 0.5 * (er + 1) + 0.5 * q * (er - 1)
    return z0_h(u_r) / math.sqrt(er_eff_t)


def stripline_kicad(w: float, b: float, t: float, er: float) -> float:
    """Symmetric stripline (KiCad STRIPLINE::lineImpedance with height = b)."""
    hmt = b - t
    if w / hmt >= 0.35:
        zl = w + (2 * b * math.log((2 * b - t) / hmt) - t * math.log(b * b / hmt / hmt - 1)) / math.pi
        return ZF0 * hmt / math.sqrt(er) / 4 / zl
    tdw = t / w if t <= w else w / t
    de = 1 + tdw / math.pi * (1 + math.log(4 * math.pi / tdw)) + 0.236 * tdw ** 1.65
    de *= (t if t > w else w) / 2
    return ZF0 / 2 / math.pi / math.sqrt(er) * math.log(4 * b / math.pi / de)


# --- synthesis ------------------------------------------------------------------------------------
def solve_width(z_target: float, z_of_w, lo: float = 0.01, hi: float = 20.0) -> float:
    """Width giving z_target for a Z(w) that decreases with w (bisection)."""
    if not (z_of_w(hi) <= z_target <= z_of_w(lo)):
        raise ValueError(f"target {z_target} ohm outside achievable range for widths {lo}-{hi} mm")
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if z_of_w(mid) > z_target else (lo, mid)
    return (lo + hi) / 2


def width_for_z0(z0: float, kind: str, h: float, t: float, er: float, gap: float | None = None) -> dict:
    """kind: microstrip | stripline (h = plane spacing b) | microstrip_diff | stripline_diff (needs gap)."""
    f = {"microstrip": lambda w: microstrip_ipc(w, h, t, er),
         "stripline": lambda w: stripline_ipc(w, h, t, er),
         "microstrip_diff": lambda w: microstrip_diff_ipc(w, gap, h, t, er),
         "stripline_diff": lambda w: stripline_diff_ipc(w, gap, h, t, er)}[kind]
    w = solve_width(z0, f)
    valid = valid_microstrip(w, h, er) if kind.startswith("microstrip") else valid_stripline(w, h, t)
    out = {"width_mm": w, "formula": f"IPC-2141 {kind}", "valid_range": valid}
    if kind in ("microstrip", "stripline"):
        # IPC-2141 drifts with thick copper (t/h) even inside its w/h range: report KiCad's value
        ref = (microstrip_hj if kind == "microstrip" else stripline_kicad)(w, h, t, er)
        out.update(kicad_z0=ref, kicad_deviation=abs(z0 - ref) / ref)
        out["valid_range"] = valid and out["kicad_deviation"] <= 0.10
    return out
