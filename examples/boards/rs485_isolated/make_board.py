"""rs485_isolated: an isolated RS-485 interface. An isolation gap with a slot, and two ground pours."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("rs485_isolated", "Isolated RS-485 interface (ADM2587E, half duplex)", layers=2)
d.rect(60, 36, r=1)
d.cut_slot(30, 5, 30, 31, 2.0)
d.notes = ["The logic side is left of U1 (GND). The bus side is right of U1 (GND2, supplied by VISO from U1).",
           "No copper crosses the gap under U1. The slot makes the creepage path longer.",
           "The gap is 6 mm between the pours and 7.25 mm between the pads of U1. The data sheet gives 7.7 mm of clearance and 7.6 mm",
           "of creepage for the package (2500 V rms). The board does not reach this: it states no working voltage.",
           "As the data sheet asks, FB2 joins the converter ground (pins 11 and 14) to the bus ground, and FB1 joins VISOOUT (pin 12)",
           "to VISOIN (pin 19). Pin 16 and pin 20 are on the bus ground. The data sheet asks for a ferrite of about 2 kohm at 100 MHz.",
           "No part is named: choose a bead that carries the isolated supply current. The GND2 pour has a notch around FB1 and FB2.",
           "Half duplex: A joins Y and B joins Z. Close JP1 at the end of the cable to add the 120 R termination.",
           "R2 and R3 hold the bus in the idle state when no driver is active."]

d.part("J1", "Connector_Generic:Conn_01x06", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "LOGIC",
       {1: "GND", 2: "+3V3", 3: "RXD", 4: "TXD", 5: "DE", 6: "~{RE}"}, at=(11, 11.65, 0), block="Logic side")
d.part("U1", "Interface_UART:ADM2587E", "Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm", "ADM2587E",
       {"VCC": "+3V3", "GND1": "GND", "RxD": "RXD", "TxD": "TXD", "DE": "DE", "~{RE}": "~{RE}",
        "11": "GND2C", "14": "GND2C", "16": "GND2", "20": "GND2", "Visoout": "VISOOUT", "Visoin": "VISO",
        "A": "RS485_A", "Y": "RS485_A", "B": "RS485_B", "Z": "RS485_B"}, at=(30, 18, 0), block="Isolator")
d.part("FB1", "Device:FerriteBead", "Inductor_SMD:L_0603_1608Metric", "2k at 100MHz", {1: "VISOOUT", 2: "VISO"},
       at=(39.8, 20.3, 0), block="Isolator")
d.part("FB2", "Device:FerriteBead", "Inductor_SMD:L_0603_1608Metric", "2k at 100MHz", {1: "GND2C", 2: "GND2"},
       at=(41.2, 27.6, 0), block="Isolator")
d.C("C1", "100n", "+3V3", "GND", (21.5, 13.5, 0), "Logic side")
d.C("C2", "10n", "+3V3", "GND", (21.5, 11.5, 0), "Logic side")
d.C("C3", "100n", "+3V3", "GND", (21.5, 21.2, 0), "Logic side")
d.C("C4", "10u", "+3V3", "GND", (21.3, 23.5, 0), "Logic side", size="0805_2012")
d.R("R4", "10k", "+3V3", "~{RE}", (16.5, 27, 0), "Logic side")
d.R("R5", "10k", "DE", "GND", (16.5, 29, 0), "Logic side")
d.C("C5", "10u", "VISOOUT", "GND2C", (38.7, 25, 180), "Bus side", size="0805_2012")
d.C("C6", "100n", "VISOOUT", "GND2C", (38.5, 22.6, 180), "Bus side")
d.C("C7", "100n", "VISO", "GND2", (38.5, 13.3, 180), "Bus side")
d.C("C8", "10n", "VISO", "GND2", (38.5, 11.3, 180), "Bus side")
d.R("R1", "120R", "RS485_A", "TERM", (44.5, 8, 0), "Bus side", size="1206_3216")
d.part("JP1", "Jumper:SolderJumper_2_Open", "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm", "TERM",
       {1: "TERM", 2: "RS485_B"}, at=(49.5, 8, 0), block="Bus side")
d.R("R2", "390R", "VISO", "RS485_A", (45.0, 28.4, 0), "Bus side")
d.R("R3", "390R", "RS485_B", "GND2", (45.0, 30.4, 0), "Bus side")
d.part("D1", "Device:D_TVS", "Diode_SMD:D_SMB", "SMBJ12CA", {1: "RS485_A", 2: "GND2"}, at=(43.8, 14.5, 90),
       block="Bus side")
d.part("D2", "Device:D_TVS", "Diode_SMD:D_SMB", "SMBJ12CA", {1: "RS485_B", 2: "GND2"}, at=(43.8, 22, 90),
       block="Bus side")
d.part("J2", "Connector:Screw_Terminal_01x03", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
       "BUS", {1: "RS485_A", 2: "RS485_B", 3: "GND2"}, at=(53, 23.08, 90), block="Bus side")
for i, (x, y) in enumerate([(4, 4), (56, 4), (4, 32), (56, 32)]):
    d.hole(f"H{i + 1}", x, y)

d.netclass("Bus", ["RS485_A", "RS485_B", "GND2", "GND2C", "VISO", "VISOOUT", "TERM"], track_width=0.3)
d.netclass("Logic", ["+3V3", "GND", "RXD", "TXD", "DE", "~{RE}"], track_width=0.3)
d.dru = '''
(rule "isolation gap"
	(condition "A.NetClass == 'Bus' && B.NetClass == 'Logic'")
	(constraint clearance (min 6mm)))
(rule "isolation creepage"
	(condition "A.NetClass == 'Bus' && B.NetClass == 'Logic'")
	(constraint creepage (min 6mm)))
'''
d.keepout(["F.Cu", "B.Cu"], [(27, 0), (33, 0), (33, 36), (27, 36)])
d.zone("GND", "B.Cu", [(0, 0), (27, 0), (27, 36), (0, 36)])
# the notch (x 33 to 42.6, y 19 to 28) keeps the GND2 pour away from FB1 and FB2, as the data sheet asks
d.zone("GND2", "B.Cu", [(33, 0), (60, 0), (60, 36), (33, 36), (33, 28), (42.6, 28), (42.6, 19), (33, 19)])
d.label_at = (14, 4)
d.build(HERE)
