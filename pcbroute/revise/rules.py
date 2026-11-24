"""Scripted revision (§6.6): failure packets -> guide patches, no LLM.

Patch (plain data, merged into the next round's plans):
  order_first: [net codes]          route these before everything else (failed nets, in failure order)
  before:      {net: [blockers]}    route `net` before the nets that blocked it
  mode_pref:   {edge_key: "shove"}  start with shove for this connection
  widen:       {edge_key: gcells}   widen the planned corridor
  history:     [(x0, y0, x1, y1)]   failure regions -> planner history cost (PathFinder, no decay)
  flags:       [str]                things a human should look at (possible placement problems)
"""
from __future__ import annotations

from collections import Counter


def patch_from_failures(packets: list[dict], prev: dict | None = None) -> dict:
    prev = prev or {}
    p = {**prev,  # keep fields this function does not own (guides: net_mode, lock_on_success)
         "order_first": list(prev.get("order_first", [])), "before": {k: list(v) for k, v in prev.get("before", {}).items()},
         "mode_pref": dict(prev.get("mode_pref", {})), "widen": dict(prev.get("widen", {})),
         "history": list(prev.get("history", [])), "flags": list(prev.get("flags", []))}
    for pk in packets:
        net, key, cat = pk["net"], repr(_key(pk)), pk.get("suggested_category")
        if net not in p["order_first"]:
            p["order_first"].append(net)
        p["history"].append(tuple(pk["corridor"]))
        if cat == "blocked_by_net":
            blk = [b["net"] for b in pk.get("blocking_nets", [])[:2]]
            p["before"].setdefault(net, [])
            p["before"][net] += [b for b in blk if b not in p["before"][net]]
            p["mode_pref"][key] = "shove"
        elif cat == "no_room_on_layer":
            p["mode_pref"][key] = "shove"
            p["widen"][key] = p["widen"].get(key, 0) + 1
        elif cat == "corridor_too_narrow":
            p["widen"][key] = p["widen"].get(key, 0) + 1
        elif cat == "pin_escape_failed":
            msg = f"net {net}: pin escape failed at {pk['from'][:2]} (possible placement problem)"
            if msg not in p["flags"]:
                p["flags"].append(msg)
    return p


def _key(pk: dict) -> tuple:
    (x1, y1, _), (x2, y2, _) = pk["from"], pk["to"]
    return (pk["net"], round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3))


def apply_order(order: list[int], patch: dict) -> list[int]:
    """Failed nets first, then each net moved ahead of the nets that blocked it."""
    first = [n for n in patch.get("order_first", []) if n in order]
    out = first + [n for n in order if n not in set(first)]
    for net, blockers in patch.get("before", {}).items():
        net = int(net)
        if net not in out:
            continue
        idx = [out.index(b) for b in blockers if b in out]
        if idx and min(idx) < out.index(net):
            out.remove(net)
            out.insert(min(idx), net)
    return out


def failure_counts(packets: list[dict]) -> Counter:
    return Counter(pk.get("suggested_category") for pk in packets)
