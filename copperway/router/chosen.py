"""Route only chosen nets (`--only-nets`, `--skip-nets`): which nets a run routes, and what its result says.

A net that is left out is not in Board.nets, so no pass of the router can add or change its copper. All its tracks,
arcs and vias are kept copper (Board.kept): fixed obstacles, written back as they are."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from ..constraints.derive_rules import wildcard

CLASS = "class:"  # `class:Power`: the nets of a KiCad net class
EXIT = 3  # the exit code of a run that did its chosen nets, on a board with nets left out
# KiCad writes some characters of a net name in this form in the board file, but plainly in its reports
_ESCAPED = {"slash": "/", "backslash": "\\", "lt": "<", "gt": ">", "colon": ":", "dblquote": '"', "space": " ",
            "bar": "|", "brace": "{", "tab": "\t", "return": "\n"}


class NetsError(ValueError):
    """--only-nets or --skip-nets does not fit the board."""


@dataclass
class Chosen:
    only: list[str]          # the patterns as given
    skip: list[str]
    routed: list[str]        # the nets that the run routes, sorted
    left_out: list[str]      # the nets with two or more pads that it does not route, sorted
    added: list[str] = field(default_factory=list)   # in `routed` only because the other half of their pair is chosen
    others: set[str] = field(default_factory=set)    # every net of the board that is not in `routed`, one pad or more

    def replaces(self, net: str) -> bool:
        """Whether --keep-tracks locked may replace the net's unlocked copper: only of a net that the user named."""
        return net != "" and net not in self.others and net not in self.added


def plain(name: str) -> str:
    """A net name as KiCad shows it: "Net-(U1-A{slash}B)" -> "Net-(U1-A/B)"."""
    return re.sub(r"\{(\w+)\}", lambda m: _ESCAPED.get(m[1], m[0]), name)


def _names(names, most: int = 8) -> str:
    names = list(names)
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _find(option: str, pattern: str, nets: list[str], every: set[str], member: dict) -> set[str]:
    """The nets that one pattern names. No net: NetsError, with the nearest names."""
    if pattern in nets:  # (an exact name wins: a name can hold * or start with "class:")
        return {pattern}
    said = f'{option} "{pattern}"'
    if pattern.startswith(CLASS):
        want = wildcard(pattern[len(CLASS):])
        hit = {n for n in nets if any(c and want.match(c) for c in member.get(n, ()))}
        if not hit:
            have = sorted({c for n in nets for c in member.get(n, ()) if c})
            raise NetsError(f"{said}: no net with two or more pads is in a net class of this name. "
                            f"Net classes with such nets: {_names(have)}.")
        return hit
    want = wildcard(pattern)
    fits = lambda n: want.match(n) or want.match(plain(n))  # noqa: E731
    if hit := {n for n in nets if fits(n)}:
        return hit
    if small := sorted(n for n in every if fits(n)):
        raise NetsError(f"{said}: {_names(small)} has fewer than two pads, so there is nothing to route.")
    core = pattern.strip("*?").lower()
    near = [n for n in nets if core and core in plain(n).lower()] or difflib.get_close_matches(pattern, nets, 5, 0.6)
    hint = f"Did you mean {_names(near, 5)}?" if near else f"The board has {len(nets)} such nets: {_names(nets)}."
    if "," in pattern:
        hint = f"Give the option once for each pattern. {hint}"
    raise NetsError(f"{said}: no net with two or more pads matches. {hint}")


def choose(only, skip, nets: list[str], every: set[str], member: dict, pairs) -> Chosen:
    """The nets that the run routes. nets: those with two or more pads. every: all net names of the board. member:
    net -> its net classes. pairs: the differential pairs. NetsError if a pattern matches no net, if nothing is left,
    or if one half of a pair is left out. If --only-nets names one half of a pair, the other half is routed too."""
    only, skip = list(only or ()), list(skip or ())
    named = set().union(*(_find("--only-nets", p, nets, every, member) for p in only)) if only else set(nets)
    out = set().union(*(_find("--skip-nets", p, nets, every, member) for p in skip))
    routed, added = named - out, set()
    if not routed:
        raise NetsError("--only-nets and --skip-nets leave no net to route.")
    more = True
    while more:  # (a rules file can put one net in two pairs)
        more = False
        for a, c in pairs:
            for one, other in ((a, c), (c, a)):
                if one in routed and other in nets and other not in routed:
                    if other in out:
                        raise NetsError(f"{one} and {other} are a differential pair, and the router routes both halves "
                                        f"together. --skip-nets leaves out only {other}. Leave out both, or neither.")
                    routed.add(other)
                    added.add(other)
                    more = True
    return Chosen(only, skip, sorted(routed), sorted(set(nets) - routed), sorted(added), set(every) - routed)


# --- the result
def split(c: Chosen, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """KiCad's open connections (verify.opens) as (those of the chosen nets, those of other nets). A row whose net
    nobody knows counts for the chosen nets: a doubt must not make the result look better."""
    others = {plain(n) for n in c.others}
    mine, rest = [], []
    for r in rows:
        (rest if r["net"] is not None and plain(r["net"]) in others else mine).append(r)
    return mine, rest


def _per_net(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        out[r["net"]] = out.get(r["net"], 0) + 1
    return out


def summary(c: Chosen, rep: dict, was: list[dict] | None) -> dict:
    """`chosen_nets` of the report. rep: the router's report. was: KiCad's open connections of the input board, None
    if nobody knows them all. `open_in_others` is None if KiCad did not check the board."""
    out = {"only": c.only, "skip": c.skip, "routed": c.routed, "added": c.added, "left_out": c.left_out,
           "open": rep["unrouted"], "open_in_others": None, "opened_in_others": None,
           "routing_errors": (rep.get("kicad_drc") or {}).get("routing_errors", 0)}
    if "open_connections" in rep:
        k = rep["kicad_drc"]
        mine, rest = split(c, rep["open_connections"])
        # KiCad stops its list at a limit: the router's own count can then be the larger one
        out["open"] = max(len(mine), rep["unrouted"]) if k["unconnected_capped"] else len(mine)
        out["open_in_others"] = len(rest)
        if was is not None and not k["unconnected_capped"]:  # a new track can cut the pour of a net that is left out
            before = _per_net(split(c, was)[1])
            out["opened_in_others"] = {n: m - before.get(n, 0) for n, m in _per_net(rest).items() if m > before.get(n, 0)}
    out["connected"] = out["open"] == 0
    return out


def partial(rep: dict) -> dict | None:
    """`chosen_nets` of a report if the run left nets out, else None."""
    c = rep.get("chosen_nets")
    return c if c and c["left_out"] else None


def only_mine(rep: dict) -> dict:
    """The report with the open connections of the chosen nets only."""
    n, k = rep["chosen_nets"]["open"], rep.get("kicad_drc")
    return {**rep, "unrouted": n, **({"kicad_drc": {**k, "unconnected": n, "unconnected_capped": False}} if k else {})}


def verdict(rep: dict, mine: dict) -> dict:
    """The result of a run that left nets out. mine: the verdict on the chosen nets. `ok` is about the whole board, and
    such a board never passes: nobody asked this run for all of it. `chosen_ok` is about the chosen nets."""
    c, k = rep["chosen_nets"], rep.get("kicad_drc") or {}
    many, n = len(c["left_out"]), c["open_in_others"]
    if n is None:
        rest = f"NOT READY TO ORDER: {many} net(s) were left out, and KiCad did not check the whole board."
    elif n:
        rest = (f"NOT READY TO ORDER: {'at least ' if k.get('unconnected_capped') else ''}{n} connection(s) are open in "
                "nets that were left out.")
        if cut := c["opened_in_others"]:
            rest += (f" {sum(cut.values())} of them were joined before this run ({_names(sorted(cut))}): new tracks can cut "
                     "a pour. Route these nets too.")
    else:
        rest = (f"KiCad finds the whole board connected, but this run did not route the {many} net(s) that were left "
                "out. Run copperway verify --strict on the board before you order it.")
    if k.get("unconnected_capped"):
        rest += " KiCad's list of open connections is not complete, so the count for the chosen nets is from the router."
    return {"ok": False, "chosen_ok": mine["ok"], "message": f"{mine['message']} {rest}"}


def status(lab: dict) -> str:
    """The result words of a run that left nets out (cli._status): first the chosen nets, then the whole board."""
    c = lab["chosen_nets"]
    out = "CHOSEN NETS CONNECTED" if c["connected"] else "CHOSEN NETS INCOMPLETE"
    if lab.get("drc_error"):
        out += ", NOT CHECKED (KiCad's DRC did not finish)"
    elif c["routing_errors"]:
        out += ", router DRC errors"
    if not lab.get("rules_ok", True):
        out += ", RULES NOT MET"
    n = c["open_in_others"]
    return out + ("; WHOLE BOARD NOT CHECKED" if n is None else
                  f"; WHOLE BOARD NOT CONNECTED ({n} open in nets left out)" if n else
                  "; WHOLE BOARD NOT CONNECTED" if not c["connected"] else
                  f"; WHOLE BOARD CONNECTED ({len(c['left_out'])} net(s) left out: run copperway verify)")
