"""scripts/amd_run.sh for a private Linux PC with a Radeon that AMD does not list (RX 6700 XT = gfx1031), and the words of the
quick check. A stand-in Python takes the place of the environment, so nothing is downloaded."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session as A  # noqa: E402

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="runs a bash script with fake programs")

# The environment's Python: logs each call with the override and the chip. The quick check fails as FAIL says (native, both).
PYTHON = r"""#!/bin/bash
log="$PCB_TEST_LOG"
echo "py $* | override=${HSA_OVERRIDE_GFX_VERSION:-none} chip=${HIP_VISIBLE_DEVICES:-none}" >> "$log"
case "$*" in
    *"import torch"*) exit 0 ;;
    *"- gfx"*) cat > /dev/null; echo "a library says 7 things"; echo "$CHIP"; exit 0 ;;
    *"--steps core-install card"*)
        mkdir -p "$PCB_TEST_ROOT/amd-results"; echo x > "$PCB_TEST_ROOT/amd-results/amd-x-cuda-short.tar.gz"
        if [ "$FAIL" = none ]; then echo "VERDICT: no card"; exit 3; fi
        if [ "$FAIL" = both ] || { [ "$FAIL" = native ] && [ -z "$HSA_OVERRIDE_GFX_VERSION" ]; }; then echo "VERDICT: bad"; exit 1; fi
        echo "VERDICT: good"; exit 0 ;;
    *amd_session.py*) echo "the long session"; exit 0 ;;
esac
exit 0
"""


class Pc:
    def __init__(self, tmp, *versions, docker=True):
        self.root, self.log = tmp / "pc b", tmp / "log"
        (self.root / "scripts").mkdir(parents=True)
        for f in ("amd_run.sh",):
            (self.root / "scripts" / f).write_text((ROOT / "scripts" / f).read_text(encoding="utf-8"), encoding="utf-8")
        env_bin = self.root / ".work/mamba/envs/pcbroute/bin"
        (self.root / "scripts" / "setup_env.sh").write_text(f"""#!/bin/bash
echo "setup try=$COPPERWAY_AMD_TRY own=$COPPERWAY_OWN_ENV tmp=$TMPDIR" >> "$PCB_TEST_LOG"
mkdir -p "{env_bin}"; cp "{tmp}/python" "{env_bin}/python"; chmod +x "{env_bin}/python"
""")
        (tmp / "python").write_text(PYTHON)
        nodes = tmp / "nodes"
        for i, v in enumerate((0, *versions)):
            (nodes / str(i)).mkdir(parents=True)
            (nodes / str(i) / "properties").write_text(f"simd_count 4\ngfx_target_version {v}\n")
        b = tmp / "bin"
        b.mkdir()
        for name, body in (("docker", 'echo "docker $*" >> "$PCB_TEST_LOG"'), ("sleep", "exit 0"), ("df", 'printf "x\\nx 1 1 99999999 1 /\\n"')):
            if name != "docker" or docker:
                (b / name).write_text(f"#!/bin/bash\n{body}\n")
                (b / name).chmod(0o755)
        self.env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "COPPERWAY_KFD_NODES": str(nodes), "COPPERWAY_KFD_DEV": "/dev/null",
                    "PCB_TEST_LOG": str(self.log), "PCB_TEST_ROOT": str(self.root), "FAIL": "", "CHIP": ""}
        for v in ("HSA_OVERRIDE_GFX_VERSION", "HIP_VISIBLE_DEVICES", "COPPERWAY_PYTHON"):
            self.env.pop(v, None)

    def run(self, **env):
        r = subprocess.run(["bash", str(self.root / "scripts" / "amd_run.sh"), "short"], env={**self.env, **env}, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        return r.returncode, r.stdout + r.stderr, self.log.read_text() if self.log.exists() else ""


@linux
def test_rx_6700_xt_needs_no_docker_and_no_override(tmp_path):
    pc = Pc(tmp_path, 100306, 100301)  # the small chip of a Ryzen comes first in the list
    code, out, log = pc.run(HSA_OVERRIDE_GFX_VERSION="10.3.0", CHIP="1")
    assert code == 0 and "AMD card: gfx1031" in out and "not on AMD's list" in out and "tries it" in out, out
    assert "docker" not in log and f"setup try=1 own=1 tmp={pc.root}/.work/tmp" in log
    assert "override=10.3.0" not in log and "The test starts without it" in out  # the setting of the PC does not get in the way
    assert out.index("VERDICT: good") < out.index("the long session") and "amd_session.py short | override=none chip=1" in log
    assert "send this one file" in out and "DESTROY" not in out and "scp" not in out
    code, out, log2 = pc.run(CHIP="1")  # again: no second set-up
    assert code == 0 and log2.count("setup try") == 1


@linux
def test_the_second_way_is_automatic_and_remembered(tmp_path):
    pc = Pc(tmp_path, 100301)
    code, out, log = pc.run(FAIL="native")
    assert code == 0 and "second try: the card answers as gfx1030" in out
    assert "pip install -q --no-deps amd-torch-device-gfx1030==2.15.0+rocm10.2.0 rocm-sdk-device-gfx1030==10.2.0" in log and "amd_session.py short | override=10.3.0" in log
    n = log.count("--steps core-install card")
    code, out, log = pc.run(FAIL="native")  # the next start goes there at once
    assert code == 0 and "second try" not in out and log.count("--steps core-install card") == n + 1


@linux
def test_both_ways_fail(tmp_path):
    code, out, log = Pc(tmp_path, 100301).run(FAIL="both")
    assert code == 1 and "useful result too" in out and "amd-x-cuda-short.tar.gz" in out and "amd_session.py short |" not in log
    assert "amd_session.py short --steps versions" in log and "chip=none" in log and "chip=a" not in log  # the driver's messages go along


@linux
@pytest.mark.parametrize("version,gfx", [(100302, "gfx1032"), (100304, "gfx1034"), (100306, "gfx1036"), (100305, "gfx1035")])
def test_the_other_small_radeons(tmp_path, version, gfx):
    code, out, log = Pc(tmp_path, version).run()
    assert code == 0 and f"AMD card: {gfx}" in out and "docker" not in log
    assert ("inside the processor" in out) == (gfx in ("gfx1035", "gfx1036"))


@linux
@pytest.mark.parametrize("version", [90402, 110000, 100300, 90008, 110501])
def test_a_listed_card_keeps_the_docker_way(tmp_path, version):
    code, out, log = Pc(tmp_path, version).run()
    assert "docker run -d --name copperway-amd" in log and "docker exec" in log and "setup try" not in log
    assert "not on AMD's list" not in out and "HSA_OVERRIDE" not in log
    (tmp_path / "log").unlink()
    pc2 = tmp_path / "2"
    pc2.mkdir()
    assert "-e HSA_OVERRIDE_GFX_VERSION=10.3.0" in Pc(pc2, version).run(HSA_OVERRIDE_GFX_VERSION="10.3.0")[2]  # a wish of the user goes along


@linux
def test_plain_words_when_it_cannot_start(tmp_path):
    pc = Pc(tmp_path, 100301)
    code, out, log = pc.run(COPPERWAY_KFD_DEV=str(tmp_path / "none"))
    assert code == 1 and "STOPPED: there is no" in out and "modprobe amdgpu" in out and not log
    if os.getuid() != 0:
        locked = tmp_path / "kfd"
        locked.write_text("")
        locked.chmod(0)
        code, out, log = pc.run(COPPERWAY_KFD_DEV=str(locked))
        assert code == 1 and "usermod -aG render,video" in out and not log
    old = tmp_path / "old"
    old.mkdir()
    code, out, log = Pc(old, 80003, docker=True).run()  # RX 580
    assert code == 1 and "this AMD card (gfx803) is too old" in out and "docker" not in log


@linux
def test_no_second_way_when_there_is_no_card(tmp_path):
    code, out, log = Pc(tmp_path, 100301).run(FAIL="none")
    assert code == 1 and "VERDICT: no card" in out and "second try" not in out and "pip install" not in log and "amd-x-cuda-short.tar.gz" in out


# ------------------------------------------------------------ the words of the quick check
@pytest.mark.parametrize("row,words", [
    (dict(status="ok", name="AMD Radeon RX 6700 XT", arch="gfx1031", seconds=31.0, core="ok, 2.1 s"), "RX 6700 XT works for this test (gfx1031, 31.0 s)."),
    (dict(status="ok", name="X", core="no hipRTC"), "Only our compiled core does not start: no hipRTC"),
    (dict(status="TIME LIMIT", job="first kernel"), "took the job 'first kernel' and did not answer. This is a hang"),
    (dict(status="FAILED", cuda_available=False, error="PyTorch sees no card"), "PyTorch does not see the card"),
    (dict(status="FAILED", job="matrix product (rocBLAS)", error="ArithmeticError: wrong numbers from: x"), "calculates wrong numbers in the job 'matrix product"),
    (dict(status="FAILED", job="matrix product (rocBLAS)", error="Cannot read /x/TensileLibrary.dat: No such file"), "A file for this chip is missing"),
    (dict(status="FAILED", job="PyTorch kernels", error="HIP error: invalid device function"), "found no program for this card"),
    (dict(status="FAILED", job="first kernel", error="exit code -11, see card/log.txt"), "the job 'first kernel' failed: exit code -11")])
def test_verdicts(row, words):
    assert words in A.verdict(row) and A.verdict(row).startswith("VERDICT: ")


def _session(tmp_path, monkeypatch, child, **limits):
    """Run the first steps with a small program in the place of the real check."""
    script = tmp_path / "child.py"
    script.write_text("import json, sys, time, os, signal\nout = sys.argv[1]\n" + child)
    real = A._run
    monkeypatch.setattr(A, "_run", lambda cmd, log, limit, env=None: real([sys.executable, str(script), cmd[5], *cmd[3:5]] if "--child" in cmd else cmd, log, limit, env))
    monkeypatch.setattr(A, "plan", lambda m, d: [dict(id="card", child="card", limit=limits.get("limit", 20), core=True, verdict=True)])
    code = A.main(["short", "--results", str(tmp_path / "res")])
    return code, json.loads(next((tmp_path / "res").glob("*/card/result.json")).read_text())


def test_a_hang_a_crash_and_a_slow_convolution(tmp_path, monkeypatch, capsys):
    note = "open(out, 'w').write(json.dumps({'ok': False, 'job': %r}))\n"
    (tmp_path / "a").mkdir()
    code, r = _session(tmp_path / "a", monkeypatch, note % "first kernel" + "time.sleep(60)", limit=3)
    assert code == 1 and r["status"] == "TIME LIMIT" and "This is a hang" in r["note"]
    monkeypatch.undo()
    (tmp_path / "b").mkdir()
    code, r = _session(tmp_path / "b", monkeypatch, note % "PyTorch kernels" + "os._exit(139)")
    assert code == 1 and r["status"] == "FAILED" and "the job 'PyTorch kernels' failed: exit code 139" in r["note"]
    monkeypatch.undo()
    (tmp_path / "c").mkdir()  # the card still answers another program ("ping"): slow, not hung
    code, r = _session(tmp_path / "c", monkeypatch, "if 'ping' in sys.argv: sys.exit(0)\n" + note % A.CONV + "time.sleep(60)", limit=3)
    assert code == 0 and r["status"] == "ok" and "first convolution is very slow" in r["note"]
    out = capsys.readouterr().out
    assert out.count("VERDICT: ") >= 3
