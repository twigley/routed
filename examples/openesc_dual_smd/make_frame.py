"""Frame for placing dual_smd from its schematic: prep.py's stripped board, keeping only the parts a designer
would pin (FETs, shunts, wiring pads by default) and dropping vias that sat under any other part.

    python examples/openesc_dual_smd/make_frame.py <prep out>/scratch.kicad_pcb frame.kicad_pcb [--pin REGEX]
"""
import re
import sys
from pathlib import Path

from copperway.io import sexpr
from copperway.place import footprints, placer


def main(src: Path, dst: Path, pin: str = r"Q[12]0[123]|R[12]50|P\d+") -> None:
    text = src.read_text(encoding="utf-8")
    boxes = []  # courtyards of the parts that will move
    drop = set()
    for head, a, b in sexpr.top_level_spans(text):
        if head != "footprint":
            continue
        n = sexpr.parse(text[a:b])
        ref = next(sexpr.unquote(p[2]) for p in n.children("property") if sexpr.unquote(p[1]) == "Reference")
        if re.fullmatch(pin, ref):
            continue
        at = n.child("at")
        it = placer.Item(ref, footprints.info(sexpr.unquote(n[1]), n), "", float(at[1]), float(at[2]),
                         float(at[3]) if len(at) > 3 else 0.0, sexpr.unquote(n.child("layer")[1]) == "B.Cu")
        if it.bottom:  # board footprints on the bottom are stored mirrored: measure the library orientation
            it.bottom = False
            x0, y0, x1, y1 = it.fp.box
            it.fp.box = (x0, -y1, x1, -y0)
            it.bottom = True
        boxes.append(placer._box(it, it.x, it.y))
        drop.add((a, b))
    out, last, vias = [], 0, 0
    for head, a, b in sexpr.top_level_spans(text):
        gone = (a, b) in drop
        if head == "via":
            at = sexpr.parse(text[a:b]).child("at")
            x, y = float(at[1]), float(at[2])
            gone = any(q[0] <= x <= q[2] and q[1] <= y <= q[3] for q in boxes)
            vias += gone
        if gone:
            out.append(text[last:a])
            last = b
    dst.write_text("".join(out) + text[last:], encoding="utf-8")
    print(f"{dst}: {len(drop)} parts left to the placer, {vias} of their vias dropped")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(Path(a[0]), Path(a[1]), a[a.index("--pin") + 1] if "--pin" in a else r"Q[12]0[123]|R[12]50|P\d+")
