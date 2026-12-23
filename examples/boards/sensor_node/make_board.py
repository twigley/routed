"""sensor_node: a small 2-layer microcontroller board with an I2C climate sensor. The first example."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("sensor_node", "Sensor node: ATtiny1614 with a BME280 climate sensor", layers=2)
d.rect(45, 30, r=2)
d.notes = ["Supply: 3.6 V to 6 V at J1 (pin 1 positive). D1 blocks a reversed battery.",
           "U3 works in I2C mode: CSB is high. SDO low gives the address 0x76.",
           "Program U1 through UPDI at J2 pin 3.",
           "J2 pin 4 (TXD) is the TX output of U1 and pin 5 (RXD) is the RX input. Join pin 4 to the RX line of a USB-UART cable.",
           "At the low end of the supply (3.6 V) the diode D1 and the dropout of U2 can bring the 3.3 V rail below 3.3 V. All parts still work.",
           "D1 has no maker: the name B5819W is sold by several makers. LED D2 and switch SW1 have no data sheet in this check."]

# power
d.part("J1", "Connector_Generic:Conn_01x02", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "VIN 3.6-6V",
       {1: "VIN", 2: "GND"}, at=(5.5, 16, 90), block="Power")
d.part("D1", "Device:D_Schottky", "Diode_SMD:D_SOD-123", "B5819W", {"K": "VIN_P", "A": "VIN"},
       at=(12.5, 10.2, 0), block="Power")
d.part("U2", "Regulator_Linear:MCP1700x-330xxTT", "Package_TO_SOT_SMD:SOT-23", "MCP1700-3302E",
       {"VI": "VIN_P", "VO": "+3V3", "GND": "GND"}, at=(13.5, 16.5, 180), block="Power")
d.C("C1", "1u", "VIN_P", "GND", (17, 13, 90), "Power")
d.C("C2", "1u", "+3V3", "GND", (17, 18, 90), "Power")

# microcontroller
d.part("U1", "MCU_Microchip_ATtiny:ATtiny1614-SS", "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "ATtiny1614-SS",
       {"VCC": "+3V3", "GND": "GND", "~{RESET}/PA0": "UPDI", "PA1": "IO1", "PA2": "IO2", "PA3": "IO3",
        "PA4": "LED", "PA5": "BUTTON", "PA6": "IO6", "PA7": "IO7", "PB0": "SCL", "PB1": "SDA",
        "PB2": "TXD", "PB3": "RXD"}, at=(25, 15, 0), block="Microcontroller")
d.C("C3", "100n", "+3V3", "GND", (25, 8.6, 0), "Microcontroller")
d.LED("D2", "green", "LED_K", "LED", (20.5, 22.5, 0), "Microcontroller")
d.R("R3", "1k", "LED_K", "GND", (20.5, 24.3, 0), "Microcontroller")
d.part("SW1", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "B3U-1000P", {1: "BUTTON", 2: "GND"},
       at=(27, 23.5, 0), block="Microcontroller")

# sensor
d.part("U3", "Sensor:BME280", "Package_LGA:Bosch_LGA-8_2.5x2.5mm_P0.65mm_ClockwisePinNumbering", "BME280",
       {"GND": "GND", "CSB": "+3V3", "SDI": "SDA", "SCK": "SCL", "SDO": "GND", "VDDIO": "+3V3", "VDD": "+3V3"},
       at=(37, 13, 0), block="Sensor")
d.C("C4", "100n", "+3V3", "GND", (37, 16.3, 0), "Sensor")
d.C("C5", "100n", "+3V3", "GND", (40.5, 13, 90), "Sensor")
d.R("R1", "4k7", "+3V3", "SCL", (32, 18.5, 0), "Sensor")
d.R("R2", "4k7", "+3V3", "SDA", (32, 20.3, 0), "Sensor")

# connectors
d.part("J2", "Connector_Generic:Conn_01x06", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical",
       "UPDI / UART", {1: "GND", 2: "+3V3", 3: "UPDI", 4: "TXD", 5: "RXD", 6: "IO1"},
       at=(16.5, 3.5, 90), block="Connectors")
d.part("J3", "Connector_Generic:Conn_01x06", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical",
       "GPIO", {1: "GND", 2: "+3V3", 3: "IO2", 4: "IO3", 5: "IO6", 6: "IO7"},
       at=(8, 27, 90), block="Connectors")
d.part("J4", "Connector_Generic_MountingPin:Conn_01x04_MountingPin",
       "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal", "I2C",
       {1: "GND", 2: "+3V3", 3: "SDA", 4: "SCL", "MP": "GND"}, at=(35.5, 26, 0), block="Connectors")
for i, (x, y) in enumerate([(3, 3), (42, 3), (3, 27), (42, 27)]):
    d.hole(f"H{i + 1}", x, y, "MountingHole:MountingHole_2.2mm_M2")

d.netclass("Power", ["VIN", "VIN_P", "+3V3"], track_width=0.4)
d.zone("GND", "B.Cu")
d.label_at = (30, 4.5)
d.build(HERE)
