"""Measures of a placed board before routing: spanning trees, crossings, track demand (copperway.place.routability)."""
import json

from copperway.place import routability as rt


def _board(tmp_path, name, pads, extra=""):
    """pads: (ref, x, y, net code, net name). One 1 x 1 mm SMD pad on F.Cu for each."""
    nets = {code: net for *_, code, net in pads}
    fp = " ".join(f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
                  f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))'
                  for ref, x, y, code, net in pads)
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / name
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") '
                 + " ".join(f'(net {c} "{n}")' for c, n in sorted(nets.items())) + f" {fp} {edge} {extra})")
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


CROSSED = [("A1", 3, 2, 1, "A"), ("A2", 17, 8, 1, "A"), ("B1", 3, 8, 2, "B"), ("B2", 17, 2, 2, "B")]
STRAIGHT = [("A1", 3, 2, 1, "A"), ("A2", 17, 2, 1, "A"), ("B1", 3, 8, 2, "B"), ("B2", 17, 8, 2, "B")]


def test_spanning_tree_joins_every_point_with_the_shortest_edges():
    edges = rt.spanning_tree([(0, 0), (10, 0), (4, 0), (4, 3)])
    assert len(edges) == 3
    pts = [(0, 0), (10, 0), (4, 0), (4, 3)]
    assert sum(abs(pts[a][0] - pts[b][0]) + abs(pts[a][1] - pts[b][1]) for a, b in edges) == 4 + 6 + 3
    assert rt.spanning_tree([(1, 1)]) == [] and rt.spanning_tree([]) == []


def test_crossings_count_only_different_nets_that_really_cross():
    x = [(0, 0, 10, 10), (0, 10, 10, 0)]
    assert rt.count_crossings(x, [1, 2])[0] == 1
    assert rt.count_crossings(x, [1, 1])[0] == 0                                  # the same net
    assert rt.count_crossings([(0, 0, 10, 0), (10, 0, 10, 10)], [1, 2])[0] == 0   # a shared end point
    assert rt.count_crossings([(0, 0, 10, 0), (0, 5, 10, 5)], [1, 2])[0] == 0     # parallel
    n, per = rt.count_crossings([(0, 0, 10, 10), (0, 10, 10, 0), (0, 4, 10, 4)], [1, 2, 3])
    assert n == 3 and per.tolist() == [2, 2, 2]
    assert rt.count_crossings([], [])[0] == 0


def test_measure_sees_the_crossing_that_a_better_placement_removes(tmp_path):
    bad, good = rt.compare([_board(tmp_path, "bad.kicad_pcb", CROSSED), _board(tmp_path, "good.kicad_pcb", STRAIGHT)])
    assert (bad["crossings"], bad["crossed"]) == (1, 2) and (good["crossings"], good["crossed"]) == (0, 0)
    assert bad["connections"] == good["connections"] == 2 and bad["signal_nets"] == 2
    assert good["tree_mm"] == 28.0 and bad["tree_mm"] == 40.0 and good["hpwl_mm"] == 28.0
    assert 0 < good["demand_p95"] <= good["demand_peak"]


def test_a_net_with_a_pour_is_left_out_on_every_board_of_the_call(tmp_path):
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    with_pour = _board(tmp_path, "pour.kicad_pcb", CROSSED, zone)
    without = _board(tmp_path, "none.kicad_pcb", CROSSED)
    assert rt.measure(without)["connections"] == 2 and rt.measure(with_pour)["connections"] == 1
    a, b = rt.compare([with_pour, without])
    assert a["connections"] == b["connections"] == 1 and a["crossings"] == b["crossings"] == 0


def test_pads_take_capacity_away(tmp_path):
    # the same two connections, once through a field of pads of another net and once over an empty board
    field = [(f"X{i}{j}", 6 + 2 * i, 1.5 + 1.4 * j, 3, "X") for i in range(5) for j in range(6)]
    crowded = rt.measure(_board(tmp_path, "crowded.kicad_pcb", STRAIGHT + field), planes={"X"})
    empty = rt.measure(_board(tmp_path, "empty.kicad_pcb", STRAIGHT), planes={"X"})
    assert crowded["tree_mm"] == empty["tree_mm"] and crowded["demand_p95"] > empty["demand_p95"]


def test_command_prints_a_row_for_each_board(tmp_path, capsys):
    a, b = _board(tmp_path, "bad.kicad_pcb", CROSSED), _board(tmp_path, "good.kicad_pcb", STRAIGHT)
    assert rt.main([str(a), str(b)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "crossings" in lines[0] and lines[1].endswith("bad.kicad_pcb") and lines[2].endswith("good.kicad_pcb")
    assert rt.main([str(a), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["crossings"] == 1
