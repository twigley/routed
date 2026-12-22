"""Check an example project with kicad-cli: ERC, DRC with schematic parity, and the nets of the schematic
against the pads of the board. Run with the Python of KiCad 10:

    python.exe tools/check.py <folder> [--png]

Exit code 0 means: no ERC error, no DRC error except open connections, and the nets agree."""
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pcbnew
import kgen

CLI = str(Path(sys.executable).with_name("kicad-cli.exe" if sys.platform == "win32" else "kicad-cli"))


def run(*args):
    r = subprocess.run([CLI, *args], capture_output=True, text=True)
    if r.returncode not in (0, 5):
        print("kicad-cli", " ".join(args[:3]), "exit", r.returncode, r.stderr[-400:])
    return r.returncode


def main(folder, png=False, board=None):
    folder = Path(folder)
    name = folder.name if not board else Path(board).stem
    sch, pcb = folder / f"{name}.kicad_sch", Path(board) if board else folder / f"{name}.kicad_pcb"
    tmp = Path(tempfile.mkdtemp())
    bad = 0
    if not board:
        run("sch", "erc", "--format", "json", "--severity-all", "-o", str(tmp / "erc.json"), str(sch))
        erc = json.loads((tmp / "erc.json").read_text())
        v = [x for s in erc["sheets"] for x in s["violations"]]
        c = Counter((x["severity"], x["type"]) for x in v)
        print("ERC:", dict(c) or "clean")
        exp = (folder / "expected.yaml").read_text(encoding="utf-8") if (folder / "expected.yaml").exists() else ""
        m = __import__("re").search(r"^erc_accepted:\s*\[(.*?)\]", exp, __import__("re").M)
        accepted = [t.strip() for t in m.group(1).split(",")] if m else []
        for x in v:
            if x["severity"] == "error" and x["type"] in accepted:
                print("    accepted (see README):", x["type"], [i["description"] for i in x["items"]][:2])
            elif x["severity"] == "error":
                bad += 1
                print("   ", x["type"], x["description"], [i["description"] for i in x["items"]][:2])
        run("sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(tmp / "net.net"), str(sch))
        tree = kgen.parse((tmp / "net.net").read_text(encoding="utf-8"))[0]
        want = {}
        for net in kgen.child(tree, "nets")[1:]:
            nname = kgen.unq(kgen.child(net, "name")[1])
            for node in net:
                if isinstance(node, list) and node[0] == "node":
                    want[(kgen.unq(kgen.child(node, "ref")[1]), kgen.unq(kgen.child(node, "pin")[1]))] = nname
        b = pcbnew.LoadBoard(str(pcb))
        diff = 0
        seen = set()
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                key = (fp.GetReference(), pad.GetNumber())
                if not pad.GetNumber():
                    continue
                seen.add(key)
                have, exp = pad.GetNetname(), want.get(key, "")
                if have != exp and not (key not in want and have):
                    diff += 1
                    print("    net differs", key, "board:", have, "schematic:", exp)
        missing = [k for k in want if k not in seen]
        print(f"nets: {len(want)} schematic pins, {diff} differences, {len(missing)} pins without a pad {missing[:5]}")
        bad += diff + len(missing)
    args = ["pcb", "drc", "--format", "json", "--severity-all", "-o", str(tmp / "drc.json")]
    run(*args, *([] if board else ["--schematic-parity"]), str(pcb))
    drc = json.loads((tmp / "drc.json").read_text())
    c = Counter((x["severity"], x["type"]) for x in drc["violations"])
    print("DRC:", dict(c) or "clean", "| open connections:", len(drc["unconnected_items"]),
          "| parity:", len(drc.get("schematic_parity", [])))
    for x in drc["violations"]:
        if x["severity"] == "error":
            bad += 1
            print("   ", x["type"], x["description"][:90], [i["description"][:50] for i in x["items"]][:2])
    for x in drc.get("schematic_parity", [])[:8]:
        bad += 1
        print("    parity", x["description"][:90], [i["description"][:50] for i in x["items"]][:2])
    if png:
        run("pcb", "render", "--side", "top", "--width", "1400", "--height", "1000", "--quality", "basic",
            "-o", str(folder / f"{name}.png"), str(pcb))
    print("RESULT", name, "OK" if not bad else f"{bad} problems")
    return bad


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    sys.exit(1 if main(a[0], "--png" in sys.argv, a[1] if len(a) > 1 else None) else 0)
