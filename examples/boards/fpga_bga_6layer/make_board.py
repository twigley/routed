"""fpga_bga_6layer: an iCE40 FPGA in a 121-ball BGA on 6 layers. BGA escape, planes, LVDS pairs with an
impedance and a length rule, decoupling capacitors on the bottom side."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design, symbol_pins  # noqa: E402

d = Design("fpga_bga_6layer", "FPGA board: iCE40HX4K in BGA-121, 6 layers", layers=6)
d.rect(80, 60, r=2)
d.rules.update(min_clearance=0.09, min_track_width=0.09, min_via_diameter=0.45, min_through_hole_diameter=0.2,
               min_hole_clearance=0.2, min_via_annular_width=0.1)
d.default_class.update(clearance=0.1, track_width=0.127, via_diameter=0.45, via_drill=0.2,
                       diff_pair_width=0.11, diff_pair_gap=0.15)
d.notes = ["Layers: F.Cu signal, In1 ground, In2 signal, In3 power (+3V3, with a +1V2 area under U1), In4 ground, B.Cu signal.",
           "U1 loads its configuration from U2 after reset (SPI master mode).",
           "Bank 3 (the left side of U1) has VCCIO_3 on +2V5 from U5: the LVDS inputs need 2.5 V. The bank 3 pins of J5 are 2.5 V.",
           "The LVDS inputs of bank 3 need the 100 R resistors R20 to R24 close to U1.",
           "VPP_2V5 takes 3.3 V here. VPP_FAST stays open.",
           "Each PLL supply has a filter: 100 R, 4.7 uF and 100 nF (R5, C30, C31 and R7, C32, C33). The capacitors return to",
           "the ball GNDPLL0 or GNDPLL1 on its own net. Do not join GNDPLL0 or GNDPLL1 to GND.",
           "The decoupling capacitors C1 to C12 are on the bottom side, under U1."]

SYM = "FPGA_Lattice:ICE40HX4K-BG121"
CX, CY = 40.0, 28.0
ROWS = "ABCDEFGHJKL"
balls = {p["number"]: p["name"] for p in symbol_pins(SYM)}


def pos(ball):
    return ((int(ball[1:]) - 6) * 0.8, (ROWS.index(ball[0]) - 5) * 0.8)


pins = {}
for ball, name in balls.items():
    if name == "VCC":
        pins[ball] = "+1V2"
    elif name == "VCCIO_3":
        pins[ball] = "+2V5"
    elif name.startswith("VCCIO") or name in ("VCC_SPI", "VPP_2V5"):
        pins[ball] = "+3V3"
    elif name.startswith(("VCCPLL", "GNDPLL")):
        pins[ball] = name                  # VCCPLL0, VCCPLL1, GNDPLL0, GNDPLL1: one net each
    elif name.startswith("GND"):
        pins[ball] = "GND"
pins.update({"K8": "CDONE", "L9": "~{CRESET}", "J9": "FLASH_MISO", "K9": "FLASH_MOSI", "L10": "FLASH_SCK",
             "K10": "FLASH_SS", "L5": "CLK12"})   # L5 is GBIN5 in bank 2 (3.3 V), not in bank 3
lvds = [("B1", "B2"), ("C2", "C1"), ("F1", "F2"), ("G1", "G2"), ("H1", "H2")]     # the A and B ball of each pair
names = ["LVDS0", "LVDS1", "LVDS2", "LVDS_CLK", "LVDS3"]
for (a, b), n in zip(lvds, names):
    pins[a], pins[b] = f"{n}_P", f"{n}_N"

free = lambda prefix: [b for b, n in balls.items() if n.startswith(prefix) and b not in pins]
top = sorted(free("IOT"), key=lambda b: (pos(b)[0], pos(b)[1]))
right = sorted(free("IOR"), key=lambda b: (pos(b)[1], -pos(b)[0]))
bottom = sorted(free("IOB") + free("IOL"), key=lambda b: (pos(b)[0], -pos(b)[1]))
for i, b in enumerate(top[:16]):
    pins[b] = f"PA{i + 1}"
for i, b in enumerate(top[16:20]):
    pins[b] = f"LED{i + 1}"
pins[top[20]] = "BUTTON"
for i, b in enumerate(right[:16]):
    pins[b] = f"PB{i + 1}"
for i, b in enumerate(bottom[:32]):
    pins[b] = f"X{i + 1}"
d.part("U1", SYM, "Package_BGA:BGA-121_9.0x9.0mm_Layout11x11_P0.8mm_Ball0.4mm_Pad0.35mm_NSMD", "ICE40HX4K-BG121",
       pins, nc=("*",), at=(CX, CY, 0), block="FPGA")

# decoupling on the bottom side, under the BGA
caps = ["+1V2"] * 4 + ["+3V3"] * 6 + ["+1V2", "+1V2"]
k = 0
for yo in (-2.6, 0, 2.6):
    for xo in (-3.3, -1.1, 1.1, 3.3):
        k += 1
        d.C(f"C{k}", "100n", caps[k - 1], "GND", (CX + xo, CY + yo, 0), "FPGA decoupling", size="0402_1005", side="B")
# one filter for each PLL supply ball: 100 R, 4.7 uF and 100 nF. The capacitors return to GNDPLLn, not to GND.
d.R("R5", "100R", "+1V2", "VCCPLL0", (48.5, 36, 0), "FPGA decoupling", size="0402_1005")
d.C("C30", "4u7", "VCCPLL0", "GNDPLL0", (48.8, 38, 0), "FPGA decoupling")
d.C("C31", "100n", "VCCPLL0", "GNDPLL0", (48.5, 34.3, 0), "FPGA decoupling", size="0402_1005")
d.R("R7", "100R", "+1V2", "VCCPLL1", (52.5, 36, 0), "FPGA decoupling", size="0402_1005")
d.C("C32", "4u7", "VCCPLL1", "GNDPLL1", (52.8, 38, 0), "FPGA decoupling")
d.C("C33", "100n", "VCCPLL1", "GNDPLL1", (52.5, 34.3, 0), "FPGA decoupling", size="0402_1005")

# configuration
d.part("U2", "Memory_Flash:W25Q16JVSS", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", "W25Q16JVSS",
       {"~{CS}": "FLASH_SS", "DO/IO_{1}": "FLASH_MISO", "DI/IO_{0}": "FLASH_MOSI", "CLK": "FLASH_SCK",
        "~{WP}/IO_{2}": "+3V3", "~{HOLD}/~{RESET}/IO_{3}": "+3V3", "VCC": "+3V3", "GND": "GND"},
       at=(57, 42, 0), block="Configuration")
d.C("C13", "100n", "+3V3", "GND", (57, 37, 0), "Configuration", size="0402_1005")
d.R("R1", "10k", "+3V3", "FLASH_SS", (63, 39, 0), "Configuration", size="0402_1005")
d.R("R2", "10k", "+3V3", "~{CRESET}", (63, 41, 0), "Configuration", size="0402_1005")
d.R("R3", "2k2", "+3V3", "CDONE", (63, 43, 0), "Configuration", size="0402_1005")
d.R("R4", "1k", "CDONE", "DONE_A", (63, 45, 0), "Configuration", size="0402_1005")
d.LED("D5", "DONE green", "GND", "DONE_A", (66.5, 45, 0), "Configuration")
d.part("SW1", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "RESET", {1: "~{CRESET}", 2: "GND"},
       at=(68, 40.5, 0), block="Configuration")
d.part("Y1", "Oscillator:ASE-xxxMHz", "Oscillator:Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm", "12MHz",
       {"EN": "+3V3", "GND": "GND", "OUT": "CLK12_O", "Vdd": "+3V3"}, at=(27, 40, 0), block="Configuration")
d.C("C14", "100n", "+3V3", "GND", (27, 43, 0), "Configuration", size="0402_1005")
d.R("R6", "33R", "CLK12_O", "CLK12", (30.5, 40, 0), "Configuration", size="0402_1005")

# supply
d.part("J1", "Connector_Generic:Conn_01x02", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "5V IN",
       {1: "+5V", 2: "GND"}, at=(11.5, 7, 0), block="Supply")
d.part("U3", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-3.3",
       {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+3V3"}, at=(18, 12, 0), block="Supply")
d.part("U4", "Regulator_Linear:AP2112K-1.2", "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-1.2",
       {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+1V2"}, at=(18, 19, 0), block="Supply")
d.part("U5", "Regulator_Linear:AP2112K-2.5", "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-2.5",
       {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+2V5"}, at=(18, 26, 0), block="Supply")
d.C("C24", "1u", "+5V", "GND", (14.2, 26, 90), "Supply")
d.C("C25", "10u", "+2V5", "GND", (22, 26, 90), "Supply", size="0805_2012")
d.C("C26", "100n", "+2V5", "GND", (CX - 5.2, CY + 0.2, 90), "FPGA decoupling", size="0402_1005", side="B")
d.C("C20", "10u", "+5V", "GND", (14, 12, 90), "Supply", size="0805_2012")
d.C("C21", "10u", "+3V3", "GND", (22, 12, 90), "Supply", size="0805_2012")
d.C("C22", "1u", "+5V", "GND", (14.2, 19, 90), "Supply")
d.C("C23", "10u", "+1V2", "GND", (22, 19, 90), "Supply", size="0805_2012")

# LVDS input connector and terminations
j4 = {}
for i, n in enumerate(names):
    j4[4 * i + 1] = j4[4 * i + 2] = "GND"
    j4[4 * i + 3], j4[4 * i + 4] = f"{n}_P", f"{n}_N"
d.part("J4", "Connector_Generic:Conn_02x10_Odd_Even", "Connector_PinHeader_1.27mm:PinHeader_2x10_P1.27mm_Vertical_SMD",
       "LVDS IN", j4, at=(8, 28, 0), block="LVDS input")
for i, n in enumerate(names):
    d.R(f"R{20 + i}", "100R", f"{n}_P", f"{n}_N", (31.5, 23.6 + 1.6 * i, 0), "LVDS input", size="0402_1005")

# headers
def pmod(ref, prefix, at, value):
    m = {}
    io = 0
    for col in range(12):
        for row in range(2):
            pin = 2 * col + row + 1
            if col % 6 == 4:
                m[pin] = "GND"
            elif col % 6 == 5:
                m[pin] = "+3V3"
            else:
                io += 1
                m[pin] = f"{prefix}{io}"
    d.part(ref, "Connector_Generic:Conn_02x12_Odd_Even", "Connector_PinHeader_2.54mm:PinHeader_2x12_P2.54mm_Vertical",
           value, m, at=at, block="Headers")


pmod("J2", "PA", (26, 7.5, 90), "IO A")
pmod("J3", "PB", (72.5, 14, 0), "IO B")
m = {1: "+5V", 2: "+5V", 3: "GND", 4: "GND", 37: "GND", 38: "GND", 39: "+3V3", 40: "+3V3"}
for i in range(32):
    m[5 + i] = f"X{i + 1}"
d.part("J5", "Connector_Generic:Conn_02x20_Odd_Even", "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Vertical",
       "IO X", m, at=(15.9, 55.5, 90), block="Headers")
for i in range(4):
    d.LED(f"D{i + 1}", "red", f"LED{i + 1}_K", "+3V3", (58 + 3.2 * i, 16, 90), "User")
    d.R(f"R{10 + i}", "1k", f"LED{i + 1}_K", f"LED{i + 1}", (58 + 3.2 * i, 19.5, 90), "User", size="0402_1005")
d.part("SW2", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "USER", {1: "BUTTON", 2: "GND"},
       at=(62, 9, 0), block="User")
d.R("R14", "10k", "+3V3", "BUTTON", (57, 9, 0), "User", size="0402_1005")
for i, (x, y) in enumerate([(3.5, 3.5), (76.5, 3.5), (3.5, 56.5), (76.5, 56.5)]):
    d.hole(f"H{i + 1}", x, y)

pairs = [f"{n}_{s}" for n in names for s in "PN"]
d.netclass("LVDS", pairs, track_width=0.11, diff_pair_width=0.11, diff_pair_gap=0.15)
d.netclass("Power", ["+5V", "+3V3", "+2V5", "+1V2", "VCCPLL0", "VCCPLL1"], track_width=0.3)
d.zone("GND", ["In1.Cu", "In4.Cu"])
d.zone("+3V3", "In3.Cu")
d.zone("+1V2", "In3.Cu", [(12, 15), (50, 15), (50, 40), (33, 40), (33, 24), (12, 24)], priority=1)
d.label_at = (66, 57.5)
d.build(HERE)
(HERE / "rules.yaml").write_text(
    "# Rules that KiCad does not hold: the impedance of the LVDS pairs and their equal length.\n"
    "fab: {outer_copper_mm: 0.035, inner_copper_mm: 0.0175, dielectric_h_mm: 0.1, er: 4.1}\n"
    "diff_pairs:\n" + "".join(f"  - {{p: /{n}_P, n: /{n}_N, zdiff_ohm: 100, gap_mm: 0.15}}\n" for n in names) +
    "length_groups:\n  - {name: LVDS, nets: [" + ", ".join("/" + p for p in pairs) + "], max_skew_mm: 2.0}\n",
    encoding="utf-8", newline="\n")
