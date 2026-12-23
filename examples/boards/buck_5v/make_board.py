"""buck_5v: a 12 V to 5 V, 2 A step-down converter. Hot loop, wide tracks, ground pours on both sides."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("buck_5v", "Step-down converter: 7-30 V in, 5 V 2 A out (AP63200)", layers=2)
d.rect(50, 34, r=1)
d.notes = ["Output: 0.8 V x (1 + R1 / R2) = 0.8 x (1 + 52k3 / 10k) = 4.98 V.",
           "Hot loop: C1, C3 and U1 pins IN and GND. Keep it on the top layer, as short as possible.",
           "SW carries fast edges: keep it small. Keep FB away from SW and L1.",
           "D1 clips small input transients only. The AP63200 allows 35 V on VIN, and the clamp voltage of a 33 V TVS diode is above that.",
           "No TVS diode fits the 7 V to 30 V range: a real design needs a limited supply range or another surge part.",
           "D1 is bidirectional, so the board has no protection against a reversed input. F1 does not open in that case."]

d.part("J1", "Connector:Screw_Terminal_01x02", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
       "VIN 7-30V", {1: "VIN_RAW", 2: "GND"}, at=(6, 14.5, 270), block="Input")
d.part("F1", "Device:Fuse", "Fuse:Fuse_1812_4532Metric", "3A", {1: "VIN_RAW", 2: "VIN"}, at=(14, 9, 0), block="Input")
d.part("D1", "Device:D_TVS", "Diode_SMD:D_SMB", "SMBJ33CA", {1: "VIN", 2: "GND"}, at=(16, 26, 90), block="Input")
d.C("C1", "10u 50V", "VIN", "GND", (21.5, 15.5, 270), "Converter", size="1206_3216")
d.C("C2", "10u 50V", "VIN", "GND", (18.8, 15.5, 270), "Converter", size="1206_3216")
d.C("C3", "100n 50V", "VIN", "GND", (23.9, 15.5, 270), "Converter")
d.part("U1", "Regulator_Switching:AP63200WU", "Package_TO_SOT_SMD:TSOT-23-6", "AP63200WU",
       {"IN": "VIN", "GND": "GND", "EN": "EN", "FB": "FB", "SW": "SW", "BST": "BST"},
       at=(26.5, 15.5, 270), block="Converter")
d.R("R3", "100k", "VIN", "EN", (24.6, 12, 0), "Converter")
d.C("C4", "100n", "BST", "SW", (30, 17, 0), "Converter")
d.part("L1", "Device:L", "Inductor_SMD:L_Bourns_SRN6045TA", "10u 3A", {1: "SW", 2: "+5V"},
       at=(29.2, 22.5, 0), block="Converter")
d.C("C5", "22u", "+5V", "GND", (34.1, 23.5, 270), "Converter", size="1206_3216")
d.C("C6", "22u", "+5V", "GND", (36.6, 23.5, 270), "Converter", size="1206_3216")
d.R("R1", "52k3", "+5V", "FB", (32.3, 13.6, 180), "Feedback")
d.R("R2", "10k", "FB", "GND", (28.8, 11.6, 180), "Feedback")
d.LED("D2", "green", "LED_K", "+5V", (40.5, 6.5, 0), "Output")
d.R("R4", "2k2", "LED_K", "GND", (40.5, 8.5, 0), "Output")
d.part("J2", "Connector:Screw_Terminal_01x02", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
       "5V OUT", {1: "+5V", 2: "GND"}, at=(44, 19.6, 90), block="Output")
for i, (x, y) in enumerate([(4, 4), (46, 4), (4, 30), (46, 30)]):
    d.hole(f"H{i + 1}", x, y)

d.netclass("Power", ["VIN_RAW", "VIN", "+5V", "SW"], track_width=1.0, clearance=0.25, via_diameter=0.8, via_drill=0.4)
d.zone("GND", ["F.Cu", "B.Cu"])
d.label_at = (25, 31.5)
d.build(HERE)
