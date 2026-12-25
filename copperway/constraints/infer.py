"""`copperway infer-constraints`: guess constraints.yaml from net names (§5.2). Every entry carries
confidence + source. Electrical values are never invented: power nets only get a role and the heuristic wider
width, flagged low-confidence in the report; a voltage only when the net name states it (+48V, +3V3)."""
from __future__ import annotations

import re

from .derive_rules import base_netclass_value

# Supply-rail name test on a net leaf (hierarchy prefix stripped): a supply shape, and no signal marker token.
_SUPPLY = re.compile(r"""^(?:
    [+-]?(?:VBUS|VCC|VDD).*                        # VBUS, VCC_IO, +VDD, VCC-DDR
  | \+\d+(?:V\d*)?.* | \+(?:V|HV)\w*               # +5V, +3.3V, +VBATT, +HV (not +IN, +OUT: signals)
  | .*_(?:PWR|VIN)                                 # MOTOR_PWR, BULK_VIN
  | (?:\w*_)?\w{0,4}(?:VCC|VDD|VBUS)\w*            # USB1_VBUS, ADC_AVDD, MGTAVCC_x
  | [+-]?V(?:IN|BAT|SYS|MOT|IO|PP|EE|CORE|REG)\w*  # VIN, Vbat, VSYS_5V
  | PWR\d+V\d*\w* | V\d+V\d*                      # PWR3V3, V3V3
  | (?:[A-Z][A-Z0-9]*_){0,3}[+-]?\d+(?:\.\d+)?V\d*[A-Z]{0,2}(?:[_.\-+]\w*)?   # 3V3, 1.8V_LDO, CAM_1V8, -5V
)$""", re.I | re.X)
# signal markers: whole tokens (split on _ . - +) that mean enable/feedback/sense/ref/bus signal, not a rail
_NOT = re.compile(r"""^[~\\]|^(?:I2C|GPIO)|ADC_VBAT|VBAT_ADC|(?:^|[_.\-+])(?:
    EN|FB|SNS|SEN|PG|GOOD|GD|SS|ILIM|MODE|BST|BS|BOOT|GATE|SCL|SDA|SCK|CS|MOSI|MISO|DAT|RXD|TXD|CLK|SYNC|RST|NRST|RESET
  | MON|HOTPLUG|FSW|PHASE|ISET|CTRL|CTL|ON|OFF|OK|FAULT|PWM|PMW|PEN|CEC|HPD|TACH|UART|GPIO|COMP|SW|IRQ|INT|TX|RX|SWD|SPI|BTN|DATA\w*|\d*MHZ
  | \w*(?:VREF|VSENS|SENSE|VSYNC|RSVD|OVP|PWRGD|PGOOD|ENABLE|DET|MEAS)\w*
  | \w*(?:VCC|VDD|VBUS)\w*EN | \d+V\d*(?:EN|FB|COMP)\w* | VIN_?[PN]       # VINP / VIN_N: a differential input
)\d*(?=$|[_.\-+])""", re.I | re.X)


def is_power(leaf: str) -> bool:
    return bool(_SUPPLY.match(leaf)) and not _NOT.search(leaf)


AGGRESSOR = re.compile(r"^(SW.*|.*_SW)$", re.I)
SENSITIVE = re.compile(r"^(AUDIO.*|.*_IN)$", re.I)
PAIR_SUFFIXES = [("_P", "_N"), ("+", "-")]
USB_DIFF_OHM = 90
VOLTS = re.compile(r"^([+-]?)(\d+)V(\d*)$", re.I)


def _leaf(net: str) -> str:
    return net.rsplit("/", 1)[-1]  # hierarchical names: /sheet/USB_D+


def infer(facts: dict) -> dict:
    nets = facts["nets"]
    default_w = base_netclass_value(facts["pro"], "", "track_width") or 0.25
    out: dict = {"nets": {}, "diff_pairs": [], "keepaway": []}
    for n in nets:
        leaf = _leaf(n)
        if is_power(leaf):
            out["nets"][n] = {"role": "power", "width_mm": round(2 * default_w, 4), "confidence": 0.3,
                              "source": "heuristic: power net name; 2x Default width (no current known)"}
        elif AGGRESSOR.match(leaf):
            out["nets"][n] = {"role": "aggressor", "confidence": 0.4, "source": "heuristic: switch-node name"}
        elif SENSITIVE.match(leaf):
            out["nets"][n] = {"role": "sensitive", "confidence": 0.4, "source": "heuristic: sensitive-signal name"}
        if m := VOLTS.match(leaf):  # drives the IPC-2221B clearance (derive_rules.derive)
            out["nets"].setdefault(n, {"source": "net name"})["voltage_v"] = float(f"{m[1]}{m[2]}.{m[3] or 0}")

    netset = set(nets)
    for n in nets:
        for sp, sn in PAIR_SUFFIXES:
            if n.endswith(sp) and (m := n[: -len(sp)] + sn) in netset:
                dp = {"p": n, "n": m, "confidence": 0.6, "source": f"KiCad diff-pair naming ({sp}/{sn})"}
                if _leaf(n).upper().startswith("USB_D"):
                    dp.update(zdiff_ohm=USB_DIFF_OHM, confidence=0.9, source="USB 2.0 pair: 90 ohm differential")
                out["diff_pairs"].append(dp)

    agg = [n for n, v in out["nets"].items() if v.get("role") == "aggressor"]
    sen = [n for n, v in out["nets"].items() if v.get("role") == "sensitive"]
    if agg and sen:
        for a in agg:
            for s in sen:  # 3W rule: centre spacing 3W -> 2W edge clearance
                out["keepaway"].append({"a": a, "b": s, "min_mm": round(2 * default_w, 4), "confidence": 0.4,
                                        "source": "3W heuristic (aggressor/sensitive names)"})
    return {k: v for k, v in out.items() if v}
