"""scripts/gpu_test.py: the verdict of the test of a PC with an Nvidia card, and the ZIP file for that PC."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session  # noqa: E402
import gpu_test as gt  # noqa: E402


def _run(mode, n=1, tracks="5:a", secs=2.0, path=None, **more):
    want = {"core": gt.CORE, "triton": gt.TRITON, "plain": gt.PLAIN, "cpu": "CPU"}
    return {"id": f"si-{mode}-{n}", "name": "si", "mode": mode, "status": "ok", "path": path or want[mode], "tracks": tracks, "open": 0,
            "routing_errors": 0, "timing_s": {"route_and_repair": secs}, **more}


GOOD = [_run("core", n, secs=s) for n, s in ((1, 1.0), (2, 2.0), (3, 9.0))] + [_run("cpu", secs=10.0), _run("plain", tracks="5:b", secs=60.0)]


def test_a_good_run():
    text, good = gt.judge(GOOD, {"si": {"linux cpu": "5:a", "wsl2 GPU core": "5:a"}}, "installed")
    assert good and "RESULT: OK" in text
    assert "| si | 0 | 10.0 | 60.0 | - | 2.0 | 5.0 x | same as cpu; same as linux cpu; same as wsl2 GPU core |" in text


@pytest.mark.parametrize("rows,ref,words", [
    ([*GOOD, _run("core", 4, tracks="5:c")], {}, "other tracks in each run"),
    (GOOD, {"si": {"wsl2 GPU core": "5:x"}}, "DIFFERS from wsl2 GPU core"),
    ([_run("core", path=gt.PLAIN), *GOOD[3:]], {}, "ran on 'plain relaxation (slow)'"),
    ([*GOOD, {"id": "kernels", "status": "FAILED", "error": "scan"}], {}, "FAILED: kernels: scan"),
    ([{**_run("core"), "status": "TIME LIMIT", "error": "stopped"}, *GOOD[3:]], {}, "FAILED: si-core-1: stopped"),
    (GOOD[3:], {}, "There is no Rust core"),
])
def test_problems_are_found(rows, ref, words):
    text, good = gt.judge(rows, ref, "why")
    assert not good and "RESULT: PROBLEM" in text and words in text, text


def test_a_difference_from_a_cpu_is_told_but_is_no_problem():
    rows = [*GOOD[:3], _run("cpu", tracks="5:z", routing_errors=None)]
    text, good = gt.judge(rows, {"si": {"linux cpu": "5:z"}}, "installed")
    assert good and "DIFFERS from cpu; DIFFERS from linux cpu" in text and "design rule check did not run" in text


def test_the_fingerprint_does_not_depend_on_the_file_format(tmp_path):
    ours = '(kicad_pcb\n(net 2 "/A (1)")\n(segment (start 1.0000 2.50) (end 3 4) (width 0.25) (layer "F.Cu") (net 2) (uuid "x"))\n' \
           '(via (at 5.10 6) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2) (uuid "y"))\n)\n'
    kicad = '(kicad_pcb\n\t(via\n\t\t(at 5.1 6)\n\t\t(size 0.6)\n\t\t(drill 0.3)\n\t\t(layers "F.Cu" "B.Cu")\n\t\t(net "/A (1)")\n\t)\n' \
            '\t(segment\n\t\t(start 3 4)\n\t\t(end 1 2.5)\n\t\t(width 0.25)\n\t\t(layer "F.Cu")\n\t\t(net "/A (1)")\n\t)\n)\n'
    got = []
    for t in (ours, kicad, kicad.replace("5.1 6", "5.2 6"), kicad.replace("F.Cu\")\n\t\t(net", "B.Cu\")\n\t\t(net")):
        (tmp_path / "b").write_text(t)
        got.append(amd_session._tracks(tmp_path / "b"))
    assert got[0] == got[1] and got[0].startswith("2:") and len(set(got)) == 3


def test_the_zip_has_the_code_the_wheels_and_the_boards(tmp_path):
    if subprocess.run(["git", "rev-parse"], cwd=ROOT, capture_output=True).returncode:
        pytest.skip("no git folder")
    c = tmp_path / "corpus"
    (c).mkdir()
    (c / "manifest.json").write_text(json.dumps([{"slug": s, "local_pcb": "b.kicad_pcb"} for s in gt.CORPUS_BOARDS]))
    for s in gt.CORPUS_BOARDS:
        (c / s).mkdir()
        (c / s / "b.kicad_pcb").write_text("(kicad_pcb)")
        (c / s / "notes.txt").write_text("not needed")
    gt.pack(tmp_path / "x.zip", c)
    names = zipfile.ZipFile(tmp_path / "x.zip").namelist()
    assert "copperway-gpu-test/COMMIT.txt" in names and "copperway-gpu-test/gpu-test-boards/ecu/b.kicad_pcb" in names
    assert "copperway-gpu-test/copperway/cli.py" in names and not any("notes.txt" in n or ".git/" in n for n in names)


def test_the_starter_is_ascii_and_changes_no_policy():
    s = (ROOT / "scripts" / "windows_gpu_test.ps1").read_bytes()
    assert s.isascii() and b"Set-ExecutionPolicy" not in s and b"-TorchIndex cu132" in s
