import numpy as np

from pcbroute.planner import gcell
from pcbroute.revise import history, rules


def _pk(net, cat, blockers=(), frm=(1.0, 1.0, 0), to=(5.0, 1.0, 0)):
    return {"net": net, "from": list(frm), "to": list(to), "corridor": (0.0, 0.0, 6.0, 2.0),
            "suggested_category": cat, "blocking_nets": [{"net": b} for b in blockers]}


def test_patch_rules_and_order():
    p = rules.patch_from_failures([_pk(7, "blocked_by_net", (3, 4)), _pk(9, "pin_escape_failed")])
    assert p["order_first"] == [7, 9] and p["before"][7] == [3, 4] and p["flags"]
    assert list(p["mode_pref"].values()) == ["shove"]
    assert rules.apply_order([1, 3, 4, 5, 7, 9], p)[:2] == [7, 9]
    # merging keeps earlier rounds' patches
    p2 = rules.patch_from_failures([_pk(5, "no_room_on_layer")], {**p, "net_mode": {1: "shove"}})
    assert p2["net_mode"] == {1: "shove"}
    assert p2["order_first"] == [7, 9, 5] and len(p2["history"]) == 3 and list(p2["widen"].values()) == [1]


def test_history_grows_capped_without_decay():
    g = gcell.GCellGrid(0, 0, 1.0, 8, 4, [0, 2], np.ones((2, 4, 7), np.float32), np.ones((2, 3, 8), np.float32))
    h = None
    for r in range(20):
        h = history.accumulate(g, h, [(0.0, 0.0, 3.0, 1.0)], r)
    inside = h[history.edge_mask(g, (0.0, 0.0, 3.0, 1.0))]
    expect = sum(min(1.15 ** r, 8.0) for r in range(20))
    assert np.allclose(inside, expect) and h.max() == inside.max() and (h == 0).any()


def test_rounds_stop_at_time_budget(monkeypatch, tmp_path):
    from pcbroute.revise import loop
    clock = [0.0]
    monkeypatch.setattr(loop.time, "monotonic", lambda: clock[0])

    def fake_route(board, out, budget, **kw):  # each candidate uses its full time slot
        clock[0] += budget.seconds
        return {}
    monkeypatch.setattr(loop, "route_file", fake_route)
    monkeypatch.setattr(loop, "result_dict", lambda r: {"clean_pass": False, "phi": -clock[0], "unrouted": 5})
    res = loop.revise_board(tmp_path / "b.kicad_pcb", tmp_path, k=1, rounds=5, patience=9, seconds=100, budget_s=250)
    assert len(res["rounds"]) == 2  # a third round would end at 300 s
