import math

import pytest

from pcbroute.constraints import impedance as zi
from pcbroute.constraints import ipc2221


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
def test_microstrip_ipc_vs_kicad_hj(w, h, er):
    """IPC-2141 inside its valid range stays within 10% of KiCad's Hammerstad-Jensen."""
    assert zi.valid_microstrip(w, h, er)
    ipc, hj = zi.microstrip_ipc(w, h, 0.035, er), zi.microstrip_hj(w, h, 0.035, er)
    assert ipc == pytest.approx(hj, rel=0.10)


def test_microstrip_hj_reference_value():
    # Classic 50 ohm: FR4 er 4.5, h 1.6 mm, 35 um copper -> w ~ 2.9-3.0 mm
    w = zi.solve_width(50, lambda w: zi.microstrip_hj(w, 1.6, 0.035, 4.5))
    assert 2.8 < w < 3.1


@pytest.mark.parametrize("w,b,er", [(0.15, 0.5, 4.2), (0.2, 0.6, 4.0)])
def test_stripline_ipc_vs_kicad(w, b, er):
    assert zi.valid_stripline(w, b, 0.0175)
    assert zi.stripline_ipc(w, b, 0.0175, er) == pytest.approx(zi.stripline_kicad(w, b, 0.0175, er), rel=0.10)


def test_synthesis_roundtrip_and_flags():
    r = zi.width_for_z0(50, "microstrip", h=0.2, t=0.035, er=4.3)
    assert zi.microstrip_ipc(r["width_mm"], 0.2, 0.035, 4.3) == pytest.approx(50, abs=1e-6)
    assert r["valid_range"]
    d = zi.width_for_z0(90, "microstrip_diff", h=0.2, t=0.035, er=4.3, gap=0.15)
    assert zi.microstrip_diff_ipc(d["width_mm"], 0.15, 0.2, 0.035, 4.3) == pytest.approx(90, abs=1e-6)
    # far outside the range: 20 ohm on thin dielectric -> w/h > 2 -> flagged
    assert not zi.width_for_z0(20, "microstrip", h=0.1, t=0.035, er=4.3)["valid_range"]
    # thick copper on thin dielectric (t/h = 0.35): IPC-2141 is >10% off KiCad's HJ -> flagged
    thin = zi.width_for_z0(55, "microstrip", h=0.1, t=0.035, er=3.5)
    assert zi.valid_microstrip(thin["width_mm"], 0.1, 3.5) and thin["kicad_deviation"] > 0.10 and not thin["valid_range"]
    with pytest.raises(ValueError):
        zi.width_for_z0(500, "microstrip", h=0.2, t=0.035, er=4.3)
