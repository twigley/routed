"""motor_driver: two brushed DC motor drivers, 24 V and 2.5 A each. High current into small pads, thermal
pads with vias, a bulk capacitor."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
from kgen import Design  # noqa: E402

d = Design("motor_driver", "Dual DC motor driver: 2 x DRV8871, 6.5-45 V, 2 A each", layers=2)
d.rect(60, 46, r=1.5)
d.notes = ["Current limit: 64 kV / R(ILIM). R1 and R2 = 27k give a trip current of 2.2 A to 2.6 A (the data sheet gives 59 kV to 69 kV).",
           "The data sheet says that U1 handles 2 A RMS at 25 C on a standard FR-4 board, and 3.6 A peak. Each motor must take 2 A or less.",
           "Pad 9 of U1 and U2 is the heat path: it joins the ground pours on both layers through the vias of the footprint.",
           "C1 supplies the current peaks. C2 and C3 sit at the VM pins.",
           "F1 (5 A) is above the 4 A load of two motors. D1 clips small transients only: its clamp voltage is above the 50 V absolute maximum of VM.",
           "No TVS diode fits the 6.5 V to 45 V range. A real design needs a limited supply range or another surge part.",
           "The inputs IN1 and IN2 have pull-down resistors inside U1 and U2."]

d.part("J1", "Connector:Screw_Terminal_01x02", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
       "VM 6.5-45V", {1: "VM_RAW", 2: "GND"}, at=(6, 20.5, 270), block="Supply")
d.part("F1", "Device:Fuse", "Fuse:Fuse_1812_4532Metric", "5A", {1: "VM_RAW", 2: "VM"}, at=(15, 9, 0), block="Supply")
d.part("D1", "Device:D_TVS", "Diode_SMD:D_SMB", "SMBJ48A", {1: "VM", 2: "GND"}, at=(15, 36, 90), block="Supply")
d.part("C1", "Device:C_Polarized", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", "100u 63V", {1: "VM", 2: "GND"},
       at=(21, 23, 0), block="Supply")
for k, (y, ch) in enumerate(((13, "A"), (33, "B"))):
    n = k + 1
    d.part(f"U{n}", "Driver_Motor:DRV8871DDA",
           "Package_SO:Texas_HTSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.4x3.1mm_ThermalVias", "DRV8871DDA",
           {"VM": "VM", "GND": "GND", "IN1": f"IN1{ch}", "IN2": f"IN2{ch}", "ILIM": f"ILIM{ch}",
            "OUT1": f"OUT1{ch}", "OUT2": f"OUT2{ch}"}, at=(37, y, 0), block=f"Driver {ch}")
    d.C(f"C{n + 1}", "100n 100V", "VM", "GND", (42.5, y + 5, 180), f"Driver {ch}", size="0805_2012")
    d.R(f"R{n}", "27k", f"ILIM{ch}", "GND", (31.5, y + 4.5, 0), f"Driver {ch}")
    d.part(f"J{n + 1}", "Connector:Screw_Terminal_01x02",
           "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal", f"MOTOR {ch}",
           {1: f"OUT1{ch}", 2: f"OUT2{ch}"}, at=(53, y + 2.54, 90), block=f"Driver {ch}")
d.part("J4", "Connector_Generic:Conn_01x05", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", "CONTROL",
       {1: "GND", 2: "IN1A", 3: "IN2A", 4: "IN1B", 5: "IN2B"}, at=(24, 4, 90), block="Supply")
for i, (x, y) in enumerate([(4, 4), (45.5, 3.8), (4, 42), (45.5, 42.5)]):
    d.hole(f"H{i + 1}", x, y)

d.netclass("Power", ["VM_RAW", "VM", "OUT1A", "OUT2A", "OUT1B", "OUT2B"], track_width=1.0, clearance=0.25,
           via_diameter=0.8, via_drill=0.4)
d.zone("GND", ["F.Cu", "B.Cu"], solid=True)
d.label_at = (30, 43.5)
d.build(HERE)
