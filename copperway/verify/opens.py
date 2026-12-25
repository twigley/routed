"""The open connections of a board: KiCad's unconnected items as a stable list for report.json (docs/REFERENCE.md)."""
from __future__ import annotations

import re
from collections import Counter

# why a connection is open (router/why.py): category -> (a count in words, one row in words). In the order that a
# summary lists them. docs/USER_GUIDE.md says what a user can do for each
REASONS = {
    "no_way": ("no way past the fixed obstacles", "no way past the pads, keep-outs, kept copper and board edge with these rules"),
    "no_via_spot": ("no place for a via to the pour", "no place for a via to the pour"),
    "congestion": ("no room between other nets", "other nets hold the room"),
    "ripped": ("gave way to another net", "it had a path, but gave way to another net"),
    "outside_window": ("no way in the area searched", "the only way is outside the area that the router searched"),
    "time": ("not finished in the time limit", "the time limit came first"),
    "way_left": ("a way is left", "a legal way is left, but the router did not find it"),
    "removed": ("removed for a rule", "removed because it broke a via neck rule"),
    "settled": ("joined by the router, open in KiCad", "the router joined it, but KiCad finds it open (often a cut pour)"),
    "left_out": ("in nets left out", "left out of this run"),
    "unknown": ("not analysed", "not analysed in the time for it"),
}
SHOWN = 20  # how many `copperway report` and the web page list
# What KiCad 10 writes: "PTH pad 1 [VCC] of D4", "Pad 2 [GND] of C1 on F.Cu", "Track [GND] on B.Cu, length 3 mm",
# "Via [GND] on F.Cu - B.Cu", "Zone 'top' [GND] on F.Cu, priority 1". A net name can contain brackets (D[0]).
_PAD = re.compile(r"^(?:\w+ )?pad(?: (?P<pad>.+?))? \[(?P<net>.*)\] of (?P<part>.+?)(?: on (?P<layer>.+))?$", re.I)
_COPPER = re.compile(r"^(?P<what>.*?)\s*\[(?P<net>.*)\](?: on (?P<layer>.+?))?(?:, (?:length|priority) .*)?$")
_KINDS = (("via", "via"), ("zone", "pour"), ("track", "track"), ("arc", "track"))


def _end(item: dict) -> tuple[str | None, dict]:
    text, pos = item.get("description", ""), item.get("pos") or {}
    end = {"kind": "other", "part": None, "pad": None, "layer": None, "x": pos.get("x"), "y": pos.get("y"),
           "description": text}
    if m := _PAD.match(text):
        end.update(kind="pad", part=m["part"], pad=m["pad"], layer=m["layer"])
    elif m := _COPPER.match(text):
        what = m["what"].lower()
        end.update(kind=next((kind for word, kind in _KINDS if word in what), "other"), layer=m["layer"])
    return (m["net"] if m else None), end


def open_connections(unconnected: list[dict]) -> list[dict]:
    """One row per unconnected item of KiCad's DRC: {"net", "ends": [{kind, part, pad, layer, x, y, description}]}.
    What KiCad does not name is None; `description` always keeps KiCad's own words."""
    rows = []
    for u in unconnected:
        found = [_end(i) for i in u.get("items", [])]
        rows.append({"net": next((net for net, _ in found if net), None), "ends": [end for _, end in found]})
    return sorted(rows, key=lambda r: (r["net"] or "", [(e["part"] or "", e["pad"] or "") for e in r["ends"]]))


def _say_end(e: dict) -> str:
    name = f"{e['part']} pad {e['pad'] or '(no number)'}" if e["kind"] == "pad" else \
        e["description"] if e["kind"] == "other" else e["kind"]
    layer = f" on {e['layer']}" if e["layer"] else ""
    at = f" at ({e['x']:.2f}, {e['y']:.2f}) mm" if e["x"] is not None and e["y"] is not None else ""
    return name + layer + at


def describe(row: dict) -> str:
    """One row in plain words: "VCC: D4 pad 1 at (107.95, 111.89) mm to D2 pad 1 at (107.95, 118.24) mm"."""
    why = REASONS.get((row.get("reason") or {}).get("category"))
    return f"{row['net'] or 'unknown net'}: " + " to ".join(map(_say_end, row["ends"])) + (f" ({why[1]})" if why else "")


def by_category(names) -> dict[str, int]:
    """How many connections each category has, in the order of REASONS."""
    n = Counter(names)
    return {c: n[c] for c in REASONS if n[c]}


def counts(reasons: dict | None) -> str:
    """The counts by category in plain words: "3 no room between other nets, 1 a way is left". KiCad's rows where KiCad
    listed them, else the router's own connections. Empty: no reasons in the report."""
    r = reasons or {}
    n = r.get("kicad_by_category") or r.get("by_category") or {}
    return ", ".join(f"{k} {REASONS[c][0]}" for c, k in n.items() if c in REASONS)


def listing(rows: list[dict] | None) -> tuple[list[str], int]:
    """(the first SHOWN rows in plain words, how many are hidden)."""
    rows = rows or []
    return [describe(r) for r in rows[:SHOWN]], max(0, len(rows) - SHOWN)
