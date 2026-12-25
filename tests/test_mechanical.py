import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pytest

from copperway import cli
from copperway.place import run
from copperway.verify import drc_kicad


@pytest.fixture(autouse=True)
def any_input_name(monkeypatch):
    """These tests replace the placer and the router, and the board name stands for a file that does not exist."""
    monkeypatch.setattr(cli, "_input_problem", lambda board: None)


def board(x=1, hole=False):
    slot = '(gr_circle (center 12 8) (end 14 8) (layer "Edge.Cuts"))' if hole else ""
    return f'''(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
         (footprint "USB" (layer "F.Cu") (locked yes) (at {x} 8) (property "Reference" "J1"))
         (gr_rect (start 0 0) (end 40 20) (layer "Edge.Cuts")) {slot})'''


def _internal_cutout_and_locked_connector(tmp_path, case):
    src, dst = tmp_path / "in.kicad_pcb", tmp_path / "out.kicad_pcb"
    src.write_text(board(hole=True))
    assert run.grow_frame(src, dst, 0.2) is None
    dst.write_text(board())
    with case.assertRaisesRegex(RuntimeError, "Edge.Cuts"):
        run.check_frame(src, dst, hint=True)
    dst.write_text(board(x=2, hole=True))
    with case.assertRaisesRegex(RuntimeError, "J1"):
        run.check_frame(src, dst, hint=True)


def _growth_requires_authorisation_even_after_bad_route(tmp_path, allow, expected):
    src = tmp_path / "frame.kicad_pcb"
    src.write_text(board())
    out = tmp_path / "out"

    def place(args, d, *_, frame=None, **kw):
        d.mkdir(parents=True)
        placed = d / "b.kicad_pcb"
        placed.write_bytes((frame or src).read_bytes())
        return dict(board=str(placed), outline_mm=[44, 22] if frame else [40, 20], unplaced=[],
                    kicad_check={"status": "passed"})

    def route(b, folder, *_, **__):
        folder.mkdir()
        output = folder / b.name
        output.write_bytes(b.read_bytes())
        ok = b.read_bytes() != src.read_bytes()
        return dict(clean_pass=ok, unrouted=int(not ok), drv=0, output=str(output))

    args = ["auto", "b.kicad_sch", "--hint", "--frame", str(src), "-o", str(out)]
    with patch.object(cli, "_place", place), patch.object(cli, "_route_gpu", route):
        assert cli.main(args + (["--allow-outline-growth"] if allow else [])) == expected
    rep = json.loads((out / "report.json").read_text())
    assert rep["outline_delta_mm"] == ([4.0, 2.0] if allow else [0.0, 0.0])
    assert rep["frame_checked"] and len(rep["attempts"]) == (3 if allow else 2)
    assert src.read_text() == board()


def _legacy_upgrade_on_writable_copy(tmp_path, case, rc, upgrade):
    src = tmp_path / "in.kicad_pcb"
    original = "(kicad_pcb (version 20241229))"
    src.write_text(original)
    src.chmod(0o444)

    def call(cmd, **kw):
        dst = Path(cmd[-1])
        assert dst != src and dst.stat().st_mode & 0o200
        if upgrade:
            dst.write_text(board())
        return SimpleNamespace(returncode=rc, stdout="", stderr="")

    with patch.object(drc_kicad, "find_kicad_cli", lambda: "kicad-cli"), patch.object(run.subprocess, "run", call):
        if rc or not upgrade:
            with case.assertRaisesRegex(RuntimeError, "upgrade failed"):
                run.upgrade_frame(src, tmp_path)
        else:
            assert run.upgrade_frame(src, tmp_path).read_text() == board()
    assert src.read_text() == original


def _timeout_keeps_missing_parts(tmp_path):
    clock = [0.0]

    def place(*args, deadline, **kw):
        assert deadline == 12  # 40 % of 30 s, by cli._placement_cutoff
        clock[0] += 31
        return dict(board="b.kicad_pcb", outline_mm=[40, 20], unplaced=["J1"], kicad_check={"status": "passed"})

    with patch.object(cli, "_place", place), patch.object(run.time, "monotonic", lambda: clock[0]):
        assert cli.main(["auto", "b.kicad_sch", "--budget", "30s", "-o", str(tmp_path)]) == 2
    rep = json.loads((tmp_path / "report.json").read_text())
    assert rep["budget_expired"] and "J1" in rep["reason"] and "budget" in rep["reason"]


class TestMechanical(TestCase):
    def test_internal_cutout_and_locked_connector(self):
        with TemporaryDirectory() as d:
            _internal_cutout_and_locked_connector(Path(d), self)

    def test_growth_requires_authorisation_even_after_bad_route(self):
        for allow, rc in [(False, 2), (True, 0)]:
            with self.subTest(allow=allow), TemporaryDirectory() as d:
                _growth_requires_authorisation_even_after_bad_route(Path(d), allow, rc)

    def test_legacy_upgrade_on_writable_copy(self):
        for rc, upgrade in [(0, True), (0, False), (1, True)]:
            with self.subTest(rc=rc, upgrade=upgrade), TemporaryDirectory() as d:
                _legacy_upgrade_on_writable_copy(Path(d), self, rc, upgrade)

    def test_timeout_keeps_missing_parts(self):
        with TemporaryDirectory() as d:
            _timeout_keeps_missing_parts(Path(d))
