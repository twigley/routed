"""Why a connection is open (router/why.py): one small board for each category, and proof that asking changes nothing."""
import json
import time

import numpy as np
import pytest
import torch

from copperway import cli
from copperway.router import board as bmod
from copperway.router import grid as gridmod
from copperway.router import route as rmod
from copperway.router import why
from copperway.router.grid import widen
from copperway.router.route import Router, outcome
from copperway.verify.opens import REASONS, by_category, counts, describe


def _board(tmp_path, w, h, pads, extra="", layers=("F.Cu",)):
    """A w x h mm board. pads: (reference, x, y, net[, width, height]), one SMD pad for each part."""
    names = sorted({p[3] for p in pads})
    feet = "".join(
        f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") (pad "1" smd rect (at 0 0) '
        f'(size {size[0] if size else 1} {size[1] if size else 1}) (layers "F.Cu") (net {names.index(net) + 1} "{net}")))'
        for ref, x, y, net, *size in pads)
    edge = "".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))' for a, b in
                   [("0 0", f"{w} 0"), (f"{w} 0", f"{w} {h}"), (f"{w} {h}", f"0 {h}"), (f"0 {h}", "0 0")])
    p = tmp_path / "w.kicad_pcb"
    lay = " ".join(f'({n} "{name}" signal)' for n, name in enumerate(layers))
    p.write_text(f'(kicad_pcb (version 20241229) (layers {lay}) (net 0 "") ' + " ".join(
        f'(net {n + 1} "{x}")' for n, x in enumerate(names)) + feet + extra + edge + ")")
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


def _keep(x0, y0, x1, y1):
    return ('(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '
            f'(polygon (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1}))))')


def _run(path, budget=60.0, iters=12):
    r = Router(bmod.load(path), 0.1, "cpu")
    r.run(iters, budget, log=lambda *_: None)
    return r


def _one(r):
    out = why.explain(r, cap_s=30)
    assert out["complete"] and out["by_category"] == {out["connections"][0]["category"]: 1}
    return out["connections"][0]


def _crossing(tmp_path):
    """One layer. A runs left to right and B top to bottom, and the pads reach the edge: no way round. One must stay open."""
    return _board(tmp_path, 10, 10, [("A1", 0.9, 5, "A"), ("A2", 9.1, 5, "A"), ("B1", 5, 0.9, "B"), ("B2", 5, 9.1, "B")])


def test_no_way_past_a_ring_of_keepouts(tmp_path):
    ring = _keep(3, 3, 7, 3.6) + _keep(3, 6.4, 7, 7) + _keep(3, 3, 3.6, 7) + _keep(6.4, 3, 7, 7)
    row = _one(_run(_board(tmp_path, 20, 10, [("A1", 5, 5, "A"), ("A2", 15, 5, "A")], ring)))
    assert row["category"] == "no_way" and row["net"] == "A"
    assert row["ends"][row["closed_end"]]["part"] == "A1" and row["at"] == {"layer": "F.Cu", "x": 5.0, "y": 5.0}
    assert row["blocked_by"][0]["kind"] == "keep-out" and row["blocked_by"][0]["share"] == 1.0
    assert row["opens_with"] == [] and row["tries"] > 0  # no rule change opens a ring of keep-outs


def test_no_way_out_of_a_pad_names_its_neighbours_and_the_rule(tmp_path):
    # four pads of another net around A1, 0.5 mm between them at the corners: 0.65 mm is needed (0.25 + 2 x 0.2)
    pads = [("A1", 5, 5, "A", 0.5, 0.5), ("A2", 15, 5, "A"), ("Z1", 5, 4.1, "Z", 1.9, 0.5), ("Z2", 5, 5.9, "Z", 1.9, 0.5),
            ("Z3", 4.0, 5, "Z", 0.4, 0.3), ("Z4", 6.0, 5, "Z", 0.4, 0.3)]
    r = _run(_board(tmp_path, 20, 10, pads))
    row = next(c for c in why.explain(r, cap_s=30)["connections"] if c["net"] == "A")
    assert row["category"] == "no_way" and row["where"] == "pad escape" and row["pocket_mm"] <= 1.0
    assert {o["name"] for o in row["blocked_by"]} == {"Z1.1", "Z2.1", "Z3.1", "Z4.1"}
    assert {o["net"] for o in row["blocked_by"]} == {"Z"} and "smaller clearance" in row["opens_with"]


def _drawn(net, *box, kind="gr_poly"):
    x0, y0, x1, y1 = box
    return (f'({kind} (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})) (stroke (width 0) (type solid)) '
            f'(fill yes) (layer "F.Cu") {net})')


@pytest.mark.parametrize("net", ["(net 1)", ""])  # its own net, or none: then the pad under it gives the net
def test_a_pad_under_a_shape_of_its_own_net_routes(tmp_path, net):
    """A shape drawn on the board over the pad: KiCad accepts a track of the net there, but not one of another net."""
    pads = [("A1", 3, 5, "A"), ("A2", 17, 5, "A"), ("B1", 3, 8.5, "B"), ("B2", 17, 8.5, "B")]
    r = _run(_board(tmp_path, 20, 10, pads, _drawn(net, 1.5, 3.5, 5, 6.5)))
    assert all(j["path"] is not None for j in r.jobs)
    g, a = r.g, r.g.net_id["A"]
    beside = g.owner_t[(0, 0, *g.cell(4, 6.6))]
    assert beside == a and g.owner_v[(0, *g.cell(4, 6.6))] == gridmod.BLOCKED  # (vias keep out of it, as before)


def test_a_shape_closes_the_way_where_kicad_reports_an_error(tmp_path):
    """The copper of a footprint has no net in KiCad. A shape over pads of two nets has no clear net."""
    pads = [("A1", 3, 5, "A"), ("A2", 17, 5, "A")]
    p = _board(tmp_path, 20, 10, pads)
    p.write_text(p.read_text().replace('(pad "1"', _drawn("", -1.5, -1.5, 2, 1.5, kind="fp_poly") + '(pad "1"', 1))
    row = _one(_run(p, iters=2))
    assert row["category"] == "no_way" and row["blocked_by"][0]["kind"] == "copper graphic"
    b = bmod.load(_board(tmp_path, 20, 10, [*pads, ("B1", 10, 5, "B"), ("B2", 10, 8, "B")]))
    box = lambda x0, x1, *nets: ("F.Cu", [(x0, 4), (x1, 4), (x1, 6), (x0, 6)], 0.0, nets)  # noqa: E731
    b.copper_shapes = [box(2, 4, "A"), box(2, 11, "A"), box(2, 4), box(2, 4, "A", "B")]
    assert [gridmod.shape_net(b, n) for n in range(4)] == ["A", None, None, None]


@pytest.mark.parametrize("groups, net", [('(net_tie_pad_groups "1, 2") ', "A"), ("", None)])
def test_a_net_tie_needs_its_pad_groups(tmp_path, groups, net):
    """KiCad reports clearance errors at the copper of a net tie that only its name shows."""
    p = _board(tmp_path, 20, 10, [("A1", 3, 5, "A"), ("A2", 17, 5, "A")])
    p.write_text(p.read_text().replace('"R"', '"NetTie-2"').replace('(pad "1"', groups + _drawn("", 0, -.2, 2, .2, kind="fp_poly") + '(pad "1"', 1))
    b = bmod.load(p)
    assert b.copper_shapes[0][3] == ("A",) and gridmod.shape_net(b, 0) == net


def test_congestion_names_the_net_that_holds_the_way(tmp_path):
    r = _run(_crossing(tmp_path))
    row = _one(r)
    other = {"A": "B", "B": "A"}[row["net"]]
    assert row["category"] == "congestion" and row["nets"] == [{"net": other, "connections": 1}]
    assert row["step"] == "legalisation" and row["at"]["layer"] == "F.Cu" and row["contested_mm"] > 0
    assert row["where"] in ("channel", "pad escape")
    assert any("ripped_by" in j["end"] for j in r.jobs)  # each was tried against the other


def test_ripped_is_a_connection_that_had_a_legal_path(tmp_path):
    r = _run(_crossing(tmp_path))
    j = next(j for j in r.jobs if j["path"] is None)
    other = next(o for o in r.jobs if o is not j)
    j["end"] = {"clean": True, "ripped_by": other["net"]}
    row = _one(r)
    assert row["category"] == "ripped" and row["ripped_by"] == r.b.nets[other["net"]] and row["nets"]


def test_a_way_outside_the_search_window(tmp_path, monkeypatch):
    monkeypatch.setattr(Router, "_last_try", lambda *a: 0)  # (it searches the whole board, and finds this way)
    # a wall 80 mm long between two near pads, open only at its far end: beyond both widenings of the window
    row = _one(_run(_board(tmp_path, 14, 90, [("A1", 5, 5, "A"), ("A2", 9, 5, "A")], _keep(6.7, -1, 7.3, 80))))
    assert row["category"] == "outside_window" and row["legal_way_now"] is True


def test_time_when_the_run_stops_before_the_conflicts_are_solved(tmp_path):
    r = _run(_crossing(tmp_path), budget=1e-3)
    out = why.explain(r, cap_s=30)
    assert out["by_category"] == {"time": len(out["connections"])} and out["connections"]


def test_a_way_that_is_left_and_a_removed_connection(tmp_path):
    r = _run(_board(tmp_path, 20, 10, [("A1", 5, 5, "A"), ("A2", 15, 5, "A")]))
    j = r.jobs[0]
    assert j["path"] is not None and why.explain(r)["connections"] == []
    j["path"] = None
    r._refresh({j["net"]})
    assert _one(r)["category"] == "way_left"
    j["end"]["removed"] = "via_necks"
    row = _one(r)
    assert row["category"] == "removed" and row["step"] == "via neck repair" and row["rule"] == "via_necks"


def test_no_place_for_a_via_to_the_pour(tmp_path):
    pour = ('(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 20) (xy 0 20))))')
    no_via = _keep(0, 0, 20, 20).replace("tracks not_allowed", "tracks allowed")
    p = _board(tmp_path, 20, 20, [("G1", 10, 10, "GND"), ("G2", 5, 5, "GND")], pour + no_via, ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"))
    b = bmod.load(p)
    b.pads = b.pads[:1]  # the only pad of its net that is left: no other pad to join
    r = Router(b, 0.1, "cpu")
    assert r.no_job and not r.jobs
    row = _one(r)
    assert row["category"] == "no_via_spot" and row["ends"][0]["part"] == "G1" and row["ends"][1]["kind"] == "pour"


def test_asking_changes_no_route_and_no_state(tmp_path):
    r = _run(_crossing(tmp_path))
    state = lambda: (r.items(), [None if j["path"] is None else j["path"].tolist() for j in r.jobs],  # noqa: E731
                     [{x: j.get(x) for x in ("win", "via_level", "tries", "blocked", "end")} for j in r.jobs],
                     r.occ_t.clone(), r.occ_v.clone(), r.hist.clone(), dict(r.prof))
    a = state()
    first, second = why.explain(r), why.explain(r)
    b = state()
    assert a[:2] == b[:2] and a[6] == b[6] and all(torch.equal(x, y) for x, y in zip(a[3:6], b[3:6]))
    assert [x["win"] for x in a[2]] == [x["win"] for x in b[2]] and [x["tries"] for x in a[2]] == [x["tries"] for x in b[2]]
    assert {**first, "seconds": 0} == {**second, "seconds": 0}


def test_the_time_limit_gives_unknown_not_a_guess(tmp_path):
    out = why.explain(_run(_crossing(tmp_path)), cap_s=-1.0)
    assert out["by_category"] == {"unknown": 1} and out["complete"] is False


def test_flood_agrees_with_the_search(tmp_path):
    # reachability by labels against the router's own search, on random maps of two layers with vias
    from copperway.router import grid
    g = Router(bmod.load(_board(tmp_path, 10, 10, [("A1", 2, 2, "A"), ("A2", 8, 8, "A")], layers=("F.Cu", "B.Cu"))), 0.1, "cpu").g
    rng, seen = np.random.default_rng(1), set()
    for _ in range(60):
        ok_t = rng.random((2, 14, 14)) < 0.62
        ok_v = (rng.random((14, 14)) < 0.06) & ok_t.all(0)
        ok_t[0, 0, 0] = ok_t[1, 13, 13] = True
        cost = lambda ok: torch.as_tensor(np.where(ok, 1.0, np.inf), dtype=torch.float32)[None]  # noqa: E731
        job = {"net": 0, "win": (0, 14, 0, 14), "src": np.array([[0, 0, 0]]), "dst": np.array([[1, 13, 13]])}
        found = grid.search(g, [job], cost(ok_t), cost(ok_v))[0] is not None
        assert bool(why.flood(ok_t, ok_v, job["src"])[1, 13, 13]) == found
        seen.add(found)
    assert seen == {True, False}


def test_the_shared_map_gives_the_same_answer_as_the_whole_board(tmp_path, monkeypatch):
    """Two connections longer than the boxes: one has a way, a wall over the full height closes the other."""
    pads = [("A", 2, 3, "OPEN"), ("B", 18, 3, "OPEN"), ("C", 2, 7, "SHUT"), ("D", 38, 7, "SHUT")]
    r = _run(_board(tmp_path, 40, 10, pads, _keep(27, -1, 28, 11)), iters=2)
    x = why._Explain(r, time.monotonic() + 60)
    fast = {r.b.nets[j["net"]]: x.way(j, 2, False)[0] for j in r.jobs}
    assert x.open_maps and fast == {"OPEN": True, "SHUT": False}
    monkeypatch.setattr(why._Explain, "joined", lambda *a: False)
    y = why._Explain(r, time.monotonic() + 60)
    assert fast == {r.b.nets[j["net"]]: y.way(j, 2, False)[0] for j in r.jobs}


@pytest.mark.parametrize("e", [1, 2, 5, 22])
def test_widening_agrees_with_max_pooling(e):
    gen = torch.Generator().manual_seed(e)
    for h, w, share in ((30, 41, 0.03), (4, 17, 0.03), (90, 70, 0.0005), (1, 60, 0.03)):
        full = torch.rand((2, h, w), generator=gen) > share
        assert torch.equal(why.wide_ok(full, e), Router._wide_ok(None, full, e))
        assert torch.equal(widen(~full, e), torch.nn.functional.max_pool2d((~full).float(), 2 * e + 1, 1, e) > 0)


def _kicad(net, *ends):
    return {"net": net, "ends": [{"kind": k, "part": part, "pad": pad, "layer": "F.Cu", "x": x, "y": y, "description": ""}
                                 for k, part, pad, x, y in ends]}


def test_reasons_match_kicads_rows(tmp_path):
    r = _run(_crossing(tmp_path))
    out = why.explain(r)
    net = out["connections"][0]["net"]
    other = {"A": "B", "B": "A"}[net]
    (a, c) = out["connections"][0]["ends"]
    rows = [_kicad(net, ("pad", c["part"], "1", c["x"], c["y"]), ("track", None, None, a["x"], a["y"])),
            _kicad(other, ("pad", other + "1", "1", 0, 0), ("pad", other + "2", "1", 1, 1))]
    why.attach(r, rows, out)
    assert rows[0]["reason"] == {"category": "congestion", "connection": 0, "match": "ends"}
    assert rows[1]["reason"] == {"category": "settled", "connection": None, "match": None}
    assert out["kicad_by_category"] == {"congestion": 1, "settled": 1} and out["connections"][0]["in_kicad"] is True
    assert describe(rows[0]).endswith("(other nets hold the room)")


def test_counts_reach_the_message_and_the_report(tmp_path, capsys):
    reasons = {"by_category": by_category(["no_way", "congestion", "congestion"])}
    assert list(reasons["by_category"]) == ["no_way", "congestion"] and set(reasons["by_category"]) <= set(REASONS)
    said = "1 no way past the fixed obstacles, 2 no room between other nets"
    assert counts(reasons) == said and counts(None) == ""
    assert outcome({"unrouted": 3, "open_reasons": reasons})["message"].endswith(f"Open connections by reason: {said}.")
    (tmp_path / "report.json").write_text(json.dumps({"output": "x", "unrouted": 3, "drv": 0, "open_reasons": reasons}))
    assert cli.main(["report", str(tmp_path)]) == 0
    assert f"why:     {said}" in capsys.readouterr().out


# --- the time limit inside a negotiation round
def test_a_batch_that_starts_too_late_keeps_its_paths(tmp_path, monkeypatch):
    r = Router(bmod.load(_crossing(tmp_path)), 0.1, "cpu")
    r.route_batch(r.jobs, 0.5, apart=True)  # (two batches: the windows overlap)
    paths = [j["path"] for j in r.jobs]
    r.route_batch(r.jobs, 0.5, apart=True, until=time.monotonic() - 1)
    cut = [j for j in r.jobs if j.get("cut")]
    assert len(cut) == 1 and cut[0]["path"] is next(p for j, p in zip(r.jobs, paths) if j is cut[0])


def test_a_run_whose_rounds_are_cut_ends_legal(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod, "ROUND_CUT", 0.0)  # every round stops after its first batch
    r = Router(bmod.load(_crossing(tmp_path)), 0.1, "cpu")
    rep = r.run(4, 60.0, log=lambda *_: None)
    assert any(x.get("cut") for x in rep["rounds"]) and not any("cut" in j for j in r.jobs)
    assert not any(len(c) for c in r.all_conflicts()) and rep["unrouted"] == 1
    want = r.occ_t.clone()
    r._refresh(set(r.by_net))
    assert torch.equal(want, r.occ_t)  # the occupancy agrees with the paths


def test_the_flat_cells_of_a_path_follow_the_path(tmp_path):
    r = _run(_crossing(tmp_path))
    j = next(j for j in r.jobs if j["path"] is not None)
    first = r._flat(j)
    assert r._flat(j) is first  # cached
    j["path"] = j["path"][:-1].copy()
    assert len(r._flat(j)[0]) == len(first[0]) - 1


@pytest.mark.parametrize("n", [1, 2])
def test_a_fixed_round_count_is_not_cut(tmp_path, n):
    r = Router(bmod.load(_crossing(tmp_path)), 0.1, "cpu")
    assert not any("cut" in x for x in r.run(n, 1e6, log=lambda *_: None)["rounds"])
