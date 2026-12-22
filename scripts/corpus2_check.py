"""Check that each board of a corpus opens in kicad-cli, and read its parts and copper from the tool.

    python scripts/corpus2_check.py BOARDS_DIR OUT.json [--kicad-cli PATH] [--timeout 300] [--only slug ...]

BOARDS_DIR holds manifest.json and one folder per board. Only the board file is copied to a new temporary folder
(kicad-cli may write next to it, and the source stays untouched). The board files are untrusted data:
kicad-cli only reads them. For each board the output holds: opened (true or false), the parts it lists, the KiCad
version, the thinnest track, the through vias and the board area (with --stats). With --drc it adds the DRC counts.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

KICAD = r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"


def run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")


def check(src: Path, entry: dict, cli: str, timeout: int, drc: bool, stats: bool) -> dict:
    """Open the board with `pcb export pos` (parts) and `pcb export stats` (copper and size). DRC only with --drc: on a busy
    machine it ran for many minutes without output."""
    res = {"slug": entry["slug"], "opened": False}
    with tempfile.TemporaryDirectory(prefix="c2chk_") as tmp:
        dst = Path(tmp) / "b"
        dst.mkdir()
        # only the board file: KiCad 6 and later keep the footprints inside it, and a library table that points to
        # a missing or remote library can stop kicad-cli
        board = str(dst / "board.kicad_pcb")
        shutil.copyfile(src / entry["slug"] / entry["local_pcb"], board)
        t0 = time.time()
        try:
            pos = Path(tmp) / "pos.csv"
            r = run([cli, "pcb", "export", "pos", "--format", "csv", "--output", str(pos), board], timeout)
            if not pos.exists():
                res["error"] = (r.stderr or r.stdout)[-200:]
                return res
            res["parts_in_pos"] = max(0, len(pos.read_text(encoding="utf-8", errors="replace").splitlines()) - 1)
            st = Path(tmp) / "stats.json"
            if stats:
                run([cli, "pcb", "export", "stats", "--format", "json", "--output", str(st), board], timeout)
            if st.exists():
                d = json.loads(st.read_text(encoding="utf-8", errors="replace"))
                res["kicad"] = d.get("metadata", {}).get("generator", "")
                res["min_track_width"] = d.get("board", {}).get("min_track_width", "")
                res["vias"] = d.get("vias", {}).get("through", 0)
                res["board_area"] = d.get("board", {}).get("area", "")
            res["opened"] = True
            if drc:
                out = Path(tmp) / "drc.json"
                run([cli, "pcb", "drc", "--format", "json", "--units", "mm", "--severity-all", "--output", str(out), board], timeout)
                if out.exists():
                    d = json.loads(out.read_text(encoding="utf-8", errors="replace"))
                    res.update(violations=len(d.get("violations", [])), unconnected=len(d.get("unconnected_items", [])))
        except subprocess.TimeoutExpired:
            res["error"] = "timeout"
        res["seconds"] = round(time.time() - t0, 1)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("boards", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--kicad-cli", default=KICAD)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--drc", action="store_true", help="also run the DRC (slow on a busy machine)")
    ap.add_argument("--stats", action="store_true", help="also export the board statistics (slow on a busy machine)")
    ap.add_argument("--only", nargs="*", default=[])
    a = ap.parse_args(argv)
    manifest = json.loads((a.boards / "manifest.json").read_text(encoding="utf-8"))
    done = json.loads(a.out.read_text()) if a.out.exists() else {}
    for e in manifest:
        if (a.only and e["slug"] not in a.only) or e["slug"] in done:
            continue
        done[e["slug"]] = check(a.boards, e, a.kicad_cli, a.timeout, a.drc, a.stats)
        a.out.write_text(json.dumps(done, indent=1))
        print(e["slug"], done[e["slug"]], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
