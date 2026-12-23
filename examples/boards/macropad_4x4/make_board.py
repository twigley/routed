"""macropad_4x4: a 16-key macro pad with a Raspberry Pi Pico. A repeated key matrix, diodes on the bottom
side, a module with two long pin rows and round board corners."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("macropad_4x4", "Macro pad: 4 x 4 keys, rotary encoder, Raspberry Pi Pico", layers=2)
d.rect(86, 113, r=5)
d.notes = ["Key matrix: the firmware drives one column high and reads the four rows (pull-downs in the Pico). Each diode has its cathode on the row, so current flows from the column to the row.",
           "Each key has a diode, so that three pressed keys do not show a fourth.",
           "The diodes D1 to D16 are on the bottom side, under their keys.",
           "The Pico supplies 3.3 V to the display header J1 (the Pico data sheet advises less than 300 mA).",
           "AGND is a separate analogue ground on the Pico. It stays open here because the board uses no ADC pin. You can join it to GND.",
           "The board has no I2C pull-up resistors and the display module is not named. Check the pin order of your module and its pull-ups."]

pico = {"GND": "GND", "3V3": "+3V3", "GPIO16": "ENC_A", "GPIO17": "ENC_B", "GPIO18": "ENC_SW",
        "GPIO20": "SDA", "GPIO21": "SCL"}
for i in range(4):
    pico[f"GPIO{2 + i}"] = f"ROW{i}"
    pico[f"GPIO{6 + i}"] = f"COL{i}"
d.part("A1", "MCU_Module:RaspberryPi_Pico", "Module:RaspberryPi_Pico_Common_THT", "Raspberry Pi Pico", pico,
       nc=("*",), at=(12, 25, 90), block="Controller")
d.part("SW17", "Device:RotaryEncoder_Switch_MP", "Rotary_Encoder:RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm",
       "EC11E", {"A": "ENC_A", "B": "ENC_B", "C": "GND", "S1": "ENC_SW", "S2": "GND", "MP": "GND"},
       at=(66.5, 6.5, 0), block="Controller")
d.part("J1", "Connector_Generic:Conn_01x04", "Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical",
       "OLED I2C", {1: "GND", 2: "+3V3", 3: "SCL", 4: "SDA"}, at=(69, 25, 90), block="Controller")

n = 0
for r in range(4):
    for c in range(4):
        n += 1
        kx, ky = 14.4 + 19.05 * c, 43 + 19.05 * r
        d.part(f"SW{n}", "Switch:SW_Push", "Button_Switch_Keyboard:SW_Cherry_MX_1.00u_PCB", f"MX r{r} c{c}",
               {1: f"COL{c}", 2: f"K{n}"}, at=(kx + 2.54, ky - 5.08, 0), block=f"Key matrix, row {r}")
        d.part(f"D{n}", "Device:D", "Diode_SMD:D_SOD-123", "1N4148W", {"K": f"ROW{r}", "A": f"K{n}"},
               at=(kx, ky + 6.2, 0), side="B", block=f"Key matrix, row {r}")
for i, (x, y) in enumerate([(5, 31), (81, 31), (5, 109.3), (81, 109.3)]):
    d.hole(f"H{i + 1}", x, y, "MountingHole:MountingHole_2.2mm_M2")

d.zone("GND", "B.Cu")
d.label_at = (43, 110.5)
d.build(HERE)
