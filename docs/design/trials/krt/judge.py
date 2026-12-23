"""Judge one routed board: judge.py BOARD INPUT_DIR SLUG OUT.json   (host Python, standard library only)
KiCad 10.0.9 in its own folder, with no network. Rules of the ORIGINAL project, then those that the tool shipped."""
import json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
K = Path.home() / "krt_test"; LIMIT = 499
def plain(p):  # a board from the seal is data: check it before KiCad opens it
    if p.is_symlink() or not p.is_file(): return "not a plain file"
    n = p.stat().st_size
    if not 100 < n < 300 << 20: return f"size {n}"
    head = p.open("rb").read(200)
    if not head.lstrip().startswith(b"(kicad_pcb") or b"\0" in p.read_bytes(): return "not a KiCad board"
def key(v): return v.get("type"), tuple(sorted((i.get("description", ""), round(i["pos"]["x"], 3), round(i["pos"]["y"], 3)) for i in v.get("items", [])))
def drc(board, save):
    out = board.with_name("drc.json"); out.unlink(missing_ok=True)
    r = subprocess.run([str(K / "kit/kicad-cli"), "pcb", "drc", "--refill-zones", *(["--save-board"] if save else []), "--severity-all", "--format", "json", "--units", "mm", "-o", str(out), str(board)],
                       capture_output=True, text=True, timeout=1800, cwd=board.parent)
    if r.returncode or not out.exists(): raise RuntimeError(f"kicad-cli {r.returncode}: {(r.stdout + r.stderr)[-300:]}")
    return json.loads(out.read_text())
def score(rep, was):
    err = [v for v in rep["violations"] if v["severity"] == "error"]; left = Counter(map(key, was)); new = []
    for v in err:
        if left[key(v)] > 0: left[key(v)] -= 1
        else: new.append(v)
    copper = [v for v in err if any(i.get("description", "").startswith(("Track", "Via", "Arc")) for i in v.get("items", []))]
    rout = [v for v in err if v in new or v in copper]
    return dict(unconnected=len(rep["unconnected_items"]), capped=len(rep["unconnected_items"]) >= LIMIT, errors=len(err), new=len(new), copper=len(copper), routing=len(rout),
                routing_by_type=Counter(v["type"] for v in rout).most_common(), warnings=len(rep["violations"]) - len(err))
def main(board, inp, slug, dst):
    board, inp = Path(board), Path(inp); res = {"board": str(board)}
    if why := plain(board): res["refused"] = why
    else:
        with tempfile.TemporaryDirectory(dir=K / "tmp") as td:
            for name in ("input", "original", "own"):
                d = Path(td) / name; d.mkdir(); f = d / f"{slug}.kicad_pcb"
                shutil.copyfile(inp / f"{slug}.kicad_pcb" if name == "input" else board, f)
                src = board if name == "own" else inp / f"{slug}.kicad_pcb"
                for e in (".kicad_pro", ".kicad_dru"):
                    s = src.with_suffix(e)
                    if s.is_file() and not s.is_symlink() and s.stat().st_size < 20 << 20: shutil.copyfile(s, f.with_suffix(e))
                rep = drc(f, name != "own")
                if name == "input": was = [v for v in rep["violations"] if v["severity"] == "error"]; res["input"] = score(rep, [])
                else: res[name] = score(rep, was)
            r = subprocess.run(["env", "-i", "PATH=/usr/bin:/bin", "bwrap", "--ro-bind", str(K / "parts/kicadroot"), "/", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev", "--ro-bind", td, "/in", "--ro-bind", str(K / "kit"), "/extra",
                                "--unshare-net", "--unshare-pid", "--die-with-parent", "--setenv", "HOME", "/tmp", "/usr/bin/python3", "/extra/count.py", f"/in/original/{slug}.kicad_pcb", f"/in/input/{slug}.kicad_pcb"], capture_output=True, text=True, timeout=3600)
            m = re.search(r"^COUNT (.*)$", r.stdout, re.M); res["count"] = json.loads(m[1]) if m else {"error": (r.stdout + r.stderr)[-500:]}
    Path(dst).write_text(json.dumps(res, indent=1)); return res
if __name__ == "__main__":
    r = main(*sys.argv[1:]); print(json.dumps(r)[:1500])
