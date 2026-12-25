import pytest

from copperway import cli, launcher


def test_cmd_text_crlf_and_quoting():
    t = launcher.cmd_text("Ubuntu-24.04", "/home/a b/copperway", "/home/a b/py/bin/python")
    assert "\n" not in t.replace("\r\n", "")
    assert ('wsl.exe -d Ubuntu-24.04 -e bash -lc "cd \'/home/a b/copperway\' && '
            '\'/home/a b/py/bin/python\' -m copperway.cli ui"') in t
    assert "if errorlevel 1 pause" in t and "close this window to stop" in t


def test_cmd_text_edge_cases():
    with pytest.raises(ValueError):
        launcher.cmd_text("Ubuntu 22", "/r", "/p")
    assert "100%%" in launcher.cmd_text("d", "/r/100%", "/p")
    assert "it'\"'\"'s" in launcher.cmd_text("d", "/r/it's", "/p")
    with pytest.raises(ValueError):
        launcher.cmd_text("d", '/r/"x', "/p")


def test_ui_wiring(monkeypatch):
    got = []
    import copperway.ui.__main__ as m
    monkeypatch.setattr(m, "main", lambda argv=None: got.append(argv) or 0)
    assert cli.main(["ui", "--port", "9000", "--no-browser"]) == 0
    assert cli.main(["ui"]) == 0
    assert got == [["--port", "9000", "--no-browser"], []]


def test_make_and_remove_shortcut(wsl, tmp_path, capsys):
    assert cli.main(["ui", "--make-shortcut", "--dest", str(tmp_path)]) == 0
    f = tmp_path / "copperway.cmd"
    assert b"\r\n" in f.read_bytes() and b"copperway.cli ui" in f.read_bytes()
    assert cli.main(["ui", "--remove-shortcut", "--dest", str(tmp_path)]) == 0
    assert not f.exists()
    cli.main(["ui", "--remove-shortcut", "--dest", str(tmp_path)])
    assert "no shortcut found" in capsys.readouterr().out
