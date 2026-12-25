"""Start-copperway.cmd and scripts/start_windows.ps1: the first start, the checks before a download, the second start.

Nothing is downloaded or installed. The flow tests run the real Windows PowerShell 5.1 in a temp folder, with a stand-in
for setup_env.ps1, for kicad-cli and for the environment's python.exe. They skip where there is no Windows PowerShell."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
PS = shutil.which("powershell.exe") if sys.platform == "win32" else None
needs_ps = pytest.mark.skipif(not PS, reason="needs native Windows PowerShell")

# Logs its arguments. The import probe prints 1, unless the file broken.txt is next to it.
FAKE_PY = r"""
using System; using System.IO;
public class P { public static int Main(string[] a) {
  string d = AppDomain.CurrentDomain.BaseDirectory;
  File.AppendAllText(Path.Combine(d, "calls.txt"), String.Join(" ", a) + "\n");
  string s = String.Join(" ", a);
  if (s.Contains("print(1)")) { if (File.Exists(Path.Combine(d, "broken.txt"))) return 1; Console.WriteLine("1"); }
  if (s.Contains("ui.doctor") && File.Exists(Path.Combine(d, "unwell.txt"))) return 1;
  return 0; } }
"""
FAKE_SETUP = r"""
param([switch]$DryRun, [switch]$ReplaceTorch, [string]$TorchIndex = '')
Add-Content (Join-Path $PSScriptRoot 'setup-calls.txt') "dry=$DryRun replace=$ReplaceTorch torch=$TorchIndex work=$env:COPPERWAY_WORK"
if ($DryRun) { exit 0 }
if (Test-Path (Join-Path $PSScriptRoot 'fail.txt')) { throw 'download failed' }
$e = Join-Path $env:COPPERWAY_WORK 'mamba\envs\pcbroute'
New-Item -ItemType Directory -Force $e | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'fake_python.exe') (Join-Path $e 'python.exe') -Force
Remove-Item (Join-Path $e 'broken.txt') -ErrorAction SilentlyContinue
"""


@pytest.fixture(scope="session")
def fake_python(tmp_path_factory):
    d = tmp_path_factory.mktemp("fakepy")
    (d / "p.cs").write_text(FAKE_PY)
    subprocess.run([PS, "-NoProfile", "-Command", "Add-Type -TypeDefinition (Get-Content -Raw p.cs) -OutputType "
                    "ConsoleApplication -OutputAssembly (Join-Path (Get-Location) 'python.exe')"], cwd=d, check=True, timeout=120)
    return d / "python.exe"


class Pc:
    def __init__(self, tmp, fake_python):
        self.root = tmp / "my copperway"  # a space, as in a real user's folder
        (self.root / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "Start-copperway.cmd", self.root)
        shutil.copy(ROOT / "pyproject.toml", self.root)
        (self.root / "wheels").mkdir()
        self.wheel = self.root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl"
        self.wheel.write_bytes(b"x")
        for f in ("start_windows.ps1", "env-lite.yml"):
            shutil.copy(ROOT / "scripts" / f, self.root / "scripts")
        (self.root / "scripts" / "setup_env.ps1").write_text(FAKE_SETUP)
        shutil.copy(fake_python, self.root / "scripts" / "fake_python.exe")
        self.home = tmp / "home"
        self.desk = tmp / "desk"
        self.desk.mkdir()
        self.home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k.upper() not in ("COPPERWAY_WORK", "COPPERWAY_KICAD_CLI", "ONEDRIVE")}
        self.env.update(USERPROFILE=str(self.home), ProgramFiles=str(tmp / "pf"), ProgramW6432=str(tmp / "pf"),
                        LOCALAPPDATA=str(tmp / "lad"))
        self.env["ProgramFiles(x86)"] = str(tmp / "pf86")
        self.env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32")
        self.kicad(tmp, "10.0.6")
        self.envdir = self.home / "copperway" / "mamba" / "envs" / "pcbroute"
        self.done = self.home / "copperway" / "setup-complete.txt"

    def kicad(self, tmp, version):
        exe = tmp / "kicad-cli.cmd"
        exe.write_text(f"@echo {version}\n")
        self.env["COPPERWAY_KICAD_CLI"] = str(exe)

    def nvidia(self, driver):  # a stand-in for the tool of the Nvidia driver
        d = self.home.parent / "nv"
        d.mkdir(exist_ok=True)
        (d / "nvidia-smi.cmd").write_text(f"@echo NVIDIA GeForce RTX 3070 Ti Laptop GPU, {driver}\n")
        self.env["PATH"] += os.pathsep + str(d)

    def start(self, *args, typed=""):
        r = subprocess.run(["cmd.exe", "/c", str(self.root / "Start-copperway.cmd"), "-ShortcutFolder", str(self.desk), *args],
                           capture_output=True, text=True, env=self.env, input=typed, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def setups(self):
        f = self.root / "scripts" / "setup-calls.txt"
        return f.read_text().splitlines() if f.exists() else []

    def calls(self):
        return (self.envdir / "calls.txt").read_text().splitlines()


@pytest.fixture
def pc(tmp_path, fake_python):
    return Pc(tmp_path, fake_python)


def test_start_files_are_ascii_and_change_no_policy():
    for f in ("Start-copperway.cmd", "scripts/start_windows.ps1"):
        s = (ROOT / f).read_bytes()
        assert s.isascii()
        assert b"Set-ExecutionPolicy" not in s and b"RunAs" not in s and b"Invoke-Expression" not in s
    cmd = (ROOT / "Start-copperway.cmd").read_text()
    assert "-ExecutionPolicy Bypass" in cmd and "goto" not in cmd  # labels break in a .cmd with LF line ends


@pytest.mark.parametrize("f", ["scripts/setup_env.ps1", "scripts/setup_env.sh"])
def test_setup_needs_no_git_for_askiff(f):
    s = (ROOT / f).read_text(encoding="utf-8")
    assert "git+https" not in s and "/askiff/archive/11f1820fa90761f1106159b62a0001d6d979ef99.zip" in s
    assert "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASKIFF" in s and "env-creating.txt" in s


@needs_ps
def test_first_start_then_second_start(pc):
    code, out = pc.start("-Yes")
    assert code == 0, out
    assert "KiCad 10.0.6" in out and "about 0.4 GB" in out
    assert len(pc.setups()) == 1 and "replace=False torch=cpu" in pc.setups()[0] and str(pc.home / "copperway") in pc.setups()[0]
    calls = pc.calls()
    assert any("copperway.ui.doctor" in c for c in calls)
    assert any("--make-shortcut --dest " + str(pc.desk) in c for c in calls) and calls[-1] == "-m copperway.cli ui"
    code, out = pc.start()  # the second start: no setup, no question, no second icon
    assert code == 0 and len(pc.setups()) == 1 and "Press Enter" not in out
    assert sum("--make-shortcut" in c for c in pc.calls()) == 1 and pc.calls()[-1] == "-m copperway.cli ui"


@needs_ps
def test_stops_before_download_without_kicad_10(pc, tmp_path):
    pc.kicad(tmp_path, "9.0.2")
    code, out = pc.start("-Yes")
    assert code == 1 and "KiCad 9.0.2 was found, but Copperway needs KiCad 10" in out and "kicad.org/download/windows" in out
    del pc.env["COPPERWAY_KICAD_CLI"]
    code, out = pc.start("-Yes")
    assert code == 1 and "KiCad 10 was not found" in out and "CategoryInfo" not in out  # no PowerShell stack trace
    assert not pc.setups() and not (pc.home / "copperway").exists()


@needs_ps
def test_stops_before_download_on_a_full_disk(pc):
    code, out = pc.start("-Yes", "-FreeGB", "2")
    assert code == 1 and "Only 2.0 GB is free" in out and "COPPERWAY_WORK" in out and not pc.setups()
    code, out = pc.start("-Yes", "-FreeGB", "5", "-Gpu")
    assert code == 1 and "needs 10 GB" in out and not pc.setups()


@needs_ps
def test_failed_setup_says_what_to_do_and_resumes(pc):
    flag = pc.root / "scripts" / "fail.txt"
    flag.write_text("")
    code, out = pc.start("-Yes")
    assert code == 1 and "The setup did not finish" in out and "keeps the finished steps" in out and not pc.done.exists()
    flag.unlink()
    code, out = pc.start("-Yes", "-NoStart")
    assert code == 0 and "Copperway is ready" in out and pc.done.exists() and len(pc.setups()) == 2


@needs_ps
def test_damaged_install_and_failed_check_run_setup_again(pc):
    assert pc.start("-Yes", "-NoStart")[0] == 0
    (pc.envdir / "broken.txt").write_text("")
    code, out = pc.start("-Yes", "-NoStart")
    assert code == 0 and "repairs it now" in out and len(pc.setups()) == 2
    (pc.envdir / "broken.txt").write_text("")
    (pc.envdir / "unwell.txt").write_text("")
    code, out = pc.start("-Yes", "-NoStart")
    assert code == 1 and "a check failed" in out and not pc.done.exists()


@needs_ps
def test_moved_folder_keeps_the_environment(pc, tmp_path):
    assert pc.start("-Yes", "-NoStart")[0] == 0
    new = tmp_path / "newer version"
    shutil.move(pc.root, new)
    pc.root = new
    assert pc.start("-Yes", "-NoStart")[0] == 0 and len(pc.setups()) == 2
    assert pc.start("-Yes", "-NoStart")[0] == 0 and len(pc.setups()) == 2


@needs_ps
def test_gpu_is_remembered(pc):
    assert pc.start("-Yes", "-NoStart", "-FreeGB", "50")[0] == 0
    assert pc.start("-Yes", "-NoStart", "-FreeGB", "50", "-Gpu")[0] == 0
    assert "replace=True torch=" in pc.setups()[1]
    assert pc.start("-Yes", "-NoStart")[0] == 0 and len(pc.setups()) == 2


@needs_ps
def test_nvidia_card_offers_the_gpu_build_and_keeps_the_cpu_default(pc):
    pc.nvidia("596.21")
    code, out = pc.start("-NoStart", "-FreeGB", "50", typed="\n\n")
    assert code == 0 and "RTX 3070 Ti" in out and "2.4 GB of download and 5.4 GB" in out and "Nobody has measured" in out
    assert "torch=cpu" in pc.setups()[0] and "about 0.4 GB" in out
    code, out = pc.start("-Yes", "-NoStart", "-FreeGB", "50", "-Gpu")  # later: the switch, and back
    assert code == 0 and "replace=True torch= " in pc.setups()[1] and "about 5.4 GB" in out
    assert pc.start("-Yes", "-NoStart", "-FreeGB", "50", "-Cpu")[0] == 0 and "replace=True torch=cpu" in pc.setups()[2]
    assert pc.start("-Yes", "-NoStart")[0] == 0 and len(pc.setups()) == 3


@needs_ps
def test_gpu_build_by_one_key(pc):
    pc.nvidia("596.21")
    code, out = pc.start("-NoStart", "-FreeGB", "50", typed="g\n\n")
    assert code == 0 and "replace=True torch= " in pc.setups()[0] and "10 GB needed" in out, out
    assert pc.start("-Yes", "-NoStart")[0] == 0 and len(pc.setups()) == 1  # remembered


@needs_ps
def test_no_gpu_offer_with_an_old_driver_or_without_the_core(pc):
    pc.nvidia("581.42")
    code, out = pc.start("-NoStart", "-Yes")
    assert code == 0 and "too old for the GPU build" in out and "type G" not in out and "torch=cpu" in pc.setups()[0]
    pc.done.unlink()
    pc.wheel.unlink()
    assert "Nvidia card" not in pc.start("-NoStart", "-Yes")[1]


@needs_ps
def test_real_setup_dry_run_for_an_nvidia_card(tmp_path):
    env = {**os.environ, "COPPERWAY_WORK": str(tmp_path / "w")}
    whl = tmp_path / "pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl"
    whl.write_bytes(b"x")
    card = '[{"Name":"NVIDIA GeForce RTX 3070 Ti Laptop GPU","DriverVersion":"32.0.15.9621"}]'.replace('"', '\\"')
    cmd = f'"{PS}" -NoProfile -ExecutionPolicy Bypass -File "{ROOT / "scripts" / "setup_env.ps1"}" -DryRun -AdaptersJson "{card}"'
    r = subprocess.run(f'{cmd} -CoreWheel "{whl}"', capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "torch==2.15.* --index-url https://download.pytorch.org/whl/cu132" in r.stdout and f"--force-reinstall {whl}" in r.stdout
    if not list(ROOT.glob("pcbroute_core-*win_amd64.whl")) + list(ROOT.glob("wheels/*.whl")):
        assert "routes on the CPU" in subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120).stdout


@needs_ps
def test_check_only_and_dry_run_change_nothing(pc):
    code, out = pc.start("-CheckOnly")
    assert code == 0 and "Checks passed" in out and not pc.setups()
    code, out = pc.start("-DryRun")
    assert code == 0 and pc.setups()[0].startswith("dry=True") and not (pc.home / "copperway").exists()


@needs_ps
def test_start_file_alone_says_extract_the_zip(tmp_path):
    shutil.copy(ROOT / "Start-copperway.cmd", tmp_path)
    r = subprocess.run(["cmd.exe", "/c", str(tmp_path / "Start-copperway.cmd")], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode == 1 and "Extract" in r.stdout


@needs_ps
def test_real_setup_dry_run_uses_the_cpu_build_and_a_zip(tmp_path):
    env = {**os.environ, "COPPERWAY_WORK": str(tmp_path / "w")}
    r = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "setup_env.ps1"),
                        "-DryRun", "-TorchIndex", "cpu"], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "whl/cpu)" in r.stdout and "askiff @ https://" in r.stdout and not (tmp_path / "w").exists()


@needs_ps
def test_half_made_environment_is_made_again(tmp_path):
    """The real setup script, stopped halfway: the stand-in micromamba fails, so nothing is downloaded."""
    w = tmp_path / "w"
    e = w / "mamba" / "envs" / "pcbroute"
    e.mkdir(parents=True)
    (e / "python.exe").write_bytes(b"")
    (w / "env-creating.txt").write_text("x")
    (w / "mm").mkdir()
    shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", w / "mm" / "micromamba.exe")  # exits non-zero
    r = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "setup_env.ps1"),
                        "-TorchIndex", "cpu"], capture_output=True, text=True, env={**os.environ, "COPPERWAY_WORK": str(w)}, timeout=120)
    assert r.returncode == 1 and "stopped halfway" in r.stdout and not e.exists() and (w / "env-creating.txt").exists()
