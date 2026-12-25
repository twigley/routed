"""Make the input that both tools get, from a corpus project. Runs with copperway's Python in ours.sh.
    prep.py BOARD.kicad_pcb OUT_DIR SLUG ORDER
Removes tracks, arcs, vias, teardrops, tuning patterns and groups. Keeps the placement, the outline and the pours. KiCad 10.0.9
fills the pours again and saves the board. ORDER 0 keeps the order of the footprints in the file, ORDER n shuffles it."""
import os, random, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "krt_test/copperway"))
from copperway.io import sexpr
src, out, slug, order = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)
def rebuild(text, drop, order=0):
    keep, last, feet = [], 0, []
    for head, a, b in sexpr.top_level_spans(text):
        keep.append(text[last:a]); last = b
        block = text[a:b]
        if drop(head, block): continue
        if head == "footprint": feet.append((len(keep), block))
        keep.append(block)
    keep.append(text[last:])
    if order:
        blocks = [f for _, f in feet]; random.Random(order).shuffle(blocks)
        for (i, _), f in zip(feet, blocks): keep[i] = f
    return "".join(keep)
dst = out / f"{slug}.kicad_pcb"
gone = lambda h, t: h in {"segment", "arc", "via", "group", "generated"} or h == "zone" and "teardrop" in t[:3000] and "(attr" in t[:3000]
dst.write_text(rebuild(src.read_text(encoding="utf-8-sig"), gone), encoding="utf-8")
for ext in (".kicad_pro", ".kicad_dru"):
    if src.with_suffix(ext).exists(): shutil.copyfile(src.with_suffix(ext), dst.with_suffix(ext))
r = subprocess.run([str(Path.home() / "krt_test/kit/kicad-cli"), "pcb", "drc", "--refill-zones", "--save-board", "--severity-all", "--format", "json",
                    "-o", str(out / "input_drc.json"), str(dst)], capture_output=True, text=True)
if r.returncode: sys.exit(f"KiCad: {r.returncode} {r.stdout[-300:]} {r.stderr[-300:]}")
if src.with_suffix(".kicad_pro").exists(): shutil.copyfile(src.with_suffix(".kicad_pro"), dst.with_suffix(".kicad_pro"))  # KiCad may have written it
dst.with_suffix(".kicad_prl").unlink(missing_ok=True)
if order: dst.write_text(rebuild(dst.read_text(encoding="utf-8"), lambda h, t: False, order), encoding="utf-8")
heads = [h for h, _, _ in sexpr.top_level_spans(dst.read_text(encoding="utf-8"))]
print(slug, order, {h: heads.count(h) for h in ("footprint", "zone", "segment", "arc", "via")})
