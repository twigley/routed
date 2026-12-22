"""Print the pins of library symbols and the pads of library footprints. Run with the Python of KiCad 10:
show.py Device:R Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"""
import sys
import pcbnew
import kgen

for arg in sys.argv[1:]:
    lib, name = arg.split(":")
    if (kgen.SHARE / "symbols" / f"{lib}.kicad_sym").exists():
        pins = kgen.symbol_pins(arg)
        print(arg, "| fp:", kgen.sym_prop(arg, "Footprint"), "|", kgen.sym_prop(arg, "Description")[:70])
        print("  " + "  ".join(f"{p['number']}={p['name']}[{p['type'][:4]}{'/u%d' % p['unit'] if p['unit'] > 1 else ''}]"
                               for p in sorted(pins, key=lambda p: (len(p['number']), p['number']))))
    else:
        fp = pcbnew.FootprintLoad(str(kgen.SHARE / "footprints" / f"{lib}.pretty"), name)
        if fp is None:
            print(arg, "NOT FOUND")
            continue
        bb = fp.GetBoundingBox(False)
        pads = {}
        for p in fp.Pads():
            pads.setdefault(p.GetNumber(), []).append((round(pcbnew.ToMM(p.GetPosition().x), 2), round(pcbnew.ToMM(p.GetPosition().y), 2)))
        print(arg, f"| box {pcbnew.ToMM(bb.GetWidth()):.1f} x {pcbnew.ToMM(bb.GetHeight()):.1f}")
        print("  " + "  ".join(f"{k}@{v[0][0]},{v[0][1]}" + (f"(x{len(v)})" if len(v) > 1 else "") for k, v in pads.items()))
