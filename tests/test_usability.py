"""Friendly-front-end pieces: the schematic hint in `route`, Windows path handling, the UI's input check."""
import pytest

from pcbroute import cli
from pcbroute.ui import check_input, to_wsl_path


def test_route_on_schematic_points_to_auto(tmp_path, capsys):
    assert cli.main(["route", str(tmp_path / "d.kicad_sch"), "-o", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert "schematic" in err and "pcbroute auto" in err


@pytest.mark.parametrize("given, want", [
    ('"C:\\Users\\me\\My Boards\\a.kicad_pcb"', "/mnt/c/Users/me/My Boards/a.kicad_pcb"),
    ("d:/x/y.kicad_sch", "/mnt/d/x/y.kicad_sch"),
    ("\\\\wsl.localhost\\Ubuntu-24.04\\home\\me\\a.kicad_pcb", "/home/me/a.kicad_pcb"),
    ("/home/me/a.kicad_pcb", "/home/me/a.kicad_pcb"),
])
def test_windows_paths(given, want):
    assert to_wsl_path(given) == want


def test_check_input(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.kicad_pcb").write_text("x")
    assert "cannot find" in check_input(str(tmp_path / "nope.kicad_pcb"))
    assert ".kicad_pcb" in check_input(str(tmp_path / "a.txt"))
    assert check_input(str(tmp_path / "b.kicad_pcb")) is None


def test_ui_server_refuses_foreign_host_and_missing_token():
    import http.client
    import threading
    from http.server import ThreadingHTTPServer

    from pcbroute.ui.__main__ import Handler
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def call(method, path, host, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_port)
            c.putrequest(method, path, skip_host=True)
            c.putheader("Host", host)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            c.putheader("Content-Length", "2")
            c.endheaders(b"{}")
            return c.getresponse().status
        assert call("GET", "/status", f"localhost:{srv.server_port}") == 200
        assert call("GET", "/ls?dir=/", "evil.example.com") == 403         # DNS rebinding
        assert call("POST", "/run", f"127.0.0.1:{srv.server_port}") == 403  # no token
        assert call("POST", "/run", "evil.example.com", {"X-Token": "x"}) == 403
    finally:
        srv.shutdown()


def test_auto_defaults_to_the_gpu_router_and_falls_back_only_when_it_must(tmp_path, capsys):
    from types import SimpleNamespace
    sch = SimpleNamespace(board="x.kicad_sch", router=None, constraints=None, guides=None, rip_existing=False)
    cli._pick_router(sch)
    assert sch.router == "gpu"
    sch = SimpleNamespace(board="x.kicad_sch", router=None, constraints="rules.yaml", guides=None, rip_existing=False)
    cli._pick_router(sch)
    assert sch.router == "portfolio" and "-c/--constraints" in capsys.readouterr().err
    bare, routed = tmp_path / "a.kicad_pcb", tmp_path / "b.kicad_pcb"
    bare.write_text("(kicad_pcb (version 20241229))")
    routed.write_text('(kicad_pcb (version 20241229) (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net 1)))')
    for board, rip, want in ((bare, False, "gpu"), (routed, False, "portfolio"), (routed, True, "gpu")):
        a = SimpleNamespace(board=str(board), router=None, constraints=None, guides=None, rip_existing=rip)
        cli._pick_router(a)
        assert a.router == want
    a = SimpleNamespace(board=str(routed), router="gpu", constraints=None, guides=None, rip_existing=False)
    cli._pick_router(a)
    assert a.router == "gpu"  # an explicit choice is never overridden (the GPU router then refuses, loudly)


def test_frame_with_tracks_gets_a_warning(tmp_path):
    bare, routed = tmp_path / "a.kicad_pcb", tmp_path / "b.kicad_pcb"
    bare.write_text("(kicad_pcb (version 20241229))")
    routed.write_text('(kicad_pcb (version 20241229) (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net 1))'
                      ' (via (at 2 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1)))')
    assert cli._frame_copper_warning(bare) is None
    w = cli._frame_copper_warning(routed)
    assert "1 track segment(s) and 1 via(s)" in w and "removes all existing" in w
