"""Real-board test: strip the finished OpenESC dual_smd board back to its power copper, for routing from scratch.

    python examples/openesc_dual_smd/prep.py <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_pcb <out_dir>

Keeps parts, zones (power copper) and vias of zone nets (power fanout); removes every track and every other via;
adds track keep-outs over the power-shape fills (PNS ignores copper fills); then, with the engine, drops the kept
vias the removed tracks left dangling, and refills the pours with kicad-cli (KiCad 10) so the bus rule sees whole
buses. The source board is only read.
"""
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from pcbroute.executor.engine_client import EngineClient
from pcbroute.io import sexpr
from pcbroute.io.downconvert import downconvert_file
from pcbroute.verify.drc_kicad import _arg_path, find_kicad_cli


def kid(n, h):
    return next((c for c in n[1:] if isinstance(c, list) and c and c[0] == h), None)


def drop_spans(text: str, drop) -> str:
    out, last = [], 0
    for head, a, b in sexpr.top_level_spans(text):
        if drop(head, sexpr.parse(text[a:b])):
            out.append(text[last:a])
            last = b
    return "".join(out) + text[last:]


def main(src: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / "scratch.kicad_pcb"
    shutil.copy(src.with_suffix(".kicad_pro"), dst.with_suffix(".kicad_pro"))
    text = src.read_text()
    zones = sexpr.parse(text).children("zone")
    zone_nets = {kid(z, "net")[1] for z in zones if kid(z, "net")}
    body = drop_spans(text, lambda h, n: h in ("segment", "arc") or (h == "via" and (kid(n, "net") or [0, ""])[1] not in zone_nets))
    ko = []
    for z in zones:
        net, layer = kid(z, "net")[1], kid(z, "layer")[1]
        if net == '"GND"':
            continue
        for fp in z.children("filled_polygon"):
            pts = " ".join(f"(xy {p[1]} {p[2]})" for p in kid(fp, "pts")[1:] if p[0] == "xy")
            ko.append(f'\t(zone (net "") (layer {layer}) (uuid "{uuid.uuid4()}") (name "ko_{net.strip(chr(34))}") (hatch edge 0.5)\n'
                      f'\t\t(connect_pads (clearance 0)) (min_thickness 0.25)\n'
                      f'\t\t(keepout (tracks not_allowed) (vias allowed) (pads allowed) (copperpour allowed) (footprints allowed))\n'
                      f'\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5))\n\t\t(polygon (pts {pts})))\n')
    end = body.rstrip().rfind(")")
    dst.write_text(body[:end] + "".join(ko) + body[end:])

    with tempfile.TemporaryDirectory(dir=out_dir) as td:  # kept vias left dangling by the removed tracks
        k9 = Path(td) / "k9.kicad_pcb"
        downconvert_file(dst, k9)
        shutil.copy(dst.with_suffix(".kicad_pro"), k9.with_suffix(".kicad_pro"))
        with EngineClient(python=sys.executable) as c:
            c.construct(k9)
            dead = {v.item_a for v in c.r.run_drc() if v.error_code == 12}
    dst.write_text(drop_spans(dst.read_text(), lambda h, n: h == "via" and sexpr.unquote(kid(n, "uuid")[1]) in dead))

    cli = find_kicad_cli()
    if cli:  # refill: pours without the old routing's antipads
        subprocess.run([cli, "pcb", "drc", "--refill-zones", "--save-board", "-o", _arg_path(cli, out_dir / "refill.rpt"),
                        _arg_path(cli, dst)], check=True, capture_output=True)
    else:
        print("kicad-cli (KiCad 10) not found: pours not refilled; the bus rule will see the old antipads")
    print(f"{dst}: kept vias of {len(zone_nets)} zone nets, dropped {len(dead)} dangling, {len(ko)} keep-outs, "
          f"refilled: {bool(cli)}")
    return dst


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
