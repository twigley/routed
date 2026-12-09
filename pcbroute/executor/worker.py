"""Baseline executor (M2): ratsnest-MST topology, shortest-first order, direct PNS execution with bounded
recovery, rip-up of one obstructing net at a time, failure packets for what stays unrouted.

Every routing attempt runs inside an engine checkpoint and is kept only if it removed a ratsnest edge
without adding DRC violations; otherwise the board is restored exactly.
"""
from __future__ import annotations

import math
import os
import shutil
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..grid import waypoint_astar
from ..io import sexpr
from ..select import potential
from .engine_client import EngineClient
from .via_neck import ViaNecks

WALKAROUND, SHOVE = 2, 1
UNSELECTED = -2  # THT pad / any-layer anchor in RatsnestEdge.layer1/2
MISSING = "Missing connection"
SEV_ERROR = 0x20
VIA_SEARCH = [(0.0, 0.0)] + [(rad * math.cos(a * math.pi / 4), rad * math.sin(a * math.pi / 4))
                             for rad in (0.3, 0.6) for a in range(8)]
PLANE_DROP = [(0.0, 0.0)] + [(0.45 * math.cos(a * math.pi / 4), 0.45 * math.sin(a * math.pi / 4)) for a in range(8)]
PROMOTED_CODES = {12, 13, 37}  # DANGLING_VIA, DANGLING_TRACK, NET_CONFLICT: counted although warnings (PCBWorld)


def is_drv(v) -> bool:
    """PCBWorld's DRV protocol: error severity or a promoted code; unconnected items are counted as unrouted."""
    return not v.error_type.startswith(MISSING) and (v.severity == SEV_ERROR or v.error_code in PROMOTED_CODES)


def copper_zones(board: Path) -> tuple[frozenset, frozenset]:
    """(pour uuids, zone net codes) of a KiCad 9 board's copper zones (rule areas excluded).
    Pour uuids are returned only with PCBROUTE_REFILL_POURS=1: clashes of new copper with them are left to the
    refill (KiCad refills pours after routing; PNS ignores fills). Off by default: PCBWorld's protocol counts them."""
    zones = [z for z in sexpr.parse(Path(board).read_text(encoding="utf-8")).children("zone") if z.child("keepout") is None]
    nets = frozenset(int(z.child("net")[1]) for z in zones if z.child("net") is not None and z.child("net")[1].isdigit())
    if os.environ.get("PCBROUTE_REFILL_POURS") != "1":
        return frozenset(), nets
    return frozenset(sexpr.unquote(z.child("uuid")[1]) for z in zones if z.child("uuid") is not None), nets


@dataclass
class Budget:
    ripups_total: int = 12        # §6.5 board-level replans (minimum) ...
    ripups_per_conn: float = 0.0  # ... raised to this x initial connections on big boards (experiment)
    ripups_per_edge: int = 4
    rounds: int = 5               # batch re-routing rounds over failed edges
    corridor_margin_mm: float = 1.5
    via_points: tuple = (0.5, 0.25, 0.75)
    seconds: float = 600.0
    finish_last: bool = False     # PNS finish() at the end of the ladder (see route_edge)
    strict_guides: bool = False   # every guide point must be reached (False: skip unreachable ones, except at vias)


@dataclass
class Result:
    board: str
    clean_pass: bool
    unrouted: int
    drv: int
    drv_by_type: dict
    drv_nets: dict
    wirelength_mm: float
    vias: int
    seconds: float
    phi: float
    connections_routed: int
    ripups: int
    rounds: int
    failures: list = field(default_factory=list)
    saved: str | None = None


def copper_layers(n: int) -> list[int]:
    """KiCad 9 PCB_LAYER_ID values of the copper stack, top to bottom: F.Cu=0, In1=4, In2=6, ..., B.Cu=2."""
    return [0] + [4 + 2 * i for i in range(n - 2)] + [2]


def edge_len(e) -> float:
    return math.hypot(e.x2_mm - e.x1_mm, e.y2_mm - e.y1_mm)


def edge_key(e) -> tuple:
    return (e.net_code, round(e.x1_mm, 3), round(e.y1_mm, 3), round(e.x2_mm, 3), round(e.y2_mm, 3))


class BoardRouter:
    def __init__(self, eng: EngineClient, rules_path: str = "", budget: Budget | None = None,
                 protected: frozenset = frozenset(), plan: dict | None = None, patch: dict | None = None,
                 pours: frozenset = frozenset(), plane_nets: frozenset = frozenset(), necks=None):
        self.eng, self.r = eng, eng.r
        self.pours = pours  # zone uuids whose clashes are left to the refill (copper_zones)
        self.plane_nets = plane_nets  # nets with a pour/plane: a pad can drop a via into it
        self.necks = necks  # via_neck.ViaNecks: vias may hole a bus pour only where enough of it is left
        self._neck0 = len(necks.violations(self.r.get_vias())) if necks else 0
        self.patch = patch or {}  # revision patch (revise/rules.py): order, mode_pref, widen
        self.plan = plan or {}   # planner output: {"hints": {repr(edge_key): {waypoints, corridor}}, "order": [...]}
        self.protected = set(protected)  # nets never ripped up (pre-existing / locked copper)
        self.rules = rules_path
        self.b = budget or Budget()
        self.layers = copper_layers(self.r.get_copper_layer_count())
        self.t0 = time.monotonic()
        self.ripups = 0
        self.routed = 0
        drc = self.r.run_drc(self.rules)
        self.base_drv = sum(1 for v in drc if not v.error_type.startswith(MISSING) and not self._pour_clash(v))
        self._pads = self.r.get_pads()
        self._net_names = {p.net_code: p.net_name for p in self._pads}
        self._edges = self.r.get_board_outline()
        self._edge_clr = self.r.get_design_rules().copper_edge_clearance_mm
        self._nc: dict[int, object] = {}

    def _pairs(self) -> dict[int, tuple[int, float]]:
        """N net code -> (P net code, gap mm) from plan["diff_pairs"] = [[p_name, n_name, gap_mm], ...]."""
        if not hasattr(self, "_pair_map"):
            codes = {v: k for k, v in self._net_names.items()}
            self._pair_map = {codes[n]: (codes[p], gap) for p, n, gap in self.plan.get("diff_pairs", [])
                              if p in codes and n in codes}
        return self._pair_map

    def _pair_follow(self, e) -> list | None:
        pn = self._pairs().get(e.net_code)
        if not pn:
            return None
        p_tracks = [t for t in self.r.get_tracks() if t.net_code == pn[0]]
        if not p_tracks:
            return None
        from .si_route import follower_waypoints
        width = (self._nc.get(e.net_code) or self._nc.setdefault(e.net_code, self.r.get_netclass_for_net(e.net_code))).track_width_mm
        layer = e.layer1 if e.layer1 >= 0 else p_tracks[0].layer
        wps = follower_waypoints(p_tracks, (e.x1_mm, e.y1_mm), (e.x1_mm, e.y1_mm), (e.x2_mm, e.y2_mm),
                                 width + pn[1], layer)
        return wps or None

    def _pitch(self, net: int) -> float:
        nc = self._nc.get(net) or self._nc.setdefault(net, self.r.get_netclass_for_net(net))
        return nc.track_width_mm + nc.clearance_mm

    def _hint(self, e) -> dict | None:
        h = self.plan.get("hints", {}).get(repr(edge_key(e)))
        if h is None and e.net_code in self.plan.get("net_hints", {}):
            from ..agent.guides import edge_hint
            h = edge_hint(self.plan["net_hints"][e.net_code], e)
        return h

    # --- state probes
    def _drc_state(self) -> tuple[int, int]:
        drc = self.r.run_drc_incremental(self.rules)
        miss = sum(1 for v in drc if v.error_type.startswith(MISSING))
        return miss, sum(1 for v in drc if not v.error_type.startswith(MISSING) and not self._pour_clash(v))

    def _pour_clash(self, v) -> bool:
        return v.item_a in self.pours or v.item_b in self.pours

    def _out_of_time(self) -> bool:
        return time.monotonic() - self.t0 > self.b.seconds

    # --- one attempt
    def _try(self, kind: str, fn, before: tuple[int, int], log: list) -> bool:
        """fn() returns None on success or the name of the step that failed. get_failure_reason() is not
        reset between calls (a reject_if_stuck fix leaves the previous reason), so we only trust it right
        after a failed start_route."""
        cp = self.r.checkpoint()
        t0 = time.monotonic()
        try:
            stage = fn()
        except Exception as e:  # noqa: BLE001 — engine refusal; board restored below
            stage = f"exception {type(e).__name__}: {e}"
        ok = stage is None
        reason = "" if ok else (f"start: {self.r.get_failure_reason()}" if stage == "start" else f"{stage} stuck")
        head = None
        if self.r.is_routing():
            head = self.r.get_route_head()
            self.r.cancel_route()
        if ok:
            miss, drv = self._drc_state()
            ok = miss < before[0] and drv <= before[1]
            if not ok:
                reason = f"rejected: missing {before[0]}->{miss}, drv {before[1]}->{drv}"
            elif self.necks and len(bad := self.necks.violations(self.r.get_vias())) > self._neck0:
                ok, reason = False, f"rejected: via neck {bad[:2]}"
        if not ok:
            self.r.restore(cp)
        self.r.release_checkpoint(cp)
        log.append({"kind": kind, "ok": ok, "reason": reason, "head": head, "secs": round(time.monotonic() - t0, 2)})
        return ok

    def _anchor_layers(self, layer: int) -> list[int]:
        return self.layers if layer == UNSELECTED else [layer]

    def route_edge(self, e) -> tuple[bool, list]:
        r, log = self.r, []
        before = self._drc_state()
        la, lb = self._anchor_layers(e.layer1), self._anchor_layers(e.layer2)
        shared = [l for l in la if l in lb]
        a, b = (e.x1_mm, e.y1_mm), (e.x2_mm, e.y2_mm)

        def direct(p, q, layer, mode):
            def go():
                r.set_routing_mode(mode)
                if not r.start_route(p[0], p[1], layer):
                    return "start"
                return None if r.fix_route(q[0], q[1], reject_if_stuck=True, expected_layer=layer) else "leg"
            return go

        def auto_finish(p, layer, mode):
            def go():  # PNS ROUTER::Finish: complete to the nearest unconnected anchor on its own
                r.set_routing_mode(mode)
                if not r.start_route(p[0], p[1], layer):
                    return "start"
                return None if r.finish(5) and not r.is_routing() else "finish"
            return go

        def astar_plan(mode):
            def go():
                nc = self._nc.get(e.net_code) or self._nc.setdefault(e.net_code, r.get_netclass_for_net(e.net_code))
                snap = {"pads": self._pads, "tracks": r.get_tracks(), "vias": r.get_vias(), "edges": self._edges,
                        "edge_clearance": self._edge_clr}
                wps = waypoint_astar.plan_waypoints(
                    snap, self.layers, e.net_code, a, b, None if e.layer1 == UNSELECTED else e.layer1,
                    None if e.layer2 == UNSELECTED else e.layer2, nc.track_width_mm, nc.clearance_mm,
                    nc.via_diameter_mm, self.corridor(e))
                if not wps:
                    return "astar no path"
                return self._follow(wps, mode)
            return go

        def via_plan(p, q, l1, l2, t, mode):
            m = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))

            def go():
                # Measured: a waypoint fix + switch_layer fails mid-route; committing the first leg with a
                # via (PCBWorld's make_via) and starting the second leg from the via works.
                r.set_routing_mode(mode)
                if not r.start_route(p[0], p[1], l1):
                    return "start"
                via_r = r.get_route_sizes()[1] / 2
                r.set_via_placement(True)
                if not r.fix_route(m[0], m[1], force_finish=True, arrive_tol_mm=via_r, require_via=True):
                    return "via"
                if not r.start_route(m[0], m[1], l2):
                    return "start-after-via"
                return None if r.fix_route(q[0], q[1], reject_if_stuck=True, expected_layer=l2) else "leg2"
            return go

        def plane_drop(p, layer, dx, dy):
            def go():  # power fanout: pad -> short stub -> via into this net's own pour / plane
                r.set_routing_mode(WALKAROUND)
                if not r.start_route(p[0], p[1], layer):
                    return "start"
                r.set_via_placement(True)
                via_r = r.get_route_sizes()[1] / 2
                ok = r.fix_route(p[0] + dx, p[1] + dy, force_finish=True, arrive_tol_mm=via_r, require_via=True)
                return None if ok else "via"
            return go

        ladder = []
        if e.net_code in self.plane_nets:
            for p, l in ((a, e.layer1), (b, e.layer2)):
                if l != UNSELECTED:
                    ladder += [(f"plane drop L{l} ({dx:+.2f},{dy:+.2f})", plane_drop(p, l, dx, dy)) for dx, dy in PLANE_DROP]
        hint = self._hint(e)
        modes = ((WALKAROUND, "walk"), (SHOVE, "shove"))
        if self.patch.get("mode_pref", {}).get(repr(edge_key(e))) == "shove" or \
                self.patch.get("net_mode", {}).get(e.net_code) == "shove":
            modes = modes[::-1]
        follow = self._pair_follow(e)
        for mode, tag in modes:
            if follow:  # diff pair N: run alongside the already routed P (si_route)
                ladder.append((f"{tag} pair-follow", lambda m=mode: self._follow(follow, m, guide_tol=0.3)))
            for l in shared:
                ladder.append((f"{tag} a->b L{l}", direct(a, b, l, mode)))
                ladder.append((f"{tag} b->a L{l}", direct(b, a, l, mode)))
            if hint:  # planned path when the direct line fails; its corridor also steers the A* below
                ladder.append((f"{tag} plan", lambda m=mode: self._follow([tuple(w) for w in hint["waypoints"]], m,
                                                                          guide_tol=2.0)))
            # (PNS finish() was dropped: 1 success in 285 tries, ~45 % of ladder time on D3-C boards)
            ladder.append((f"{tag} astar", astar_plan(mode)))
            for l1 in la:
                for l2 in lb:
                    if l1 != l2:
                        for t in (self.b.via_points if mode == WALKAROUND else self.b.via_points[:1]):
                            ladder.append((f"{tag} via L{l1}->L{l2} t={t}", via_plan(a, b, l1, l2, t, mode)))
        if self.b.finish_last:  # PNS finish() as a last resort only (rarely wins, but costly when tried early)
            for l in la:
                ladder.append((f"walk finish a L{l}", auto_finish(a, l, WALKAROUND)))
            for l in lb:
                ladder.append((f"walk finish b L{l}", auto_finish(b, l, WALKAROUND)))
        for kind, fn in ladder:
            if self._out_of_time():
                break
            if self._try(kind, fn, before, log):
                return True, log
        return False, log

    def _follow(self, wps: list, mode: int, guide_tol: float = 0.5) -> str | None:
        """Drive PNS through waypoints [(x, y, layer)]; a layer change at one xy is a via. Intermediate points
        are guides: the head must come within guide_tol of each (grid A* points are legal: 0.5 mm; global-plan
        gcell centres may sit on obstacles: looser)."""
        r = self.r
        r.set_routing_mode(mode)
        x, y, l = wps[0]
        if not r.start_route(x, y, l):
            return "start"
        tol = guide_tol
        for n, (x, y, nl) in enumerate(wps[1:], start=1):
            last = n == len(wps) - 1
            if nl != l:  # via here: commit the leg ending on a via, restart on the new layer
                via_r = r.get_route_sizes()[1] / 2
                placed = None
                # guide/grid via positions are approximate: try the point, then two rings around it
                for dx, dy in VIA_SEARCH:
                    px, py = x + dx, y + dy
                    r.move(px, py)  # measured: a via fix right after a waypoint fix at the same xy fails without this
                    r.set_via_placement(True)
                    if r.fix_route(px, py, force_finish=True, arrive_tol_mm=via_r, require_via=True):
                        placed = (px, py)
                        break
                    if not r.is_routing():
                        return f"astar via {n}"
                if placed is None:
                    return f"astar via {n}"
                x, y = placed
                if not r.start_route(x, y, nl):
                    return f"astar start after via {n}"
                l = nl
                if last:
                    return "astar ends on via"
                continue
            if last:
                return None if r.fix_route(x, y, reject_if_stuck=True, expected_layer=l) else "astar last leg"
            r.fix_route(x, y, force_finish=False)
            hx, hy, _ = r.get_route_head()
            # a guide point the head cannot reach is skipped unless the next step needs us there (a via)
            nxt_via = n + 1 < len(wps) and wps[n + 1][2] != l
            if math.hypot(hx - x, hy - y) > tol and (nxt_via or self.b.strict_guides):
                return f"astar waypoint {n}"
        return "astar empty"

    # --- length matching (si_route.detour_waypoints)
    def tune_lengths(self, groups: list[dict], iters: int = 4) -> list[dict]:
        """groups: [{"nets": [names], "max_mm": skew}]. Re-route shorter 2-pin members through a detour."""
        from .si_route import detour_waypoints
        r, log = self.r, []
        codes = {v: k for k, v in self._net_names.items()}

        def lengths():
            out = Counter()
            for t in r.get_tracks():
                out[t.net_code] += math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm)
            return out

        for g in groups:
            nets = [codes[n] for n in g["nets"] if n in codes]
            L = lengths()
            if not nets or any(L[n] == 0 for n in nets):
                log.append({"group": g.get("name"), "skipped": "not all members routed"})
                continue
            target = max(L[n] for n in nets)
            for n in nets:
                pads = [p for p in self._pads if p.net_code == n]
                if target - L[n] <= g["max_mm"] / 2 or len(pads) != 2:
                    continue
                a, b = (pads[0].x_mm, pads[0].y_mm), (pads[1].x_mm, pads[1].y_mm)
                layer = pads[0].layer if pads[0].layer >= 0 else 0
                base_cp = r.checkpoint()                 # the net's original routing
                best_err, best_cp, best_len = abs(target - L[n]), None, L[n]
                extra = target - L[n]
                for _ in range(iters):
                    for sgn, amp in ((1.0, 1.0), (-1.0, 1.0), (1.0, 0.5), (-1.0, 0.5)):
                        wps = detour_waypoints(a, b, extra, sgn, layer, amp=amp, pitch=max(1.0, 3 * self._pitch(n)))
                        if not wps:
                            continue
                        r.restore(base_cp)
                        r.delete_routing_of_nets([n])
                        before = self._drc_state()
                        if not self._try(f"tune {self._net_names[n]} +{extra:.2f}",
                                         lambda: self._follow(wps, WALKAROUND, guide_tol=0.3), before, []):
                            continue
                        new = lengths()[n]
                        if abs(target - new) < best_err:
                            if best_cp is not None:
                                r.release_checkpoint(best_cp)
                            best_err, best_cp, best_len = abs(target - new), r.checkpoint(), new
                    if best_err <= g["max_mm"] / 2 or best_cp is None:
                        break
                    extra += target - best_len  # PNS reshapes the detour: correct the requested extra length
                r.restore(best_cp if best_cp is not None else base_cp)
                for cp in (best_cp, base_cp):
                    if cp is not None:
                        r.release_checkpoint(cp)
                log.append({"net": self._net_names[n], "target_mm": round(target, 2), "before_mm": round(L[n], 2),
                            "after_mm": round(lengths()[n], 2)})
        return log

    # --- blockers
    def corridor(self, e) -> tuple[float, float, float, float]:
        hint = self._hint(e)
        w = 1.0 * self.patch.get("widen", {}).get(repr(edge_key(e)), 0)   # one gcell (1 mm) per widen step
        if hint:
            x0, y0, x1, y1 = hint["corridor"]
            return (x0 - w, y0 - w, x1 + w, y1 + w)
        m = self.b.corridor_margin_mm + w
        return (min(e.x1_mm, e.x2_mm) - m, min(e.y1_mm, e.y2_mm) - m,
                max(e.x1_mm, e.x2_mm) + m, max(e.y1_mm, e.y2_mm) + m)

    def blockers(self, e) -> list[dict]:
        x0, y0, x1, y1 = self.corridor(e)
        inside = Counter()
        for t in self.r.get_tracks():
            if t.net_code == e.net_code or t.net_code in self.protected:
                continue
            n = 16
            for i in range(n + 1):
                x = t.x1_mm + (t.x2_mm - t.x1_mm) * i / n
                y = t.y1_mm + (t.y2_mm - t.y1_mm) * i / n
                if x0 <= x <= x1 and y0 <= y <= y1:
                    inside[(t.net_code, t.net_name)] += math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm) / (n + 1)
        for v in self.r.get_vias():
            if v.net_code != e.net_code and v.net_code not in self.protected and x0 <= v.x_mm <= x1 and y0 <= v.y_mm <= y1:
                inside[(v.net_code, v.net_name)] += 1.0
        return [{"net": k[0], "net_name": k[1], "copper_in_corridor_mm": round(v, 3)}
                for k, v in inside.most_common()]

    # --- board loop
    def run(self, order: str = "shortest", order_seed: int = 0) -> dict:
        r = self.r
        edges0 = r.get_ratsnest()
        self.ripup_cap = max(self.b.ripups_total, int(self.b.ripups_per_conn * len(edges0)))
        net_len = Counter()
        for e in edges0:
            net_len[e.net_code] += edge_len(e)
        if order == "plan" and self.plan.get("order"):  # planner's congestion ranking, unplanned nets after
            ranked = [n for n in self.plan["order"] if n in net_len]
            order = ranked + [n for n in net_order(net_len, "shortest") if n not in set(ranked)]
        else:
            order = net_order(net_len, order, order_seed)
        if self.patch:
            from ..revise.rules import apply_order
            order = apply_order(order, self.patch)
        for n, (p, _) in self._pairs().items():  # a diff pair's N routes right after its P
            if n in order and p in order:
                order.remove(n)
                order.insert(order.index(p) + 1, n)
        failures: dict[tuple, dict] = {}
        rounds = 0
        queue = deque(order)
        while rounds < self.b.rounds and not self._out_of_time():
            rounds += 1
            progress = False
            failed_this_round: set[tuple] = set()
            while queue and not self._out_of_time():
                net = queue.popleft()
                while not self._out_of_time():
                    left = [e for e in r.get_ratsnest() if e.net_code == net]
                    todo = [e for e in left if edge_key(e) not in failed_this_round]
                    if not todo:
                        if not left and net in self.patch.get("lock_on_success", ()) and net not in self.protected:
                            r.lock_net(net, True)       # guides: keep this net's routing fixed from now on
                            self.protected.add(net)
                        break
                    e = min(todo, key=edge_len)
                    ok, log = self.route_edge(e)
                    if not ok:
                        ok, log2, requeue = self._ripup_and_route(e)
                        log += log2
                        queue.extend(n for n in requeue if n not in queue)
                    if ok:
                        self.routed += 1
                        progress = True
                        failures.pop(edge_key(e), None)
                    else:
                        failed_this_round.add(edge_key(e))
                        failures[edge_key(e)] = self._packet(e, log)
            remaining = sorted({e.net_code for e in r.get_ratsnest()}, key=lambda n: (net_len.get(n, 0), n))
            if not remaining or not progress:
                break
            queue = deque(remaining)
        live = {edge_key(e) for e in r.get_ratsnest()}
        return {"rounds": rounds, "failures": [p for k, p in failures.items() if k in live]}

    def _ripup_and_route(self, e) -> tuple[bool, list, list]:
        log, tried = [], 0
        for blk in self.blockers(e):
            if tried >= self.b.ripups_per_edge or self.ripups >= self.ripup_cap or self._out_of_time():
                break
            tried += 1
            cp = self.r.checkpoint()
            self.r.delete_routing_of_nets([blk["net"]])
            self.ripups += 1
            ok, sub = self.route_edge(e)
            log.append({"kind": f"ripup net {blk['net_name']}", "ok": ok, "reason": "" if ok else "edge still unroutable"})
            log += sub
            if ok:
                self.r.release_checkpoint(cp)
                return True, log, [blk["net"]]
            self.r.restore(cp)
            self.r.release_checkpoint(cp)
        return False, log, []

    def _packet(self, e, log: list) -> dict:
        blk = self.blockers(e)
        starts_failed = all(a["reason"].startswith("start") for a in log if not a["kind"].startswith("ripup"))
        category = "blocked_by_net" if blk else ("pin_escape_failed" if starts_failed else "no_room_on_layer")
        last = next((a for a in reversed(log) if a.get("head")), None)
        return {"net": e.net_code, "net_name": self._net_names.get(e.net_code, ""),
                "from": [e.x1_mm, e.y1_mm, e.layer1], "to": [e.x2_mm, e.y2_mm, e.layer2],
                "length_mm": round(edge_len(e), 3), "corridor": self.corridor(e),
                "attempts": [{k: a.get(k) for k in ("kind", "ok", "reason", "secs")} for a in log],
                "last_position": last["head"] if last else None, "blocking_nets": blk[:5],
                "suggested_category": category}


def measure(r, rules: str, pours: frozenset = frozenset()) -> dict:
    drc = [v for v in r.run_drc(rules) if v.item_a not in pours and v.item_b not in pours]
    viol = [v for v in drc if is_drv(v)]
    warn = [v for v in drc if not v.error_type.startswith(MISSING) and not is_drv(v)]
    by_net = Counter(n for v in viol for n in (v.net_names or ["<none>"]))
    all_net = Counter(n for v in drc if is_drv(v) or v.error_type.startswith(MISSING)
                      for n in (v.net_names or ["<none>"]))  # DRVs + missing connections, for Phi
    wl = sum(math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm) for t in r.get_tracks())
    vias = r.get_via_count()
    return {"unrouted": r.get_unrouted_count(), "drv": len(viol), "drv_by_type": dict(Counter(v.error_type for v in viol)),
            "drv_nets": dict(by_net), "wirelength_mm": round(wl, 3), "vias": vias,
            "phi": round(potential.phi(all_net, wl, vias), 6),
            "drc_warnings": dict(Counter(v.error_type for v in warn))}


def net_order(net_len: dict, strategy: str, seed: int = 0) -> list:
    """shortest (PCBRouteAgent default) | longest | random (seeded shuffle)."""
    nets = sorted(net_len, key=lambda n: (net_len[n], n))
    if strategy == "longest":
        return nets[::-1]
    if strategy == "random":
        import random
        random.Random(seed).shuffle(nets)
    elif strategy != "shortest":
        raise ValueError(f"unknown order strategy {strategy!r}")
    return nets


def route_file(board: Path, out: Path | None = None, seed: int = 0, budget: Budget | None = None,
               strip: bool = True, python: str | None = None, order: str = "shortest",
               plan: dict | None = None, patch: dict | None = None, unroute: list[int] | None = None) -> Result:
    """Route a KiCad 9 board (strip existing routing first if `strip`) and optionally save it."""
    board = Path(board).resolve()
    rules = board.with_suffix(".kicad_dru")
    t0 = time.monotonic()
    with EngineClient(python=python) as eng:
        eng.construct(board, engine_seed=seed)
        r = eng.r
        if unroute:  # revise: re-route just these nets, keep (and lock) the rest
            r.delete_routing_of_nets(sorted(unroute))
        existing = sorted({t.net_code for t in r.get_tracks()} | {v.net_code for v in r.get_vias()})
        if strip and existing:
            r.delete_routing_of_nets(existing)
        protected = frozenset() if strip else frozenset(existing)
        for n in protected:  # keep the user's copper: immovable for shove, never ripped up
            r.lock_net(n, True)
        r.build_connectivity()
        pours, planes = copper_zones(board)
        necks = ViaNecks(board, plan["via_necks"]) if (plan or {}).get("via_necks") else None
        br = BoardRouter(eng, str(rules) if rules.exists() else "", budget, protected, plan, patch, pours, planes, necks)
        info = br.run(order, seed)
        if (plan or {}).get("length_groups"):
            info["length_tuning"] = br.tune_lengths(plan["length_groups"])
        m = measure(r, br.rules, br.pours)
        saved = None
        if out is not None:
            out = Path(out).resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            r.save(str(out))
            saved = str(out)
            for ext in (".kicad_pro", ".kicad_dru"):  # netclasses / rules travel with the board (re-routing reads them)
                if board.with_suffix(ext).exists() and board.with_suffix(ext) != out.with_suffix(ext):
                    shutil.copy(board.with_suffix(ext), out.with_suffix(ext))
    return Result(board=str(board), clean_pass=m["unrouted"] == 0 and m["drv"] == 0, unrouted=m["unrouted"],
                  drv=m["drv"], drv_by_type=m["drv_by_type"], drv_nets=m["drv_nets"],
                  wirelength_mm=m["wirelength_mm"], vias=m["vias"], seconds=round(time.monotonic() - t0, 2), phi=m["phi"],
                  connections_routed=br.routed, ripups=br.ripups, rounds=info["rounds"],
                  failures=info["failures"], saved=saved)


def evaluate_file(board: Path, python: str | None = None, cleanup: bool = False) -> dict:
    """Same metrics as route_file, for a board routed by anything (e.g. Freerouting). `cleanup` first runs
    KiCad's track cleanup for dangling tracks and vias only (what a user does after an external router)."""
    board = Path(board).resolve()
    rules = board.with_suffix(".kicad_dru")
    with EngineClient(python=python) as eng:
        eng.construct(board, engine_seed=0)
        if cleanup:
            eng.r.cleanup_tracks(dry_run=False, merge_segments=False, clean_vias=False, remove_shorts=False,
                                 tracks_in_pads=False, dangling_tracks=True, dangling_vias=True, net_codes=[])
        eng.r.build_connectivity()
        m = measure(eng.r, str(rules) if rules.exists() else "", copper_zones(board)[0])
    return {**m, "clean_pass": m["unrouted"] == 0 and m["drv"] == 0}


def result_dict(r: Result) -> dict:
    return asdict(r)
