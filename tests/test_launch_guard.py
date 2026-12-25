"""The autouse guards in conftest.py block real launches and writes to the real Desktop."""
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

import pytest

from copperway import platform_env as pe
import conftest


def test_guard_blocks_webbrowser(_no_real_launch):
    with pytest.raises(RuntimeError, match="real launch"):
        webbrowser.open("http://127.0.0.1:1/")
    assert len(_no_real_launch) == 1
    _no_real_launch.clear()


@pytest.mark.skipif(not hasattr(os, "startfile"), reason="os.startfile exists on Windows only")
def test_guard_blocks_startfile(_no_real_launch):
    with pytest.raises(RuntimeError, match="real launch"):
        os.startfile("http://127.0.0.1:1/")
    _no_real_launch.clear()


def test_guard_blocks_launcher_programs(_no_real_launch):
    for cmd in (["xdg-open", "u"], ["gio", "open", "u"], ["explorer.exe", "C:\\x"], ["cmd", "/c", "start", "u"]):
        with pytest.raises(RuntimeError, match="real launch"):
            subprocess.Popen(cmd)
    assert len(_no_real_launch) == 4
    _no_real_launch.clear()


def test_guard_lets_other_programs_run():
    subprocess.run([sys.executable, "-c", "pass"], check=True)


def test_open_url_reaches_the_guard_not_the_browser(_no_real_launch):
    with pytest.raises(RuntimeError, match="real launch"):
        pe.open_url("http://127.0.0.1:1/")
    _no_real_launch.clear()


def test_profile_is_redirected():
    assert not conftest._under_real_dir(Path.home())
    assert os.environ["USERPROFILE"] == str(Path.home())
    winreg = pytest.importorskip("winreg")  # Windows only
    with pytest.raises(OSError):  # the registry names the real Desktop, so no test may read it
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft")


def test_write_to_real_desktop_is_refused():
    desk = [d for d in conftest._REAL_DIRS if d.is_dir()]
    if not desk:
        pytest.skip("no real Desktop folder on this host")
    with pytest.raises(RuntimeError, match="real user folder"):
        (desk[0] / "copperway-guard-test.txt").write_text("x")
    assert not (desk[0] / "copperway-guard-test.txt").exists()
