"""IPC-2221 conductor sizing: I = k * dT^0.44 * A^0.725 (A in mil^2). Conservative baseline (IPC-2152 is a TODO hook)."""
from __future__ import annotations

K_EXTERNAL, K_INTERNAL = 0.048, 0.024
MIL_PER_MM = 1000 / 25.4
OZ_TO_MM = 0.0348  # 1 oz/ft^2 copper = 34.8 um


def area_mil2(current_a: float, temp_rise_c: float, external: bool) -> float:
    if current_a <= 0 or temp_rise_c <= 0:
        raise ValueError("current and temperature rise must be > 0")
    k = K_EXTERNAL if external else K_INTERNAL
    return (current_a / (k * temp_rise_c ** 0.44)) ** (1 / 0.725)


def width_mm(current_a: float, temp_rise_c: float, copper_mm: float, external: bool = True) -> float:
    """Minimum trace width (mm) for a current, allowed temperature rise and copper thickness (mm)."""
    return area_mil2(current_a, temp_rise_c, external) / (copper_mm * MIL_PER_MM) / MIL_PER_MM


def current_a(width: float, temp_rise_c: float, copper_mm: float, external: bool = True) -> float:
    """Inverse: current a trace of `width` mm can carry."""
    k = K_EXTERNAL if external else K_INTERNAL
    a = width * MIL_PER_MM * copper_mm * MIL_PER_MM
    return k * temp_rise_c ** 0.44 * a ** 0.725
