import math

import numpy as np
import pytest
from scipy.special import jv

from copperway.constraints import impedance as zi
from copperway.constraints import ipc2221


def test_ipc2221_known_point():
    # 1 A, 10 C rise, 1 oz (34.8 um = 1.370 mil) external: A = (1/(0.048*10^0.44))^(1/0.725) = 16.30 mil^2
    # -> 16.30 / 1.370 = 11.89 mil = 0.302 mm
    assert ipc2221.area_mil2(1, 10, True) == pytest.approx(16.30, rel=1e-3)
    assert ipc2221.width_mm(1, 10, 0.0348, True) == pytest.approx(0.3021, rel=1e-3)


def test_ipc2221_internal_wider_and_inverse():
    we, wi = ipc2221.width_mm(2, 20, 0.035, True), ipc2221.width_mm(2, 20, 0.035, False)
    assert wi > 2 * we  # k halves -> area grows by 2^(1/0.725) = 2.6x
    assert ipc2221.current_a(we, 20, 0.035, True) == pytest.approx(2, rel=1e-9)
    with pytest.raises(ValueError):
        ipc2221.width_mm(0, 10, 0.035)


@pytest.mark.parametrize("w,h,er", [(0.3, 0.2, 4.3), (1.0, 1.0, 4.5), (2.9, 1.6, 4.5)])
def test_microstrip_ipc_vs_field_solution(w, h, er):
    """IPC-2141 inside its valid range stays within 10% of the field solution."""
    assert zi.valid_microstrip(w, h, er)
    ipc, exact = zi.microstrip_ipc(w, h, 0.035, er), zi.microstrip_z0(w, h, 0.035, er)
    assert ipc == pytest.approx(exact, rel=0.10)


def test_microstrip_z0_reference_value():
    # Classic 50 ohm: FR4 er 4.5, h 1.6 mm, 35 um copper -> w ~ 2.9-3.0 mm
    w = zi.solve_width(50, lambda w: zi.microstrip_z0(w, 1.6, 0.035, 4.5))
    assert 2.8 < w < 3.1


@pytest.mark.parametrize("w,b,er", [(0.15, 0.5, 4.2), (0.2, 0.6, 4.0)])
def test_stripline_ipc_vs_field_solution(w, b, er):
    assert zi.valid_stripline(w, b, 0.0175)
    assert zi.stripline_ipc(w, b, 0.0175, er) == pytest.approx(zi.stripline_z0(w, b, 0.0175, er), rel=0.10)


def test_synthesis_roundtrip_and_flags():
    r = zi.width_for_z0(50, "microstrip", h=0.2, t=0.035, er=4.3)
    assert zi.microstrip_ipc(r["width_mm"], 0.2, 0.035, 4.3) == pytest.approx(50, abs=1e-6)
    assert r["valid_range"]
    d = zi.width_for_z0(90, "microstrip_diff", h=0.2, t=0.035, er=4.3, gap=0.15)
    assert zi.microstrip_diff_ipc(d["width_mm"], 0.15, 0.2, 0.035, 4.3) == pytest.approx(90, abs=1e-6)
    # far outside the range: 20 ohm on thin dielectric -> w/h > 2 -> flagged
    assert not zi.width_for_z0(20, "microstrip", h=0.1, t=0.035, er=4.3)["valid_range"]
    # narrow track, thick copper on thin dielectric (w/h = 0.17, t/h = 0.35): in the IPC range, but > 10% off -> flagged
    thin = zi.width_for_z0(90, "microstrip", h=0.1, t=0.035, er=4.3)
    assert zi.valid_microstrip(thin["width_mm"], 0.1, 4.3) and thin["model_deviation"] > 0.10 and not thin["valid_range"]
    with pytest.raises(ValueError):
        zi.width_for_z0(500, "microstrip", h=0.2, t=0.035, er=4.3)


@pytest.mark.xfail(strict=True, reason="pins the removed approximation: the field solution gives 60.0 ohm, so 8.3 %")
def test_old_thin_dielectric_flag():
    # thick copper on thin dielectric (t/h = 0.35). An independent finite-difference solution converges to 59.9 ohm
    thin = zi.width_for_z0(55, "microstrip", h=0.1, t=0.035, er=3.5)
    assert zi.valid_microstrip(thin["width_mm"], 0.1, 3.5) and thin["model_deviation"] > 0.10 and not thin["valid_range"]


# The accurate model against exact and independent results (docs/design/IMPEDANCE_SOURCES.md)

ETA0 = zi.C0 * 4e-7 * math.pi


def _k_ratio(k):
    """K(k') / K(k), with the complete elliptic integrals from the arithmetic-geometric mean."""
    def agm(a, b):
        while abs(a - b) > 1e-15 * a:
            a, b = (a + b) / 2, math.sqrt(a * b)
        return a
    return agm(1, math.sqrt(1 - k * k)) / agm(1, k)


@pytest.mark.parametrize("w", [0.05, 0.2, 1, 3])
def test_stripline_zero_thickness_exact(w):
    exact = ETA0 / 4 / math.sqrt(4.2) * _k_ratio(math.tanh(math.pi * w / 2))
    assert zi.stripline_z0(w, 1, 0, 4.2) == pytest.approx(exact, rel=1e-3)


@pytest.mark.parametrize("w,s", [(0.2, 0.05), (0.2, 0.2), (1, 0.2), (0.2, 2)])
def test_stripline_pair_zero_thickness_exact(w, s):
    k = math.tanh(math.pi * w / 2) / math.tanh(math.pi * (w + s) / 2)
    assert zi.stripline_zdiff(w, s, 1, 0, 1) == pytest.approx(ETA0 / 2 * _k_ratio(k), rel=1e-3)


@pytest.mark.parametrize("w,t", [(1, 0.05), (2, 0.1), (6, 0.5)])
def test_thick_stripline_parallel_plate_plus_fringe(w, t):
    """Wide thick track: two plate capacitors plus the exact fringe of a semi-infinite thick plate at each corner."""
    a = 1 / (1 - t)
    fringe = (2 * a * math.log(a + 1) - (a - 1) * math.log(a * a - 1)) / math.pi
    assert zi.stripline_z0(w, 1, t, 1) == pytest.approx(ETA0 / (4 * (w * a + fringe)), rel=1e-3)


@pytest.mark.parametrize("c", [1.2, 3, 30, 1000, 1e5])
def test_microstrip_air_zero_thickness_exact(c):
    """Schwarz-Christoffel map of the quarter plane with a slit. c is the free parameter: it gives w/h and Z0."""
    def mean(f, top=math.pi / 2, n=4000):
        return f(np.sin((np.arange(n) + 0.5) * top / n) ** 2).mean() * top
    p = mean(lambda q: np.sqrt(1 + (c - 1) * q)) / mean(lambda q: 1 / np.sqrt(1 + (c - 1) * q))
    h = mean(lambda q: 2 * (p - q) / np.sqrt(c - q))
    half = mean(lambda q: 2 * (p - 1 - (c - 1) * q) / np.sqrt(1 + (c - 1) * q), math.asin(math.sqrt((p - 1) / (c - 1))))
    exact = ETA0 / 2 * mean(lambda q: 1 / np.sqrt(c - q)) / mean(lambda q: 1 / np.sqrt(1 + (c - 1) * q))
    assert zi.microstrip_z0(2 * half / h, 1, 0, 1) == pytest.approx(exact, rel=1e-3)


@pytest.mark.parametrize("w,s", [(0.2, 0.2), (1, 0.2)])
def test_coplanar_pair_on_half_space_exact(w, s):
    """Plane far away: two coplanar strips between air and dielectric, where C / C_air = (1 + er) / 2 exactly."""
    exact = ETA0 / _k_ratio(s / (s + 2 * w)) / math.sqrt((1 + 4.3) / 2)
    assert zi.microstrip_zdiff(w, s, 300, 0, 4.3) == pytest.approx(exact, rel=1e-3)


@pytest.mark.parametrize("w,er", [(0.1, 4.3), (1, 4.3), (5, 4.3), (1, 14.9)])
def test_microstrip_dielectric_vs_spectral_solution(w, er):
    """Independent method for t = 0 and h = 1: a smooth charge basis (Chebyshev / edge singularity) and its potential in
    the Fourier domain, where the dielectric slab is exact and needs no image series."""
    a, top, n, order = w / 2, 2000.0, 80000, 6
    u = (np.arange(n) + 0.5) / n
    k, dk = top * u ** 2 / a, 2 * top * u / n / a  # the steps are small near k = 0, where the plane has its effect
    basis = [(-1) ** m * jv(2 * m, k * a) for m in range(order)]

    def cap(e):
        green = 1 / (k * (1 + e / np.tanh(k))) * dk / math.pi
        tail = 1 / (math.pi ** 2 * (1 + e) * top)  # from `top` to infinity, with the mean of the squared Bessel function
        m = np.array([[(p * q * green).sum() + tail for q in basis] for p in basis])
        # C = inverse(m)[0, 0], from the Schur complement of the block m[1:, 1:]
        v = m[1:, 0]
        return 1 / (m[0, 0] - (v * zi._solve(m[1:, 1:] / v[:, None])).sum())
    exact = 1 / (zi.C0 * zi.EPS0 * math.sqrt(cap(er) * cap(1)))
    assert zi.microstrip_z0(w, 1, 0, er) == pytest.approx(exact, rel=1e-3)


def test_field_solution_limits():
    # wide microstrip: C * h / (eps0 * w) falls to 1, the parallel-plate value
    ratio = [ETA0 / zi.microstrip_z0(w, 1, 0, 1) / w for w in (10, 30, 90)]
    assert ratio[0] > ratio[1] > ratio[2] > 1 and ratio[2] == pytest.approx(1, abs=0.05)
    # wide stripline: the fringe is constant, so each added width adds two parallel-plate capacitors
    added = ETA0 / zi.stripline_z0(6, 1, 0.2, 1) - ETA0 / zi.stripline_z0(4, 1, 0.2, 1)
    assert added == pytest.approx(4 * 2 / (1 - 0.2), rel=1e-3)
    # large gap: no coupling
    assert zi.microstrip_zdiff(0.3, 20, 0.2, 0.035, 4.3) == pytest.approx(2 * zi.microstrip_z0(0.3, 0.2, 0.035, 4.3), rel=1e-3)
    assert zi.stripline_zdiff(0.2, 5, 0.5, 0.035, 4.3) == pytest.approx(2 * zi.stripline_z0(0.2, 0.5, 0.035, 4.3), rel=1e-6)
    # er = 1 is the limit of the dielectric series, and t = 0 is the limit of a thin track
    assert zi.microstrip_z0(0.3, 0.2, 0.035, 1 + 1e-9) == pytest.approx(zi.microstrip_z0(0.3, 0.2, 0.035, 1), rel=1e-6)
    assert zi.microstrip_z0(0.3, 0.2, 1e-6, 4.3) == pytest.approx(zi.microstrip_z0(0.3, 0.2, 0, 4.3), rel=1e-3)


def test_field_solution_converges():
    for f, args in [(zi._microstrip, (0.3, None, 0.2, 0.035, 4.3)), (zi._microstrip, (0.1, 0.05, 0.1, 0.035, 4.3)),
                    (zi._stripline, (0.15, None, 0.5, 0.0175, 4.2)), (zi._stripline, (0.15, 0.1, 0.5, 0.035, 4.2))]:
        coarse, default, fine, finest = (f(*args, growth) for growth in (2.2, zi.PANEL_GROWTH, 1.3, 1.1))
        assert abs(coarse - finest) > abs(default - finest) > abs(fine - finest)
        assert default == pytest.approx(finest, rel=2e-3)


def test_field_solution_is_monotonic():
    for z in (lambda w: zi.microstrip_z0(w, 0.2, 0.035, 4.3), lambda w: zi.microstrip_zdiff(w, 0.15, 0.2, 0.035, 4.3),
              lambda w: zi.stripline_z0(w, 0.5, 0.035, 4.3), lambda w: zi.stripline_zdiff(w, 0.1, 0.5, 0.035, 4.3)):
        values = [z(float(w)) for w in np.geomspace(0.01, 4, 40)]
        assert all(a > b for a, b in zip(values, values[1:]))
    gaps = [zi.microstrip_zdiff(0.2, float(s), 0.2, 0.035, 4.3) for s in np.geomspace(0.02, 5, 20)]
    assert all(a < b for a, b in zip(gaps, gaps[1:]))


def test_ti_worked_examples():
    """TI SNLA035 (AN-905): 0.127 cm on 0.102 cm, er 4.3, t 35.56 um -> 64 ohm; 75 ohm, s 10, h 20 mil -> factor 0.702."""
    assert zi.microstrip_ipc(1.27, 1.02, 0.03556, 4.3) == pytest.approx(64, abs=0.5)
    single, pair = zi.microstrip_ipc(1, 0.508, 0.035, 4.3), zi.microstrip_diff_ipc(1, 0.254, 0.508, 0.035, 4.3)
    assert pair / (2 * single) == pytest.approx(0.702, abs=0.002)


@pytest.mark.parametrize("args", [(0, 0.2, 0.035, 4.3), (0.2, 0.2, -1, 4.3), (0.2, 0.2, 0.035, 0.5), (math.nan, 1, 0, 1)])
def test_field_solution_rejects_bad_input(args):
    with pytest.raises(ValueError):
        zi.microstrip_z0(*args)
