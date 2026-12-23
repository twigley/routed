"""rp2040_4layer: an RP2040 microcontroller board on 4 layers. A QFN with 0.4 mm pitch, ground and power
planes, a USB pair with an impedance, decoupling capacitors on both sides."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("rp2040_4layer", "RP2040 board: QFN-56, QSPI flash, USB-C, 4 layers", layers=4)
d.rect(66, 56, r=2)
d.rules.update(min_clearance=0.1, min_track_width=0.127, min_via_diameter=0.45, min_through_hole_diameter=0.2)
d.default_class.update(clearance=0.15, track_width=0.2, via_diameter=0.5, via_drill=0.25)
d.notes = ["Layers: F.Cu signal, In1 ground plane, In2 +3V3 plane, B.Cu signal.",
           "U1 starts from the flash U2. Hold SW1 (BOOT) during reset to start the USB boot loader.",
           "The core supply +1V1 comes from the regulator inside U1 (VREG_VOUT to DVDD).",
           "R1 and R2 (27 R) match the USB driver to the cable. The crystal load is C14 and C15, R7 limits the drive.",
           "C2 to C7 are on the bottom side, under U1.",
           "The USB pair is 0.28 mm wide with a 0.15 mm gap: about 90 ohm on 0.21 mm of prepreg (0.2 mm gives about 103 ohm).",
           "The USB crystal part, the ESD protection on the USB lines and the full part number of U2 are not named."]
CX, CY = 33.0, 27.0

pins = {"IOVDD": "+3V3", "USB_VDD": "+3V3", "ADC_AVDD": "+3V3", "VREG_VIN": "+3V3", "DVDD": "+1V1",
        "VREG_VOUT": "+1V1", "GND": "GND", "TESTEN": "GND", "XIN": "XIN", "XOUT": "XOUT", "SWCLK": "SWCLK",
        "SWDIO": "SWDIO", "RUN": "RUN", "USB_DP": "USB_D+", "USB_DM": "USB_D-", "~{QSPI_SS}": "QSPI_SS",
        "QSPI_SCLK": "QSPI_SCLK", "QSPI_SD0": "QSPI_SD0", "QSPI_SD1": "QSPI_SD1", "QSPI_SD2": "QSPI_SD2",
        "QSPI_SD3": "QSPI_SD3"}
for i in range(26):
    pins[f"GPIO{i}"] = f"GPIO{i}"
for i in range(4):
    pins[f"GPIO{26 + i}/ADC{i}"] = f"GPIO{26 + i}"
d.part("U1", "MCU_RaspberryPi:RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", "RP2040", pins,
       at=(CX, CY, 0), block="Microcontroller")
s = "0402_1005"
d.C("C1", "100n", "+3V3", "GND", (CX - 0.4, CY - 6.6, 0), "Microcontroller", size=s)
for ref, dx, dy in (("C2", -2.2, -2.6), ("C3", -2.2, 0.9), ("C4", -0.3, 2.6), ("C5", 2.2, 0.9), ("C6", 2.2, -2.6),
                    ("C7", 0, -1.0)):
    d.C(ref, "100n", "+3V3", "GND", (CX + dx, CY + dy, 0), "Microcontroller", size=s, side="B")
d.C("C8", "100n", "+1V1", "GND", (CX + 3.6, CY + 5.4, 0), "Microcontroller", size=s)
d.C("C9", "100n", "+1V1", "GND", (CX - 2.5, CY - 6.6, 0), "Microcontroller", size=s)
d.C("C16", "1u", "+1V1", "GND", (CX + 4.2, CY - 6.6, 0), "Microcontroller", size=s)
d.C("C17", "1u", "+3V3", "GND", (CX + 6.4, CY - 6.6, 0), "Microcontroller", size=s)
d.C("C18", "100n", "+3V3", "GND", (CX + 6.6, CY - 4.2, 90), "Microcontroller", size=s)
d.C("C19", "10u", "+3V3", "GND", (46, 21, 0), "Microcontroller", size="0805_2012")
d.part("Y1", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "12MHz",
       {1: "XIN", 3: "XTAL_O", "G": "GND"}, at=(CX - 1, CY + 9.5, 0), block="Microcontroller")
d.C("C14", "15p", "XIN", "GND", (CX - 4.6, CY + 9.5, 90), "Microcontroller", size=s)
d.C("C15", "15p", "XTAL_O", "GND", (CX + 2.6, CY + 9.5, 90), "Microcontroller", size=s)
d.R("R7", "1k", "XOUT", "XTAL_O", (CX + 1.2, CY + 6.4, 0), "Microcontroller", size=s)
d.R("R8", "10k", "+3V3", "RUN", (CX + 7.5, CY + 6.5, 0), "Microcontroller", size=s)
d.part("SW2", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "RESET", {1: "RUN", 2: "GND"},
       at=(45, 40, 0), block="Microcontroller")
d.LED("D2", "green", "GND", "LED_A", (50, 46, 0), "Microcontroller")
d.R("R9", "1k", "GPIO25", "LED_A", (50, 43.8, 0), "Microcontroller", size=s)

d.part("U2", "Memory_Flash:W25Q16JVSS", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", "W25Q16JVSS",
       {"~{CS}": "QSPI_SS", "DO/IO_{1}": "QSPI_SD1", "DI/IO_{0}": "QSPI_SD0", "CLK": "QSPI_SCLK",
        "~{WP}/IO_{2}": "QSPI_SD2", "~{HOLD}/~{RESET}/IO_{3}": "QSPI_SD3", "VCC": "+3V3", "GND": "GND"},
       at=(21, 14.5, 0), block="Flash")
d.C("C13", "100n", "+3V3", "GND", (21, 10, 0), "Flash", size=s)
d.R("R5", "10k", "+3V3", "QSPI_SS", (14.5, 10, 0), "Flash", size=s)
d.R("R6", "1k", "QSPI_SS", "BOOT", (14.5, 12, 0), "Flash", size=s)
d.part("SW1", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "BOOT", {1: "BOOT", 2: "GND"},
       at=(12, 16, 0), block="Flash")

d.part("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "USB-C",
       {"VBUS": "VBUS", "GND": "GND", "CC1": "CC1", "CC2": "CC2", "D+": "USB_CON_D+", "D-": "USB_CON_D-",
        "SHIELD": "GND"}, nc=("SBU1", "SBU2"), at=(CX, 4.6, 180), block="USB and supply")
# R1 (D+) is left of R2 (D-), as the pads of U1 and J1 are, and pad 1 points to J1: nothing of the pair must cross
d.R("R1", "27R", "USB_CON_D+", "USB_D+", (CX + 0.5, CY - 10, 270), "USB and supply", size=s)
d.R("R2", "27R", "USB_CON_D-", "USB_D-", (CX + 1.7, CY - 10, 270), "USB and supply", size=s)
d.R("R3", "5k1", "CC1", "GND", (27, 12, 0), "USB and supply", size=s)
d.R("R4", "5k1", "CC2", "GND", (39, 12, 0), "USB and supply", size=s)
d.part("D1", "Device:D_Schottky", "Diode_SMD:D_SOD-123", "B5819W", {"A": "VBUS", "K": "+5V"},
       at=(44, 6.5, 0), block="USB and supply")
d.part("U3", "Regulator_Linear:AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", "AP2112K-3.3",
       {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+3V3"}, at=(51.5, 8, 0), block="USB and supply")
d.C("C10", "1u", "+5V", "GND", (48, 9.5, 90), "USB and supply")
d.C("C11", "1u", "+3V3", "GND", (55, 8, 90), "USB and supply")
d.C("C12", "10u", "+3V3", "GND", (52, 12.5, 0), "USB and supply", size="0805_2012")

left = {1: "+5V", 2: "GND", 19: "GND", 20: "+3V3"}
for i in range(16):
    left[3 + i] = f"GPIO{i}"
right = {1: "+3V3", 2: "GND", 17: "RUN", 18: "GND", 19: "GND", 20: "+5V"}
for i in range(14):
    right[3 + i] = f"GPIO{29 - i}"
hdr = "Connector_PinHeader_2.54mm:PinHeader_1x20_P2.54mm_Vertical"
d.part("J2", "Connector_Generic:Conn_01x20", hdr, "GPIO0-15", left, at=(3.5, 3.87, 0), block="Headers")
d.part("J3", "Connector_Generic:Conn_01x20", hdr, "GPIO16-29", right, at=(62.5, 3.87, 0), block="Headers")
d.part("J4", "Connector_Generic:Conn_01x03", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "SWD",
       {1: "SWCLK", 2: "GND", 3: "SWDIO"}, at=(30.5, 50, 90), block="Headers")
for i, (x, y) in enumerate([(10, 4), (56, 4), (10, 52), (56, 52)]):
    d.hole(f"H{i + 1}", x, y, "MountingHole:MountingHole_2.2mm_M2")

d.netclass("USB", ["USB_D+", "USB_D-", "USB_CON_D+", "USB_CON_D-"], track_width=0.28, diff_pair_width=0.28,
           diff_pair_gap=0.15)
d.netclass("Power", ["VBUS", "+5V", "+3V3", "+1V1"], track_width=0.3)
d.zone("GND", "In1.Cu")
d.zone("+3V3", "In2.Cu")
d.label_at = (45, 53)
d.build(HERE)
