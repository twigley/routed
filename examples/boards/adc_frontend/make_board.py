"""adc_frontend: a two-channel analogue input with a 12-bit ADC. Analogue and digital signals on one board,
a filtered analogue supply, a keep-away, and a board outline with a cut corner."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("adc_frontend", "Two-channel ADC front end: MCP6002 buffers, MCP3204, 2.5 V reference", layers=2)
d.poly([(0, 0), (56, 0), (56, 30), (46, 40), (0, 40)])
d.notes = ["Inputs: 0 V to 2.5 V. Each input has an RC low-pass (10k, 10n: 1.6 kHz) and a buffer.",
           "R3, C3 and R4, C4 hold the ADC input still while it samples.",
           "FB1, C7 and C8 filter the supply of the analogue parts (+3.3VA).",
           "One ground for analogue and digital parts. Keep the SPI tracks away from AIN, BUF and ADC nets.",
           "CH2 and CH3 are not used and connect to ground."]

d.part("J2", "Connector_Generic:Conn_01x02", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "IN A",
       {1: "AIN_A", 2: "GND"}, at=(5, 12, 90), block="Analogue inputs")
d.part("J3", "Connector_Generic:Conn_01x02", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "IN B",
       {1: "AIN_B", 2: "GND"}, at=(5, 28, 90), block="Analogue inputs")
d.R("R1", "10k", "AIN_A", "FILT_A", (11.5, 12, 0), "Analogue inputs")
d.C("C1", "10n", "FILT_A", "GND", (14.5, 14.5, 90), "Analogue inputs")
d.R("R2", "10k", "AIN_B", "FILT_B", (11.5, 26, 0), "Analogue inputs")
d.C("C2", "10n", "FILT_B", "GND", (14.5, 23.5, 90), "Analogue inputs")
d.part("U1", "Amplifier_Operational:MCP6002-xSN", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "MCP6002",
       {1: "BUF_A", 2: "BUF_A", 3: "FILT_A", 5: "FILT_B", 6: "BUF_B", 7: "BUF_B", 4: "GND", 8: "+3.3VA"},
       at=(20.5, 19, 0), block="Analogue inputs")
d.C("C5", "100n", "+3.3VA", "GND", (20.5, 13.8, 0), "Analogue inputs")
d.R("R3", "100R", "BUF_A", "ADC_A", (26.5, 13.5, 0), "Converter")
d.C("C3", "1n", "ADC_A", "GND", (29, 11, 0), "Converter")
d.R("R4", "100R", "BUF_B", "ADC_B", (26.5, 24.5, 0), "Converter")
d.C("C4", "1n", "ADC_B", "GND", (29, 27, 0), "Converter")
d.part("U2", "Analog_ADC:MCP3204", "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "MCP3204-CI/SL",
       {"CH0": "ADC_A", "CH1": "ADC_B", "CH2": "GND", "CH3": "GND", "DGND": "GND", "AGND": "GND",
        "~{CS}/SHDN": "~{CS}", "Din": "MOSI", "Dout": "MISO", "CLK": "SCK", "Vref": "VREF", "Vdd": "+3.3VA"},
       at=(35, 19, 0), block="Converter")
d.C("C6", "100n", "+3.3VA", "GND", (35, 12.3, 0), "Converter")
d.part("U3", "Reference_Voltage:REF3025", "Package_TO_SOT_SMD:SOT-23", "REF3025",
       {"IN": "+3.3VA", "OUT": "VREF", "GND": "GND"}, at=(36, 30, 0), block="Converter")
d.C("C9", "1u", "VREF", "GND", (40, 27.5, 90), "Converter")
d.C("C10", "100n", "+3.3VA", "GND", (32, 30, 90), "Converter")
d.part("FB1", "Device:FerriteBead", "Inductor_SMD:L_0603_1608Metric", "600R at 100MHz", {1: "+3V3", 2: "+3.3VA"},
       at=(43, 6, 180), block="Supply")
d.C("C7", "10u", "+3.3VA", "GND", (38.5, 6, 90), "Supply", size="0805_2012")
d.C("C8", "100n", "+3V3", "GND", (46, 8.5, 0), "Supply")
d.part("J1", "Connector_Generic:Conn_01x06", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "SPI",
       {1: "+3V3", 2: "GND", 3: "SCK", 4: "MISO", 5: "MOSI", 6: "~{CS}"}, at=(51.5, 9, 0), block="Supply")
for i, (x, y) in enumerate([(4, 4), (52, 4), (4, 36), (41, 36)]):
    d.hole(f"H{i + 1}", x, y, "MountingHole:MountingHole_2.2mm_M2")

d.netclass("Analogue", ["AIN_A", "AIN_B", "FILT_A", "FILT_B", "BUF_A", "BUF_B", "ADC_A", "ADC_B", "VREF"],
           track_width=0.3, clearance=0.25)
d.netclass("Power", ["+3V3", "+3.3VA"], track_width=0.4)
d.zone("GND", "B.Cu")
d.label_at = (22, 36.5)
d.build(HERE)
