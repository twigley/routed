"""The GPU router keeps existing copper (--keep-tracks all|locked): fixed obstacles of their net at the larger
clearance of the two nets, pads they join count as connected, and the output has them unchanged."""
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from copperway.io import sexpr
from copperway.router import board as bmod
from copperway.router import route
from copperway.router.grid import FREE
from copperway.router.route import Router, write
from tests.test_router import DEVICES, _board

FIX = Path(__file__).parent / "fixtures" / "ecc83_k10"


def _add(p: Path, items: str) -> Path:
    p.write_text(p.read_text().rstrip()[:-1] + items + ")")
    return p


def _spans(text: str, heads=("segment", "arc", "via", "generated")) -> list[str]:
    return [text[a:b] for h, a, b in sexpr.top_level_spans(text) if h in heads]


A_STUB = '(segment (locked yes) (start 3 5) (end 6 5) (width 0.25) (layer "F.Cu") (net 1) (uuid "k1"))'
B_FREE = '(segment (start 10 3) (end 10 7) (width 0.25) (layer "B.Cu") (net 2) (uuid "k2"))'


def test_keep_modes_choose_the_items(tmp_path):
    group = '(segment (start 12 8) (end 14 8) (width 0.2) (layer "B.Cu") (net 2) (uuid "g1")) (group "" (locked yes) (members "g1"))'
    p = _add(_board(tmp_path), A_STUB + B_FREE + '(via locked (at 15 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2) (uuid "v1"))' + group)
    assert bmod.load(p).kept == []  # nothing kept unless asked
    locked = bmod.load(p, keep="locked").kept
    assert sorted(k.uid for k in locked) == ["g1", "k1", "v1"] and all(k.locked for k in locked)
    assert sorted(k.uid for k in bmod.load(p, keep="all").kept) == ["g1", "k1", "k2", "v1"]
    via = next(k for k in locked if k.kind == "via")
    assert via.layers == ("F.Cu", "B.Cu") and via.width == 0.6 and via.drill == 0.3
    with pytest.raises(ValueError, match="keep"):
        bmod.load(p, keep="some")


def test_a_tuning_pattern_stays_with_its_kept_track(tmp_path):
    gen = '(generated (uuid "t1") (type tuning_pattern) (members "k1"))'
    p = _add(_board(tmp_path), A_STUB + gen)
    assert {k.kind for k in bmod.load(p, keep="locked").kept} == {"track", "generated"}


def test_kept_copper_joins_pads_and_leaves_free_ends_as_terminals(tmp_path):
    p = _add(_board(tmp_path), A_STUB + B_FREE.replace('"B.Cu"', '"F.Cu"'))
    b = bmod.load(p, keep="all")
    pads, items, terms = bmod.kept_joins(b)
    q = {f"{x.ref}": i for i, x in enumerate(b.pads)}
    assert items[0] == q["A1"]  # the stub starts in A1
    assert pads[q["B1"]] == pads[q["B2"]] == pads[q["W1"]]  # the B track runs over the wall and both B pads
    assert [(t[0], t[1], t[3]) for t in terms] == [(6.0, 5.0, "A")]  # only the A stub's far end is free


@pytest.mark.parametrize("dev", DEVICES)
def test_kept_copper_is_an_obstacle_at_the_larger_clearance(tmp_path, dev):
    p = _add(_board(tmp_path), B_FREE)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3},
                    {"name": "HV", "clearance": 0.8, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}],
        "netclass_patterns": [{"netclass": "HV", "pattern": "B"}]}}))
    b = bmod.load(p, keep="all")
    assert b.rules.clr("B") == 0.8
    g = Router(b, 0.05, dev).g
    a, bn, layer = g.net_id["A"], g.net_id["B"], 1  # B.Cu
    owner = g.owner_t[g.net_cls[a], layer].cpu().numpy()
    i = g.cell(10, 5)[0]
    # a track centre of A: 0.125 + 0.8 + 0.125 = 1.05 mm from the kept centre line at least (B's 0.8 mm counts)
    for x, free in ((10.5, False), (11.0, False), (11.2, True)):
        assert (int(owner[i, g.cell(x, 5)[1]]) in (FREE, a)) == free, x
    assert int(g.owner_t[g.net_cls[bn], layer, i, g.cell(10.5, 5)[1]]) == bn  # its own net may come close
    assert int(g.owner_v[g.net_cls[a], i, g.cell(11.2, 5)[1]]) not in (FREE, a)  # no via of A beside it


@pytest.mark.parametrize("dev", DEVICES)
def test_pads_joined_by_kept_copper_need_no_new_connection(tmp_path, dev):
    full = '(segment (locked yes) (start 3 5) (end 3 8) (width 0.25) (layer "B.Cu") (net 1) (uuid "a1")) ' \
           '(segment (locked yes) (start 3 8) (end 17 8) (width 0.25) (layer "B.Cu") (net 1) (uuid "a2")) ' \
           '(segment (locked yes) (start 17 8) (end 17 5) (width 0.25) (layer "B.Cu") (net 1) (uuid "a3"))'
    # (pads A1 / A2 are on F.Cu only: the B.Cu tracks reach them through two vias)
    vias = '(via locked (at 3 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "v1")) ' \
           '(via locked (at 17 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "v2"))'
    p = _add(_board(tmp_path), full + vias)
    r = Router(bmod.load(p, keep="locked"), 0.1, dev)
    assert not [j for j in r.jobs if j["net"] == r.g.net_id["A"]]
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0


@pytest.mark.parametrize("dev", DEVICES)
def test_a_blocked_net_stays_open_and_kept_copper_does_not_move(tmp_path, dev):
    # the wall W1 blocks F.Cu; a kept B track blocks B.Cu under it, from edge band to edge band
    wall = '(segment (locked yes) (start 10 0.4) (end 10 9.6) (width 1.2) (layer "B.Cu") (net 2) (uuid "w"))'
    p = _add(_board(tmp_path), wall)
    b = bmod.load(p, keep="locked")
    r = Router(b, 0.1, dev)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 1
    segs, vias = r.items()
    out = tmp_path / "out.kicad_pcb"
    write(p, out, segs, vias, b.rules, kept=b.kept)
    assert _spans(p.read_text())[0] in _spans(out.read_text())
    assert not [s for s in segs if s[5] == "A" and min(s[0], s[2]) < 10 < max(s[0], s[2])]  # nothing of A crosses


def _pair_board(tmp_path: Path, kept_pts) -> Path:
    """A pair CLK_P / CLK_N, 24 mm apart end to end, with the kept CLK_P tracks along kept_pts (a detour up to y 2)."""
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.4 0.3) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "30 0"), ("30 0", "30 10"), ("30 10", "0 10"), ("0 10", "0 0")])
    kept = " ".join(f'(segment (start {a[0]} {a[1]}) (end {c[0]} {c[1]}) (width 0.25) (layer "F.Cu") (net 1) (uuid "k{i}"))'
                    for i, (a, c) in enumerate(zip(kept_pts, kept_pts[1:])))
    p = tmp_path / "pair.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "CLK_P") '
                 f'(net 2 "CLK_N") {pad("P1", 3, 5, "CLK_P", 1)} {pad("P2", 27, 5, "CLK_P", 1)} '
                 f'{pad("N1", 3, 5.6, "CLK_N", 2)} {pad("N2", 27, 5.6, "CLK_N", 2)} {edge} {kept})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


DETOUR = [(3, 5), (8, 5), (11, 2), (19, 2), (22, 5), (27, 5)]


@pytest.mark.parametrize("kept", [6, 4], ids=["whole", "part"])
def test_the_free_half_of_a_pair_follows_the_kept_half(tmp_path, kept):
    """Whole: CLK_P is kept from pad to pad. Part: it is kept up to (19, 2) and routed from there. CLK_N follows the
    kept copper on its own side at the pair's gap; without that it runs straight (coupled 0.0 and 0.45)."""
    from copperway.verify.si_rules import Track, check_diff_pairs
    b = bmod.load(_pair_board(tmp_path, DETOUR[:kept]), keep="all")
    r = Router(b, 0.05, "cpu")
    assert set(r.kept_tracks) == {r.g.net_id["CLK_P"]}
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, _ = r.items()
    tracks = [Track(*s[:4], s[6], 0 if s[4] == "F.Cu" else 2, s[5]) for s in segs]
    tracks += [Track(*a, *c, 0.25, 0, "CLK_P") for a, c in zip(DETOUR[:kept], DETOUR[1:kept])]
    pair = check_diff_pairs(tracks, [("CLK_P", "CLK_N", 0.2)])["pairs"][0]
    assert pair["coupled_fraction"] >= 0.9 and pair["mismatch_mm"] <= 0.1, pair
    n = [s for s in segs if s[5] == "CLK_N"]
    assert min(min(s[1], s[3]) for s in n) > 2.0 + 0.4  # below the kept detour: never across it


def test_write_keeps_the_items_byte_for_byte_and_drops_the_rest(tmp_path):
    p = _add(_board(tmp_path), A_STUB + B_FREE)
    b = bmod.load(p, keep="locked")
    out = tmp_path / "out.kicad_pcb"
    write(p, out, [], [], b.rules, kept=b.kept)
    assert _spans(out.read_text()) == [A_STUB]
    assert route.kept_changes(b.kept, out) == []
    out.write_text(out.read_text().replace("(end 6 5)", "(end 6.5 5)"))
    assert route.kept_changes(b.kept, out) == ["k1"]


def test_an_old_drc_error_on_kept_copper_is_not_a_routing_error():
    item = {"description": "Track [B] on F.Cu", "pos": {"x": 1, "y": 2}, "uuid": "k"}
    err = [{"type": "clearance", "items": [item, {"description": "Pad 1 [A] of R1", "pos": {"x": 1, "y": 3}}]}]
    assert route.drc_new_and_routing(err, err) == ([], err)  # without kept copper: a track error is ours
    assert route.drc_new_and_routing(err, err, frozenset({"k"})) == ([], [])
    ours = [{"type": "clearance", "items": [dict(item, uuid="new")]}]
    assert route.drc_new_and_routing(ours, ours, frozenset({"k"}))[1] == ours


def test_a_changed_kept_item_fails_the_result():
    rep = {"unrouted": 0, "kept_copper": {"changed": ["k1"]}}
    res = route.outcome(rep)
    assert not res["ok"] and "1 kept track(s) / via(s) changed" in res["message"]


def _locked_fixture(tmp_path: Path, every: int = 4) -> tuple[Path, list[str]]:
    """The ecc83 board in a temp folder with every `every`-th track locked, written as KiCad 10 writes it."""
    for f in ("ecc83-pp.kicad_pcb", "ecc83-pp.kicad_pro"):
        shutil.copy(FIX / f, tmp_path / f)
    p = tmp_path / "ecc83-pp.kicad_pcb"
    text = p.read_text(encoding="utf-8")
    spans = [(a, b) for h, a, b in sexpr.top_level_spans(text) if h == "segment"][::every]
    for a, b in reversed(spans):  # KiCad 10 puts (locked yes) after the width
        text = text[:a] + re.sub(r"(\(width [^)]*\))", r"\1\n\t\t(locked yes)", text[a:b], count=1) + text[b:]
    p.write_text(text, encoding="utf-8", newline="\n")
    return p, [s for s in _spans(text) if "(locked yes)" in s]


def test_fixture_with_locked_tracks_routes_clean_around_them(tmp_path):
    from copperway.verify import drc_kicad
    if not drc_kicad.find_kicad_cli():
        pytest.skip("kicad-cli not found")
    p, kept = _locked_fixture(tmp_path)
    assert len(kept) == 15
    rc = route.main([str(p), str(tmp_path / "out"), "--device", "cpu", "--budget", "120", "--plain"])
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    out = (tmp_path / "out" / p.name).read_text(encoding="utf-8")
    assert all(s in out for s in kept)  # byte for byte, after KiCad saved the refilled board
    assert rep["kept_copper"] == {"mode": "locked", "tracks": 15, "vias": 0, "locked": 15, "changed": []}
    drc = rep["kicad_drc"]
    assert drc["routing_errors"] == 0 and not drc["new_by_type"] and drc["unconnected"] == 0
    assert "clearance" not in drc["by_type"] and rc == 0
    # the unlocked tracks were replaced: none of their uuids is left
    gone = [re.search(r'\(uuid "([^"]+)"', s)[1] for s in _spans(p.read_text(encoding="utf-8"), ("segment",))
            if "(locked yes)" not in s]
    assert not any(u in out for u in gone)
    assert np.isclose(rep["quality"]["designer"]["length_mm"], 211.0)
