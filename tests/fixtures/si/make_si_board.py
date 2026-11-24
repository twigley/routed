"""Generate the M7 SI fixture (KiCad 9 format): USB pair with an obstacle on its path, SPI length group with
5-10 mm natural skew, audio/switch-node keep-away, GND reference pour on B.Cu. Run: python make_si_board.py"""
import json
from pathlib import Path

HERE = Path(__file__).parent
NETS = ["GND", "USB_D+", "USB_D-", "SPI_SCK", "SPI_MOSI", "SPI_MISO", "AUDIO_IN", "SW_NODE", "OBST"]
CODE = {n: i + 1 for i, n in enumerate(NETS)}


def pad(ref, x, y, net, w=0.8, h=0.25):
    return (f'\t(footprint "t:{ref}" (layer "F.Cu") (at {x} {y})\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -1 0) (layer "F.SilkS") (hide yes) (effects (font (size 0.5 0.5))))\n'
            f'\t\t(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu" "F.Mask") (net {CODE[net]} "{net}")))\n')


def board() -> str:
    fp = []
    # USB pair: connector J (x=105) to MCU (x=150), 0.5 mm pitch; an obstacle pad sits on the straight path
    fp += [pad("J1", 105, 110.0, "USB_D+"), pad("J2", 105, 110.5, "USB_D-"),
           pad("U1", 150, 110.0, "USB_D+"), pad("U2", 150, 110.5, "USB_D-"),
           pad("X1", 127.5, 110.25, "OBST", w=1.5, h=1.5), pad("X2", 127.5, 104.0, "OBST", w=1.5, h=1.5)]
    # SPI: flash at x=150, MCU pins at increasing x -> natural lengths 35 / 30 / 25 mm
    for i, (net, x) in enumerate((("SPI_SCK", 115), ("SPI_MOSI", 120), ("SPI_MISO", 125))):
        fp += [pad(f"M{i}", x, 120 + 3 * i, net, w=0.6, h=0.6), pad(f"F{i}", 150, 120 + 3 * i, net, w=0.6, h=0.6)]
    # audio next to a switch node, 3 mm apart (keep-away 2 mm edge to edge)
    fp += [pad("A1", 110, 132, "AUDIO_IN", 0.6, 0.6), pad("A2", 140, 132, "AUDIO_IN", 0.6, 0.6),
           pad("S1", 110, 135, "SW_NODE", 0.6, 0.6), pad("S2", 140, 135, "SW_NODE", 0.6, 0.6),
           pad("G1", 102, 138, "GND", 0.8, 0.8)]
    zone = ('\t(zone (net 1) (net_name "GND") (layer "B.Cu") (uuid "00000000-0000-0000-0000-00000000a001")\n'
            '\t\t(hatch edge 0.5) (connect_pads (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)\n'
            '\t\t(fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))\n'
            '\t\t(polygon (pts (xy 100.5 100.5) (xy 159.5 100.5) (xy 159.5 139.5) (xy 100.5 139.5)))\n'
            '\t\t(filled_polygon (layer "B.Cu") (pts (xy 100.5 100.5) (xy 159.5 100.5) (xy 159.5 139.5) (xy 100.5 139.5))))\n')
    nets = "\t(net 0 \"\")\n" + "".join(f'\t(net {c} "{n}")\n' for n, c in CODE.items())
    return ('(kicad_pcb\n\t(version 20241229)\n\t(generator "pcbroute")\n\t(generator_version "9.0")\n'
            '\t(general (thickness 0.4))\n\t(paper "A4")\n'
            '\t(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (1 "F.Mask" user) (3 "B.Mask" user) (5 "F.SilkS" user)'
            ' (25 "Edge.Cuts" user))\n\t(setup (pad_to_mask_clearance 0))\n' + nets + "".join(fp) + zone +
            '\t(gr_rect (start 100 100) (end 160 140) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts"))\n)\n')


if __name__ == "__main__":
    (HERE / "si.kicad_pcb").write_text(board())
    pro = json.loads((HERE.parent / "clearance" / "clearance.kicad_pro").read_text())
    pro["meta"]["filename"] = "si.kicad_pro"
    pro["net_settings"]["classes"][0].update(clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3)
    (HERE / "si.kicad_pro").write_text(json.dumps(pro, indent=2))
    (HERE / "constraints.yaml").write_text(
        "fab: {outer_copper_mm: 0.035, dielectric_h_mm: 0.2, er: 4.5}\n"
        "diff_pairs: [{p: USB_D+, n: USB_D-, zdiff_ohm: 90, gap_mm: 0.2}]\n"
        "length_groups: [{name: SPI, nets: [SPI_SCK, SPI_MOSI, SPI_MISO], max_skew_mm: 1.0}]\n"
        "keepaway: [{a: SW_NODE, b: AUDIO_IN, min_mm: 2.0}]\n")
    print("wrote si.kicad_pcb, si.kicad_pro, constraints.yaml")
