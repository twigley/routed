"""usbc_uart: a USB-C to serial adapter. A USB 2.0 pair through an ESD part, on 2 layers."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("usbc_uart", "USB-C to UART adapter: CH340C with ESD protection", layers=2)
d.rect(54, 26, r=1.5)
d.notes = ["J1 is a USB-C device port: 5k1 on CC1 and CC2 asks the host for 5 V.",
           "U2 runs from 3.3 V, so V3 connects to VCC and the UART levels are 3.3 V.",
           "USB_D+ and USB_D- pass through U1 (pins 1-6 and 3-4) on the way to U2. Keep the pair short and coupled.",
           "J2 pin 2 (+5V) and pin 3 (+3V3) are both outputs. Use only one of them to power the target, and never feed either pin.",
           "F1 has no part number: hold current and trip current are not checked."]

d.part("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "USB-C",
       {"VBUS": "VBUS", "GND": "GND", "CC1": "CC1", "CC2": "CC2", "D+": "USB_D+", "D-": "USB_D-", "SHIELD": "GND"},
       nc=("SBU1", "SBU2"), at=(4.6, 13, 270), block="USB port")
d.R("R1", "5k1", "CC1", "GND", (11.5, 6.3, 0), "USB port")
d.R("R2", "5k1", "CC2", "GND", (11.5, 19.7, 0), "USB port")
d.part("F1", "Device:Polyfuse", "Fuse:Fuse_1206_3216Metric", "500mA", {1: "VBUS", 2: "+5V"},
       at=(13, 3.2, 0), block="USB port")
# D+ is on channel 1 (pins 1 and 6), so that the pair reaches U2 without a crossing. The two channels are equal: the
# data sheet (ST DS4260 rev. 7) gives one value for "any I/O pin" and a capacitance match of 0.015 pF between them
d.part("U1", "Power_Protection:USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "USBLC6-2SC6",
       {1: "USB_D+", 6: "USB_D+", 3: "USB_D-", 4: "USB_D-", "GND": "GND", "VBUS": "+5V"},
       at=(14.5, 13, 0), block="USB port")

d.part("U2", "Interface_USB:CH340C", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "CH340C",
       {"VCC": "+3V3", "V3": "+3V3", "GND": "GND", "UD+": "USB_D+", "UD-": "USB_D-", "TXD": "TXD", "RXD": "RXD",
        "~{DTR}": "DTR", "~{RTS}": "RTS"}, nc=("~{CTS}", "~{DSR}", "~{RI}", "~{DCD}", "R232"),
       at=(25.5, 13, 0), block="USB to UART")
d.C("C1", "100n", "+3V3", "GND", (25.5, 5.6, 0), "USB to UART")
d.C("C2", "10u", "+3V3", "GND", (30.5, 5.6, 0), "USB to UART", size="0805_2012")
d.LED("D2", "TX yellow", "LED_TX", "+3V3", (27, 21.3, 0), "USB to UART")
d.R("R4", "1k", "LED_TX", "TXD", (27, 23.3, 0), "USB to UART")
d.LED("D3", "RX green", "LED_RX", "+3V3", (33, 21.3, 0), "USB to UART")
d.R("R5", "1k", "LED_RX", "RXD", (33, 23.3, 0), "USB to UART")

d.part("U3", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-3.3",
       {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+3V3"}, at=(37.5, 6, 0), block="Supply")
d.C("C3", "1u", "+5V", "GND", (34.2, 6, 90), "Supply")
d.C("C4", "1u", "+3V3", "GND", (40.8, 6, 90), "Supply")
d.LED("D1", "PWR red", "LED_PWR", "+3V3", (39, 21.3, 0), "Supply")
d.R("R3", "2k2", "LED_PWR", "GND", (39, 23.3, 0), "Supply")

d.part("J2", "Connector_Generic:Conn_01x07", "Connector_PinHeader_2.54mm:PinHeader_1x07_P2.54mm_Vertical", "UART",
       {1: "GND", 2: "+5V", 3: "+3V3", 4: "TXD", 5: "RXD", 6: "DTR", 7: "RTS"}, at=(46, 5.4, 0), block="Connectors")
for i, (x, y) in enumerate([(3, 3), (3, 23), (51, 3), (51, 23)]):
    d.hole(f"H{i + 1}", x, y, "MountingHole:MountingHole_2.2mm_M2")

d.netclass("Power", ["VBUS", "+5V", "+3V3"], track_width=0.4)
d.netclass("USB", ["USB_D+", "USB_D-"], track_width=0.25, diff_pair_width=0.25, diff_pair_gap=0.2)
d.zone("GND", "B.Cu")
d.label_at = (20, 24.3)
d.build(HERE)
