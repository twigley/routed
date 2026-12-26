"""copperway's own router (prototype, milestone 1): negotiated-congestion routing on the GPU.

    python -m copperway.router.route board.kicad_pcb out_dir [--pitch MM] [--device cuda|xpu|mps|cpu] [--iters N] [--no-drc]
                                    [--keep-tracks all|locked]

Every net becomes 2-pin connections (minimum spanning tree over its pads). Each iteration routes the
connections in batched GPU searches (grid.search); a cell inside another net's footprint (its track centre
line + width + clearance) costs more the longer the conflict lasts (PathFinder: present x history cost), until
no two nets overlap. Connections still in conflict are ripped and re-routed one by one with every committed
route as a hard obstacle; one that finds no way rips what blocks it. Kept copper (--keep-tracks: the locked tracks
and vias, or all of them) is fixed: an obstacle for other nets, and pads that it joins count as connected. Output:
the board with its other tracks and vias removed and ours written in, checked by kicad-cli DRC (the referee).
Limits: one track width (plus a neck width at tight pins) and one via for every net, clearance per netclass;
through vias only; pours are refilled by KiCad, inner planes reached by a via per SMD pad.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from . import mps_env
from .. import progress as progress_mod
from .. import stop
from ..progress import clock

mps_env.prime()  # before the first torch import: the MPS CPU-fallback switch is read when torch loads

import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from matplotlib.path import Path as MplPath
from scipy import ndimage

from ..io import sexpr
from ..io.outputs import COMPANIONS, check_destination, publish
from ..io.outputs import refuse_overwrite
from ..place.footprints import _arc
from ..constraints import rules_file
from ..verify import drc_kicad
from .apart import Apart
from . import board as bmod
from . import chosen as chosen_mod
from . import copper_rules
from . import core as _core
from . import guides as guides_mod
from . import grid as gridmod
from . import small_via
from .grid import BLOCKED, FREE, GROUND, INF, SQ2, Grid, pad_dist, search, widen
from .trim import trim
from .quality import _pairs, _power, _pt_seg, _samples, pair_lengths

POWER_WIDTH = 2.0  # x the track width for supply / ground nets the board gives no wider netclass
NECK_REACH = 1.0  # mm from a pad within which a net class width may narrow
NECK_STEP = 1.4  # a neck of a net with a required width is as wide as fits, in widths that grow by this factor (_steps)
FAT_COST = 1.3  # x the old route's cost a wider re-route of a supply connection may take (_fatten)
CORRIDOR, CORRIDOR_CELLS = True, 2_000_000  # coarse-to-fine for windows bigger than this (cells per layer)
CORRIDOR_S, CORRIDOR_PIECE, CORRIDOR_MARGIN = 8, 16, 3  # coarse factor; fine pieces of 16 coarse cells, 3 around
GPU_ROOM = 768 << 20  # bytes of the graphics card that torch may not take: see leave_gpu_room
MEMORY_ERRORS = (RuntimeError, MemoryError)  # what a full graphics card or main memory can raise: see memory_full


def memory_full(e: BaseException) -> bool:
    """A full graphics card (or, on the CPU, a full main memory). PyTorch raises OutOfMemoryError when its own request
    does not fit, and a plain AcceleratorError when the driver reports it later ("CUDA error: out of memory")."""
    return isinstance(e, (torch.OutOfMemoryError, MemoryError)) or (
        isinstance(e, RuntimeError) and "out of memory" in str(e).lower())


def free_gpu_cache() -> None:
    """Give the memory that torch only caches back to the card, so that a smaller try has room."""
    import gc
    gc.collect()
    for mod in (getattr(torch, "cuda", None), getattr(torch, "xpu", None)):
        try:
            if mod is not None and mod.is_available():
                mod.empty_cache()
        except Exception:  # noqa: BLE001: freeing is a help, never a reason to fail
            pass


def leave_gpu_room(device) -> None:
    """Keep GPU_ROOM bytes of the card free of torch's cache. Each large search window has its own size, so the cache grew to 14 GB
    on a card of 8 GB, for 3 GB in use (hw-pdnode-600-pro). The driver then has no memory to start a kernel, and CUDA reports a
    "sticky" error: each later call of the process fails, so no smaller try can help. With the limit, torch gives its cache back
    first, or raises OutOfMemoryError, which the search can handle."""
    if not str(device).startswith("cuda") or not torch.cuda.is_available():
        return
    n = torch.device(device).index  # (the limit needs a number: "cuda" alone raises ValueError)
    n = torch.cuda.current_device() if n is None else n
    free, total = torch.cuda.mem_get_info(n)
    usable = free + torch.cuda.memory_reserved(n) - GPU_ROOM  # (other programs use the card too)
    torch.cuda.set_per_process_memory_fraction(min(1.0, max(usable, total // 4) / total), n)


class NeedsMoreMemory(RuntimeError):
    """The maps of the board do not fit in the memory of the device."""


SKIP_BLOCKED = True  # do not search again for a connection that a soft search proved has no way (_known_blocked)
SHARE = 1.2  # mm: two vias of one net this close do one job (_share_vias)
STITCH_GAP = 1.0  # mm: a collided stitching via with a via of its net this close is not needed (stitching_that_fits)
VIA_COST = 8.0  # a via costs like this many via-widths (via + clearance) of track
RETRY_MISSES = 3  # failed retries in a row before giving up: 766 bench logs had gains after 1 miss (4x); without a
# cap a connection with no way at all spun 2 h of a 4 h budget (esp32_canbus, 0 of 13 on every retry)
UNVIA = float(os.environ.get("COPPERWAY_UNVIA", "3"))  # via cost x this in the via clean-up pass (0: no pass)
UNVIA_MOVE = 2  # the via clean-up pass moves at most this many connections out of a hop's way
TIE_FINAL = 1e-5  # grid.TIE in the straightening pass (float sums of equal paths differ by order: relative)
NUDGE_MAX = 8  # a stalled negotiation with at most this many conflicts left gets one more window, tie-break on
TRACE = None  # optional callable(stage, router): per-round snapshots for the demo animation (docs/demo)
RIP_LIMIT = 3  # legalisation: how often one connection may be ripped for another
ROUND_CUT = 0.9  # share of the budget after which a negotiation round stops between two batches (it ends at 0.8 between rounds)
RETRY_BEFORE = 0.5  # share of the budget after which no new negotiation starts on what is left unrouted
LAST_TRY = 0.05  # share of the budget that the last try of the open connections may take (_last_try)
SPARE = True  # use the time that is left at the end for more tries of the open connections (_spare_time)
SPARE_MISSES = 12  # tries in a row without a gain before that ends
SPARE_LEARN = 0.4  # what a path that rips others adds to the cost of its cells, for the next tries
SPARE_TIDY = 1.5  # it leaves this many times as long as the clean-up passes took, for the same passes on its result
PATIENCE = 100  # negotiation rounds without a new best before it stops (at least; see run)
KICAD_S = 120.0  # all calls of KiCad's DRC share as long as the budget, at least this many seconds (`needed`: a check may get more)
REPAIR_S = 60.0  # seconds after which no new repair of what KiCad's DRC finds starts, once each kind had a turn
# a pair split across layers (not coupled at all) re-routed onto its partner's layer is kept up to this x its old
# cost: joining it costs vias and a detour (otter-iron: 1.55x and 1.57x, coupled 0.21); a pair on one layer: 1.5x
FOLLOW_CAP = 2.0
ROOM_BELOW = 0.9  # a pair less coupled than this after following tries again with room for both (_couple_with_room)
PAIR_LAYER = 3.0  # a following pair net: cells off its partner's main layer cost x this
PAIR_BAND, PAIR_BONUS = 2, 0.5  # a pair's second net: cells this close outside its partner's footprint cost x this
OWN_COST = float(os.environ.get("COPPERWAY_OWN_COST", "1"))  # a cell with a track of another connection of the same net costs x this
# during the negotiation (_share_own; 1: no change). A trial: docs/design/trials/share_net_copper
GUIDE_COST = 4.0  # guides: a guided net's track cell off its corridors, or via outside its via regions, costs x this


def _mst(pts: list[tuple[float, float]], groups=None) -> list[tuple[int, int]]:
    """A minimum spanning tree over the points (Prim). groups: a group per point; points of one group are joined
    already (kept copper), so they cost nothing to join and give no edge."""
    n = len(pts)
    same = (lambda a, c: groups[a] == groups[c]) if groups is not None else (lambda a, c: False)  # noqa: E731
    inside, edges = {0}, []
    best = {k: (0.0 if same(0, k) else math.dist(pts[0], pts[k]), 0) for k in range(1, n)}
    while best:
        k = min(best, key=lambda q: best[q][0])
        a = best.pop(k)[1]
        if not same(a, k):
            edges.append((a, k))
        inside.add(k)
        for q in best:
            d = 0.0 if same(k, q) else math.dist(pts[k], pts[q])
            if d < best[q][0]:
                best[q] = (d, k)
    return edges


def _overlap(a, b, m: int) -> bool:
    """Windows (i0, i1, j0, j1) closer than m cells."""
    return a[0] < b[1] + m and b[0] < a[1] + m and a[2] < b[3] + m and b[2] < a[3] + m


def _disk(r: float, device) -> torch.Tensor:
    n = int(math.ceil(r))
    y, x = torch.meshgrid(torch.arange(-n, n + 1), torch.arange(-n, n + 1), indexing="ij")
    return ((x * x + y * y) <= r * r).float().to(device)[None, None]


def _offsets(K: torch.Tensor) -> torch.Tensor:
    """A (1, 1, s, s) kernel's cells as (m, 2) offsets from its centre."""
    return torch.nonzero(K[0, 0] > 0.5) - K.shape[-1] // 2


def _late(t0: float, budget_s: float) -> bool:
    """The time budget of a run that began at t0 is used up, or its end came forward because the user stopped the run
    (Router.run)."""
    now = time.monotonic()
    return now - t0 > budget_s or gridmod.DEADLINE is not None and now > gridmod.DEADLINE


def _box_max(t: torch.Tensor, e: int, pad: bool = True) -> torch.Tensor:
    """max_pool2d with a window of 2 e + 1 (pad: the same size as t) and the same values. A large window is built from
    windows of half the size, first over the rows, then over the columns. A 6 mm clearance is a window of 200 x 200 cells:
    this pooling took 95 % of the time on rs485_isolated, also after the time limit."""
    if e < 3:
        return F.max_pool2d(t, 2 * e + 1, 1, e if pad else 0)
    if pad:
        t = F.pad(t, (e, e, e, e), value=-INF)
    for d in (-2, -1):
        size, want = 1, 2 * e + 1  # each cell of t holds the maximum of `size` cells from itself on
        while size < want:
            step = min(size, want - size)
            n = t.shape[d] - step
            t, size = torch.maximum(t.narrow(d, 0, n), t.narrow(d, step, n)), size + step
    return t


class Router:
    apart: Apart | None = None  # clearances between two groups of nets, for the routed copper (apart.py)
    small: small_via.SmallVias | None = None  # smaller vias, once an open connection needed one

    @staticmethod
    def _say_core_missing(device) -> None:
        """Once at the start: an Nvidia card without the compiled search core (device.core_note)."""
        from ..device import core_note
        try:
            note = core_note(device)
        except Exception:  # noqa: BLE001  (a note must never stop a run)
            return
        if note:
            p = progress_mod.current()
            if p:
                p.say(note.rstrip("."))
            else:
                print("note: " + note, file=sys.stderr)

    def __init__(self, b: bmod.Board, pitch: float, device: str, guides: dict | None = None):
        if str(device).startswith("xpu"):
            from . import xpu_compat  # (stock XPU nonzero / boolean indexing / unique are wrong on some stacks)
            xpu_compat.install()
        elif str(device).startswith("mps") and not os.environ.get(mps_env.VAR):
            import warnings
            warnings.warn(f"{mps_env.VAR} was not set before torch loaded: an op MPS lacks will raise (docs/platforms/APPLE_MPS.md)")
        leave_gpu_room(device)
        self.b, self.g = b, Grid(b, pitch, device)
        self._say_core_missing(device)
        g, r, dev = self.g, b.rules, device
        self.dev = dev
        # via necks (a rules file's via_necks, router/necks.py): cells where a via of another net would cut a bus pour
        # too thin. The kept vias count; the routed ones are checked after routing (_neck_repair)
        self.necks, self.neck_ban, self._neck_fixed = None, [], []
        self.oom, self.step_failures = False, []  # the search ran out of graphics memory; late steps that failed
        if (nk := (r.rules_file or {}).get("via_necks")):
            from .necks import ViaNecks
            self.necks = ViaNecks(b.path, nk)
            self._neck_fixed = [(x, y, d, net) for x, y, d, _, net, _ in b.kept_vias] + \
                [(*it.pts[0], it.width, it.net) for it in b.kept if it.kind == "via"]
            self._set_ban([])
        # kept copper (bmod.kept_joins): pads it joins form one group, connected once; its free ends and lone vias
        # are terminals, appended to g.pad_cells after the pads, so that new tracks join it there
        P = len(b.pads)
        self.where = [(p.x, p.y) for p in b.pads]  # each pad / terminal: its position
        self.group, item_group = list(range(P)), []
        if b.kept:
            self.group, item_group, terms = bmod.kept_joins(b)
            g.pad_cells = list(g.pad_cells)
            for x, y, lays, net, grp in terms:
                g.pad_cells.append(self._terminal_cells(x, y, lays, net))
                self.where.append((x, y))
                self.group.append(grp)
            self.terminal_net = [net for *_, net, _ in terms]
        else:
            self.terminal_net = []
        planed = self._kept_planes(item_group) if b.kept else set()  # groups that reach their plane through kept copper
        per = [[] for _ in b.nets]
        for pi, net in enumerate([p.net for p in b.pads] + self.terminal_net):
            k = g.net_id.get(net)
            if k is not None and len(g.pad_cells[pi]):
                per[k].append(pi)
        self.jobs = []
        self.no_job = []  # (net, pad) of a plane net with no connection at all: no place for its via (why.py)
        for k, pads in enumerate(per):
            if k in g.plane_mask:  # plane net: each SMD pad gets a short track to a via inside the plane
                fanned = set()  # (groups given a fan-out: one each)
                for q in sorted(pads, key=lambda q: q >= P):  # pads first, then kept copper islands
                    if q < P and b.pads[q].drill and len(b.pads[q].layers) == g.L:
                        continue  # a through-hole pad reaches the plane itself
                    if q < P and any(v[5] and v[4] == b.nets[k] and bool(g.plane_mask[k][g.cell(*v[:2])])
                                     and pad_dist(b.pads[q], np.float64(v[0]), np.float64(v[1])) <= 0 for v in b.kept_vias):
                        continue  # the design's own via in the pad already reaches it
                    if self.group[q] in planed or self.group[q] in fanned:
                        continue  # kept copper joins it to the plane, or to a pad that gets a fan-out
                    fanned.add(self.group[q])
                    j = self._fanout(k, q)
                    j = j if len(j["dst"]) else self._fanout(k, q, 6.0)
                    if len(j["dst"]):
                        self.jobs.append(j)
                    elif not any(self.group[x] != self.group[q] for x in pads):  # nowhere for a via, no other pad to join
                        self.no_job.append((k, q))
                    else:  # nowhere for a via: a track to the nearest pad of the net instead
                        self.jobs.append(self._pair(k, q, min((x for x in pads if self.group[x] != self.group[q]),
                                                              key=lambda x: math.dist(self.where[x], self.where[q]))))
                continue
            for a, c in _mst([self.where[q] for q in pads], [self.group[q] for q in pads]) if len(pads) > 1 else []:
                self.jobs.append(self._pair(k, pads[a], pads[c]))
        self.jobs = [j for j in self.jobs if j["pads"][0] != j["pads"][1] or j.get("via_end")]
        self.tht_np = g.tht.cpu().numpy()
        self.by_net: dict[int, list] = {}
        for j in self.jobs:
            self.by_net.setdefault(j["net"], []).append(j)
        p = g.pitch
        e = lambda R: (R + 0.01 + p * p / (4 * R)) / p  # noqa: E731  same margin as the pad raster (grid.py)
        self._e = e
        self._make_kernels((min(d for d, _ in g.vias), min(h for _, h in g.vias)))
        self.k_pad = max(int(k["via_via"].shape[-1]) for k in self.kern)
        # a wider netclass width where one is set; supply / ground nets with none: twice the track width, at least
        # 0.5 mm, at most 1 mm (no currents are known; the corpus designers run supplies 0.5-2 mm)
        plain = max(r.track_wanted, r.track)
        def wanted(n):
            if n in r.net_width:  # a user class's width: exactly that
                return r.net_width[n]
            if _power(n):
                return max(plain, min(max(POWER_WIDTH * r.track, 0.5), 1.0))
            return plain
        self.width = [wanted(n) for n in b.nets]
        # cells a required width adds on each side: the search may not go where they do not fit
        self.must = [math.ceil((w - r.track) / 2 / p - 1e-9) if (w := r.net_width.get(n, 0.0)) > r.track + 1e-9 else 0
                     for n in b.nets]
        self._zone: dict = {}  # net -> (H, W): beside its own pads, where it may narrow
        self.extra = [math.ceil((w - r.track) / 2 / p - 1e-9) if w > r.track else 0 for w in self.width]  # cells
        # pairs by name, and the pairs a rules file names (r.extra_pairs)
        named = _pairs(b.nets)
        self.pairs = named + [(a, c) for a, c in r.extra_pairs if {a, c} not in [set(x) for x in named]]
        self.follow = {g.net_id[n]: g.net_id[p] for p, n in self.pairs if p in g.net_id and n in g.net_id}  # N -> P
        # a class's pair gap wider than the clearance: net -> (partner, cells: the partner's path is kept that far,
        # before the `must` cells that _costs adds)
        self.gap: dict = {}
        for a, c in (x for n, m in self.follow.items() for x in ((n, m), (m, n))):
            want = r.pair_gap.get(b.nets[a], 0.0)
            if want > g.classes[g.net_cls[a]] + 1e-9:
                self.gap[a] = (c, ((self.width[a] + self.width[c]) / 2 + want) / p - self.must[a] - 1e-3)
        self._beside: dict = {}  # net -> (H, W): beside its pair's pads, where the gap cannot be held
        # kept tracks of a pair net: its partner follows them, as it follows routed copper (_partner_mask)
        paired = set(self.follow) | set(self.follow.values())
        self.kept_tracks: dict[int, list] = {}
        for it in b.kept:
            if it.kind == "track" and g.net_id.get(it.net) in paired:
                self.kept_tracks.setdefault(g.net_id[it.net], []).append(it)
        self._kept_near_c: dict = {}  # (net, kept partner) -> (L, H, W): _kept_near
        self.on_batch = None  # called with the size of each finished batch (first pass only: _run)
        self.locked: set = set()  # (ids of pair connections routed first and held: _pairs_first)
        self.partner = self.follow | {p: n for n, p in self.follow.items()}  # each net of a pair -> the other one
        self._lead: dict = {}  # (net -> the net it follows, during _couple)
        self._pair_layer: int | None = None  # (the followed net's main layer, during _follow)
        self._side = None  # (connection id, (h, w) mask: the band side it may use, during _follow with side)
        self._nv: dict = {}  # net -> (its paths, its vias, owner index): _net_vias
        self.sharing, self._nc = False, {}  # (_share_own is on; net -> (its paths, their cells, owner index): _net_cells)
        # only nets wider than plain ones shape the search; the user's plain width is applied afterwards, where it fits
        self.seek = [e if r.net_width.get(n) or m or _power(n) else 0 for e, n, m in zip(self.extra, b.nets, self.must)]
        # a wide track's footprint reaches (w - track) farther than a normal one's
        self.k_pad += 2 * max(0, math.ceil((max(self.width, default=0) - r.track) / p - 1e-9))
        # cells to grow others' footprints by, per class: they assume the smallest clearance (classes[0]). Where a net class
        # asks for less than Default, the other nets read a second map (occ_up), in which the footprints of the nets
        # with less are grown to `base` already: so Default's nets do not keep farther from each other
        self.low = [c < r.clearance - 1e-9 for c in g.classes]
        base = min((c for c, low in zip(g.classes, self.low) if not low), default=g.classes[0])
        self.grow = [math.ceil((c - (g.classes[0] if low else base)) / p - 1e-9) for c, low in zip(g.classes, self.low)]
        self.up = [math.ceil((base - c) / p - 1e-9) if low else 0 for c, low in zip(g.classes, self.low)]
        def holes(drill):  # same-net vias: closer than this breaks hole-to-hole
            hole = (drill + r.hole_to_hole + 0.01) / p
            n = int(math.ceil(hole))
            yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
            return np.stack(np.nonzero((xx * xx + yy * yy < hole * hole) & ((xx != 0) | (yy != 0))), 1) - n, hole * hole
        self.hole_off, self.hole_r2 = holes(r.via_drill)
        self.net_holes = {g.net_id[n]: holes(h) for n, (_, h) in r.net_via.items() if n in g.net_id}
        self.via_cost = VIA_COST * (r.via_d + r.clearance) / p  # a via costs like ~8 via-widths of track
        L, H, W = g.L, g.H, g.W
        self.hist = torch.zeros((L, H, W), device=dev)
        self._island_pads: set[int] = set()  # plane pads given a repair track (_repair_planes)
        self.occ_t = torch.zeros((L * H * W,), device=dev)
        self.occ_v = torch.zeros((H * W,), device=dev)
        self.occ_up = (torch.zeros_like(self.occ_t), torch.zeros_like(self.occ_v)) if any(self.low) and not all(self.low) else None
        self.foot: dict[int, tuple[torch.Tensor, torch.Tensor]] = {}
        self.apart = Apart(self) if r.apart else None
        self.prof = {"costs_s": 0.0, "search_s": 0.0, "foot_s": 0.0, "blocked_skips": 0}
        # guides (router/guides.py): nets routed first, nets held once routed, and where a net's tracks and vias
        # cost nothing extra
        self.g_first, self.g_held, self.g_track, self.g_via, self.pre = [], set(), {}, {}, set()
        if guides:
            self.g_first, self.g_held = guides_mod.first(guides, b.nets)
            gt, gv = guides_mod.masks(guides, g, b.pads, b.nets, b.copper)
            self.g_track = {k: torch.as_tensor(m, device=dev) for k, m in gt.items()}
            self.g_via = {k: torch.as_tensor(m, device=dev) for k, m in gv.items()}

    def _make_kernels(self, least: tuple[float, float]) -> None:
        """Footprint kernels per netclass clearance (grid.classes): where others may not put a centre. least: the smallest
        via (diameter, drill) of another net. _others grows a footprint for a net whose own via is larger."""
        self.via_small, self._wkern = least, {}
        self.kern = [self._kernel(cl, vd, vh) for cl, (vd, vh) in zip(self.g.classes, self.g.vias)]
        self.koff = [self._offsets_of(k) for k in self.kern]
        self.vgrow = [self._via_grow(d, h) for d, h in self.g.vias]  # cells to grow others' vias by, per class

    def _kernel(self, cl: float, vd: float, vh: float) -> dict:
        r, e, dev, (dmin, hmin) = self.b.rules, self._e, self.dev, self.via_small
        ct, cv, cvv = max(cl, r.pair("track", "track")), max(cl, r.pair("track", "via")), max(cl, r.pair("via", "via"))
        hole, low = vh / 2 + r.hole_clearance, hmin / 2 + r.hole_clearance  # hole clearance, if larger than copper's
        tv = _disk(e(max(vd / 2 + cv, hole) + r.track / 2), dev)
        vt = _disk(e(max(dmin / 2 + cv, low) + r.track / 2), dev)
        return {"track": _disk(e(r.track + ct), dev),                # other tracks near our tracks
                "neck": _disk(e(r.neck / 2 + r.track / 2 + ct), dev),  # ... near our narrow tracks
                "track_via": tv, "via_track": vt,                   # tracks near our vias, and back
                # vias near vias: copper, each hole to the other's copper (not the same for two sizes), and the holes
                "via_via": _disk(e(max(max(vd / 2 + cvv, hole) + dmin / 2, low + vd / 2, (vh + hmin) / 2 + r.hole_to_hole)), dev)}

    @staticmethod
    def _offsets_of(kernel: dict) -> dict:
        return {name: _offsets(K) for name, K in kernel.items()}

    def _via_grow(self, d: float, h: float) -> int:
        """How many cells larger a via (diameter, drill) is than the smallest one."""
        return math.ceil(max(d - self.via_small[0], h - self.via_small[1]) / 2 / self.g.pitch - 1e-9)

    def _small(self, j) -> bool:
        return self.small is not None and small_via.is_small(j)

    def _offs(self, j) -> dict:
        """The footprint offsets (koff) of connection j, with the size of its vias."""
        ci = int(self.g.net_cls[j["net"]])
        return self.small.koff[ci] if self._small(j) else self.koff[ci]

    def _via_size(self, j) -> tuple[float, float]:
        """(diameter, drill) of connection j's vias."""
        return self.small.sizes[int(self.g.net_cls[j["net"]])] if self._small(j) else self.b.rules.via(self.b.nets[j["net"]])

    def _via_cells(self, j) -> int:
        ci = int(self.g.net_cls[j["net"]])
        return self.small.vgrow[ci] if self._small(j) else self.vgrow[ci]

    def _terminal_cells(self, x: float, y: float, layers, net: str) -> np.ndarray:
        """The cells where a new track may join kept copper at (x, y): within a cell and a half of the point, on its
        layers, legal for the net in the narrow-track raster (as pad cells are)."""
        g, k = self.g, self.g.net_id.get(net)
        if k is None:
            return np.zeros((0, 3), np.int64)
        i, j = g.cell(x, y)
        out = []
        for l in (self.b.copper.index(n) for n in layers):
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    a, c = i + di, j + dj
                    if 0 <= a < g.H and 0 <= c < g.W and int(g.owner_n[g.net_cls[k], l, a, c]) == k:
                        out.append((l, a, c))
        return np.array(out, np.int64).reshape(-1, 3)

    def _kept_planes(self, item_group: list[int]) -> set:
        """Pad groups that kept copper joins to their net's plane: a through-hole pad in the group, or a kept via of
        the group inside the plane's outline."""
        b, g = self.b, self.g
        out = {self.group[q] for q, p in enumerate(b.pads)
               if g.net_id.get(p.net) in g.plane_mask and p.drill and len(p.layers) == g.L}
        for it, grp in zip(b.kept, item_group):
            k = g.net_id.get(it.net)
            if it.kind == "via" and grp >= 0 and k in g.plane_mask:
                i, j = g.cell(*it.pts[0])
                if 0 <= i < g.H and 0 <= j < g.W and bool(g.plane_mask[k][i, j]):
                    out.add(grp)
        return out

    def _pair(self, k: int, pa: int, pc: int) -> dict:
        """A 2-pin connection pad pa -> pad pc; window = their box + max(2 mm, 30 % of its span)."""
        g = self.g
        cells = np.concatenate([g.pad_cells[pa], g.pad_cells[pc]])
        span = max(np.ptp(cells[:, 1]), np.ptp(cells[:, 2]))
        m = int(max(2.0 / g.pitch, 0.3 * span))
        win = (max(0, cells[:, 1].min() - m), min(g.H, cells[:, 1].max() + m + 1),
               max(0, cells[:, 2].min() - m), min(g.W, cells[:, 2].max() + m + 1))
        return {"net": k, "src": g.pad_cells[pa], "dst": g.pad_cells[pc], "win": tuple(int(x) for x in win),
                "pads": (pa, pc), "path": None}

    def _grow(self, j, times: int = 2) -> bool:
        """Widen a connection's window by half its larger side + 2 mm each way (at most `times` times)."""
        if j.get("grown", 0) >= times:
            return False
        g, (i0, i1, j0, j1) = self.g, j["win"]
        m = max(i1 - i0, j1 - j0) // 2 + int(2.0 / g.pitch)
        j["win"], j["grown"] = (max(0, i0 - m), min(g.H, i1 + m), max(0, j0 - m), min(g.W, j1 + m)), j.get("grown", 0) + 1
        return True

    def _fanout(self, k: int, q: int, reach_mm: float = 2.5, area=None, level: int = 0) -> dict:
        """Pad q of plane net k -> a via inside the plane (or inside `area`, (H, W) bool) within reach_mm."""
        g = self.g
        src = g.pad_cells[q]
        m = int(reach_mm / g.pitch)
        i0, i1 = max(0, src[:, 1].min() - m), min(g.H, src[:, 1].max() + m + 1)
        j0, j1 = max(0, src[:, 2].min() - m), min(g.W, src[:, 2].max() + m + 1)
        l = int(src[0, 0])
        ci = g.net_cls[k]
        ot = g.owner_t[ci, l, i0:i1, j0:j1]
        free = (g.plane_mask[k] if area is None else area)[i0:i1, j0:j1] & ((ot == FREE) | (ot == k))
        while True:  # nowhere clear of the pads: a via near or in a pad rather than an unconnected one
            ov = g.owner_vs[level][ci, i0:i1, j0:j1]
            cand = free & ((ov == FREE) | (ov == k))
            if level in (2, 5) or cand.any():  # (3 to 5: the same steps with the smaller via, small_via.py)
                break
            level += 1
        for bus, per in self.neck_ban:  # (a fan-out's via is its last cell: no via cost decides it)
            if bus != k:
                cand = cand & ~per[ci][i0:i1, j0:j1]
        ii, jj = torch.nonzero(cand, as_tuple=True)
        dst = np.stack([np.full(len(ii), l), (ii + i0).cpu().numpy(), (jj + j0).cpu().numpy()], 1)
        return {"net": k, "src": src, "dst": dst, "win": (int(i0), int(i1), int(j0), int(j1)), "pads": (q, q),
                "path": None, "via_end": True, "via_level": level, "fan": (reach_mm, area)}

    def _loosen(self, j, top: int) -> bool:
        """The connection's next looser via raster (Grid.owner_vs), up to `top`. False: it has that already."""
        level = j.get("via_level", 0)
        if level >= top:
            return False
        j["via_level"] = level + 1
        if j.get("via_end"):  # a fan-out's candidate spots come from that raster too
            new = self._fanout(j["net"], j["pads"][0], *j["fan"], level=level + 1)
            j.update({x: new[x] for x in ("dst", "win", "via_level")})
        return True

    def _tighten(self, t0: float, budget_s: float) -> None:
        """A connection that had to loosen its via raster often has a way on a stricter one once all is routed:
        re-routed there, the old path kept if not. Pairs and connections something else ends on stay."""
        for j in self.jobs:
            k, P, level = j["net"], j["path"], j.get("via_level", 0)
            if _late(t0, budget_s):
                return
            if not level or P is None or not len(self._vias(j)) or k in self.follow or k in self.follow.values():
                continue
            mine = set(map(tuple, P[:, 1:].tolist()))
            if any(c in mine for o in self.by_net[k] if o is not j and o["path"] is not None
                   for c in map(tuple, o["path"][[0, -1], 1:].tolist())):
                continue
            old = {x: j[x] for x in ("dst", "win", "path", "via_level")}
            for new in range(level):
                if j.get("via_end"):
                    f = self._fanout(k, j["pads"][0], *j["fan"], level=new)
                    if f["via_level"] != new:
                        continue
                    j.update(dst=f["dst"], win=f["win"])
                j.update(path=None, via_level=new)
                self._refresh({k})
                self.route_batch([j], 0.0, hard=True)
                if j["path"] is not None:
                    break
            if j["path"] is None:
                j.update(old)
            self._refresh({k})

    def _vias(self, j) -> np.ndarray:
        """Via cells of a connection: layer changes outside our own THT pads, plus a plane fan-out's last cell."""
        p, g = j["path"], self.g
        if p is None or not len(p):
            return np.zeros((0, 3), int)
        c = j.get("_vias")
        if c is not None and c[0] is p:  # cached until the path changes
            return c[1]
        v = p[1:][p[1:, 0] != p[:-1, 0]] if len(p) > 1 else np.zeros((0, 3), int)
        if j.get("via_end"):
            v = np.concatenate([v, p[-1:]])
        if len(v):
            v = v[self.tht_np[v[:, 1], v[:, 2]] != j["net"]]
        j["_vias"] = (p, v)
        return v

    def _wide_ok(self, full, e: int):
        """Where a track e cells wider on each side still fits: full (L, h, w) eroded by e (beyond the window counts
        as not fitting)."""
        bad = F.pad((~full).float(), (e, e, e, e), value=1.0)
        return _box_max(bad, e, pad=False) <= 0

    def _escape(self, k: int) -> torch.Tensor:
        """(H, W) cells near net k's pads where it may be narrower than its required width: a track necks down as it
        enters a pad, within NECK_REACH (or one track width, when that is more)."""
        z = self._zone.get(k)
        if z is None:
            g, w = self.g, self.b.rules.net_width[self.b.nets[k]]
            z = torch.zeros((g.H, g.W), dtype=torch.bool, device=self.dev)
            for q, pad in enumerate(self.b.pads):
                if pad.net == self.b.nets[k] and len(g.pad_cells[q]):
                    c = torch.as_tensor(g.pad_cells[q], device=self.dev)
                    z[c[:, 1], c[:, 2]] = True
            z = self._zone[k] = widen(z, math.ceil(max(w, NECK_REACH) / g.pitch))
        return z

    def _levels(self, k: int, p: np.ndarray, wide=None) -> np.ndarray:
        """Per path cell: 0 only the neck width fits, 1 the normal width, 2 the net's own wider width (only where
        the widening pass found room: `wide`, a (path, mask) pair for this very path)."""
        return self._levels_t(k, p, torch.as_tensor(p, device=self.dev), wide).cpu().numpy()

    def _levels_t(self, k: int, p: np.ndarray, Pt: torch.Tensor, wide=None) -> torch.Tensor:
        """_levels on the GPU, for the path `p` already there as Pt."""
        o = self.g.owner_t[self.g.net_cls[k]]
        v = o[Pt[:, 0], Pt[:, 1], Pt[:, 2]]
        lev = ((v == FREE) | (v == k)).to(torch.int8)
        if self.must[k]:  # a required width: the search kept room for it everywhere but beside narrow pads
            lev = torch.where((lev == 1) & ~self._escape(k)[Pt[:, 1], Pt[:, 2]], 2, lev).to(torch.int8)
        if wide is not None and wide[0] is p:
            lev = torch.where((lev == 1) & torch.as_tensor(wide[1], device=self.dev), 2, lev).to(torch.int8)
        return lev

    def _foot_mask(self, k: int, win) -> torch.Tensor:
        """Net k's track footprint as a (L, h, w) mask of the window."""
        g, (i0, i1, j0, j1) = self.g, win
        f = self.foot[k][0]
        fl, fr = f // (g.H * g.W), f % (g.H * g.W)
        fi, fj = fr // g.W - i0, fr % g.W - j0
        q = (fi >= 0) & (fi < i1 - i0) & (fj >= 0) & (fj < j1 - j0)
        m = torch.zeros((g.L, i1 - i0, j1 - j0), device=self.dev)
        m[fl[q], fi[q], fj[q]] = 1.0
        return m

    def _near_partner(self, k: int, win) -> torch.Tensor:
        """(L, h, w): cells nearer the partner's path than net k's pair gap allows."""
        g, (i0, i1, j0, j1), (partner, R) = self.g, win, self.gap[k]
        K = _disk(R, self.dev)
        n = K.shape[-1] // 2  # (partner cells up to n outside the window still reach into it)
        m = torch.zeros((g.L, i1 - i0 + 2 * n, j1 - j0 + 2 * n), device=self.dev)
        for j in self.by_net.get(partner, []):
            if (P := j["path"]) is not None:
                P = P[(P[:, 1] >= i0 - n) & (P[:, 1] < i1 + n) & (P[:, 2] >= j0 - n) & (P[:, 2] < j1 + n)]
                m[P[:, 0], P[:, 1] - i0 + n, P[:, 2] - j0 + n] = 1.0
        return F.conv2d(m[:, None], K)[:, 0] > 0.5

    def _held(self, k: int, other: int, win, foot: torch.Tensor) -> torch.Tensor:
        """Where net k may not go beside `other`: its footprint mask, or the pair gap where k's class asks for one."""
        if self.gap.get(k, (None,))[0] != other:
            return foot
        m = self.must[k]
        return _box_max(self._near_partner(k, win).float(), m)

    def _kept_near(self, k: int, pk: int) -> torch.Tensor:
        """(L, H, W): cells where net k's track centre is nearer to the kept tracks of its partner pk than the pair's
        gap (or the clearance, if larger) allows. The band just outside is where k runs beside the kept half."""
        key = (k, pk)
        if key not in self._kept_near_c:
            g, r, b = self.g, self.b.rules, self.b
            c = max(g.classes[g.net_cls[k]], r.clr(b.nets[pk]), r.pair("track", "track"), r.pair_gap.get(b.nets[k], 0.0))
            m = np.zeros((g.L, g.H, g.W), bool)
            for it in self.kept_tracks.get(pk, []):
                R = c + it.width / 2 + r.track / 2
                R += gridmod.margin(g.pitch, R)
                sl, d = g._line(it.pts, R)
                if sl is not None:
                    for name in it.layers:
                        m[b.copper.index(name)][sl] |= d < R
            t = torch.as_tensor(m, device=self.dev).float()
            if self.must[k]:  # a required width: its centre keeps the added cells farther out
                t = _box_max(t, self.must[k])
            self._kept_near_c[key] = t
        return self._kept_near_c[key]

    def _has_copper(self, k: int) -> bool:
        """Net k has routed or kept tracks for its pair partner to follow."""
        return k in self.foot or k in self.kept_tracks

    def _partner_mask(self, k: int, pk: int, win) -> torch.Tensor:
        """(L, h, w): where net k may not go beside its partner pk, from pk's routed tracks (_held) and its kept
        tracks (_kept_near). The band just outside this mask is where k follows pk."""
        i0, i1, j0, j1 = win
        fm = self._held(k, pk, win, self._foot_mask(pk, win)) if pk in self.foot else None
        if pk in self.kept_tracks:
            km = self._kept_near(k, pk)[:, i0:i1, j0:j1]
            fm = km if fm is None else torch.maximum(fm, km)
        return fm

    def _partner_wide(self, k: int, win) -> torch.Tensor | None:
        """(L, h, w): the footprint of the pair partner's tracks where they have their class width, and where nothing
        else of the partner reaches. _wide_kernels made it for a neighbour of the same width, so net k's own width is
        in it. None: no such partner, or it is narrower than net k."""
        pk = self.partner.get(k)
        if pk is None or pk not in self.foot or not self.must[pk] or self.width[pk] < self.width[k] - 1e-9:
            return None
        g, (i0, i1, j0, j1), O = self.g, win, self.koff[self.g.net_cls[pk]]
        wide, rest = (torch.zeros((g.L, i1 - i0, j1 - j0), device=self.dev) for _ in range(2))

        def mark(m, cells, off, every=False):  # the cells + offsets on each cell's layer, or on every layer
            ij = (cells[:, None, 1:] + off[None]).reshape(-1, 2) - torch.tensor([i0, j0], device=self.dev)
            l = cells[:, 0].repeat_interleave(len(off))
            ok = (ij[:, 0] >= 0) & (ij[:, 0] < i1 - i0) & (ij[:, 1] >= 0) & (ij[:, 1] < j1 - j0)
            m[slice(None) if every else l[ok], ij[ok, 0], ij[ok, 1]] = 1.0
        for j in self.by_net[pk]:
            if (P := j["path"]) is None:
                continue
            Pt = torch.as_tensor(P, device=self.dev)
            lv = self._levels_t(pk, P, Pt, j.get("wide"))
            mark(wide, Pt[lv == 2], self._wide_kernels(int(g.net_cls[pk]), self.width[pk])[0])
            mark(rest, Pt[lv < 2], O["track"])
            mark(rest, torch.as_tensor(self._vias(j), device=self.dev).reshape(-1, 3), self._offs(j)["track_via"], every=True)
        return wide * (rest == 0)

    def _pair_pads(self, k: int) -> torch.Tensor:
        """(H, W) cells near the pads of net k and its partner: the pair breaks out there, closer than its gap."""
        z = self._beside.get(k)
        if z is None:
            g, partner = self.g, self.gap[k][0]
            z = torch.zeros((g.H, g.W), device=self.dev)
            for q, pad in enumerate(self.b.pads):
                if pad.net in (self.b.nets[k], self.b.nets[partner]) and len(g.pad_cells[q]):
                    c = torch.as_tensor(g.pad_cells[q], device=self.dev)
                    z[c[:, 1], c[:, 2]] = 1.0
            n = math.ceil((self.width[k] + self.b.rules.pair_gap[self.b.nets[k]]) / g.pitch)
            z = self._beside[k] = _box_max(z[None], n)[0] > 0
        return z

    def _occ(self, k: int) -> tuple[torch.Tensor, torch.Tensor]:
        """The footprint counts that net k reads, flat: (tracks, vias). See self.grow."""
        return (self.occ_t, self.occ_v) if self.occ_up is None or self.low[self.g.net_cls[k]] else self.occ_up

    def _grown(self, f: tuple, d: int) -> tuple:
        """A footprint (as in self.foot) grown by d cells on each side."""
        g, n = self.g, torch.arange(-d, d + 1, device=self.dev)
        out = []
        for idx in f:
            l, i, j = idx // (g.H * g.W), idx % (g.H * g.W) // g.W, idx % g.W
            for a in (0, 1):  # (a box: first the rows, then the columns)
                i, j = ((i[:, None] + n).reshape(-1), j.repeat_interleave(len(n))) if a == 0 else \
                    (i.repeat_interleave(len(n)), (j[:, None] + n).reshape(-1))
                l = l.repeat_interleave(len(n))
                ok = (i >= 0) & (i < g.H) & (j >= 0) & (j < g.W)
                flat = torch.unique((l[ok] * g.H + i[ok]) * g.W + j[ok])
                l, i, j = flat // (g.H * g.W), flat % (g.H * g.W) // g.W, flat % g.W
            out.append(flat)
        return tuple(out)

    def _others(self, k: int, win, own_grow: int | None = None) -> tuple[torch.Tensor, torch.Tensor]:
        """How many other nets' footprints cover each window cell, for net k: (tracks (L, h, w), vias (h, w)). Its own
        footprint is taken out; theirs are grown where k's netclass clearance is larger than they assume, and for its via
        (own_grow: _via_cells of a connection, None: the class's)."""
        g, (i0, i1, j0, j1) = self.g, win
        occ_t, occ_v = self._occ(k)
        t = occ_t.view(g.L, g.H, g.W)[:, i0:i1, j0:j1].clone()
        v = occ_v.view(g.H, g.W)[i0:i1, j0:j1].clone()
        f = self.foot.get(k)
        if f is not None:
            for idx, tgt in ((f[0], t), (f[1], v)):
                ii, jj = idx % (g.H * g.W) // g.W - i0, idx % g.W - j0
                m = (ii >= 0) & (ii < i1 - i0) & (jj >= 0) & (jj < j1 - j0)
                at = (idx[m] // (g.H * g.W),) if tgt is t else ()
                tgt[(*at, ii[m], jj[m])] -= 1
        d = self.grow[g.net_cls[k]]
        if d > 0:
            t = _box_max(t, d)
        if dv := d + (self.vgrow[g.net_cls[k]] if own_grow is None else own_grow):
            v = _box_max(v[None], dv)[0]
        partner = self.gap.get(k, (None,))[0]
        if partner is not None:  # its pair's class gap: the partner keeps farther than another net
            t = t + (self._near_partner(k, win) & ~self._pair_pads(k)[i0:i1, j0:j1]).float()
        if self.apart is not None and k in self.apart.of:
            far_t, far_v = self.apart.window(k, win)
            t, v = t + far_t, v + far_v
        return t, v

    def _room(self, k: int, win) -> torch.Tensor:
        """Cells (L, h, w) of the window where net k's wide track fits among the tracks as routed: the normal track
        fits (pads: owner_t, others: their footprints) on every cell within extra[k], half the width it adds. A wide
        neighbour's footprint already counts its own width, so that is legal too."""
        g, (i0, i1, j0, j1) = self.g, win
        o = g.owner_t[g.net_cls[k], :, i0:i1, j0:j1]
        return self._wide_ok(((o == FREE) | (o == k)) & (self._others(k, win)[0] <= 0), self.extra[k])

    def _fatten(self, t0: float, budget_s: float) -> int:
        """Supply / wide-class connections with narrow stretches re-route between the same ends around the finished
        tracks, preferring room for their width; kept when wider, at most FAT_COST longer and with no more vias.
        Connections something else ends on stay. Returns how many changed."""
        n = 0
        for k in sorted((k for k, e in enumerate(self.seek) if e), key=lambda k: (-self.width[k], k)):
            if k in self.follow or k in self.follow.values():
                continue
            for j in self.by_net.get(k, []):
                P = j["path"]
                if _late(t0, budget_s):
                    return n
                if P is None or len(P) < 3:
                    continue
                ends = {tuple(o["path"][i].tolist()) for o in self.by_net[k] if o is not j and o["path"] is not None for i in (0, -1)}
                if ends & set(map(tuple, P[1:-1].tolist())):
                    continue
                room = self._room(k, j["win"])
                i0, j0 = j["win"][0], j["win"][2]
                narrow = lambda p: int((~room[p[:, 0], p[:, 1] - i0, p[:, 2] - j0]).sum())  # noqa: E731
                was, cost, vias = narrow(P), self._cost(P, j), len(self._vias(j))
                if not was:
                    continue
                old = {x: j[x] for x in ("src", "dst", "path")}
                j.update(src=P[:1], dst=P[-1:], path=None, fat=room)
                self._refresh({k})
                self.route_batch([j], 0.0, hard=True)
                del j["fat"]
                p = j["path"]
                if p is not None and narrow(p) < was and self._cost(p, j) <= FAT_COST * cost and len(self._vias(j)) <= vias:
                    j.update(src=old["src"], dst=old["dst"])
                    n += 1
                else:
                    j.update(old)
                self._refresh({k})
        return n

    def _pull(self, t0: float, budget_s: float) -> int:
        """Jogs pulled straight: a stretch of one layer with two or more bends becomes one 45-degree bend where that
        is clear of everything, no narrower anywhere, between the same points. Branch points and vias stay. A cell
        path is never longer for it (octilinear is the shortest). Returns the bends removed."""
        g, gone = self.g, 0
        for k, jobs in self.by_net.items():
            if k in self.follow or k in self.follow.values():
                continue
            ci = g.net_cls[k]
            for j in jobs:
                P = j["path"]
                if _late(t0, budget_s):
                    return gone
                if P is None or len(P) < 4:
                    continue
                i0, i1, j0, j1 = j["win"]
                others = self._others(k, j["win"])[0]
                mine = lambda o: (o[ci, :, i0:i1, j0:j1] == FREE) | (o[ci, :, i0:i1, j0:j1] == k)  # noqa: E731
                lv = torch.where(mine(g.owner_n), 0, -1)  # per cell: -1 blocked, 0 neck, 1 normal, 2 the wide width
                lv = torch.where(mine(g.owner_t), 1, lv)
                if self.extra[k]:
                    lv = torch.where(self._room(k, j["win"]), 2, lv)
                if m := self.must[k]:  # a required width is written outside the zone: only where it fits, as in _costs
                    fits = self._wide_ok(mine(g.owner_t), m) & (_box_max(others, m) <= 0)
                    lv = torch.where(self._escape(k)[i0:i1, j0:j1], lv, torch.where(fits, 2, -1))
                lv = torch.where(others > 0, -1, lv).cpu().numpy()
                hold = {tuple(o["path"][i].tolist()) for o in jobs if o is not j and o["path"] is not None for i in (0, -1)}
                met = hold | {c for o in jobs if o is not j and o["path"] is not None for c in map(tuple, o["path"].tolist())}
                step = np.diff(P, axis=0)
                turn = [0] + [t for t in range(1, len(P) - 1) if (step[t] != step[t - 1]).any() or tuple(P[t].tolist()) in hold]
                turn.append(len(P) - 1)
                fixed = {t for t in turn if t in (0, len(P) - 1) or tuple(P[t].tolist()) in hold or step[t - 1][0] or step[t][0]}
                out, a = [P[:1]], 0
                while a < len(turn) - 1:
                    b, new = a + 1, None
                    stop = next(n for n in range(a + 1, len(turn)) if turn[n] in fixed)
                    for n in range(stop, a + 2, -1):  # (the farthest first; at least two bends between)
                        keep = tuple(tuple(P[t].tolist()) in met for t in (turn[a], turn[n]))
                        new = _octile_clear(P[turn[a]:turn[n] + 1], lv, i0, j0, keep)
                        if new is not None:
                            b, gone = n, gone + (n - a - 2)
                            break
                    out.append(new[1:] if new is not None else P[turn[a] + 1:turn[b] + 1])
                    a = b
                path = np.concatenate(out)
                if len(path) != len(P) or (path != P).any():
                    j["path"] = path
                    self._refresh({k})
        return gone

    def _widen(self) -> int:
        """Nets with a wider width (a netclass, or supplies) route at the normal width; here they widen wherever
        the wide track fits (_room). Net by net, footprints refreshed in between, so two wide nets see each other.
        Then a net with a required width gets the widest track that fits where its whole width does not (_steps: beside
        pads), so that a neck takes no other net's whole width. Returns cells."""
        g, n, L = self.g, 0, self.g.L
        order = sorted({j["net"] for j in self.jobs if self.extra[j["net"]]}, key=lambda k: (-self.width[k], k))  # widest first
        for k, necks in [(k, False) for k in order] + [(k, True) for k in order if self.must[k]]:
            m = self.extra[k] + self.grow[g.net_cls[k]] + 1
            for j in self.by_net.get(k, []):
                P = j["path"]
                if P is None or not len(P):
                    continue
                i0, i1 = max(0, int(P[:, 1].min()) - m), min(g.H, int(P[:, 1].max()) + m + 1)
                j0, j1 = max(0, int(P[:, 2].min()) - m), min(g.W, int(P[:, 2].max()) + m + 1)
                if necks:
                    j["step"] = (P, self._steps(k, P, (i0, i1, j0, j1)))
                    j.pop("_foot", None)
                    n += int((j["step"][1] > 0).sum())
                    continue
                ok = self._room(k, (i0, i1, j0, j1))
                mask = ok[torch.as_tensor(P[:, 0]), torch.as_tensor(P[:, 1] - i0), torch.as_tensor(P[:, 2] - j0)].cpu().numpy()
                j["wide"] = (P, mask)
                j.pop("_foot", None)  # same path object, wider footprint
                n += int(mask.sum())
            self._refresh({k})
        return n


    def _steps(self, k: int, P: np.ndarray, win) -> np.ndarray:
        """Per path cell of net k: how many cells wider on each side than the normal track fits there, short of the
        net's whole width (_room with smaller widths). The widths grow by NECK_STEP, so that a neck has few pieces."""
        g, r, (i0, i1, j0, j1) = self.g, self.b.rules, win
        o = g.owner_t[g.net_cls[k], :, i0:i1, j0:j1]
        room = ((o == FREE) | (o == k)) & (self._others(k, win)[0] <= 0)
        at = torch.as_tensor(P[:, 0]), torch.as_tensor(P[:, 1] - i0), torch.as_tensor(P[:, 2] - j0)
        out, w = np.zeros(len(P), np.int64), r.track * NECK_STEP
        while (e := int((w - r.track) / 2 / g.pitch + 1e-9)) < self.extra[k]:
            if e:
                fits = self._wide_ok(room, e)[at].cpu().numpy()
                if not fits.any():
                    break
                out[fits] = e
            w *= NECK_STEP
        return out

    def _wide_kernels(self, ci: int, w: float):
        """Footprint offsets for a track of width w (wider than normal): tracks, then vias, of other nets."""
        if (ci, w) not in self._wkern:
            r, cl = self.b.rules, self.g.classes[ci]
            ct, cv = max(cl, r.pair("track", "track")), max(cl, r.pair("track", "via"))
            self._wkern[(ci, w)] = (_offsets(_disk(self._e(w + ct), self.dev)),  # w/2 + max(w, others' normal track)/2 + ct
                                    _offsets(_disk(self._e(max(self.via_small[0] / 2 + cv, self.via_small[1] / 2 + r.hole_clearance) + w / 2),
                                                 self.dev)))
        return self._wkern[(ci, w)]

    # --- footprints (where other nets may not put a track / via centre)
    def _net_foot(self, k: int):
        """Union of the net's connection footprints: (track cells flat in (L, H, W), via cells flat in (H, W))."""
        fs = [self._job_foot(j) for j in self.by_net.get(k, []) if j["path"] is not None]
        if not fs:
            return None
        if len(fs) == 1:  # (already unique and sorted)
            return fs[0]
        return torch.unique(torch.cat([f[0] for f in fs])), torch.unique(torch.cat([f[1] for f in fs]))

    def _job_foot(self, j):
        """One connection's footprint, cached until its path changes: every path / via cell plus the kernel's
        offsets (sparse: a long path's box is mostly empty, so no dense convolution over it)."""
        c = j.get("_foot")
        if c is not None and c[0] is j["path"]:
            return c[1]
        g, k, P = self.g, j["net"], j["path"]
        O, HW = self._offs(j), g.H * g.W
        Pt = torch.as_tensor(P, device=self.dev)
        lv = self._levels_t(k, P, Pt, j.get("wide"))
        Vt = torch.as_tensor(self._vias(j), device=self.dev).reshape(-1, 3)

        def dil(cells, off, layers):  # flat cells of cells + offsets: on each cell's layer, every layer, or (H, W)
            ij = (cells[:, None, 1:] + off[None]).reshape(-1, 2)
            ok = (ij[:, 0] >= 0) & (ij[:, 0] < g.H) & (ij[:, 1] >= 0) & (ij[:, 1] < g.W)
            flat = ij[:, 0] * g.W + ij[:, 1]
            if layers == "own":
                return (cells[:, 0].repeat_interleave(len(off)) * HW + flat)[ok]
            if layers == "all":
                return (torch.arange(g.L, device=self.dev)[:, None] * HW + flat[ok][None]).reshape(-1)
            return flat[ok]
        ft = [dil(Pt[lv == 0], O["neck"], "own"), dil(Pt[lv == 1], O["track"], "own"), dil(Vt, O["track_via"], "all")]
        fv = [dil(Pt[lv <= 1], O["via_track"], None), dil(Vt, O["via_via"], None)]
        if self.extra[k]:
            kw, kwv = self._wide_kernels(int(g.net_cls[k]), self.width[k])
            ft.append(dil(Pt[lv == 2], kw, "own"))
            fv.append(dil(Pt[lv == 2], kwv, None))
        if j.get("step") is not None and j["step"][0] is P:  # (_widen: necks as wide as they fit)
            step = torch.as_tensor(j["step"][1], device=self.dev)
            for e in sorted(set(j["step"][1].tolist()) - {0}):
                kw, kwv = self._wide_kernels(int(g.net_cls[k]), self.b.rules.track + 2 * e * g.pitch)
                ft.append(dil(Pt[(lv == 1) & (step == e)], kw, "own"))
                fv.append(dil(Pt[(lv == 1) & (step == e)], kwv, None))
        it_, iv = torch.unique(torch.cat(ft)), torch.unique(torch.cat(fv))
        j["_foot"] = (P, (it_, iv))
        return it_, iv

    def _refresh(self, nets):
        t0 = time.monotonic()
        self._refresh_nets(nets)
        self.prof["foot_s"] += time.monotonic() - t0

    def _prefetch_foot(self, jobs) -> None:
        """Footprints of many connections at once (the same cells as _job_foot): per group of connections with the
        same kernels, one dilation and one sort over (connection, cell) keys, instead of a few small operations and
        host syncs per connection. Fills each connection's cache."""
        g = self.g
        todo = [j for j in jobs if j["path"] is not None and not (j.get("_foot") is not None and j["_foot"][0] is j["path"])
                and not self.must[j["net"]] and not self._small(j)]  # (_job_foot knows required widths and smaller vias)
        if len(todo) < 2:
            return
        HW, NT = g.H * g.W, g.L * g.H * g.W
        groups: dict = {}
        for j in todo:
            k = j["net"]
            groups.setdefault((int(g.net_cls[k]), self.width[k] if self.extra[k] else None), []).append(j)
        for (ci, width), js in groups.items():
            m = max(len(o) for o in self.koff[ci].values()) * (g.L if width is None else 2 * g.L)
            chunk, cells = [], 0
            for j in js:  # (bounded memory: about 8M (connection, cell) keys per chunk)
                chunk.append(j)
                cells += len(j["path"]) + len(self._vias(j)) * g.L
                if cells * m > 8_000_000:
                    self._foot_group(chunk, ci, width, HW, NT)
                    chunk, cells = [], 0
            if chunk:
                self._foot_group(chunk, ci, width, HW, NT)

    def _foot_group(self, js, ci, width, HW, NT) -> None:
        g, dev, O = self.g, self.dev, self.koff[ci]
        n = torch.as_tensor([len(j["path"]) for j in js], device=dev)
        jid = torch.repeat_interleave(torch.arange(len(js), device=dev), n)
        Pt = torch.as_tensor(np.concatenate([j["path"] for j in js]), device=dev)
        v = g.owner_t[ci][Pt[:, 0], Pt[:, 1], Pt[:, 2]]
        net = torch.as_tensor([j["net"] for j in js], device=dev)[jid]
        lv = ((v == FREE) | (v == net)).to(torch.int8)
        wide = [j["wide"][1] if j.get("wide") is not None and j["wide"][0] is j["path"] else np.zeros(len(j["path"]), bool) for j in js]
        lv = torch.where((lv == 1) & torch.as_tensor(np.concatenate(wide), device=dev), 2, lv)
        V = [self._vias(j) for j in js]
        Vt = torch.as_tensor(np.concatenate(V).reshape(-1, 3), device=dev)
        vid = torch.repeat_interleave(torch.arange(len(js), device=dev), torch.as_tensor([len(x) for x in V], device=dev))

        def dil(cells, cid, off, layers):  # keys (connection, cell) of cells + offsets, as in _job_foot
            m = len(off)
            ij = (cells[:, None, 1:] + off[None]).reshape(-1, 2)
            ok = (ij[:, 0] >= 0) & (ij[:, 0] < g.H) & (ij[:, 1] >= 0) & (ij[:, 1] < g.W)
            flat = ij[:, 0] * g.W + ij[:, 1]
            c = cid.repeat_interleave(m)
            if layers == "own":
                return (c * NT + cells[:, 0].repeat_interleave(m) * HW + flat)[ok]
            if layers == "all":
                return (c[ok][None] * NT + torch.arange(g.L, device=dev)[:, None] * HW + flat[ok][None]).reshape(-1)
            return (c * HW + flat)[ok]
        ft = [dil(Pt[lv == 0], jid[lv == 0], O["neck"], "own"), dil(Pt[lv == 1], jid[lv == 1], O["track"], "own"),
              dil(Vt, vid, O["track_via"], "all")]
        fv = [dil(Pt[lv <= 1], jid[lv <= 1], O["via_track"], None), dil(Vt, vid, O["via_via"], None)]
        if width is not None:
            kw, kwv = self._wide_kernels(ci, width)
            ft.append(dil(Pt[lv == 2], jid[lv == 2], kw, "own"))
            fv.append(dil(Pt[lv == 2], jid[lv == 2], kwv, None))
        out = []
        for keys, N in ((torch.unique(torch.cat(ft)), NT), (torch.unique(torch.cat(fv)), HW)):
            sizes = torch.bincount(keys // N, minlength=len(js)).tolist()
            out.append(torch.split(keys % N, sizes))
        for j, a, b in zip(js, *out):
            j["_foot"] = (j["path"], (a, b))

    def _refresh_nets(self, nets):
        self._prefetch_foot([j for k in nets for j in self.by_net.get(k, [])])
        for k in nets:
            old = self.foot.pop(k, None)
            if old is not None:
                self._count(k, old, -1.0)
            f = self._net_foot(k)
            if f is not None:
                self.foot[k] = f
                self._count(k, f, 1.0)
            if self.apart is not None:
                self.apart.refresh(k)

    def _count(self, k: int, f: tuple, sign: float) -> None:
        """Add net k's footprint f to the counts (sign 1), or take it out (-1)."""
        maps = [((self.occ_t, self.occ_v), f)]
        if self.occ_up is not None:
            d = self.up[self.g.net_cls[k]]
            maps.append((self.occ_up, self._grown(f, d) if d else f))
        for occ, cells in maps:
            for o, c in zip(occ, cells):
                o.index_add_(0, c, torch.full_like(c, sign, dtype=torch.float))

    # --- one batch of searches
    def _costs(self, jobs, pres: float, hard: bool, couple: bool = False, like=None):
        g, B, L = self.g, len(jobs), self.g.L
        like = like or jobs  # (the batch these jobs came from: its window size, and the same choice of cost path)
        Hb = max(j["win"][1] - j["win"][0] for j in like)
        Wb = max(j["win"][3] - j["win"][2] for j in like)
        C = torch.full((B, L, Hb, Wb), INF, device=self.dev)
        CV = torch.full((B, Hb, Wb), INF, device=self.dev)
        pc = _core.load() if str(self.g.device).startswith("cuda") and os.environ.get("COPPERWAY_CORE", "1") != "0" else None
        # shortcut: the core's kernel has no pair gap; port it to kernels.cu if pair batches get slow
        if any(j["net"] in self.gap or j["net"] in self.g_track or j["net"] in self.g_via for j in like):
            pc = None  # (nor guides)
        if self.apart is not None and any(j["net"] in self.apart.of for j in like):
            pc = None  # (nor a clearance between two groups of nets)
        if couple and any(self.must[j["net"]] and j["net"] in self.partner for j in like):
            pc = None  # (nor a partner at the pair's own distance: _partner_wide)
        if pc is not None and not (couple and any(self._has_copper(self._lead.get(j["net"], -1)) for j in like)) \
                and not any(j.get("via_level") or j.get("fat") is not None for j in like):  # (the core knows neither)
            return self._costs_core(pc, jobs, C, CV, pres, hard)  # (the pair band stays here: _couple only)
        for b, j in enumerate(jobs):
            i0, i1, j0, j1 = j["win"]
            h, w, k = i1 - i0, j1 - j0, j["net"]
            ci = g.net_cls[k]
            ot, on = g.owner_t[ci, :, i0:i1, j0:j1], g.owner_n[ci, :, i0:i1, j0:j1]
            ov = g.owner_vs[j.get("via_level", 0)][ci, i0:i1, j0:j1]
            others_t, others_v = self._others(k, j["win"], self._via_cells(j))
            full = (ot == FREE) | (ot == k)
            ok_t = (on == FREE) | (on == k)  # a superset of full: the narrow track fits wherever the full one does
            ok_v = (ov == FREE) | (ov == k)
            if self.must[k]:  # the class width is a limit, not a preference
                zone = self._escape(k)[i0:i1, j0:j1]
                m = self.must[k]
                fits = self._wide_ok(full, m) | zone
                ok_t &= fits
                ok_v &= fits.all(0)  # the wide track ending at a via fits too
                wide = self._partner_wide(k, j["win"]) if couple else None
                if wide is None:
                    others_t = torch.where(zone, others_t, _box_max(others_t, m))
                else:  # (this footprint counts net k's width already: widened again, no pair could meet its gap)
                    others_t = torch.where(zone, others_t, _box_max(others_t - wide, m) + wide)
            if hard:
                ok_t &= others_t <= 0
                ok_v &= others_v <= 0
            fac = torch.where(full, 1.0, 2.0)  # necked: x2
            if j.get("fat") is not None:  # (_fatten: room among the tracks as routed, worth a longer way)
                fac = torch.where(j["fat"], 1.0, torch.where(full, 3.0, 4.0))
            elif self.seek[k]:  # a wider net: its own width x1, the normal width x1.5, the neck x2
                fac = torch.where(self._wide_ok(full, self.seek[k]), 1.0, torch.where(full, 1.5, 2.0))
            ct = (1 + self.hist[:, i0:i1, j0:j1]) * (1 + pres * others_t.clamp(min=0)) * fac * g.layer_cost[:, None, None]
            pk = self._lead.get(k) if couple else None
            if pk is not None and self._has_copper(pk):  # a pair's second net: cheaper right beside its partner's tracks
                fm = self._partner_mask(k, pk, j["win"])  # (routed or kept; beside the gap, not beside the clearance)
                band = (F.max_pool2d(fm[None], 2 * PAIR_BAND + 1, 1, PAIR_BAND)[0] > 0) & (fm == 0)
                if self._side is not None and self._side[0] == id(j):  # (_follow with side)
                    if self._side[1] is not None:
                        band &= self._side[1]  # only on the side of the partner where this net ran
                    band &= full  # (no bonus where only the neck fits: it would cancel the neck's cost)
                    # the cell right beside the partner is cheaper than the ones farther out: the gap, not 1.5 gaps
                    inner = (F.max_pool2d(fm[None], 3, 1, 1)[0] > 0) & band
                    ct = torch.where(inner, ct * PAIR_BONUS, torch.where(band, ct * (1 + PAIR_BONUS) / 2, ct))
                else:
                    ct = torch.where(band, ct * PAIR_BONUS, ct)
                if self._pair_layer is not None:  # off the partner's main layer: dearer (_follow)
                    off = torch.arange(g.L, device=self.dev) != self._pair_layer
                    ct = torch.where(off[:, None, None], ct * PAIR_LAYER, ct)
            if (gm := self.g_track.get(k)) is not None:  # guides: off the corridors, dearer
                ct = torch.where(gm[:, i0:i1, j0:j1], ct, ct * GUIDE_COST)
            cv = self.via_cost * (1 + pres * others_v.clamp(min=0))
            if (gm := self.g_via.get(k)) is not None:  # guides: a via outside the via regions, dearer
                cv = torch.where(gm[i0:i1, j0:j1], cv, cv * GUIDE_COST)
            C[b, :, :h, :w] = torch.where(ok_t, ct, INF)
            # own THT pad: ~free, where a track may sit on every layer (the search does not check the layer a via lands
            # on: elsewhere the via's own legality covers it; pico-ice: a GND via here left B.Cu beside /ICE_3)
            tht = (g.tht[i0:i1, j0:j1] == k) & ok_t.all(0)
            CV[b, :h, :w] = torch.where(tht, 0.5, torch.where(ok_v, cv, INF))
            near = self._same_net_holes(j)
            if near is not None:  # beside another connection's via of our net (the same cell is a shared via: fine)
                CV[b, near[:, 0], near[:, 1]] = INF
        self._share_own(jobs, C, CV)
        self._ban_vias(jobs, CV)
        return C, CV

    def _share_own(self, jobs, C, CV) -> None:
        """Nets with three or more pads: a track cell or a via of another connection of the same net costs x OWN_COST, so that a
        connection runs along its net's copper and the net takes less room. Each path still goes from pad to pad: a shared cell is
        in the paths of both connections, so ripping one leaves the other whole. A cell where the copper conflicts with another
        net keeps its price: else two connections hold each other there. Pairs and plane nets do not share: a pair keeps its two
        tracks side by side, and each pad of a plane net keeps its own via."""
        if not self.sharing:
            return
        g, cells, vias = self.g, [], []
        for b, j in enumerate(jobs):
            k = j["net"]
            if k in self.partner or k in g.plane_mask or len(self.by_net.get(k, ())) < 2:
                continue
            i0, i1, j0, j1 = j["win"]
            me = next((n for n, o in enumerate(self.by_net[k]) if o is j), -1)
            for (P, own), out in ((self._net_cells(k), cells), (self._net_vias(k), vias)):
                P = P[(own != me) & (P[:, 1] >= i0) & (P[:, 1] < i1) & (P[:, 2] >= j0) & (P[:, 2] < j1)]
                out.append(np.column_stack([np.full(len(P), b), P, P[:, 1] - i0, P[:, 2] - j0]))
        if not cells:
            return
        # (the same cell twice is harmless: both writes have the same value)
        b, l, i, c, wi, wc = torch.as_tensor(np.concatenate(cells), device=self.dev).long().T
        f = torch.where(self.occ_t[(l * g.H + i) * g.W + c] < 2, OWN_COST, 1.0)  # (1: only our own footprint)
        C[b, l, wi, wc] = C[b, l, wi, wc] * f
        b, l, i, c, wi, wc = torch.as_tensor(np.concatenate(vias), device=self.dev).long().T
        CV[b, wi, wc] = CV[b, wi, wc] * torch.where(self.occ_v[i * g.W + c] < 2, OWN_COST, 1.0)

    def _net_cells(self, k):
        """Every path cell of net k's connections and the index of the connection each belongs to (as _net_vias)."""
        jobs, c = self.by_net.get(k, []), self._nc.get(k)
        if c is None or len(c[0]) != len(jobs) or any(a is not o["path"] for a, o in zip(c[0], jobs)):
            ps = [o["path"] if o["path"] is not None else np.zeros((0, 3), int) for o in jobs]
            c = self._nc[k] = ([o["path"] for o in jobs], np.concatenate(ps), np.repeat(np.arange(len(jobs)), [len(p) for p in ps]))
        return c[1], c[2]

    def _set_ban(self, extra) -> None:
        """The via-neck bans for every net class's via, with the kept vias and `extra` ((x, y, diameter, net)) counted."""
        g, out = self.g, []
        for rule in self.necks.rules:
            masks = {}
            for d, _ in g.vias:
                if d not in masks:
                    masks[d] = torch.as_tensor(self.necks.ban(rule, g.x0, g.y0, g.pitch, g.H, g.W,
                                                              self._neck_fixed + list(extra), d), device=self.dev)
            out.append((g.net_id.get(rule["net"], -1), [masks[d] for d, _ in g.vias]))
        self.neck_ban = out

    def _ban_vias(self, jobs, CV) -> None:
        """No via of another net where a via neck rule forbids it (an own THT pad is a hole already: allowed)."""
        for bus, per in self.neck_ban:
            for b, j in enumerate(jobs):
                k = j["net"]
                if k == bus:
                    continue
                i0, i1, j0, j1 = j["win"]
                m = per[self.g.net_cls[k]][i0:i1, j0:j1] & (self.g.tht[i0:i1, j0:j1] != k)
                CV[b, :i1 - i0, :j1 - j0] = torch.where(m, INF, CV[b, :i1 - i0, :j1 - j0])

    def _routed_vias(self) -> list:
        """Every routed via as (x, y, diameter, net, connection)."""
        g, out = self.g, []
        for j in self.jobs:
            k = j["net"]
            d = self._via_size(j)[0]
            for _, i, c in self._vias(j):
                out.append((*g.xy(int(i), int(c)), d, self.b.nets[k], j))
        return out

    def _neck_repair(self, t0: float, budget_s: float, rounds: int = 4) -> dict:
        """Routed vias that break a via neck rule together (each one alone is allowed by the ban): their connections
        route again, one by one, with every other via counted in the ban. What still breaks a rule stays unrouted."""
        fixed = len(self._neck_fixed)
        rerouted, left = 0, 0
        for n in range(rounds + 1):
            vias = self._routed_vias()
            bad = [i - fixed for i, _, _ in self.necks.bad(self._neck_fixed + [v[:4] for v in vias]) if i >= fixed]
            guilty = list({id(vias[i][4]): vias[i][4] for i in bad}.values())
            if not guilty:
                break
            for j in guilty:
                j["path"] = None
                j.setdefault("end", {})["removed"] = "via_necks"
            self._refresh({j["net"] for j in guilty})
            if n == rounds or _late(t0, budget_s):
                left = len(guilty)
                break
            for j in guilty:
                self._set_ban([v[:4] for v in self._routed_vias()])
                self.route_batch([j], 0.0, hard=True)
                self._refresh({j["net"]})
                rerouted += j["path"] is not None
        self._set_ban([v[:4] for v in self._routed_vias()])
        return {"rerouted": rerouted, "left_open": left}

    def _costs_core(self, pc, jobs, C, CV, pres: float, hard: bool):
        """_costs for the whole batch in the Rust core (kernels.cu own_mark / others / costs): same values."""
        g, B, L = self.g, len(jobs), self.g.L
        _, _, Hb, Wb = C.shape
        if self.occ_up is not None and len({bool(self.low[g.net_cls[j["net"]]]) for j in jobs}) > 1:
            for low in (True, False):  # (the kernel reads one map of footprints for all of its jobs)
                at = [b for b, j in enumerate(jobs) if self.low[g.net_cls[j["net"]]] == low]
                sel = torch.as_tensor(at, device=self.dev)
                C[sel], CV[sel] = self._costs_core(pc, [jobs[b] for b in at], C[sel].contiguous(), CV[sel].contiguous(), pres, hard)
            return C, CV
        occ_t, occ_v = self._occ(jobs[0]["net"])
        rows = np.array([(j["win"][0], j["win"][2], j["win"][1] - j["win"][0], j["win"][3] - j["win"][2], j["net"],
                          g.net_cls[j["net"]], self.seek[j["net"]], self.grow[g.net_cls[j["net"]]], self.must[j["net"]],
                          self.grow[g.net_cls[j["net"]]] + self.vgrow[g.net_cls[j["net"]]]) for j in jobs], np.int32)
        jt = torch.as_tensor(rows, device=self.dev)
        own = [(b, self.foot[j["net"]]) for b, j in enumerate(jobs) if j["net"] in self.foot]

        def flat(part):  # every job's own footprint cells, and the job each belongs to
            if not own:
                return torch.zeros(0, dtype=torch.int64, device=self.dev), torch.zeros(0, dtype=torch.int64, device=self.dev)
            idx = [f[part] for _, f in own]
            who = torch.repeat_interleave(torch.as_tensor([b for b, _ in own], device=self.dev),
                                          torch.as_tensor([len(x) for x in idx], device=self.dev))
            return torch.cat(idx).contiguous(), who.contiguous()
        (it, wt), (iv, wv) = flat(0), flat(1)
        Mt = torch.zeros((B, L, Hb, Wb), dtype=torch.uint8, device=self.dev)
        Mv = torch.zeros((B, Hb, Wb), dtype=torch.uint8, device=self.dev)
        O, Ov = torch.empty((B, L, Hb, Wb), device=self.dev), torch.empty((B, Hb, Wb), device=self.dev)
        lc = g.layer_cost.float().contiguous()
        Z = torch.zeros((B, Hb, Wb), dtype=torch.uint8, device=self.dev)  # beside narrow pads (required widths only)
        for b, j in enumerate(jobs):
            if self.must[j["net"]]:
                i0, i1, j0, j1 = j["win"]
                Z[b, :i1 - i0, :j1 - j0] = self._escape(j["net"])[i0:i1, j0:j1]
        pc.costs(jt.data_ptr(), B, it.data_ptr(), wt.data_ptr(), len(it), iv.data_ptr(), wv.data_ptr(), len(iv),
                 Mt.data_ptr(), Mv.data_ptr(), occ_t.data_ptr(), occ_v.data_ptr(), O.data_ptr(), Ov.data_ptr(),
                 self.hist.data_ptr(), lc.data_ptr(), g.owner_t.data_ptr(), g.owner_n.data_ptr(), g.owner_v.data_ptr(),
                 g.tht.data_ptr(), Z.data_ptr(), C.data_ptr(), CV.data_ptr(), L, g.H, g.W, Hb, Wb, float(pres), float(self.via_cost),
                 bool(hard), g.owner_t.dtype == torch.int16, torch.cuda.current_stream().cuda_stream)
        for b, j in enumerate(jobs):
            near = self._same_net_holes(j)
            if near is not None:  # beside another connection's via of our net (the same cell is a shared via: fine)
                CV[b, near[:, 0], near[:, 1]] = INF
        self._share_own(jobs, C, CV)
        self._ban_vias(jobs, CV)
        return C, CV

    def route_batch(self, jobs, pres: float, hard: bool = False, max_cells: int = 24_000_000, apart: bool = False,
                    couple: bool = False, until: float | None = None):
        """Route jobs in batches of similar window size (bounded memory). apart: a batch only holds connections
        whose windows (+ a footprint) do not overlap, and the occupancy is refreshed after each batch, so
        connections that can meet see each other's new paths, as in sequential PathFinder; the GPU still runs the
        independent ones together. until: time.monotonic() after which no further batch starts, nor after a stop by
        the user; the connections of the batches left keep their paths and are marked "cut"."""
        jobs = sorted(jobs, key=lambda j: (j["win"][1] - j["win"][0]) * (j["win"][3] - j["win"][2]))
        m, L = self.k_pad, self.g.L
        far = (lambda a, c: max(m, self.apart.cells(a["net"], c["net"]))) if self.apart is not None else (lambda a, c: m)
        batches: list[list] = []  # [jobs, max h, max w]
        for j in jobs:
            h, w = j["win"][1] - j["win"][0], j["win"][3] - j["win"][2]
            for bt in reversed(batches) if apart else batches[-1:]:
                hb, wb = max(bt[1], h), max(bt[2], w)
                if (len(bt[0]) + 1) * L * hb * wb <= max_cells and not (apart and any(_overlap(j["win"], q["win"], far(j, q)) for q in bt[0])):
                    bt[0].append(j)
                    bt[1], bt[2] = hb, wb
                    break
            else:
                batches.append([[j], h, w])
        out = 0
        for n, (batch, _, _) in enumerate(batches):
            if until is not None and n and (time.monotonic() > until or stop.requested()):
                for j in (j for bt in batches[n:] for j in bt[0]):
                    j["cut"] = True
                break
            # a connection a soft search proved has no way fails again: no search, but the batches stay as they were
            known = [j for j in batch if self._known_blocked(j)] if SKIP_BLOCKED else []
            for j in known:
                j["path"] = None
            self.prof["blocked_skips"] += len(known)
            live = [j for j in batch if not any(j is o for o in known)]
            for j in batch:  # (for the report on open connections: why.py)
                j["tries"] = j.get("tries", 0) + 1
            if self.oom:  # (the memory ran out: these connections keep what they have)
                continue
            corridor = len(batch) == 1 and CORRIDOR and (batch[0]["win"][1] - batch[0]["win"][0]) * (batch[0]["win"][3] - batch[0]["win"][2]) > CORRIDOR_CELLS
            if live and corridor:
                j = batch[0]  # a board-sized window: coarse route first, then fine pieces along it (see _corridor)
                t0 = time.monotonic()
                key = self._blocked_key(j)
                j["unreachable"] = False
                j["path"] = self._corridor_safely(j, pres, hard, couple)
                self._note_blocked(j, key, hard)
                self.prof["search_s"] += time.monotonic() - t0
                out += j["path"] is not None
            elif live:
                out += self._search_safely(live, batch, pres, hard, couple, bool(known))
            if apart:
                self._refresh({j["net"] for j in batch})
            if self.on_batch:
                self.on_batch(len(batch))
        return out

    def _search_live(self, live, batch, pres, hard, couple, settle) -> int:
        """The costs and the search of one batch of connections. Returns how many found a path."""
        t0 = time.monotonic()
        keys = [self._blocked_key(j) for j in live]  # (before any path of this batch changes)
        # the batch's tensor size and cost path as with all its connections, and after a skip the relaxation
        # runs to its fixed point, as the failing search held it there: the others get the same paths
        C, CV = self._costs(live, pres, hard, couple, like=batch)
        t1 = time.monotonic()
        res = search(self.g, live, C, CV, settle=settle)
        self.prof["costs_s"] += t1 - t0
        self.prof["search_s"] += time.monotonic() - t1
        out = 0
        for j, p, key in zip(live, res, keys):
            j["path"] = p
            self._note_blocked(j, key, hard)
            out += p is not None
        return out

    def _search_safely(self, live, batch, pres, hard, couple, settle) -> int:
        """_search_live; when the memory is full, free the cache and search again in halves of the batch, down to one
        connection. When one connection does not fit, the search ends (self.oom): the paths found so far stay."""
        if self.oom:
            return 0
        try:
            return self._search_live(live, batch, pres, hard, couple, settle)
        except MEMORY_ERRORS as e:  # (handled outside, so that the traceback no longer holds the tensors)
            if not memory_full(e):
                raise
        free_gpu_cache()
        if len(live) > 1:
            h = len(live) // 2
            return (self._search_safely(live[:h], live[:h], pres, hard, couple, settle) +
                    self._search_safely(live[h:], live[h:], pres, hard, couple, settle))
        self._memory_ended()
        return 0

    def _corridor_safely(self, j, pres: float, hard: bool, couple: bool):
        """_corridor; when the memory is full, free the cache and try once more, else the search ends."""
        for _ in range(2):
            try:
                return self._corridor(j, pres, hard, couple)
            except MEMORY_ERRORS as e:
                if not memory_full(e):
                    raise
            free_gpu_cache()
        self._memory_ended()
        return j["path"]

    def _memory_ended(self) -> None:
        if not self.oom:
            self.oom = True
            self.step_failures.append({"step": "search", "error": "out of memory"})
            print("warning: the graphics memory is full, also with a smaller batch. The search ends here and the "
                  "connections that are legal stay. A card with more memory, or COPPERWAY_DEVICE=cpu, can finish them.")

    def _corridor(self, j, pres: float, hard: bool, couple: bool):
        """One connection with a board-sized window, coarse to fine: its costs pooled CORRIDOR_S x (mean cost of
        the passable cells, dearer the less of a block is passable, blocked under 20 %), a coarse route over them,
        then the fine route in pieces along it, each in a small window from where the last ended to the next
        waypoint's block. Every piece is an ordinary search, so the path is legal; if anything fails, the full window
        as before. Scans cost the window's area per round: pieces cost a corridor's."""
        g, S, K, Rm = self.g, CORRIDOR_S, CORRIDOR_PIECE, CORRIDOR_MARGIN
        C, CV = self._costs([j], pres, hard, couple)
        i0, i1, j0, j1 = j["win"]
        h, w = i1 - i0, j1 - j0
        ph, pw = (-h) % S, (-w) % S
        Cf = F.pad(C[0], (0, pw, 0, ph), value=INF)
        fin = torch.isfinite(Cf)
        num, den = F.avg_pool2d(torch.where(fin, Cf, 0.0)[None], S)[0], F.avg_pool2d(fin.float()[None], S)[0]
        Cc = torch.where(den >= 0.2, num / den.clamp(min=0.2) * S / den.clamp(min=0.2), INF)[None]
        cvf = F.pad(CV[0], (0, pw, 0, ph), value=INF)
        CVc = -F.max_pool2d(-torch.where(torch.isfinite(cvf), cvf, 1e30)[None, None], S)[0]
        CVc = torch.where(CVc >= 1e29, INF, CVc * S)  # (a coarse via: the cheapest in its block)
        coarse = lambda cells: np.unique(np.stack([cells[:, 0], (cells[:, 1] - i0) // S, (cells[:, 2] - j0) // S], 1), axis=0)  # noqa: E731
        jc = {"net": j["net"], "win": (0, Cc.shape[2], 0, Cc.shape[3]), "src": coarse(j["src"]), "dst": coarse(j["dst"]),
              "via_end": j.get("via_end")}
        pc = search(SimpleNamespace(L=g.L, device=self.dev), [jc], Cc, CVc)[0]
        full = lambda: search(g, [j], C, CV)[0]  # noqa: E731
        if pc is None:
            return full()
        parts, src = [], j["src"]
        for q in range(0, len(pc), K):
            last = q + K >= len(pc) - 1
            piece = pc[q:min(q + K, len(pc) - 1) + 1]
            dst = j["dst"] if last else None
            if dst is None:  # the next waypoint's block on its layer: any passable cell of it
                l, bi, bj = pc[q + K]
                ii, jj = np.mgrid[bi * S:min((bi + 1) * S, h), bj * S:min((bj + 1) * S, w)]
                ok = torch.isfinite(C[0, l, torch.as_tensor(ii.ravel()), torch.as_tensor(jj.ravel())]).cpu().numpy()
                dst = np.stack([np.full(ok.sum(), l), ii.ravel()[ok] + i0, jj.ravel()[ok] + j0], 1)
                if not len(dst):
                    return full()
            cells = np.concatenate([src[:, 1:], dst[:, 1:], np.stack([piece[:, 1] * S + i0, piece[:, 2] * S + j0], 1),
                                    np.stack([piece[:, 1] * S + i0 + S - 1, piece[:, 2] * S + j0 + S - 1], 1)])
            a0, b0 = max(i0, int(cells[:, 0].min()) - Rm * S), min(i1, int(cells[:, 0].max()) + Rm * S + 1)
            a1, b1 = max(j0, int(cells[:, 1].min()) - Rm * S), min(j1, int(cells[:, 1].max()) + Rm * S + 1)
            sub = {"net": j["net"], "win": (a0, b0, a1, b1), "src": src, "dst": dst,
                   "via_end": last and j.get("via_end")}  # (without it the via at the end is not checked: a short)
            p = search(g, [sub], C[:, :, a0 - i0:b0 - i0, a1 - j0:b1 - j0].contiguous(),
                       CV[:, a0 - i0:b0 - i0, a1 - j0:b1 - j0].contiguous())[0]
            if p is None:
                return full()
            parts.append(p if not parts else p[1:])
            src = p[-1:]
            if last:
                break
        return np.concatenate(parts)

    def _flat(self, j):
        """A connection's track cells flat in (L, H, W) and via cells flat in (H, W), cached until its path changes
        (_blockers asks for hundreds of connections at a time: half of the legalisation of zynq-som-pinguz)."""
        c = j.get("_flat")
        if c is not None and c[0] is j["path"]:
            return c[1]
        g, p, v = self.g, torch.as_tensor(j["path"], device=self.dev), torch.as_tensor(self._vias(j), device=self.dev)
        out = p[:, 0] * g.H * g.W + p[:, 1] * g.W + p[:, 2], (v[:, 1] * g.W + v[:, 2]) if len(v) else v[:0, 0]
        j["_flat"] = (j["path"], out)
        return out

    def _blockers(self, j) -> list:
        """Other nets' connections j runs into, or that run into j's footprint (all candidates in one pass), and those
        that stand nearer than a clearance between two groups of nets allows."""
        near = self._touching(j)
        if self.apart is not None and j["net"] in self.apart.of:
            near += [v for v in self.apart.blockers(j) if not any(v is x for x in near)]
        return near

    def _touching(self, j) -> list:
        (jt, jv), (pt, pv), m = self._job_foot(j), self._flat(j), self.k_pad
        g, w = self.g, j["win"]
        cand = [v for v in self.jobs if v["net"] != j["net"] and v["path"] is not None and not (
            v["win"][1] + m <= w[0] or w[1] + m <= v["win"][0] or v["win"][3] + m <= w[2] or w[3] + m <= v["win"][2])]
        if not cand:
            return []

        HW = g.H * g.W
        rows = torch.cat([jt % HW // g.W, jv // g.W, pt % HW // g.W, pv // g.W])
        cols = torch.cat([jt % g.W, jv % g.W, pt % g.W, pv % g.W])
        i0, i1, j0, j1 = (int(x) for x in torch.stack([rows.min(), rows.max() + 1, cols.min(), cols.max() + 1]).tolist())
        d = self._via_cells(j)  # (a via larger than the footprints assume: see all_conflicts)
        i0, i1, j0, j1 = i0 - d, i1 + d, j0 - d, j1 + d
        h, w = i1 - i0, j1 - j0  # everything of j's lies in this box: masks over it, not the board

        def local(idx, layered):  # flat board cells -> flat cells of the box (-1: outside it)
            r, c = idx % HW // g.W - i0, idx % g.W - j0
            inside = (r >= 0) & (r < h) & (c >= 0) & (c < w)
            f = (idx // HW * h * w if layered else 0) + r * w + c
            return torch.where(inside, f, -1)

        def mask(idx, layered):
            z = torch.zeros((g.L if layered else 1) * h * w + 1, dtype=torch.bool, device=self.dev)  # last: outside
            z[local(idx, layered)] = True
            z[-1] = False
            return z
        Jt, Jv, Pt, Pv = mask(jt, True), mask(jv, False), mask(pt, True), mask(pv, False)
        if d:
            Pv[:-1] = F.max_pool2d(Pv[:-1].view(1, h, w).float(), 2 * d + 1, 1, d).view(-1) > 0
        parts = [(self._job_foot(v), self._flat(v)) for v in cand]
        n = torch.zeros(len(cand), device=self.dev)
        for M, pick, layered in ((Pt, lambda f: f[0][0], True), (Pv, lambda f: f[0][1], False),  # our path in its
                                 (Jt, lambda f: f[1][0], True), (Jv, lambda f: f[1][1], False)):  # footprint, its path in ours
            cells = [pick(f) for f in parts]
            who = torch.repeat_interleave(torch.arange(len(cand), device=self.dev),
                                          torch.as_tensor([len(c) for c in cells], device=self.dev))
            n.index_add_(0, who, M[local(torch.cat(cells), layered)].float())
        return [v for v, y in zip(cand, (n > 0).tolist()) if y]

    def _net_vias(self, k):
        """Every via of net k's connections, (n, 3), and the index in by_net[k] of the connection each belongs to;
        cached until a path of the net changes (the cache holds the paths, so a changed one is a new object)."""
        jobs = self.by_net.get(k, [])
        c = self._nv.get(k)
        if c is not None and len(c[0]) == len(jobs) and all(a is o["path"] for a, o in zip(c[0], jobs)):
            return c[1], c[2]
        vs = [self._vias(o) for o in jobs]
        V = np.concatenate(vs) if vs else np.zeros((0, 3), int)
        own = np.repeat(np.arange(len(jobs)), [len(v) for v in vs])
        self._nv[k] = ([o["path"] for o in jobs], V, own)
        return V, own

    def _holes(self, k: int):
        return getattr(self, "net_holes", {}).get(k) or (self.hole_off, self.hole_r2)

    def _near_vias(self, j) -> np.ndarray:
        """The vias (n, 3) of the other connections of j's net whose hole disc reaches j's window."""
        i0, i1, j0, j1 = j["win"]
        V, own = self._net_vias(j["net"])
        v = V[own != next(n for n, o in enumerate(self.by_net[j["net"]]) if o is j)] if len(V) else V
        off = self._holes(j["net"])[0]
        r = int(np.abs(off).max()) if len(off) else 0
        return v[(v[:, 1] >= i0 - r) & (v[:, 1] < i1 + r) & (v[:, 2] >= j0 - r) & (v[:, 2] < j1 + r)] if len(v) else v

    def _blocked_key(self, j) -> tuple:
        """Everything that decides which cells j's search may pass: its window, its via raster, its terminals, and
        the vias of its net's other connections near the window. Costs (pres, history, others' footprints) change
        each round, but they are finite: with hard=False only the static owner maps and these vias block a cell."""
        return j["win"], j.get("via_level", 0), j["src"], j["dst"], self._near_vias(j).tobytes()

    def _note_blocked(self, j, key: tuple, hard: bool) -> None:
        """After a search of j: keep its key when a soft search proved that no way exists, drop it when j found one.
        A failed hard search proves nothing (others' footprints block it), so it neither sets nor drops the key."""
        if j["path"] is not None:
            j.pop("blocked", None)
        elif not hard and j.get("unreachable"):
            j["blocked"] = key

    def _known_blocked(self, j) -> bool:
        """A soft search proved that j has no way with these terminals, window, via raster and nearby vias of its net.
        Any search with the same key fails too: the soft search passes the most cells (hard=True only adds blocked
        ones, and the pair and wide-track terms are finite), so skip it. zynq-sdr-dongle: 467 of about 640
        connections per negotiation round had no way, and repeating those searches took 76 % of the search time."""
        k = j.get("blocked")
        if k is None:
            return False
        now = self._blocked_key(j)
        return k[0] == now[0] and k[1] == now[1] and k[2] is now[2] and k[3] is now[3] and k[4] == now[4]

    def _same_net_holes(self, j):
        """Window cells (i, j) where j's via would sit too close to a via of another connection of its net."""
        i0, i1, j0, j1 = j["win"]
        v = self._near_vias(j)
        if not len(v):
            return None
        off = self._holes(j["net"])[0]
        c = (v[:, None, 1:] + off[None]).reshape(-1, 2) - (i0, j0)
        c = c[(c[:, 0] >= 0) & (c[:, 0] < i1 - i0) & (c[:, 1] >= 0) & (c[:, 1] < j1 - j0)]
        return torch.as_tensor(c, device=self.dev) if len(c) else None

    def all_conflicts(self) -> list[np.ndarray]:
        """Per connection: its path / via cells that sit in another net's footprint (our own footprint covers our
        path once, so a count >= 2 is someone else's). One pass over the occupancy for all connections."""
        g, live = self.g, [j for j in self.jobs if j["path"] is not None]
        out = {id(j): np.zeros((0, 3), int) for j in self.jobs}
        if not live:
            return [out[id(j)] for j in self.jobs]
        P = np.concatenate([j["path"] for j in live])
        V = [self._vias(j) for j in live]
        Vc = np.concatenate(V)
        pt = torch.as_tensor(P, device=self.dev)
        bad = (self.occ_t[pt[:, 0] * g.H * g.W + pt[:, 1] * g.W + pt[:, 2]] >= 2).cpu().numpy()
        # footprints assume the other via is the smallest: a larger one is checked with its extra radius (vgrow)
        vbad = bad[:0]
        if len(Vc):
            grow = np.repeat([self._via_cells(j) for j in live], [len(v) for v in V])
            taken = (self.occ_v.view(g.H, g.W) >= 2).float()
            at = torch.as_tensor(Vc[:, 1] * g.W + Vc[:, 2], device=self.dev)
            vbad = np.zeros(len(Vc), bool)
            for d in np.unique(grow):
                near = F.max_pool2d(taken[None], 2 * int(d) + 1, 1, int(d))[0] if d else taken
                sel = grow == d
                vbad[sel] = near.view(-1)[at[torch.as_tensor(sel, device=self.dev)]].bool().cpu().numpy()
        a = b = 0
        for j, v in zip(live, V):
            n = len(j["path"])
            on, von = bad[a:a + n], vbad[b:b + len(v)]
            if self.apart is not None and j["net"] in self.apart.of:
                far_t, far_v = self.apart.hits(j)
                on, von = on | far_t, von | far_v
            out[id(j)] = np.concatenate([j["path"][on], v[von]])
            a, b = a + n, b + len(v)
        for k, jobs in self.by_net.items():  # same-net vias of different connections too close (not the same cell)
            vv = [(j, c) for j in jobs if j["path"] is not None for c in self._vias(j)]
            if len(vv) < 2:
                continue
            P = np.array([c[1:] for _, c in vv], float)
            d2 = ((P[:, None] - P[None]) ** 2).sum(-1)
            for x, y in zip(*np.nonzero((d2 > 0) & (d2 < self._holes(k)[1]))):
                if vv[x][0] is not vv[y][0]:
                    out[id(vv[x][0])] = np.concatenate([out[id(vv[x][0])], vv[x][1][None]])
        return [out[id(j)] for j in self.jobs]

    def run(self, iters: int = 2000, budget_s: float = 600.0, log=print, progress=None) -> dict:
        """log gets one dict per negotiation round (also in the report's `rounds`), and one for each return to an
        earlier state. progress: a copperway.progress.Progress that tells a person what happens."""
        gridmod.DEADLINE = time.monotonic() + budget_s  # searches stop relaxing past the budget (grid._late)

        def hurry():  # the user stops the run: the negotiation ends, and the end of the budget comes forward
            gridmod.DEADLINE = min(gridmod.DEADLINE, time.monotonic() + stop.GRACE_S)
        try:
            with stop.on_request(hurry):
                return self._run(iters, budget_s, log, progress)
        finally:
            gridmod.DEADLINE = self.on_batch = None

    def _keep(self):
        """What items() reads, for _back_to: the connections (each one's own entries, shallow: a path is never changed
        in place, and the caches that hang on a path object stay valid), their order, and the via-neck bans."""
        return ([(j, dict(j)) for j in self.jobs], {k: list(v) for k, v in self.by_net.items()},
                set(self.locked), set(self.pre), self.neck_ban, set(self._island_pads))

    def _put_back(self, kept, refresh: bool = True) -> None:
        """The connections as _keep found them. refresh: also the maps of the nets whose copper changed since."""
        jobs, by_net, self.locked, self.pre, self.neck_ban = kept[0], kept[1], set(kept[2]), set(kept[3]), kept[4]
        self._island_pads = set(kept[5])
        then, now = {id(j) for j, _ in jobs}, {id(j) for j in self.jobs}  # (_repair_planes adds connections)
        changed = {j["net"] for j in self.jobs if id(j) not in then}
        for j, d in jobs:
            if id(j) not in now or any(j.get(x) is not d.get(x) for x in ("path", "wide", "step")):
                changed.add(j["net"])
            j.clear()
            j.update(d)
        self.jobs[:] = [j for j, _ in jobs]
        self.by_net.clear()
        self.by_net.update({k: list(v) for k, v in by_net.items()})
        if refresh:
            self._refresh(changed)

    def _back_to(self, kept, step: str, why: str) -> None:
        """Go back to the state from _keep after the pass `step` failed: one plain warning, a line in the report."""
        free_gpu_cache()
        self._put_back(kept, refresh=False)
        self.step_failures.append({"step": step, "error": why})
        print(f"warning: the step '{step}' failed ({why}). The board keeps the result of the step before it.")
        try:
            self._refresh(set(self.by_net))
        except Exception as e:  # noqa: BLE001: the paths are back; only the occupancy maps are not exact
            print(f"warning: the maps could not be rebuilt ({type(e).__name__}: {e}).")

    def _pairs_first(self, t0: float, budget_s: float) -> None:
        """Differential pairs on the empty board, side by side (_couple), then held while everything else routes
        around them; released when a connection finds no legal way."""
        nets = set(self.follow) | set(self.follow.values())
        jobs = [j for j in self.jobs if j["net"] in nets]
        for j in jobs:
            if _late(t0, budget_s) or stop.requested():
                break
            self.route_batch([j], 0.0, hard=True)
            self._refresh({j["net"]})
        self._first_coupled = 0
        if not stop.requested():
            first = self._keep()
            try:
                self._first_coupled = self._couple(t0, budget_s)
            except Exception as e:  # noqa: BLE001: the pairs on the empty board are an extra: the search goes on without
                self._back_to(first, "coupling the pairs on the empty board", f"{type(e).__name__}: {e}")
        self.locked = {id(j) for j in jobs if j["path"] is not None}
        # guides: these nets next, in their order, each on the board as it stands; a held net (lock_on_success) is
        # held like the pairs once every connection of it has a path
        self.pre = set()
        for k in self.g_first:
            if stop.requested():
                break
            mine = [j for j in self.by_net.get(k, []) if id(j) not in self.locked]
            for j in mine:
                self.route_batch([j], 0.0, hard=True)
                self._refresh({k})
            self.pre |= {id(j) for j in mine if j["path"] is not None}
            if k in self.g_held and all(j["path"] is not None for j in self.by_net.get(k, [])):
                self.locked |= {id(j) for j in self.by_net.get(k, [])}

    def _legal_way(self, j, pres: float, wider: bool) -> bool:
        """A way for connection j around everything on the board: in its window, then in a wider one (`wider`), then with
        its via near a pad or in one."""
        self.route_batch([j], pres, hard=True)
        while j["path"] is None and wider and self._grow(j):  # a legal way can lie outside the window (a detour round a QFN)
            self.route_batch([j], pres, hard=True)
        while j["path"] is None and self._loosen(j, 2):  # no legal way with vias clear of pads: near, then in one
            self.route_batch([j], pres, hard=True)
        return j["path"] is not None

    def _legalise(self, queue: list, pres: float, wider: bool, late, say=lambda: None, learn: float = 0.0) -> None:
        """Route the connections of the queue one by one around everything committed. One that finds no way takes its
        least-conflicting path and rips what it runs into (each at most RIP_LIMIT times), which joins the queue. late():
        the time is over. say(): called before each connection. learn: a path that rips others adds this to the cost of its
        cells for all later searches."""
        ripped: dict = {}
        while queue and not late():
            say()
            j = queue.pop(0)
            if not self._legal_way(j, pres, wider):
                self.locked = set()  # a connection is worth more than a held pair: it may be ripped now
                self.route_batch([j], pres)
                victims = self._blockers(j) if j["path"] is not None else []
                if any(ripped.get(id(v), 0) >= RIP_LIMIT for v in victims):  # (no victims: the soft path is legal)
                    j["path"] = None
                    j["end"]["rip_limit"] = True
                for v in victims if j["path"] is not None else []:
                    v["path"] = None
                    v["end"]["ripped_by"] = j["net"]
                    ripped[id(v)] = ripped.get(id(v), 0) + 1
                    queue.append(v)
                if learn and victims and j["path"] is not None:
                    c = torch.as_tensor(j["path"], device=self.dev)
                    self.hist[c[:, 0], c[:, 1], c[:, 2]] += learn
                self._refresh({v["net"] for v in victims})
            self._refresh({j["net"]})
            if j["path"] is None and late():
                j["end"]["waiting"] = True  # (its searches stopped at the time limit)
        for j in queue:
            j["end"]["waiting"] = True

    def _open(self) -> list:
        return [j for j in self.jobs if j["path"] is None]

    def _last_try(self, t0: float, budget_s: float) -> int:
        """Each open connection once more, around everything as it is now: a pass that moved tracks can have opened a way.
        Then those still open on the whole board: a way can lie outside every window searched so far. Nothing else moves.
        It takes at most LAST_TRY of the budget and half of the time left, because the planes are repaired after it.
        Returns how many it connected."""
        g, n, now = self.g, 0, time.monotonic()
        end = min(now + LAST_TRY * budget_s, now + (t0 + budget_s - now) / 2)
        # (one search on the CPU can take longer than this: it stops at `end` too)
        deadline, gridmod.DEADLINE = gridmod.DEADLINE, min(end, gridmod.DEADLINE or end)
        try:
            for whole in (False, True):
                for j in self._open():
                    if time.monotonic() > end or stop.requested():
                        return n
                    if not whole:
                        self._legal_way(j, 0.0, True)
                    elif not j.get("via_end"):  # (a fan-out reaches no farther than its window)
                        win, j["win"] = j["win"], (0, g.H, 0, g.W)
                        self.route_batch([j], 0.0, hard=True)
                        if j["path"] is None:
                            j["win"] = win
                    if j["path"] is not None:
                        n += 1
                        self._refresh({j["net"]})
        finally:
            gridmod.DEADLINE = deadline
        return n

    def _spare_time(self, end: float, pres: float, say=lambda: None) -> dict:
        """The open connections again, each time in another order, until `end` (time.monotonic()) or SPARE_MISSES tries
        without a gain. A try legalises them as after a negotiation: they may rip others, which then find another way. The
        board is legal after each connection of a try, so the state with the fewest open connections stays, and each try
        starts from it. A path that rips others costs more afterwards, so that the next try looks elsewhere."""
        rng, hist = random.Random(0), self.hist.clone()
        best = first = len(self._open())
        tries = misses = 0
        kept = None
        late = lambda: time.monotonic() > end or stop.requested() or self.oom  # noqa: E731

        def keep():
            nonlocal kept, best
            kept, best = self._keep(), len(self._open())
            for j in self.jobs:  # (legalisation writes into these: not into the kept ones)
                j["end"] = dict(j.get("end") or {})

        def step():
            say()
            if len(self._open()) < best:
                keep()
        deadline, gridmod.DEADLINE = gridmod.DEADLINE, min(end, gridmod.DEADLINE or end)
        try:
            keep()
            while best and misses < SPARE_MISSES and not late():
                todo = [j for j in self._open() if not self._known_blocked(j)]  # (no way at all: no order helps)
                if not todo:
                    break
                rng.shuffle(todo)
                was = best
                self._legalise(todo, pres, True, late, step, learn=SPARE_LEARN)
                step()
                tries += 1
                misses = 0 if best < was else misses + 1
                self._put_back(kept)
                keep()
        finally:
            gridmod.DEADLINE = deadline
            self.hist = hist
        return {"tries": tries, "open_before": first, "open_after": best}

    def _run(self, iters: int, budget_s: float, log, progress=None) -> dict:
        t0 = time.monotonic()

        def settled():  # between negotiations every path is legal: a connection without one is all that is left
            n = sum(1 for j in self.jobs if j["path"] is None)
            return len(self.jobs) - n, len(self.jobs), 0, n

        say = (lambda: progress.counts("resolving", settled)) if progress else lambda: None
        if progress:
            progress.stage("routing", f"finding a first path for each of {len(self.jobs)} connections" + (
                f" (up to {clock(budget_s)} for this attempt)" if progress.attempts > 1 else ""))
            tried = 0

            def on_batch(n):
                nonlocal tried
                tried += n
                progress.tried(min(tried, len(self.jobs)), len(self.jobs))
            self.on_batch = on_batch
        self.locked = set()
        legal_s = budget_s - small_via.reserve(self, budget_s)  # legalisation ends then: the smaller vias come last
        self._pairs_first(t0, budget_s)
        self.sharing = OWN_COST < 1  # (until the tracks are straight: then _improve joins the net's own copper)
        rounds, kept, misses = [], None, 0
        todo = [j for j in self.jobs if id(j) not in self.locked and id(j) not in self.pre]  # (guides: routed already)
        # a negotiation that stalls with a few conflicts leaves legalisation a few unrouted; with time to spare,
        # negotiate again from that legal state (unrouted first, the history costs kept) and keep the better
        # (pico-ice: 4 conflicts stuck from round 120, 9 unrouted at 120 s of a 3600 s budget)
        while True:
            pres, hist_inc = 0.5, 0.4
            best, best_at, nudged = None, 0, False  # fewest conflicted + failed so far, the round it came
            gridmod.TIE = 0.0
            for it in range(iters):
                # round 0: nothing to negotiate yet, all together. A round that runs far past its time stops between two
                # batches: the connections left keep their paths, and legalisation has some time
                n_ok = self.route_batch(todo, pres, apart=it > 0, until=t0 + budget_s * ROUND_CUT)
                cut = sum(j.pop("cut", False) for j in todo)
                self.on_batch = None  # later passes count settled connections
                if it == 0:  # (later rounds: route_batch refreshed after each batch)
                    self._refresh({j["net"] for j in todo})
                cs = self.all_conflicts()
                bad = [j for j, c in zip(self.jobs, cs) if len(c) and id(j) not in self.locked]
                if bad:
                    ct = torch.as_tensor(np.concatenate([c for c in cs if len(c)]), device=self.dev)
                    self.hist.index_put_((ct[:, 0], ct[:, 1], ct[:, 2]), torch.full((len(ct),), hist_inc, device=self.dev), accumulate=True)
                failed = [j for j in self.jobs if j["path"] is None]
                rounds.append({"iter": it, "routed": n_ok, "of": len(todo), "conflicted": len(bad), "failed": len(failed),
                               "s": round(time.monotonic() - t0, 1), **({"cut": cut} if cut else {})})
                log(rounds[-1])
                if TRACE is not None:
                    TRACE("round", self)
                ids = {id(j) for j in bad}
                todo = bad + [j for j in failed if id(j) not in ids]
                if progress and (todo or it):  # (all settled at once: no conflicts to resolve)
                    progress.counts("resolving", (len(self.jobs) - len(todo), len(self.jobs), len(todo) - len(failed), len(failed)))
                # no way at all inside its window: look further, then allow vias with the ring over a pad's edge
                grown = [j for j in failed if self._grow(j) or self._loosen(j, 1)] if not cut else []
                if best is None or len(bad) + len(failed) < best:
                    best, best_at = len(bad) + len(failed), it
                    snap = {id(j): j["path"] for j in self.jobs}
                timed_out = time.monotonic() - t0 > budget_s * 0.8 or stop.requested() or self.oom
                if (not bad and not grown) or timed_out:
                    break
                # stalled: no new best for max(100, twice the rounds the best took). Progress comes in steps with
                # long flat stretches (the dual ESC board: 127 rounds from 5 left to 3, 0 at round 256), so the
                # patience grows with the run; what never improves is left to legalisation, not the whole budget
                if it - best_at > (PATIENCE if nudged else max(PATIENCE, 2 * best_at)):
                    if nudged or best > NUDGE_MAX:
                        break
                    # a few conflicts stuck in one pattern (buspirate, faderbuddy, kicad-keyboard, mushak: 2-4 left for
                    # 100 rounds): the straight-run tie-break on picks other equal-cost paths, one more patience window
                    gridmod.TIE, nudged, best_at = TIE_FINAL, True, it
                pres = min(pres * 1.6, 1000.0)  # capped (VPR's max_pres_fac): beyond it float32 path costs lose unit steps
            # drifted past its best: legalise from there. Not when stopped on time: the refresh costs the legalising
            # what it gains (butterstick, classic-repair, zynq-sdr +12-20 unconnected; twistedfields-base -3)
            if best is not None and len(bad) + len(failed) > best and not timed_out:
                for j in self.jobs:
                    j["path"] = snap[id(j)]
                self._refresh(set(self.by_net))
                log({"restored": best_at})
            # legalise: rip every connection still in conflict, re-route one by one around everything committed; one
            # that finds no way takes its least-conflicting path and rips what it runs into (each at most 3 times)
            bad = [j for j, c in zip(self.jobs, self.all_conflicts()) if (len(c) and id(j) not in self.locked) or j["path"] is None]
            for j in self.jobs:  # what happens to each connection from here on (why.py reads it for the open ones)
                j["end"] = {"clean": True}
            for j in bad:
                j["end"]["clean"] = False
                j["path"] = None
            self._refresh({j["net"] for j in bad})
            # negotiation ended before its time: room for wider searches
            roomy = time.monotonic() - t0 < budget_s * 0.8 and not stop.requested() and not self.oom
            self._legalise(sorted(bad, key=lambda q: len(q["src"]) + len(q["dst"])), pres, roomy, lambda: _late(t0, legal_s), say)
            # plane pads that tracks cut off: their repair tracks are negotiated with the rest (pico-ice: 9 of 19
            # unrouted when only tried once, after the improvement pass)
            before = self._keep()
            try:
                self._repair_planes(t0, legal_s if self._open() else budget_s)
            except Exception as e:  # noqa: BLE001: the repair is an extra: the legal routes stay
                self._back_to(before, "repairing the planes", f"{type(e).__name__}: {e}")
            left = sum(1 for j in self.jobs if j["path"] is None)
            if kept is not None:
                log({"retry_from": kept[0], "now": left})
                if left >= kept[0]:  # no better: back to the earlier legal state (a repair job added since: unrouted)
                    for j in self.jobs:
                        j["path"], j["end"] = kept[1].get(id(j)), kept[2].get(id(j), j.get("end"))
                    self._refresh(set(self.by_net))
                    left = sum(1 for j in self.jobs if j["path"] is None)
                    misses += 1
                    if misses >= RETRY_MISSES:
                        break
                else:
                    misses = 0
            if not left or stop.requested() or self.oom or time.monotonic() - t0 > budget_s * RETRY_BEFORE:
                break
            kept = (left, {id(j): j["path"] for j in self.jobs}, {id(j): j.get("end") for j in self.jobs})
            todo = [j for j in self.jobs if j["path"] is None]
            if progress:
                progress.stage("resolving", f"trying again to connect the last {left} of {len(self.jobs)} connections", settled())
        if progress:
            n, total, _, left = settled()
            progress.stage("finishing", (f"{n} of {total} connections settled, {left} not settled" if left else
                                         f"all {total} connections settled") + ". Tidying the tracks and vias", settled())
        good = legal = self._keep()  # the legal board: a pass that fails goes back to the state after the last good pass

        def tidy(step, fn, default=0):
            nonlocal good
            if self.oom:  # the memory ran out in the search: no more searches, the legal connections stay
                return default
            try:
                out = fn()
            except Exception as e:  # noqa: BLE001: a late pass must not lose the board (Stopped is no Exception)
                self._back_to(good, step, f"{type(e).__name__}: {e}")
                return default
            if self.oom:  # (its searches did nothing from the failed batch on: the pass is not whole)
                self._back_to(good, step, "the graphics memory was full")
                return default
            good = self._keep()
            return out

        def work() -> float:
            """When the passes end, in seconds from t0. With an open connection that can get a smaller via: a little before the
            budget, because that step comes last."""
            return budget_s - small_via.reserve(self, budget_s, {j["net"] for j in self._open()} | {k for k, _ in self.no_job})

        def finish() -> dict:
            """All passes that clean up the legal board. Returns what they did, for the report."""
            did, work_s = {}, work()
            gridmod.TIE = TIE_FINAL  # every pass from here re-routes around legal routes: straight runs where equal
            try:
                did["straightened"] = tidy("straightening the tracks", lambda: self._straighten(t0, work_s))
                self.sharing = False
                did["coupled"] = self._first_coupled + tidy("coupling the pairs", lambda: self._couple(t0, work_s))
                # length tuning takes seconds and searches nothing, so it runs also when the search used all the time
                # (fpga_bga_6layer: pairs of 2 to 5 mm difference were left as they were)
                late = min(work_s, gridmod.DEADLINE - t0) + min(30.0, max(5.0, 0.05 * budget_s))
                did["tuned"] = tidy("tuning the length of the pairs", lambda: self._tune_pairs(t0, late))
                did["improved"] = tidy("improving the tracks", lambda: self._improve(t0, work_s))
                did["vias_removed"] = tidy("removing vias", lambda: self._unvia(t0, work_s))
                tidy("widening the tracks (fatten)", lambda: self._fatten(t0, work_s))
                tidy("pulling the tracks tight", lambda: self._pull(t0, work_s))
                tidy("tightening the tracks", lambda: self._tighten(t0, work_s))
                if self._open():  # (before the planes: a new track can cut a pour)
                    did["last_try"] = tidy("trying the open connections once more", lambda: self._last_try(t0, work_s))
                tidy("repairing the planes", lambda: self._repair_planes(t0, work_s))  # after improving: moved tracks can cut a plane into islands again
                did["vias_shared"] = tidy("sharing vias", lambda: self._share_vias(t0, work_s))  # last: a pad that now ends on another's via keeps it there
                if self.necks:  # (before the bumps: no new vias there)
                    did["via_necks"] = tidy("repairing the via necks", lambda: self._neck_repair(t0, work_s), {"rerouted": 0, "left_open": 0})
                did["length_groups_tuned"] = tidy("tuning the length groups", lambda: self._tune_groups(t0, late))  # (after every pass that can shorten a path)
                # each net of a group was tuned on its own: the two halves of a pair can differ by the skew of the group
                # (and the last try can have connected the second half of a pair)
                if did.get("last_try") or any(x["kind"] == "skew" for x in (self.b.rules.rules_file or {}).get("rules", [])):
                    tidy("tuning the pairs again", lambda: self._tune_pairs(t0, late))
                did["widened"] = tidy("widening the tracks", self._widen)
            finally:
                gridmod.TIE = 0.0
            return did
        t1 = time.monotonic()
        did, spare = finish(), None
        left, end = len(self._open()), t0 + work() - SPARE_TIDY * (time.monotonic() - t1)
        if SPARE and left and not self.oom and not stop.requested() and time.monotonic() < end:
            # the board is finished and time is left: from the legal board, other orders of the open connections. A better
            # result gets the same passes, and it replaces the finished board only if it still has fewer open connections
            finished, failures = self._keep(), len(self.step_failures)
            if progress:
                progress.stage("resolving", f"using the time left to connect the last {left} of {len(self.jobs)} connections", settled())
            t1 = time.monotonic()
            try:
                self._put_back(legal)
                self.sharing = OWN_COST < 1
                spare = self._spare_time(end, pres, say)
                better = spare["open_after"] < left and not stop.requested()
                if better:
                    good, again = self._keep(), finish()
                    better = len(self._open()) < left and len(self.step_failures) == failures and not _late(t0, work())
                if better:
                    did = again
                else:
                    self._put_back(finished)
            except Exception as e:  # noqa: BLE001: these tries are an extra: the finished board stays
                spare, better = {}, False
                self._back_to(finished, "using the time left", f"{type(e).__name__}: {e}")
            self.sharing = False
            spare.update(used=better, seconds=round(time.monotonic() - t1, 1))

        def smaller_vias() -> int:
            """The last step, on the finished board: a smaller via for what is still open (small_via.py), then the passes that a new
            track asks for. The finished board stays if no connection is won. Returns how many are joined."""
            nonlocal good
            finished, lost, gridmod.TIE = self._keep(), list(self.no_job), TIE_FINAL
            many = len(self._open()) + len(lost)
            try:
                if not (joined := small_via.connect(self, t0 + budget_s)):
                    return 0
                good = self._keep()
                tidy("repairing the planes", lambda: self._repair_planes(t0, budget_s))
                if self.necks:
                    was = did["via_necks"]["rerouted"]
                    necks = tidy("repairing the via necks", lambda: self._neck_repair(t0, budget_s), {"rerouted": 0, "left_open": 0})
                    did["via_necks"] = {"rerouted": was + necks["rerouted"],
                                        "left_open": sum((j.get("end") or {}).get("removed") == "via_necks" for j in self._open())}
                late = min(budget_s, gridmod.DEADLINE - t0) + min(30.0, max(5.0, 0.05 * budget_s))
                did["length_groups_tuned"] = tidy("tuning the length groups", lambda: self._tune_groups(t0, late))
                tidy("tuning the pairs again", lambda: self._tune_pairs(t0, late))
                did["widened"] = tidy("widening the tracks", self._widen)
                if len(self._open()) + len(self.no_job) >= many:  # (the via necks took it all back)
                    small_via.take_back(self, finished, lost)
                    return 0
                return joined
            finally:
                gridmod.TIE = 0.0
        joined = 0
        if (self._open() or self.no_job) and not self.oom and not stop.requested():
            if progress:
                progress.counts("resolving", settled())
            joined = smaller_vias()
        unrouted = sum(1 for j in self.jobs if j["path"] is None)
        prof = {k: round(v, 1) for k, v in self.prof.items()} | dict(gridmod.STATS)
        return {"connections": len(self.jobs), "unrouted": unrouted, "rounds": rounds, "seconds": round(time.monotonic() - t0, 1),
                **did, **({"joined_by_smaller_vias": joined} if joined else {}), "profile": prof, **({"spare_time": spare} if spare is not None else {}),
                **({"step_failures": self.step_failures} if self.step_failures else {})}

    # --- after routing: straight runs
    def _straighten(self, t0: float, budget_s: float) -> int:
        """Negotiation traces paths with no preference among equal-cost moves (a straight-run preference there
        packs routes into the same channels: imu-array, lpddr4, m2-pcie left connections unrouted). Here, with
        every route legal, each connection re-routes hard with the preference on and keeps the new path if it
        costs no more: the same length and vias, fewer bends (run sets grid.TIE for this and every later pass).
        Pairs are skipped (coupling re-routes them next). Returns how many changed."""
        cand = [j for j in self.jobs if j["path"] is not None and j["net"] not in self.follow and j["net"] not in self.follow.values()]
        # batched by levels: a connection goes one level after every earlier one whose window (+ a footprint) it
        # overlaps, so connections that can see each other keep their order; each level re-routes together
        win = np.array([j["win"] for j in cand]).reshape(-1, 4)
        m, level = self.k_pad, np.zeros(len(cand), int)
        for n in range(1, len(cand)):
            a, b = win[n], win[:n]
            ov = (a[0] < b[:, 1] + m) & (b[:, 0] < a[1] + m) & (a[2] < b[:, 3] + m) & (b[:, 2] < a[3] + m)
            level[n] = level[:n][ov].max() + 1 if ov.any() else 0
        changed = 0
        for lv in range(level.max() + 1 if len(cand) else 0):
            if _late(t0, budget_s):
                break
            group = [j for j, x in zip(cand, level) if x == lv]
            old = [(j["path"], self._cost(j["path"], j)) for j in group]
            for j in group:
                j["path"] = None
            nets = {j["net"] for j in group}
            self._refresh(nets)
            area = lambda j: (j["win"][1] - j["win"][0]) * (j["win"][3] - j["win"][2])  # noqa: E731
            big = [j for j in group if CORRIDOR and area(j) > CORRIDOR_CELLS]  # alone, as before: the corridor route
            small = [j for j in group if not (CORRIDOR and area(j) > CORRIDOR_CELLS)]
            if small:
                self.route_batch(small, 1.0, hard=True)
            for j in big:
                self.route_batch([j], 1.0, hard=True)
            for j, (p, cost) in zip(group, old):
                if j["path"] is None or self._cost(j["path"], j) > cost + 1e-6:
                    j["path"] = p
                elif len(j["path"]) != len(p) or (j["path"] != p).any():
                    changed += 1
            self._refresh(nets)
        return changed

    # --- after routing: differential pairs side by side
    def _couple(self, t0: float, budget_s: float) -> int:
        """Pairs side by side: each pair's second net (N of P / N, by name) re-routes hard with cells right beside
        its partner's tracks at half cost (see _follow). Where less than half of it then runs beside P, P re-routes
        to follow N instead, kept if more of it runs alongside. Returns how many connections moved."""
        moved = 0
        for n, p in self.follow.items():
            if _late(t0, budget_s):
                break
            if any(id(j) in self.locked for j in self.by_net.get(n, [])):  # coupled on the empty board and held
                continue
            # a pair split across layers gets a layer preference and a looser cost cap (_follow); kept only if it ends
            # clearly more coupled and still matchable in length, else the pair is coupled as before (hdmi: joined a
            # layer, then 0.91 mm apart and tuning failed)
            if self._main_layer(n) != self._main_layer(p):
                start = (self._alongside(n, p), {id(j): j["path"] for k in (n, p) for j in self.by_net.get(k, [])})
                got = self._couple_pair(n, p, t0, budget_s, True)
                if self._alongside(n, p) >= start[0] + 0.05 and self._tune_pair(n, p):
                    moved += got
                    continue
                for k in (n, p):
                    for j in self.by_net.get(k, []):
                        j["path"] = start[1][id(j)]
                self._refresh({n, p})
            moved += self._couple_pair(n, p, t0, budget_s, False)
            if self._coupling(n, p) < ROOM_BELOW and not _late(t0, budget_s):
                moved += self._couple_with_room(n, p, t0, budget_s)
        return moved

    def _coupling(self, n: int, p: int) -> float:
        """How much of the pair runs side by side: the mean of _alongside both ways."""
        return (self._alongside(n, p) + self._alongside(p, n)) / 2

    def _couple_with_room(self, n: int, p: int, t0: float, budget_s: float) -> int:
        """A pair that an obstacle splits (one net each side of it: the SI board): one net re-routes with room for the
        other beside it on both sides (_make_room), then the other follows it. Each order is tried; kept if the pair
        ends clearly more coupled and still matchable in length. Returns how many connections moved."""
        start = (self._coupling(n, p), {id(j): j["path"] for k in (n, p) for j in self.by_net.get(k, [])})
        for a, c in ((p, n), (n, p)):
            got = self._make_room(a, c, t0, budget_s)
            if got:
                got += self._follow(c, a, t0, budget_s, side=True)
                if self._coupling(n, p) >= start[0] + 0.05 and self._tune_pair(n, p):
                    return got
            for k in (n, p):
                for j in self.by_net.get(k, []):
                    j["path"] = start[1][id(j)]
            self._refresh({n, p})
        return 0

    def _make_room(self, a: int, c: int, t0: float, budget_s: float) -> int:
        """Net a's connections re-route hard with room for net c's track beside them, on either side: a's required
        width grows by the pair gap and c's width each side, except near the pads and ends of both nets, where the
        pair breaks out. Each kept if it costs at most FOLLOW_CAP x its old route. Returns how many moved."""
        g, r, nets = self.g, self.b.rules, self.b.nets
        gap = max(r.pair_gap.get(nets[a], 0.0), g.classes[g.net_cls[a]], r.pair("track", "track"))
        room = math.ceil((gap + self.width[c]) / g.pitch - 1e-9) + self.must[c] + PAIR_BAND  # (c's own band slack)
        z = torch.zeros((g.H, g.W), device=self.dev)
        for j in self.by_net.get(a, []) + self.by_net.get(c, []):
            for cells in (j["src"], j["dst"]):
                t = torch.as_tensor(cells, device=self.dev).reshape(-1, 3)
                z[t[:, 1], t[:, 2]] = 1.0
        reach = math.ceil(max(NECK_REACH, 2 * (self.width[a] + gap + self.width[c])) / g.pitch)
        zone = _box_max(z[None], reach)[0] > 0
        if self.must[a]:
            zone |= self._escape(a)
        old_must, old_zone = self.must[a], self._zone.get(a)
        moved = 0
        for j in self.by_net.get(a, []):
            if _late(t0, budget_s):
                break
            if j["path"] is None or j.get("via_end"):
                continue
            old, old_cost = j["path"], self._cost(j["path"], j)
            j["path"] = None
            self._refresh({a})  # (with a's own width: the footprints must not see the wider one)
            self.must[a], self._zone[a] = old_must + room, zone
            try:
                self.route_batch([j], 0.0, hard=True)
            finally:
                self.must[a] = old_must
                if old_zone is None:
                    self._zone.pop(a, None)
                else:
                    self._zone[a] = old_zone
            if j["path"] is None or self._cost(j["path"], j) > FOLLOW_CAP * old_cost:
                j["path"] = old
            else:
                moved += 1
            self._refresh({a})
        return moved

    def _couple_pair(self, n: int, p: int, t0: float, budget_s: float, split: bool) -> int:
        """N follows P; where less than half of it then runs beside P, P follows N, kept if more runs alongside.
        split: with the layer preference and FOLLOW_CAP (_follow). Returns how many connections moved."""
        side = n in self.kept_tracks or p in self.kept_tracks  # (a kept half: the other stays on its own side)
        moved = self._follow(n, p, t0, budget_s, split, side)
        before = self._alongside(n, p)
        if before < 0.5:
            keep = {id(j): j["path"] for j in self.by_net.get(p, [])}
            got = self._follow(p, n, t0, budget_s, split, side)
            if got and self._alongside(p, n) <= before:
                for j in self.by_net.get(p, []):
                    j["path"] = keep[id(j)]
                self._refresh({p})
            else:
                moved += got
        return moved

    def _main_layer(self, k):
        """The layer most of net k's path cells are on (None: no path)."""
        cells = [j["path"][:, 0] for j in self.by_net.get(k, []) if j["path"] is not None]
        n = np.bincount(np.concatenate(cells), minlength=self.g.L).astype(float) if cells else np.zeros(self.g.L)
        for it in self.kept_tracks.get(k, []):  # kept tracks count by their length in cells
            n[self.b.copper.index(it.layers[0])] += sum(map(math.dist, it.pts, it.pts[1:])) / self.g.pitch
        return int(n.argmax()) if n.any() else None

    def _follow(self, a: int, b: int, t0: float, budget_s: float, split: bool = False, side: bool = False) -> int:
        """Net a's connections re-route hard beside net b (the band next to b's footprint at PAIR_BONUS), each
        kept if it costs at most 1.5x its old route (length + vias); FOLLOW_CAP x for a pair split across layers.
        side: the band only on the side of b where a ran before (_side_ok), so that a does not cross b to run on its
        far side. Returns how many moved."""
        moved = 0
        ref = [j["path"] for j in self.by_net.get(a, []) if j["path"] is not None] if side else []
        self._lead = {a: b}
        # the partner's main layer: a pair split across layers is not coupled at all (otter-iron: USB_P on B.Cu,
        # USB_N on F.Cu), and the band alone does not pull a net across (the vias): cells elsewhere cost PAIR_LAYER x,
        # where a's main layer is not b's
        lb = self._main_layer(b) if split else None  # (a pair on one layer already: the preference only distorts)
        self._pair_layer = lb if lb is not None and self._main_layer(a) != lb else None
        for j in self.by_net.get(a, []):
            if _late(t0, budget_s):
                break
            if j["path"] is None or j.get("via_end") or not self._has_copper(b):
                continue
            old, old_cost = j["path"], self._cost(j["path"], j)
            self._side = (id(j), self._side_ok(b, j["win"], ref)) if ref else None
            j["path"] = None
            self._refresh({a})
            try:
                self.route_batch([j], 0.0, hard=True, couple=True)
            finally:
                self._side = None
            cap = FOLLOW_CAP if self._pair_layer is not None else 1.5  # (a pair on one layer: as before)
            if j["path"] is None or self._cost(j["path"], j) > cap * old_cost:
                j["path"] = old
            else:
                moved += 1
            self._refresh({a})
        self._lead, self._pair_layer = {}, None
        return moved

    def _side_ok(self, b: int, win, ref: list) -> torch.Tensor | None:
        """(h, w) cells of the window on the side of net b's copper (routed paths and kept tracks) where the paths
        `ref` of its partner run: for each cell, the nearest point of b and b's direction there decide the side, and
        the partner's path cell nearest that point decides the wanted side. Layers are not told apart. None: no
        copper of b or no partner path near the window."""
        g, (i0, i1, j0, j1) = self.g, win
        M = 4 * PAIR_BAND + 2 + max(self.must, default=0) + int(math.ceil(max(self.b.rules.pair_gap.values(), default=0.0)
                                                                             / g.pitch))
        a0, a1, c0, c1 = max(0, i0 - M), min(g.H, i1 + M), max(0, j0 - M), min(g.W, j1 + M)
        pts = []  # b's centre points: (i, j, di, dj); the sign of a direction does not matter (see below)
        for j in self.by_net.get(b, []):
            P = j["path"]
            if P is not None and len(P) > 1:
                t = np.arange(len(P))
                d = P[np.minimum(t + 1, len(P) - 1)] - P[np.maximum(t - 1, 0)]
                pts.append(np.concatenate([P[:, 1:], d[:, 1:]], 1).astype(float))
        for it in self.kept_tracks.get(b, []):
            for (x0, y0), (x1, y1) in zip(it.pts, it.pts[1:]):
                n = max(2, int(math.dist((x0, y0), (x1, y1)) / (g.pitch / 2)) + 1)
                t = np.linspace(0.0, 1.0, n)
                ii, jj = np.round((y0 + t * (y1 - y0) - g.y0) / g.pitch), np.round((x0 + t * (x1 - x0) - g.x0) / g.pitch)
                pts.append(np.stack([ii, jj, np.full(n, y1 - y0), np.full(n, x1 - x0)], 1))
        if not pts:
            return None
        Q = np.concatenate(pts)
        Q = Q[(Q[:, 0] >= a0) & (Q[:, 0] < a1) & (Q[:, 1] >= c0) & (Q[:, 1] < c1)]
        R = np.concatenate(ref)
        R = R[(R[:, 1] >= a0) & (R[:, 1] < a1) & (R[:, 2] >= c0) & (R[:, 2] < c1)]
        if not len(Q) or not len(R):
            return None
        qi, qj = Q[:, 0].astype(int) - a0, Q[:, 1].astype(int) - c0
        free = np.ones((a1 - a0, c1 - c0), bool)
        free[R[:, 1] - a0, R[:, 2] - c0] = False
        _, (ni, nj) = ndimage.distance_transform_edt(free, return_indices=True)  # nearest partner path cell
        cross = lambda d, di, dj: np.sign(d[:, 1] * di - d[:, 0] * dj)  # noqa: E731  (di, dj: offset from the point)
        want = cross(Q[:, 2:], ni[qi, qj] - qi, nj[qi, qj] - qj)  # per point of b: the partner's side of it
        owner = np.full((a1 - a0, c1 - c0), -1)
        owner[qi, qj] = np.arange(len(Q))
        _, (oi, oj) = ndimage.distance_transform_edt(owner < 0, return_indices=True)  # nearest point of b
        q = owner[oi, oj]
        ci, cj = np.mgrid[a0:a1, c0:c1]
        here = cross(Q[q.ravel(), 2:], (ci - a0 - qi[q]).ravel(), (cj - c0 - qj[q]).ravel()).reshape(q.shape)
        ok = (here == want[q]) | (here == 0) | (want[q] == 0)
        return torch.as_tensor(ok[i0 - a0:i1 - a0, j0 - c0:j1 - c0], device=self.dev)

    def _alongside(self, a: int, b: int) -> float:
        """Share of net a's path cells in the band right beside net b's footprint (where _follow pulls it)."""
        paths = [j["path"] for j in self.by_net.get(a, []) if j["path"] is not None]
        if not paths or not self._has_copper(b):
            return 0.0
        g, P, m = self.g, np.concatenate(paths), PAIR_BAND + 1
        i0, i1 = max(0, int(P[:, 1].min()) - m), min(g.H, int(P[:, 1].max()) + m + 1)
        j0, j1 = max(0, int(P[:, 2].min()) - m), min(g.W, int(P[:, 2].max()) + m + 1)
        fm = self._partner_mask(a, b, (i0, i1, j0, j1))
        band = (F.max_pool2d(fm[None], 2 * PAIR_BAND + 1, 1, PAIR_BAND)[0] > 0) & (fm == 0)
        return float(band[torch.as_tensor(P[:, 0]), torch.as_tensor(P[:, 1] - i0), torch.as_tensor(P[:, 2] - j0)].float().mean())

    def _pair_lengths(self, n: int, p: int) -> tuple[float, float]:
        """quality.pair_lengths (mm) of nets n and p as they would be written now."""
        segs, vias = self.items({n, p})
        li = {c: k for k, c in enumerate(self.b.copper)}
        tracks = [(*s[:4], s[6], li[s[4]], s[5]) for s in segs]
        vias = [(x, y, self.b.rules.via(net, x, y)[0], net) for x, y, net in vias]
        names = {self.b.nets[n], self.b.nets[p]}
        for it in self.b.kept:  # kept copper of the pair counts too
            if it.net in names and it.kind == "track":
                tracks += [(*a, *c, it.width, li[it.layers[0]], it.net) for a, c in zip(it.pts, it.pts[1:])]
            elif it.net in names and it.kind == "via":
                vias.append((*it.pts[0], it.width, it.net))
        return pair_lengths(self.b, self.b.nets[n], self.b.nets[p], tracks, vias)

    def _tune_pairs(self, t0: float, budget_s: float, tol_mm: float = 0.1) -> int:
        """Equal lengths inside each pair (designers tune P / N to within 0.1 mm): the shorter net gets
        bumps (out k cells, along a few, back k, corners cut at 45 degrees) on its longest straight run, either side,
        where every new cell is free for it (hard) and no conflict results. Returns pairs tuned."""
        tuned = 0
        for n, p in self.follow.items():
            if time.monotonic() - t0 > budget_s:
                break
            tuned += self._tune_pair(n, p, tol_mm)
        return tuned

    def _tune_pair(self, n: int, p: int, tol_mm: float = 0.1) -> bool:
        """One pair's length tuning (see _tune_pairs): True if its nets end within tol_mm of each other."""
        for _ in range(8):  # a few bumps at most per pair
            ln, lp = self._pair_lengths(n, p)
            off = abs(ln - lp)
            if off <= tol_mm or not ln or not lp:
                break
            k_net = n if ln < lp else p
            jobs = [j for j in self.by_net.get(k_net, []) if j["path"] is not None and not j.get("via_end")]
            for j in sorted(jobs, key=lambda j: len(j["path"]), reverse=True):
                old = j["path"]
                if not self._bump(j, off / self.g.pitch):
                    continue
                a, b = self._pair_lengths(n, p)
                if abs(a - b) < off - 1e-6:
                    break
                j["path"] = old  # on a side branch: it adds nothing between the parts
                self._refresh({k_net})
            else:
                break
        ln, lp = self._pair_lengths(n, p)
        return abs(ln - lp) <= tol_mm

    def _net_length(self, k: int) -> float:
        segs, _ = self.items({k})
        return sum(math.dist(s[:2], s[2:4]) for s in segs)

    def _tune_groups(self, t0: float, budget_s: float, bumps: int = 32) -> int:
        """Length groups of a rules file: each shorter net of a group gets bumps (_bump) until it is within half the
        group's allowed skew of the longest. Only complete groups. Returns the groups that end within their skew."""
        applied = self.b.rules.rules_file or {}
        done = 0
        for grp in (x for x in applied.get("rules", []) if x["kind"] == "skew"):
            ks = [self.g.net_id[n] for n in grp["nets"] if n in self.g.net_id]
            if len(ks) < 2 or any(j["path"] is None for k in ks for j in self.by_net.get(k, [])):
                continue
            tol = grp["max_mm"] / 2
            L = {k: self._net_length(k) for k in ks}
            goal = max(L.values())
            for k in ks:
                for _ in range(bumps):
                    miss = goal - L[k]
                    if miss <= tol or time.monotonic() - t0 > budget_s:
                        break
                    jobs = [j for j in self.by_net.get(k, []) if j["path"] is not None and not j.get("via_end")]
                    for j in sorted(jobs, key=lambda j: len(j["path"]), reverse=True):
                        old = j["path"]
                        if not self._bump(j, miss / self.g.pitch):
                            continue
                        new = self._net_length(k)
                        if L[k] + 1e-6 < new <= goal + tol:
                            L[k] = new
                            break
                        j["path"] = old  # no longer, or now too long
                        self._refresh({k})
                    else:
                        break
            done += max(L.values()) - min(L.values()) <= grp["max_mm"] + 1e-9
        return done

    def _bump(self, j, missing: float) -> bool:
        """One bump adding about `missing` cells of length (at most 1 mm out) on one of j's longest straight runs,
        at its middle or a quarter in, either side: the first spot where it fits (a coupled pair's partner
        blocks one side of every run, so the middle of the longest alone often fails: otter-iron, gmsl). The two
        legs are track width + clearance apart, centre to centre, or more: closer, they short the bump out."""
        g, P, k_net = self.g, j["path"], j["net"]
        apart = self.width[k_net] + max(g.classes[g.net_cls[k_net]], self.b.rules.pair("track", "track"))  # mm
        step = np.diff(P, axis=0)
        same = step[:, 0] == 0
        runs, run = [], (0, 0)  # straight runs on one layer: (length, start) in path indices
        for t in range(1, len(step) + 1):
            if t < len(step) and same[t] and same[t - 1] and (step[t] == step[t - 1]).all():
                continue
            a = run[0]
            along = math.ceil(apart / (g.pitch * (SQ2 if abs(step[a, 1:]).sum() == 2 else 1.0)) - 1e-9)  # steps
            if same[a] and t - a >= along + 2 * (along // 3) + 2:
                runs.append((t - a, a, along))
            run = (t, t)
        if not runs:
            return False
        C, _ = self._costs([j], 0.0, True, couple=True)  # (couple: beside the partner at the pair's own distance)
        i0, _, j0, _ = j["win"]
        before = sum(len(c) for c in self.all_conflicts())
        Cn = C[0].cpu().numpy()
        for length, a, along, f in [(*run, f) for run in sorted(runs, reverse=True)[:6] for f in (2, 1, 3)]:
            d = step[a, 1:]
            unit = SQ2 if abs(d).sum() == 2 else 1.0
            for c in range(along // 3, -1, -1):  # the cut: smaller for a bump too low to hold it (each loses length)
                k = int(min(round((missing + 4 * c * unit * (2 - SQ2)) / (2 * unit)), round(1.0 / (g.pitch * unit))))
                if k >= 2 * c:
                    break
            if k < 1:
                return False
            mid = a + c + (length - along - 2 * c) * f // 4
            rest = np.concatenate([P[:a], P[a + length + 1:]])  # j's own path off this run
            if self._bump_at(j, P, mid, d, k, along, c, Cn, i0, j0, before, rest, apart):
                return True
        return False

    def _bump_at(self, j, P, mid, d, k, along, c, Cn, i0, j0, before, rest, apart) -> bool:
        """The bump out of P[mid] k cells, `along` cells on, back, corners cut c cells: on either side, kept where it fits and stays
        `apart` mm (centre to centre) from the net's other copper: `rest`, its other connections, vias and pads."""
        g, r, net = self.g, self.b.rules, j["net"]
        others = [o for o in self.by_net[net] if o is not j and o["path"] is not None]
        copper = np.concatenate([rest, *(o["path"] for o in others),
                                 *(g.pad_cells[q] for q, p in enumerate(self.b.pads) if g.net_id.get(p.net) == net)])
        vias = np.concatenate([self._vias(o) for o in (j, *others)])[:, 1:]
        via_apart = apart + (r.via(self.b.nets[net])[0] - self.width[net]) / 2
        for perp in (np.array([d[1], -d[0]]), np.array([-d[1], d[0]])):
            def cut(u, v):  # the 45-degree cut of a corner from direction u to v
                n = abs(u + v).max()
                return [(u + v) // n] * (c * n)
            steps = (cut(d, perp) + [perp] * (k - 2 * c) + cut(perp, d) + [d] * (along - 2 * c)
                     + cut(d, -perp) + [-perp] * (k - 2 * c) + cut(-perp, d))
            start = P[mid - c]
            seq = start[1:] + np.cumsum([[0, 0], *steps], axis=0)  # from P[mid - c] to P[mid + along + c]
            cells = np.insert(seq[1:-1], 0, start[0], axis=1)
            ii, jj = cells[:, 1] - i0, cells[:, 2] - j0
            if (ii < 0).any() or (jj < 0).any() or (ii >= Cn.shape[1]).any() or (jj >= Cn.shape[2]).any():
                continue
            if not np.isfinite(Cn[start[0], ii, jj]).all():
                continue
            if any(len(o) and (((cells[:, None, 1:] - o[None]) ** 2).sum(-1) < (d_mm / g.pitch) ** 2 - 1e-6).any()
                   for o, d_mm in ((copper[copper[:, 0] == start[0], 1:], apart), (vias, via_apart))):
                continue
            # diagonal steps: no corner cutting (both orthogonal cells free)
            q, r_ = seq[:-1], seq[1:]
            diag = (q != r_).all(1)
            ci = np.concatenate([np.stack([q[diag, 0], r_[diag, 1]], 1), np.stack([r_[diag, 0], q[diag, 1]], 1)]) - [i0, j0]
            if (ci < 0).any() or (ci[:, 0] >= Cn.shape[1]).any() or (ci[:, 1] >= Cn.shape[2]).any() or \
                    not np.isfinite(Cn[start[0], ci[:, 0], ci[:, 1]]).all():
                continue
            old, hung = P, self._hung(j)
            j["path"] = np.concatenate([P[:mid - c + 1], cells, P[mid + along + c:]])
            if not self._holds(j, hung):  # (another connection ends on this run)
                j["path"] = old
                continue
            self._refresh({j["net"]})
            if sum(len(c) for c in self.all_conflicts()) > before:
                j["path"] = old
                self._refresh({j["net"]})
                continue
            return True
        return False

    # --- after routing: shorter ways, joining the net's own copper (Steiner points)
    def _cost(self, p: np.ndarray, j) -> float:
        """Length in cells (diagonal sqrt 2) plus the via cost per via: what the search minimises without congestion."""
        d = np.abs(np.diff(p[:, 1:], axis=0))
        return float(np.where(d.sum(1) == 2, SQ2, d.sum(1)).sum() + self.via_cost * len(self._vias(j)))

    def _unvia(self, t0: float, budget_s: float, mult: float = UNVIA) -> int:
        """Vias negotiation kept as a cheap hop over another net's track (werkzeug: 22 short dips, 44 vias, against
        the designer's 3). With every route legal, each connection with a via re-routes alone, hard, around everything
        else, with the via cost raised mult times; the new path is kept if it has fewer vias and costs less at that
        price (one via less buys up to (mult - 1) via costs of extra length). Most hops are real crossings, so if that
        fails: a soft route (overlap allowed) names the connections in the way; with at most UNVIA_MOVE of them, they
        are ripped, j re-routes hard, then they do; kept if all route and the group has fewer vias and costs less at
        that price, else everything goes back. Pairs and connections tied to another's track never move.
        Returns how many vias went."""
        if mult <= 1:
            return 0
        # _improve can hang a connection on another's track (Steiner): neither end of such a tie may move
        tied = {a[1] for o in self.jobs for a in o.get("att", ()) if a[0] == "job"}
        tied |= {id(o) for o in self.jobs if any(a[0] == "job" for a in o.get("att", ()))}
        cand = [j for j in self.jobs if j["path"] is not None and len(self._vias(j)) and id(j) not in tied
                and j["net"] not in self.follow and j["net"] not in self.follow.values()]
        cand.sort(key=lambda j: -len(self._vias(j)))
        base, removed = self.via_cost, 0
        self.via_cost = base * mult
        try:
            fixed = lambda v: id(v) in tied or v["net"] in self.follow or v["net"] in self.follow.values()  # noqa: E731
            for j in cand:
                if _late(t0, budget_s):
                    break
                if j["path"] is None or not len(self._vias(j)):  # (moved as another's blocker meanwhile)
                    continue
                p = j["path"]
                n, cost = len(self._vias(j)), self._cost(p, j)
                j["path"] = None
                self._refresh({j["net"]})
                self.route_batch([j], 1.0, hard=True)
                if j["path"] is not None and len(self._vias(j)) < n and self._cost(j["path"], j) < cost - 1e-6:
                    removed += n - len(self._vias(j))
                    self._refresh({j["net"]})
                    continue
                # alone it can't: who is in the way of a one-layer path?
                j["path"] = None
                self.route_batch([j], 1.0)
                victims = self._blockers(j) if j["path"] is not None and len(self._vias(j)) < n else []
                if not victims or len(victims) > UNVIA_MOVE or any(fixed(v) for v in victims):
                    j["path"] = p
                    self._refresh({j["net"]})
                    continue
                group = [j] + victims
                old = {id(o): (o["path"] if o is not j else p, o["win"], o.get("grown", 0)) for o in group}
                n_old = sum(len(self._vias(o)) for o in victims) + n
                c_old = sum(self._cost(o["path"], o) for o in victims) + cost
                w = [o["win"] for o in group]  # all search the group's box: a moved track may need to go round j's end
                box = (min(x[0] for x in w), max(x[1] for x in w), min(x[2] for x in w), max(x[3] for x in w))
                for o in group:
                    o["path"], o["win"] = None, box
                nets = {o["net"] for o in group}
                self._refresh(nets)
                for o in group:  # j first: it takes the one-layer way, the others go round or over
                    self.route_batch([o], 1.0, hard=True)
                    while o["path"] is None and self._grow(o):  # going round can leave its window
                        self.route_batch([o], 1.0, hard=True)
                    self._refresh({o["net"]})
                ok = all(o["path"] is not None for o in group)
                n_new = sum(len(self._vias(o)) for o in group) if ok else n_old
                if ok and n_new < n_old and sum(self._cost(o["path"], o) for o in group) < c_old - 1e-6:
                    removed += n_old - n_new
                else:
                    for o in group:
                        o["path"], o["win"], o["grown"] = old[id(o)]
                self._refresh(nets)
        finally:
            self.via_cost = base
        return removed

    def _improve(self, t0: float, budget_s: float) -> int:
        """With every route legal: each 2-pin connection of a multi-pin net, in turn, is re-routed (hard, around
        everything else) from anywhere on one side of its net to anywhere on the other, pads and tracks alike
        (Steiner points), and kept if cheaper. Each connection records what its two ends attach to (a pad, or
        another connection's track); the sides come from walking those attachments without it, so they follow
        the copper, not the original pad tree. A connection something hangs on is not moved. Returns how many
        got better."""
        better = 0
        for k, jobs in self.by_net.items():
            if k in self.follow or k in self.follow.values():  # pairs: coupled and tuned already; a shortcut would undo it
                continue
            pairs = [j for j in jobs if not j.get("via_end") and j["pads"][0] != j["pads"][1]]
            if len(pairs) < 2 or any(j["path"] is None for j in pairs):
                continue
            byid = {id(o): o for o in pairs}
            rank = {id(o): n for n, o in enumerate(pairs)}
            for o in pairs:
                o.setdefault("att", (("pad", o["pads"][0]), ("pad", o["pads"][1])))
            for j in pairs:
                if _late(t0, budget_s):
                    return better
                if any(("job", id(j)) in o["att"] for o in pairs if o is not j):
                    continue  # something hangs on its track
                adj: dict = {}
                for o in pairs:
                    if o is not j:
                        for a in o["att"]:
                            adj.setdefault(("job", id(o)), set()).add(a)
                            adj.setdefault(a, set()).add(("job", id(o)))
                if self.b.kept:  # pads and terminals that kept copper joins are joined without any job
                    for a in [a for o in pairs for a in o["att"] if a[0] == "pad"]:
                        adj.setdefault(a, set()).add(("grp", self.group[a[1]]))
                        adj.setdefault(("grp", self.group[a[1]]), set()).add(a)

                def reach(start):
                    seen, todo = {start}, [start]
                    while todo:
                        for nb in adj.get(todo.pop(), ()):
                            if nb not in seen:
                                seen.add(nb)
                                todo.append(nb)
                    return seen

                side = reach(j["att"][0])
                if j["att"][1] in side:
                    continue  # its ends are joined without it (a loop): leave it
                rest = reach(j["att"][1])
                i0, i1, j0, j1 = j["win"]

                def copper(nodes):  # cells in the window, and which node each belongs to
                    cs, who = [], {}
                    # a fixed order (a set of ids would change from run to run): the first node owns a shared cell
                    for kind, x in sorted((n for n in nodes if n[0] != "grp"),
                                          key=lambda n: (n[0], n[1] if n[0] == "pad" else rank[n[1]])):
                        c = self.g.pad_cells[x] if kind == "pad" else byid[x]["path"]
                        c = c[(c[:, 1] >= i0) & (c[:, 1] < i1) & (c[:, 2] >= j0) & (c[:, 2] < j1)]
                        cs.append(c)
                        for cell in map(tuple, c.tolist()):
                            who.setdefault(cell, (kind, x))
                    return (np.concatenate(cs) if cs else np.zeros((0, 3), int)), who

                (src, a_who), (dst, b_who) = copper(side), copper(rest)
                if not len(src) or not len(dst):
                    continue
                old, old_cost = {x: j[x] for x in ("src", "dst", "path")}, self._cost(j["path"], j)
                j.update(src=src, dst=dst, path=None)
                self._refresh({k})
                self.route_batch([j], 0.0, hard=True)
                p = j["path"]
                if p is not None and len(p) > 1 and self._cost(p, j) < old_cost - 1e-6 \
                        and tuple(p[0].tolist()) in a_who and tuple(p[-1].tolist()) in b_who:
                    better += 1
                    j["att"] = (a_who[tuple(p[0].tolist())], b_who[tuple(p[-1].tolist())])
                    # a later pass may route j again. It must end where it ends now: the other copper of its side can move
                    # away, and a path from there would hang on nothing
                    j["src"], j["dst"] = (self.g.pad_cells[x] if kind == "pad" else end for (kind, x), end in zip(j["att"], (p[:1], p[-1:])))
                else:
                    j.update(old)
                self._refresh({k})
        return better

    def _hung(self, j) -> np.ndarray:
        """The cells (n, 3) where other connections of the net end on j's path or on one of its vias, and on no pad. A pass that
        moves j must keep them (_holds): _improve and _share_vias make such ends."""
        P, V, pads = j["path"], self._vias(j), self.g.pad_cells
        ends = [o["path"][e] for o in self.by_net[j["net"]] if o is not j and o["path"] is not None and len(o["path"]) for e in (0, -1)]
        if P is None or not ends:
            return np.zeros((0, 3), int)
        E = np.unique(np.array(ends), axis=0)
        E = E[(E[:, None] == P[None]).all(-1).any(1) | (E[:, None, 1:] == V[None, :, 1:]).all(-1).any(1)]
        if len(E):
            own = [pads[q] for q, p in enumerate(self.b.pads) if self.g.net_id.get(p.net) == j["net"] and len(pads[q])]
            E = E[~(E[:, None] == np.concatenate(own)[None]).all(-1).any(1)] if own else E
        return E

    def _holds(self, j, cells: np.ndarray) -> bool:
        """j's path still joins each of these cells (_hung): it passes through them, or it has a via there."""
        P, V = j["path"], self._vias(j)
        return P is not None and bool(((cells[:, None] == P[None]).all(-1).any(1)
                                       | (cells[:, None, 1:] == V[None, :, 1:]).all(-1).any(1)).all())

    def _share_vias(self, t0: float, budget_s: float) -> int:
        """A plane pad's own via beside another via of its net (within SHARE mm): the pad's track goes to that one
        instead, where that is clear and at most SHARE longer. Supplies other than ground keep theirs (current).
        Returns vias gone."""
        gone, hosts, near = 0, set(), SHARE / self.g.pitch
        for k in self.g.plane_mask:
            if _power(self.b.nets[k]) and not GROUND.search(self.b.nets[k]):
                continue
            jobs = self.by_net.get(k, [])
            for j in jobs:
                P = j["path"]
                if _late(t0, budget_s):
                    return gone
                if P is None or not j.get("via_end") or id(j) in hosts or len(self._vias(j)) != 1:
                    continue
                at = P[-1, 1:]
                if any(o is not j and o["path"] is not None and (o["path"][:, 1:] == at).all(1).any() for o in jobs):
                    continue  # something else runs through this via
                V, own = self._net_vias(k)
                d = np.hypot(*(V[:, 1:] - at).T) if len(V) else np.zeros(0)
                ok = (own != next(n for n, o in enumerate(jobs) if o is j)) & (d <= near)
                w = j["win"]  # (a target outside the search window indexes another cell, or crashes the GPU)
                ok &= (V[:, 1] >= w[0]) & (V[:, 1] < w[1]) & (V[:, 2] >= w[2]) & (V[:, 2] < w[3])
                if not ok.any():
                    continue
                old = {x: j[x] for x in ("dst", "path", "via_end")}
                length = self._cost(P, j) - self.via_cost
                dst = np.unique(np.concatenate([np.full((int(ok.sum()), 1), P[0, 0]), V[ok, 1:]], 1), axis=0)
                j.update(dst=dst, path=None, via_end=False)
                self._refresh({k})
                self.route_batch([j], 0.0, hard=True)
                p = j["path"]
                if p is not None and not len(self._vias(j)) and self._cost(p, j) <= length + near:
                    gone += 1
                    j["dst"] = p[-1:]  # (if j is routed again: only this via is sure to stay, see _hung)
                    hosts |= {id(jobs[n]) for n, v in zip(own[ok], V[ok]) if (v[1:] == p[-1, 1:]).all()}
                else:
                    j.update(old)
                self._refresh({k})
        return gone

    # --- planes cut by signal tracks
    def _islands(self, k: int) -> dict:
        """Per plane layer of net k: (labels of its pour as routed, the largest island's label). The pour is the
        plane outline minus other nets' claims and our footprints (stricter than KiCad's fill: +track/2)."""
        g, ci = self.g, self.g.net_cls[k]
        others = self._occ(k)[0].view(g.L, g.H, g.W).clone()
        f = self.foot.get(k)
        if f is not None:
            others.view(-1).index_add_(0, f[0], -torch.ones_like(f[0], dtype=torch.float))
        if self.apart is not None and k in self.apart.of:
            others += self.apart.window(k, (0, g.H, 0, g.W))[0]
        out = {}
        for l, area in g.plane_layers.get(k, {}).items():
            o = g.owner_t[ci, l]
            pour = (torch.as_tensor(area, device=self.dev) & ((o == FREE) | (o == k)) & (others[l] <= 0)).cpu().numpy()
            if self.b.rules.zone_min > 0:  # KiCad's fill drops necks thinner than the zone's minimum width
                pour = ndimage.binary_opening(pour, structure=gridmod._disk_np(self.b.rules.zone_min / 2 / g.pitch))
            lab, n = ndimage.label(pour, structure=np.ones((3, 3), int))
            if n:
                out[l] = (lab, int(np.bincount(lab.ravel())[1:].argmax()) + 1)
        return out

    def _repair_planes(self, t0: float, budget_s: float) -> None:
        """Signal tracks on a plane layer can cut its pour into islands; a plane-net via or through-hole pad on a
        small island connects to nothing. Fan-outs re-route to a via in the main island; through-hole pads get a
        track to it."""
        g, todo = self.g, []
        for k in g.plane_layers:
            isl = self._islands(k)
            if not isl:
                continue
            main = np.zeros((g.H, g.W), bool)
            for lab, m in isl.values():
                main |= lab == m
            fine = lambda cells: bool(main[cells[:, 1], cells[:, 2]].any())  # noqa: E731
            area = torch.as_tensor(main, device=self.dev)
            for j in list(self.by_net.get(k, [])):
                if j.get("via_end") and j["path"] is not None and not fine(j["path"][-1:]):
                    new = self._fanout(k, j["pads"][0], 4.0, area)
                    if len(new["dst"]):
                        todo.append((j, new))
            for q, p in enumerate(self.b.pads):
                cells = g.pad_cells[q]
                if g.net_id.get(p.net) != k or not (p.drill and len(p.layers) == g.L) or not len(cells) or fine(cells) \
                        or q in self._island_pads:  # (has its repair track already: run calls this more than once)
                    continue
                l = next(iter(isl))
                for reach in (4.0, 12.0):
                    m = int(reach / g.pitch)
                    i0, i1 = max(0, cells[:, 1].min() - m), min(g.H, cells[:, 1].max() + m + 1)
                    j0, j1 = max(0, cells[:, 2].min() - m), min(g.W, cells[:, 2].max() + m + 1)
                    ii, jj = np.nonzero(isl[l][0][i0:i1, j0:j1] == isl[l][1])
                    if len(ii):
                        break
                if len(ii):  # a track from the pad onto the main island of the pour
                    todo.append(({"net": k, "src": cells, "dst": np.stack([np.full(len(ii), l), ii + i0, jj + j0], 1),
                                  "win": (int(i0), int(i1), int(j0), int(j1)), "pads": (q, q), "path": None, "island": True}, None))
        for j, new in todo:  # one at a time, the budget checked before anything changes
            if _late(t0, budget_s):
                break
            if new is None:
                self._island_pads.add(j["pads"][0])
                self.jobs.append(j)
                self.by_net.setdefault(j["net"], []).append(j)
            else:
                old, hung = {x: j[x] for x in new}, self._hung(j)
                j.update(new)  # (path None: its old route leaves the occupancy)
                self._refresh({j["net"]})
            self.route_batch([j], 1000.0, hard=True)
            if j["path"] is None and self._loosen(j, 1):
                self.route_batch([j], 1000.0, hard=True)
            if new is not None and not self._holds(j, hung):
                j.update(old)  # no way into the main island, or another pad's track would lose this via: keep the old fan-out
            self._refresh({j["net"]})

    def quality(self, segs, vias) -> dict:
        """Route quality beyond DRC: length, vias, necked share, nets below their netclass width, plane left whole."""
        g, r = self.g, self.b.rules
        length = sum(math.dist(s[:2], s[2:4]) for s in segs)
        neck = sum(math.dist(s[:2], s[2:4]) for s in segs if s[6] < r.track)
        routed = {self.b.nets[j["net"]] for j in self.jobs if j["path"] is not None}
        gaps = {}  # pairs whose class asks for a gap: the share of the length at it, and the length closer
        for a, c in self.pairs:
            want = r.pair_gap.get(a)
            one, two = ([s for s in segs if s[5] == n] for n in (a, c))
            if not want or not one or not two:
                continue
            P = _samples(one)
            S = np.array([s[:4] for s in two], float)
            k = P[:, 3].astype(int)
            d = _pt_seg(P[:, :2], S) - (np.array([s[6] for s in one])[k][:, None] + np.array([s[6] for s in two])[None]) / 2
            d[np.array([s[4] for s in one])[k][:, None] != np.array([s[4] for s in two])[None]] = np.inf
            d, total = d.min(1), P[:, 2].sum()
            gaps[f"{a}/{c}"] = {"gap_mm": want,
                               "held": round(float(P[(d > want - 0.01) & (d < want + PAIR_BAND * g.pitch + 0.01), 2].sum() / total), 2),
                               "closer_mm": round(float(P[d < want - 0.01, 2].sum()), 2)}
        return {"length_mm": round(length, 1), "vias": len(vias), "neck_share": round(neck / max(length, 1e-9), 3),
                "pair_gap": gaps,
                "netclass_wider": sorted(n for n, w in r.net_width.items() if n in routed and w > r.track + 1e-9),
                "below_class_width": {n: mm for n in sorted(routed) if (mm := round(sum(
                    math.hypot(s[2] - s[0], s[3] - s[1]) for s in segs if s[5] == n and s[6] < min(
                        r.net_width.get(n, 0.0), r.net_layer_max.get(n, {}).get(s[4], math.inf)) - 1e-9), 2))},  # their netclass asks for more
}

    # --- geometry
    def items(self, nets=None) -> tuple[list, list]:
        """(segments [(x1, y1, x2, y2, layer, net, width)], vias [(x, y, net)]) from the paths: cell steps, merged
        while direction and width stay the same; a step touching a neck cell is narrow. nets: only these net ids. The whole board
        (nets None) comes without loose track ends (trim.py)."""
        g, r, segs, vias = self.g, self.b.rules, set(), set()
        r.via_at = self.small.at(self) if self.small is not None else {}
        for j in self.jobs:
            p = j["path"]
            if p is None or (nets is not None and j["net"] not in nets):
                continue
            net = self.b.nets[j["net"]]
            vias |= {(*g.xy(c[1], c[2]), net) for c in self._vias(j)}
            lv, wk = (self._levels(j["net"], p, j.get("wide")) if len(p) else []), self.width[j["net"]]
            # a tuning profile's width per layer is KiCad's maximum there; routed with the normal footprints (room for
            # the wider track), written no wider than the profile
            cap = r.net_layer_max.get(net, {})
            more = j["step"][1] if j.get("step") is not None and j["step"][0] is p else None  # (_widen)
            run = None  # [first cell, last cell, step, width]
            for t in range(1, len(p) + 1):
                step = tuple(p[t][1:] - p[t - 1][1:]) if t < len(p) and p[t][0] == p[t - 1][0] else None
                level = min(lv[t - 1], lv[t]) if step else 1
                w = (r.neck, r.track, wk)[level]
                if level == 1 and step and more is not None:  # (a cell at the whole width fits every step)
                    a, c = (more[x] if lv[x] == 1 else self.extra[j["net"]] for x in (t - 1, t))
                    w = round(r.track + 2 * min(a, c) * g.pitch, 4)
                w = min(w, cap.get(self.b.copper[p[t - 1][0]], math.inf))
                if run and step == run[2] and w == run[3]:
                    run[1] = t
                    continue
                if run:
                    a, b = p[run[0]], p[run[1]]
                    segs.add((*g.xy(a[1], a[2]), *g.xy(b[1], b[2]), self.b.copper[a[0]], net, run[3]))
                run = [t - 1, t, step, w] if step else None
        for q, (l, pts, w) in g.escapes.items():  # a fine-pitch pin's exact escape, where a route starts at its end
            k, end = g.net_id[self.b.pads[q].net], g.pad_cells[q][0]
            if (nets is None or k in nets) and \
                    any(j["path"] is not None and (j["path"] == end).all(1).any() for j in self.by_net.get(k, [])):
                w = min(w, r.net_layer_max.get(self.b.nets[k], {}).get(self.b.copper[l], math.inf))
                segs |= {(*a, *e, self.b.copper[l], self.b.nets[k], w) for a, e in zip(pts, pts[1:])}
        segs, kept = sorted(segs), []
        of = lambda v: r.via(v[2], *v[:2])  # noqa: E731
        for size in sorted({of(v) for v in vias}):  # (vias merge within a net, so size by size)
            segs, some = merge_vias(segs, sorted(v for v in vias if of(v) == size), size[1] + r.hole_to_hole, size[0], r.neck)
            kept += some
        vias = sorted(kept)
        segs = drop_doubles(split_at_tees(segs))
        if nets is None:  # (a part of the board serves only to measure lengths)
            # what rejoin.py added can end on copper that only the written board has: those ends stay
            hold = [g.xy(*j["path"][e][1:]) for j in self.jobs if j.get("rejoin") and j["path"] is not None for e in (0, -1)]
            segs = split_at_tees(trim(self.b, segs, vias, hold))  # (a shortened track can end on the middle of another)
        return segs, vias


def _octile_clear(old: np.ndarray, lv: np.ndarray, i0: int, j0: int, keep=(False, False)):
    """A path (n, 3) from old[0] to old[-1] on their layer with one 45-degree bend that is clear in `lv` (level grid
    of the window at i0, j0) and has no more cells under any width level than `old`; None if neither bend does.
    keep: (first, last) steps stay as they were: a branch meets there, at the angle it has."""
    l, a, b = int(old[0, 0]), old[0, 1:], old[-1, 1:]
    d = b - a
    n, m = int(np.abs(d).min()), int(np.abs(d).max())
    diag = np.sign(d)
    straight = np.where(np.abs(d) == m, diag, 0)
    was = lv[old[:, 0], old[:, 1] - i0, old[:, 2] - j0]
    for steps in ([diag] * n + [straight] * (m - n), [straight] * (m - n) + [diag] * n):
        if not steps:
            return None
        if (keep[0] and (steps[0] != old[1, 1:] - a).any()) or (keep[1] and (steps[-1] != b - old[-2, 1:]).any()):
            continue
        q = a + np.concatenate([[[0, 0]], np.cumsum(steps, axis=0)])
        qi, qj = q[:, 0] - i0, q[:, 1] - j0
        if qi.min() < 0 or qj.min() < 0 or qi.max() >= lv.shape[1] or qj.max() >= lv.shape[2]:
            continue
        got = lv[l, qi, qj]
        s = np.diff(q, axis=0)
        c = np.nonzero((s != 0).all(1))[0]  # a diagonal step: both cells it cuts past must be passable too
        cut = np.concatenate([lv[l, qi[c], qj[c + 1]], lv[l, qi[c + 1], qj[c]]])
        if got.min() >= 0 and (not len(cut) or cut.min() >= 0) and all((got < w).sum() <= (was < w).sum() for w in (1, 2)):
            return np.concatenate([np.full((len(q), 1), l, old.dtype), q.astype(old.dtype)], 1)
    return None


def split_at_tees(segs):
    """Segments another track of the same net and layer ends on (a Steiner join from _improve) are split there:
    KiCad's DRC calls a track end on the middle of another track dangling (it joins tracks end to end)."""
    groups: dict = {}
    for k, s in enumerate(segs):
        groups.setdefault((s[4], s[5]), []).append(k)
    out = []
    for ks in groups.values():
        S = np.array([segs[k][:4] for k in ks], float)
        E = np.unique(np.concatenate([S[:, :2], S[:, 2:]]), axis=0)  # every track end of the group
        a, d = S[:, None, :2], (S[:, 2:] - S[:, :2])[:, None]
        w = E[None] - a
        cross = np.abs(d[..., 0] * w[..., 1] - d[..., 1] * w[..., 0])
        L2 = (d ** 2).sum(-1)
        t = (w * d).sum(-1) / np.maximum(L2, 1e-18)
        inside = (cross <= 1e-6 * np.sqrt(L2)) & (t > 1e-9) & (t < 1 - 1e-9)  # (segment k, end e) strictly inside
        for row, k in enumerate(ks):
            cut = sorted(t[row][inside[row]])
            if not cut:
                out.append(segs[k])
                continue
            x1, y1, x2, y2, *rest = segs[k]
            pts = [(x1, y1)] + [(x1 + c * (x2 - x1), y1 + c * (y2 - y1)) for c in cut] + [(x2, y2)]
            out += [(*p, *q, *rest) for p, q in zip(pts, pts[1:])]
    return sorted(out)


def drop_doubles(segs):
    """One segment per pair of ends, layer and net, the widest: where two connections of a net run along each other
    (they join near a pad), split_at_tees cuts both at the same points and the shared pieces would be written twice."""
    out: dict = {}
    for s in segs:
        a, c = sorted([(round(s[0], 4), round(s[1], 4)), (round(s[2], 4), round(s[3], 4))])
        if (k := (a, c, s[4], s[5])) not in out or s[6] > out[k][6]:
            out[k] = s
    return sorted(out.values())


def merge_vias(segs, vias, lim: float, via_d: float, least: float = math.inf):
    """Same-net vias closer than lim (centre to centre) become one: the dropped via's tracks get a stub to the kept
    one. Only where every stub stays inside the two via pads (no new copper near other nets): a wide track gets a stub
    as narrow as that asks, down to `least` (moteus-r5: 0.5 mm tracks on 0.458 mm vias). Never a via no
    track ends at (a pad's own via, e.g. in a thermal pad): those stay (shortcut: a hole_to_hole error then
    remains; keep same-net vias apart while routing if a board shows it)."""
    ends: dict = {}
    for s in segs:
        for xy in (s[:2], s[2:4]):
            ends.setdefault((*xy, s[5]), {})[s[4]] = s[6]
    kept, extra = [], []
    for x, y, n in vias:
        d, a, b = min(((math.dist((x, y), v[:2]), *v[:2]) for v in kept if v[2] == n), default=(INF, 0, 0))
        mine = ends.get((x, y, n), {})
        waist = math.sqrt(max(via_d * via_d / 4 - d * d / 4, 0.0))  # half-width of the two pads' overlap, mid-way
        slim = math.floor(2 * waist * 1e4) / 1e4
        if d >= lim or not mine or any(w > slim and slim < least for w in mine.values()):
            kept.append((x, y, n))
            continue
        extra += [(x, y, a, b, lay, n, min(w, slim)) for lay, w in sorted(mine.items())]
    return sorted(segs + extra), kept


def _drop_children(text: str, heads: tuple[str, ...]) -> str:
    """An s-expression's text without its direct children of the given heads (layout of the rest kept)."""
    out, i, depth, skip_from = [], 0, 0, None
    k, n, in_str = 0, len(text), False
    while k < n:
        ch = text[k]
        if in_str:
            if ch == "\\":
                k += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
            if depth == 2 and skip_from is None and any(text.startswith(h, k + 1) and not (text[k + 1 + len(h)].isalnum() or text[k + 1 + len(h)] == "_") for h in heads):
                out.append(text[i:k])
                skip_from = k
        elif ch == ")":
            if depth == 2 and skip_from is not None:
                i, skip_from = k + 1, None
            depth -= 1
        k += 1
    out.append(text[i:])
    return "".join(out)


def stitching_that_fits(kept, segs, vias, rules: bmod.Rules, g: Grid | None = None) -> list:
    """The design's stitching vias for the written board: those in pads (routed around) and the free-standing ones
    that clear our copper. With the router's grid, a colliding one moves to the nearest legal spot (its entry then
    ends with the old (x, y)), unless it stands on a pad of its net or another via of its net is within STITCH_GAP (it
    is not needed then); the others are dropped."""
    S = np.array([s[:4] for s in segs], float).reshape(-1, 4)
    Sw = np.array([s[6] for s in segs], float)
    Sn, Si = np.unique(np.array([s[5] for s in segs], str), return_inverse=True)  # net names, index per track
    Slo, Shi = np.minimum(S[:, :2], S[:, 2:]), np.maximum(S[:, :2], S[:, 2:])  # each track's box, to skip far ones
    seen: dict = {}  # the arrays of one `others` list (it stays the same over many calls of clear)

    def gaps(n, nets, kind):  # per net of `nets`: the clearance between a via of net n and `kind` copper of it
        return np.array([max(rules.clr(n), rules.clr(o), rules.pair(kind, "via"), rules.between(n, o)) for o in nets])

    def arrays(others):
        if seen.get("id") is not others:
            on, oi = np.unique(np.array([o[4] for o in others], str), return_inverse=True)
            seen.update(id=others, V=np.array([o[:2] for o in others], float).reshape(-1, 2),
                        d=np.array([o[2] for o in others], float), dr=np.array([o[3] for o in others], float),
                        on=on, oi=oi)
        return seen

    def clear(P, v, others):  # which of the points P (n, 2) via v may stand on, beside our tracks and `others` vias
        size, drill, n = v[2:5]
        ok = np.ones(len(P), bool)
        lo, hi = P.min(0), P.max(0)
        if len(S):
            need_s = np.maximum(size / 2 + gaps(n, Sn, "track")[Si], drill / 2 + rules.hole_clearance) + Sw / 2
            need_s = np.where(Sn[Si] == n, -np.inf, need_s)
            reach = need_s.max() - 1e-4
            near = np.nonzero(np.all((Shi >= lo - reach) & (Slo <= hi + reach), 1))[0]  # others cannot be that close
            if len(near):
                ok &= ~(_pt_seg(P, S[near]) < need_s[near] - 1e-4).any(1)
        if others:
            o = arrays(others)
            d, dr = o["d"], o["dr"]
            apart = np.maximum(np.maximum(size / 2 + d / 2 + gaps(n, o["on"], "via")[o["oi"]],
                                          drill / 2 + rules.hole_clearance + d / 2),
                               dr / 2 + rules.hole_clearance + size / 2)
            need_v = np.maximum(drill / 2 + dr / 2 + rules.hole_to_hole, np.where(o["on"][o["oi"]] == n, -np.inf, apart))
            reach = need_v.max() - 1e-4
            near = np.nonzero(np.all((o["V"] >= lo - reach) & (o["V"] <= hi + reach), 1))[0]
            if len(near):
                dv = np.hypot(*np.moveaxis(P[:, None] - o["V"][near][None], -1, 0))
                ok &= ~(dv < need_v[near] - 1e-4).any(1)
        return ok

    ours = [(x, y, *rules.via(n, x, y), n) for x, y, n in vias]
    out, hit = [], []
    for v in kept:
        (out if v[5] or clear(np.array([v[:2]]), v, ours)[0] else hit).append(v)
    for v in hit if g is not None else ():
        others = ours + [w[:5] for w in out]
        same = np.array([o[:2] for o in others if o[4] == v[4]], float).reshape(-1, 2)

        def apart(P):  # no via of its net within STITCH_GAP
            return ~(np.hypot(*np.moveaxis(P[:, None] - same[None], -1, 0)) < STITCH_GAP).any(1)

        if not apart(np.array([v[:2]]))[0]:
            continue  # redundant: a via of its net already joins the layers here
        spot = _stitch_spot(g, v, lambda P: clear(P, v, others) & apart(P))
        if spot is not None:
            out.append((*spot, *v[2:6], v[:2]))
    return out


def loose_kept_vias(kept, drc, tol: float = 0.002) -> list:
    """The kept stitching and thermal vias in `kept` that the DRC `drc` reports as open (cut off their pour) or dangling
    (joined on one layer only: they join nothing, so taking them out cannot open a connection). Our own vias are not in
    `kept`. A via on a pad of its net goes too when dangling, but stays when only reported open."""
    def at(items):
        return [(i["pos"]["x"], i["pos"]["y"]) for i in items if i.get("description", "").startswith("Via")]

    opened = [p for u in drc.unconnected for p in at(u.get("items", []))]
    dangling = [p for e in drc.errors if e.get("type") == "via_dangling" for p in at(e.get("items", []))]
    near = lambda v, pts: any(abs(v[0] - x) <= tol and abs(v[1] - y) <= tol for x, y in pts)  # noqa: E731
    return [v for v in kept if near(v, dangling) or not v[5] and near(v, opened)]


def _stitch_spot(g: Grid, v, clear, reach: float = 2.5):
    """The nearest point to via v, within `reach` mm, where the router's via raster allows its net a via (pads, edge,
    keep-outs, holes), inside the net's pour on every layer v was in it, and `clear` of our copper. None: nowhere."""
    x, y, size, drill, net, _ = v
    b, k = g.board, g.net_id.get(net)
    if k is None:
        return None
    # on its own net's pad (a thermal via near the end of a long one, which board.in_pad's circle misses): never moved
    if any(p.net == net and pad_dist(p, np.array([x]), np.array([y]))[0] <= 0 for p in b.pads):
        return None

    def poured(layer, P):  # inside an outline of the net's pour, not cut out by a higher pour or a no-pour area
        inside = lambda q: MplPath(q).contains_points(P)  # noqa: E731
        out = np.zeros(len(P), bool)
        for n, ls, poly, prio in b.zones:
            if n == net and layer in ls:
                m = inside(poly)
                for n2, ls2, q, pr in b.zones:
                    if n2 != net and layer in ls2 and pr > prio:
                        m &= ~inside(q)
                out |= m
        for lays, q in b.no_pour:
            if layer in lays:
                out &= ~inside(q)
        return out

    layers = [l for l in b.copper if poured(l, np.array([[x, y]]))[0]]
    if not layers:
        return None
    # the raster is for our via size: a larger one needs that much more room all round
    vd, vh = b.rules.via(net)
    e = math.ceil(max(0.0, size - vd, drill - vh) / 2 / g.pitch - 1e-9)
    (i, j), m = g.cell(x, y), int(reach / g.pitch) + e
    i0, j0 = max(0, i - m), max(0, j - m)
    for raster in g.owner_vs[:2]:  # clear of SMD pads first, else with the ring over a pad's edge
        o = raster[g.net_cls[k], i0:i + m + 1, j0:j + m + 1].cpu().numpy()
        ok = (o == FREE) | (o == k)
        if e:
            ok = ndimage.binary_erosion(ok, gridmod._disk_np(e))
        ii, jj = np.nonzero(ok)
        P = np.round(np.stack([g.x0 + (jj + j0) * g.pitch, g.y0 + (ii + i0) * g.pitch], 1), 4)
        d = np.hypot(P[:, 0] - x, P[:, 1] - y)
        P = P[np.argsort(d, kind="stable")][:int((d <= reach).sum())]
        for layer in layers:
            P = P[poured(layer, P)]
        for p in b.pads:  # not into an SMD pad it was not in already (solder wicks down it), exposed pads included
            if len(P) and not p.drill and math.dist((x, y), (p.x, p.y)) <= reach + drill + math.hypot(p.w, p.h) / 2 \
                    and pad_dist(p, np.array([x]), np.array([y]))[0] > 0:
                P = P[pad_dist(p, P[:, 0], P[:, 1]) > drill / 2]
        for a in range(0, len(P), 256):  # in chunks, nearest first: most are found in the first
            good = np.nonzero(clear(P[a:a + 256]))[0]
            if len(good):
                return float(P[a + good[0], 0]), float(P[a + good[0], 1])
    return None


SPOKE_WAYS = 32  # directions of a spoke that are tried from each start
SPOKE_GAP = 0.05  # mm of bare board that a spoke must cross between the pad and the pour


def _spoke_starts(p, w: float) -> list[tuple[float, float]]:
    """Where on pad p a spoke of width w may start: its centre first, then points near its edge. A pad with a track on
    its axis, or a long one, often has room beside the centre only."""
    a = math.radians(p.angle)
    out = [(p.x, p.y)]
    for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
        x, y = sx * max(p.w / 2 - w, 0), sy * max(p.h / 2 - w, 0)
        q = p.x + x * math.cos(a) + y * math.sin(a), p.y - x * math.sin(a) + y * math.cos(a)
        if q not in out and pad_dist(p, np.array([q[0]]), np.array([q[1]]))[0] <= -w / 2:
            out.append(q)
    return out


def _zone_fill(board: Path, uid: str, b: bmod.Board) -> tuple[dict[int, list], float]:
    """The filled polygons of one zone of a written board, {layer index: [path]}, and its gap around a pad (mm)."""
    out: dict[int, list] = {}
    gap = 0.0
    for z in sexpr.parse(Path(board).read_text(encoding="utf-8")).children("zone"):
        if bmod._uid(z) == uid:
            gap = bmod._f(z.child("fill").child("thermal_gap") if z.child("fill") is not None else None)
            for f in z.children("filled_polygon"):
                lay, pts = sexpr.unquote(f.child("layer")[1]), bmod._pts(f.child("pts"))
                if lay in b.copper and len(pts) >= 3:
                    out.setdefault(b.copper.index(lay), []).append(MplPath(np.array(pts)))
    return out, gap


def thermal_spokes(board: Path, errors: list[dict], g: Grid, reach: float = 2.0) -> list:
    """For each starved thermal in `errors`: a straight track from the pad into its net's pour, which KiCad
    counts as one more spoke (our own track often stops short of the fill, or is cut at a tee). Only into a filled piece
    that reaches another pad or via of the net, or a track that leads out of it: a pocket ending at this pad carries
    nothing. `board` is the written board with its pours filled."""
    from .quality import _copper
    b, r = g.board, g.board.rules
    is_zone = lambda i: i.get("description", "").startswith("Zone")  # noqa: E731
    todo = [(b.copper_layer(m[1]), i["pos"], next((z.get("uuid") for z in v["items"] if is_zone(z)), None))
            for v in errors if v.get("type") == "starved_thermal"
            and (m := re.search(r"layer ([^;)]+)", v.get("description", "")))
            for i in v.get("items", []) if not is_zone(i)]
    if not todo:
        return []
    tracks, vias, fills = _copper(board, b)
    drills = {(round(x, 3), round(y, 3)): d for x, y, _, d, *_ in b.kept_vias} | {
        (round(it.pts[0][0], 3), round(it.pts[0][1], 3)): it.drill for it in b.kept if it.kind == "via"} | {
        (round(x, 3), round(y, 3)): h for (_, x, y), (_, h) in r.via_at.items()}  # (else ours, as its net class has it)
    out = []
    for layer, pos, zone in todo:
        li, at = b.copper.index(layer), (pos["x"], pos["y"])
        p = next((q for q in b.pads if layer in q.layers and math.dist((q.x + q.hole_off[0], q.y + q.hole_off[1]), at) < 0.01), None)
        k = g.net_id.get(p.net) if p is not None else None
        if k is None:
            continue
        # the net's tracks on this layer that do not start at this pad, their ends in a row
        away = np.array([t[:4] for t in tracks if t[5] == li and t[6] == p.net], float).reshape(-1, 4)
        off = lambda E: pad_dist(p, E[:, 0], E[:, 1]) > 0  # noqa: E731
        a_off, e_off = off(away[:, :2]), off(away[:, 2:])
        # one that starts at the pad, crosses the fill and ends behind it leads out of it too (olimex-esp32-poe2)
        own = np.concatenate([away[a_off < e_off], away[e_off < a_off][:, [2, 3, 0, 1]]])
        along = own[:, None, :2] + np.linspace(0, 1, 20)[None, :, None] * (own[:, 2:] - own[:, :2])[:, None]
        away = away[a_off & e_off]

        def leads(path):
            if (path.contains_points(away[:, :2]) != path.contains_points(away[:, 2:])).any():
                return True
            through = path.contains_points(along.reshape(-1, 2)).reshape(along.shape[:2])
            return bool((through.any(1) & ~through[:, -1]).any())

        def on_via(path):  # the ring of a via of the net touches the fill, its centre can lie outside
            rim = np.concatenate([path.vertices, path.vertices[:1]])
            return any(n == p.net and (path.contains_point((x, y)) or _pt_seg(
                np.array([[x, y]]), np.concatenate([rim[:-1], rim[1:]], 1)).min() < d / 2) for x, y, d, n in vias)
        pours = [path for net, path in fills.get(li, []) if net == p.net and (
            on_via(path) or leads(path)
            or any(q is not p and q.net == p.net and layer in q.layers  # (a solid pad lies in it, a spoke ends on it)
                   and (path.contains_point((q.x, q.y)) or pad_dist(q, *path.vertices.T).min() <= 0) for q in b.pads))]
        # KiCad counts a track that starts at the pad and ends in the fill of the zone that it names: a teardrop, or
        # another zone of the net, does not count
        named, wide = _zone_fill(board, zone, b) if zone else ({}, 0.0)
        if named.get(li):
            filled = named[li]
            pours = [q for q in pours if any(len(q) == len(o) and np.allclose(q.vertices, o.vertices) for o in filled)]
        else:
            filled = [path for net, path in fills.get(li, []) if net == p.net]
        w, step = r.neck, g.pitch / 2
        far = math.hypot(p.w, p.h) / 2 + reach + 1.0
        S = [t for t in tracks if t[5] == li and t[6] != p.net and _pt_seg(np.array([[p.x, p.y]]), np.array([t[:4]], float))[0, 0] < far + t[4]]
        V = [v for v in vias if v[3] != p.net and math.dist(v[:2], (p.x, p.y)) < far + v[2]]
        S_xy = np.array([t[:4] for t in S], float).reshape(-1, 4)
        S_need = np.array([max(r.clr(p.net), r.clr(t[6]), r.between(p.net, t[6]), r.pair("track", "track")) + (w + t[4]) / 2 for t in S])
        V_xy = np.array([v[:2] for v in V], float).reshape(-1, 2)
        V_need = np.array([max(max(r.clr(p.net), r.clr(v[3]), r.between(p.net, v[3]), r.pair("track", "via")) + v[2] / 2,
                               r.hole_clearance + drills.get((round(v[0], 3), round(v[1], 3)), r.via(v[3])[1]) / 2) + w / 2 for v in V])
        owner = g.owner_n[g.net_cls[k], li].cpu().numpy()
        t, best = np.arange(0.0, reach, step), None
        deep = int(math.ceil(0.1 / step))  # 0.1 mm into the fill, not just touching it
        turn = np.arange(SPOKE_WAYS) * 2 * math.pi / SPOKE_WAYS
        for x0, y0 in _spoke_starts(p, w):
            P = np.array([x0, y0]) + t[None, :, None] * np.stack([np.cos(turn), np.sin(turn)], -1)[:, None]
            Q = P.reshape(-1, 2)
            i = np.clip(np.round((Q[:, 1] - g.y0) / g.pitch).astype(int), 0, g.H - 1)
            j = np.clip(np.round((Q[:, 0] - g.x0) / g.pitch).astype(int), 0, g.W - 1)
            ok = (owner[i, j] == FREE) | (owner[i, j] == k)
            ok &= ~(_pt_seg(Q, S_xy) < S_need - 1e-4).any(1)
            ok &= ~(np.hypot(*np.moveaxis(Q[:, None] - V_xy[None], -1, 0)) < V_need - 1e-4).any(1)
            away_from_pad = pad_dist(p, Q[:, 0], Q[:, 1])
            out_of_pad = away_from_pad > 0
            inside, poured = np.zeros(len(Q), bool), np.zeros(len(Q), bool)
            for path in pours:
                inside |= path.contains_points(Q)
            for path in filled:
                poured |= path.contains_points(Q)
            inside &= out_of_pad
            # a track that lies on a spoke of the pour, or ends in one, adds nothing: it must cross the gap around the
            # pad, at least half of it beside the pour, and end in the pour behind the gap
            inside &= away_from_pad >= wide
            gap = (out_of_pad & ~poured).reshape(P.shape[:2]).cumsum(1) * step
            ok, inside, out_of_pad = (m.reshape(P.shape[:2]) for m in (ok, inside, out_of_pad))
            for d in range(SPOKE_WAYS):
                for e in range(deep, len(t) if ok[d].all() else int(np.argmin(ok[d]))):
                    if inside[d, e - deep:e + 1].all():
                        # the shortest; of two alike, one at 45 degrees from the centre
                        cost = (out_of_pad[d, :e + 1].sum() + 2 * (d % (SPOKE_WAYS // 8) > 0) + 2 * ((x0, y0) != (p.x, p.y))) * step
                        if gap[d, e] >= max(SPOKE_GAP, wide / 2) and (best is None or cost < best[0] - 1e-9):
                            best = cost, P[d, e], (x0, y0)
                        break
        if best is not None:
            out.append((round(best[2][0], 4), round(best[2][1], 4), round(float(best[1][0]), 4), round(float(best[1][1]), 4), layer, p.net, w))
    return list(dict.fromkeys(out))  # (two pads at one place, as in a USB-C connector, share a track)


def repair(r, src: Path, dst: Path, d, segs: list, vias: list, kept: list, fresh, check, going) -> tuple:
    """Two repairs in turn on the written board dst, each kept only if KiCad's check agrees, until neither helps:
    - nets that KiCad finds in more pieces than the router (a cut pour), and pads whose spokes end on a pocket of the
      pour: one more track or via each (rejoin.py)
    - a pad our tracks left with one pour spoke: a track from it into the pour
    d: the check of dst. fresh(d): its errors that the input did not have. check(): a new check of dst, None if it
    failed. going(turn): whether there is time for one more. Returns (d, segs, vias, kept, spokes, joined)."""
    from . import rejoin
    b, spokes, joined, turn, idle = r.b, [], 0, 0, 0
    while idle < 2 and going(turn):
        faults, new, more, pockets = fresh(d), [], [], []
        if turn % 2:
            more = thermal_spokes(dst, faults, r.g)
        elif not d.unconnected_capped:
            new = rejoin.jobs(r, dst, d.unconnected, REPAIR_S / 2) if d.unconnected else []
            pockets = rejoin.pocket_vias(r, dst, faults, REPAIR_S / 2)
            new += pockets
        turn, idle = turn + 1, idle + 1
        if not new and not more:
            continue
        segs2, vias2, kept2, before = segs + more, vias, kept, dst.read_bytes()
        if new:
            segs2, vias2 = r.items()
            segs2 = segs2 + spokes
            kept2 = rejoin.stitching(lambda v: stitching_that_fits(v, segs2, vias2, b.rules, r.g), kept)
        write(src, dst, segs2, vias2, b.rules, kept2, b.kept)
        d2 = check()
        if d2 is None:
            rejoin.drop(r, new)
            dst.write_bytes(before)
            break
        now, then = ((len(x.unconnected), len(fresh(x))) for x in (d2, d))
        # (a pocket with one spoke still counts one when it is joined: the track of the next turn is the second)
        if now == then and not pockets or now[0] > then[0] or now[1] > then[1]:
            rejoin.drop(r, new)
            dst.write_bytes(before)
            continue
        d, segs, vias, kept, spokes, joined, idle = d2, segs2, vias2, kept2, spokes + more, joined + len(new), 0
    return d, segs, vias, kept, spokes, joined


def _stitch_counts(before: list, kept: list) -> dict:
    moved = sum(len(v) > 6 for v in kept)
    return {"kept": len(kept) - moved, "moved": moved, "dropped": len(before) - len(kept)}


def _teardrop_verdicts(text: str, root, hold: set, kept) -> dict[int, str]:
    """{start of a teardrop zone in text: "remove" | "keep" | "doubt"} (io/teardrop.py). A teardrop goes with the tracks
    that it joins: it stays when a kept track of its net touches it. Empty for a board without teardrops."""
    from ..io import teardrop
    if not teardrop.mentions(text):
        return {}
    names = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    spans = sexpr.top_level_spans(text)
    zones = [(a, n) for h, a, b in spans if h == "zone" and (n := sexpr.parse(text[a:b])) is not None and teardrop.is_teardrop(n)]
    if not zones:
        return {}
    pt = lambda n, k: (float(n.child(k)[1]), float(n.child(k)[2]))  # noqa: E731
    gone = []
    for h, a, b in spans:
        if h in ("segment", "arc") and text[a:b] not in hold:
            n = sexpr.parse(text[a:b])
            pts = [pt(n, "start"), pt(n, "end")] if h == "segment" else _arc(pt(n, "start"), pt(n, "mid"), pt(n, "end"))
            gone.append((bmod._net(n, names), sexpr.unquote(n.child("layer")[1]), pts, float(n.child("width")[1])))
    verdict = teardrop.decide([n for _, n in zones], kept, gone, lambda z: bmod._net(z, names))
    return {a: v for (a, _), v in zip(zones, verdict)}


def write(src: Path, dst: Path, segs, vias, rules: bmod.Rules, kept_vias=(), kept=()) -> dict:
    """The board with its tracks / vias / tuning patterns removed and ours added (net by code or by name). kept:
    board.Kept items, which stay exactly as the input has them. The teardrops of the removed tracks go too. Returns
    how many teardrops it removed, kept and kept in doubt (a teardrop that a kept and a removed track share)."""
    hold = {it.text for it in kept}
    text = src.read_text(encoding="utf-8")
    root = sexpr.parse(text)
    td = _teardrop_verdicts(text, root, hold, kept)
    codes = {sexpr.unquote(c[2]): c[1] for c in root.children("net") if len(c) > 2}
    ref = (lambda n: f"(net {codes[n]})") if codes else (lambda n: f"(net {sexpr.quote(n)})")
    copper = [sexpr.unquote(c[1]) for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")]
    keep, last = [], 0
    stay = {}  # the input position of a kept stitching via -> where it goes
    for v in kept_vias:
        old = v[6] if len(v) > 6 else v[:2]
        stay[round(old[0], 4), round(old[1], 4)] = v[:2], len(v) > 6, v[2], v[3]
    for head, a, b in sexpr.top_level_spans(text):
        keep.append(text[last:a])
        if td.get(a) == "remove":  # a teardrop of a removed track
            pass
        elif head == "zone":  # the designer's fill is stale once the copper changes: KiCad refills on open / DRC
            keep.append(_drop_children(text[a:b], ("filled_polygon", "fill_segments")))
        elif head not in ("segment", "arc", "via", "generated") or text[a:b] in hold:
            keep.append(text[a:b])
        elif head == "via" and stay:
            at = sexpr.parse(text[a:b]).child("at")
            to, moved, size, drill = stay.get((round(float(at[1]), 4), round(float(at[2]), 4)), (None, False, 0, 0))
            if to is not None:
                via = text[a:b]
                if moved:
                    via = re.sub(r"\(at\s[^)]*\)", f"(at {to[0]:.4f} {to[1]:.4f})", via, count=1)
                old = sexpr.parse(via)  # at least the board's via minimums (bmod._stitching_vias)
                if float(old.child("size")[1]) < size - 1e-9:
                    via = re.sub(r"\(size\s[^)]*\)", f"(size {size:g})", via, count=1)
                if float(old.child("drill")[1]) < drill - 1e-9:
                    via = re.sub(r"\(drill\s[^)]*\)", f"(drill {drill:g})", via, count=1)
                keep.append(via)
        last = b
    body = "".join(keep) + text[last:]
    end = body.rstrip().rfind(")")
    new = [f'\t(segment (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f}) (width {w}) (layer "{l}") {ref(n)} '
           f'(uuid "{uuid.uuid4()}"))' for x1, y1, x2, y2, l, n, w in segs]
    new += [f'\t(via (at {x:.4f} {y:.4f}) (size {rules.via(n, x, y)[0]}) (drill {rules.via(n, x, y)[1]}) (layers "{copper[0]}" "{copper[-1]}") '
            f'{ref(n)} (uuid "{uuid.uuid4()}"))' for x, y, n in vias]
    dst.write_text(body[:end] + "\n".join(new) + "\n" + body[end:], encoding="utf-8", newline="\n")
    return {"removed": sum(v == "remove" for v in td.values()), "kept": sum(v == "keep" for v in td.values()),
            "doubt": sum(v == "doubt" for v in td.values())}


def teardrop_notice(td: dict) -> str:
    """What the user needs to know about teardrops when KiCad did not check the board, or an empty string if there were
    none to remove. With the check, KiCad refills the pours and makes the teardrops that the board asks for."""
    if not td.get("removed"):
        return ""
    more = (f" {td['kept'] + td['doubt']} teardrop(s) of kept tracks stay" + (f", {td['doubt']} of them shared with a removed track"
            if td["doubt"] else "") + ".") if td["kept"] or td["doubt"] else ""
    return (f"removed {td['removed']} teardrop(s) with the tracks that they belonged to.{more} KiCad did not "
            "check this board. To add teardrops again, open it in KiCad and choose Edit > Edit Teardrops.\n")


def plane_fill(board: Path) -> dict:
    """Plane integrity from KiCad's own fill (needs a filled board): per inner plane (board.planes), the largest
    filled island's area / the plane zone's outline area, and the number of islands."""
    area = lambda q: abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]))) / 2  # noqa: E731
    b = bmod.load(board)
    planes = {(n, l) for n, v in bmod.planes(b).items() for l, _, _ in v}
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    best = {}  # (net, layer) -> (outline area, island areas) of the plane's largest zone
    for z in root.children("zone"):
        nn, poly = z.child("net_name"), bmod._zone_outline(z)  # (without its holes)
        net = sexpr.unquote(nn[1]) if nn is not None else bmod._net(z, codes)
        outline = area(poly) if poly else 0.0
        isl: dict = {}
        for f in z.children("filled_polygon"):
            isl.setdefault(sexpr.unquote(f.child("layer")[1]), []).append(area(bmod._pts(f.child("pts"))))
        for lay in (sexpr.unquote(x) for x in (z.child("layers") or z.child("layer"))[1:]):
            if (net, lay) in planes and outline > best.get((net, lay), (0.0, []))[0]:
                best[(net, lay)] = (outline, isl.get(lay, []))
    return {f"{n}@{l}": {"main": round(max(a) / o, 3) if a and o else 0.0, "islands": len(a)} for (n, l), (o, a) in best.items()}


def design_stats(board: Path) -> dict:
    """The designer's own routing in the input board: track length (segments and arcs), vias, and per net the
    width most of its length uses (length-weighted median)."""
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    pt = lambda n, k: (float(n.child(k)[1]), float(n.child(k)[2]))  # noqa: E731
    per: dict[str, list] = {}
    length = 0.0
    for s in root.children("segment") + root.children("arc"):
        q = [pt(s, "start"), pt(s, "end")] if s.head == "segment" else _arc(pt(s, "start"), pt(s, "mid"), pt(s, "end"))
        ln = sum(math.dist(u, v) for u, v in zip(q, q[1:]))
        length += ln
        n = s.child("net")
        net = codes.get(n[1], sexpr.unquote(n[1])) if n is not None and len(n) > 1 else ""
        per.setdefault(net, []).append((float(s.child("width")[1]), ln))
    width = {}
    for net, wl in per.items():
        wl.sort()
        half, acc = sum(x[1] for x in wl) / 2, 0.0
        width[net] = next(w for w, ln in wl if (acc := acc + ln) >= half)
    return {"length_mm": round(length, 1), "vias": len(root.children("via")), "width": width}


def locked_copper(path: Path) -> int:
    """How many tracks, vias and tuning patterns the user locked in KiCad (directly or through a locked group)."""
    root = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    ids = bmod.locked_group_members(root)
    return sum(bmod.is_locked(n) or bmod._uid(n) in ids for h in ("segment", "arc", "via", "generated")
               for n in root.children(h))


def kept_changes(kept: list, board: Path) -> list[str]:
    """The kept items that the written board does not have as they were (after KiCad saved it): their uuids, or a
    short description for an item with none. Compared by kind, net, layers, points, size and the locked flag."""
    if not kept:
        return []
    text = Path(board).read_text(encoding="utf-8")
    root = sexpr.parse(text)
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    copper = [sexpr.unquote(c[1]) for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")]
    copper = [copper[0]] + sorted(copper[1:-1], key=lambda s: int(s[2:-3])) + [copper[-1]] if len(copper) > 2 else copper

    def sig(it):
        return (it.kind, it.net, it.layers, tuple((round(x, 4), round(y, 4)) for x, y in it.pts), round(it.width, 4),
                round(it.drill, 4), it.locked)
    now = Counter(map(sig, bmod.kept_copper(text, root, codes, copper, "all")))
    out = []
    for it in kept:
        if now[sig(it)]:
            now[sig(it)] -= 1
        else:
            out.append(it.uid or f"{it.kind} {it.net} at {it.pts[0] if it.pts else '?'}")
    return out


PAIR_TYPES = ("clearance", "hole_clearance", "hole_to_hole")  # errors between two items, which nothing else can cause


def input_copper(board: Path, rules: bmod.Rules) -> dict[str, tuple[float, float]]:
    """The uuids of the tracks, arcs and vias of the input board, each with the point that KiCad reports for a via (its
    centre). Our own copper has new uuids, so one that is still on the written board is the designer's. Vias that are
    written larger (bmod._stitching_vias) are left out."""
    out = {}
    min_d, min_h, ring = rules.via_min
    for n in sexpr.parse(Path(board).read_text(encoding="utf-8")).children():
        if n.head in ("segment", "arc", "via") and (uid := bmod._uid(n)):
            at = n.child("at" if n.head == "via" else "start")
            size, drill = bmod._f(n.child("size")), bmod._f(n.child("drill"))
            if n.head != "via" or drill >= min_h - 1e-9 and size >= max(min_d, drill + 2 * ring) - 1e-9:
                out[uid] = bmod._f(at, 1), bmod._f(at, 2)
    return out


def drc_new_and_routing(errors: list[dict], was: list[dict], kept_ids=frozenset()) -> tuple[list[dict], list[dict]]:
    """(errors the input did not have, errors to blame on the routing: those and any on a track / via, but not an
    old one whose tracks and vias are all the designer's, kept_ids being their uuids). An error is the same one only if
    its type and its items (what and where) match: a count by type hid one fixed and one introduced.
    KiCad stops after 199 errors of a type. If the list of the input ends there, an error between two pads or vias that
    stand where the input has them is old too, although the list does not show it (kept_ids: input_copper)."""
    full = {t for t, n in Counter(v.get("type") for v in was).items() if n >= drc_kicad.ERROR_LIMIT and t in PAIR_TYPES}

    def unmoved(i):
        if i.get("description", "").startswith(("Pad ", "PTH pad", "NPTH pad")):
            return True
        at = kept_ids.get(i.get("uuid")) if isinstance(kept_ids, dict) else None
        return at is not None and i["description"].startswith("Via") and math.dist(at, (i["pos"]["x"], i["pos"]["y"])) < 2e-3

    def key(v):
        return v.get("type"), tuple(sorted((i.get("description", ""), round(i["pos"]["x"], 3), round(i["pos"]["y"], 3))
                                           for i in v.get("items", [])))
    left = Counter(map(key, was))
    new, routing = [], []
    for v in errors:
        k = key(v)
        fresh = not left[k]
        left[k] -= not fresh
        if fresh and v.get("type") in full and v.get("items") and all(map(unmoved, v["items"])):
            continue
        if fresh:
            new.append(v)
        if fresh or any(i.get("description", "").startswith(("Track", "Via")) and i.get("uuid") not in kept_ids
                        for i in v.get("items", [])):
            routing.append(v)
    return new, routing


def _drc_failure(e: Exception) -> str:
    """One sentence on why KiCad's check has no result."""
    if isinstance(e, subprocess.TimeoutExpired):
        return f"kicad-cli did not finish in {e.timeout:.0f} s"
    if isinstance(e, FileNotFoundError):
        return "kicad-cli was not found"
    return " ".join(str(e).split())[:300] or type(e).__name__


def outcome(rep: dict) -> dict:
    """The verdict of a run (_verdict). If the user stopped it, the message says so first, and how much is open. If the
    run left nets out, it says what holds for the chosen nets, then for the whole board (chosen.verdict)."""
    if chosen_mod.partial(rep):
        return chosen_mod.verdict(rep, _outcome(chosen_mod.only_mine(rep), " of the chosen nets"))
    return _outcome(rep)


def _outcome(rep: dict, of: str = "") -> dict:
    out = _verdict(rep, of)
    if rep.get("stopped"):
        k = rep.get("kicad_drc") or {}
        n = k.get("unconnected", rep["unrouted"])
        many = f"{'At least ' if k.get('unconnected_capped') else ''}{n} connection(s){of} are" if n else f"No connection{of} is"
        out["message"] = f"{stop.said(rep['stopped'])} {many} open. {out['message']}"
    return out


def _verdict(rep: dict, of: str = "") -> dict:
    """The run's result in plain words (of: which connections it is about, " of the chosen nets");
    ok = every connection routed, no routing error found, and every rule of the
    user's rules file met."""
    k = rep.get("kicad_drc")
    unrouted = k["unconnected"] if k else rep["unrouted"]
    from ..verify.opens import counts
    why = f" Open connections by reason: {said}." if unrouted and (said := counts(rep.get("open_reasons"))) else ""
    bad = [f"{unrouted} connection(s){of} are missing"] if unrouted else []
    if bad and k and k.get("unconnected_capped"):  # KiCad stops counting at its limit: the router knows more
        bad = [f"at least {unrouted} connection(s) are missing (KiCad stops counting at {unrouted}; "
               f"the router left {rep['unrouted']} not settled)"]
    if k and k["routing_errors"]:
        bad.append(f"KiCad found {k['routing_errors']} design-rule error(s) from the routing")
    if k and (capped := k.get("capped_types")):
        bad.append(f"KiCad stopped at {drc_kicad.ERROR_LIMIT} errors of the type {', '.join(capped)}, so errors from the routing can be missing")
    if bad:
        msg = ("NOT READY TO ORDER: " + " and ".join(bad) + ". Open the board in KiCad and run Inspect > Design Rules "
               "Checker to see where." + why)
    elif rep.get("drc_error"):
        msg = f"All connections{of} routed."
    elif not k:
        msg = f"All connections{of} routed. Design rules NOT checked: run the Design Rules Checker in KiCad before ordering."
    else:
        msg = f"All connections{of} routed, no design-rule errors from the routing."
        if k["errors"]:
            msg += f" KiCad still reports {k['errors']} error(s) the input board already had: check them before ordering."
    if rep.get("drc_error"):  # never ok without a check
        bad.append("the design rule check did not finish")
        msg = (f"NOT CHECKED: KiCad's design rule check did not finish ({rep['drc_error']}). The routed board is written. "
               "Open it in KiCad, press B to fill the pours, and run Inspect > Design Rules Checker before you order."
               + (f" {unrouted} connection(s){of} are missing, by the count of the router.{why}" if unrouted else ""))
    if not_met := (rep.get("rules_file") or {}).get("not_met"):  # KiCad's DRC does not know these rules
        said = f"{len(not_met)} of your own rules (rules file) are not met: " + "; ".join(not_met)
        msg = msg + " Also " + said + "." if bad else (
            f"RULES NOT MET: all connections{of} are routed, but {said}. KiCad's design rule check does not look at these rules." + (
                f" It found no error from the routing{', but ' + str(k['errors']) + ' error(s) that the input board already had' if k['errors'] else ''}."
                if k else " Design rules NOT checked: run the Design Rules Checker in KiCad before ordering."))
        bad.append(said)
    if changed := (rep.get("kept_copper") or {}).get("changed"):
        bad.insert(0, f"{len(changed)} kept track(s) / via(s) changed in the output")
        msg = ("NOT READY TO ORDER: " + " and ".join(bad) + ". This is a copperway error: compare the output with "
               "your board, and report it.")
    fab = rep.get("fab") or {}
    if v := fab.get("violations"):
        what = "; ".join(f"{'our routing' if x['source'] == 'routing' else 'the input design'}: {x['rule']} "
                         f"{x['mm']:g} mm, minimum {x['limit']:g} ({x['count']}x)" for x in v)
        msg = (f"NOT READY TO ORDER: below what {fab['profile']} can make: {what}." +
               ("" if not bad else " Also " + " and ".join(bad) + "." + why))
        return {"ok": False, "message": msg}
    return {"ok": not bad, "message": msg}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("board", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--pitch", type=float)
    ap.add_argument("--device", default=mps_env.default_device(), help="cuda > xpu > cpu by default; mps is opt-in and untested (docs/platforms/APPLE_MPS.md)")
    ap.add_argument("--iters", type=int, default=2000, help="negotiation rounds at most (a safety cap: the router stops "
                    "when it stops improving, or at the budget)")
    ap.add_argument("--budget", type=float, default=600.0, help="seconds")
    ap.add_argument("--no-drc", action="store_true")
    ap.add_argument("--fab", choices=["jlcpcb", "pcbway", "none"],
                    help="the fab whose minimums our tracks / vias keep and the written board is checked against "
                         "(default: fab.profile of the rules file, else jlcpcb)")
    ap.add_argument("-c", "--constraints", type=Path,
                    help="a rules file (YAML): widths, currents, voltages, impedances, pairs, length groups, keep-aways, via necks "
                         "(docs/USER_GUIDE.md). Applied on top of the KiCad rules and written into the output project. "
                         "Without -c, a net whose name states a voltage (+48V) gets its IPC-2221B clearance, and the "
                         "router names each one. `-c none`: nothing from net names")
    ap.add_argument("--guides", type=Path,
                    help="a guides file (YAML): nets to route first or hold, corridors and via regions (docs/USER_GUIDE.md)")
    ap.add_argument("--plain", action="store_true", help="words only: no grid details and no JSON line (`copperway auto` uses this)")
    ap.add_argument("--keep-tracks", choices=bmod.KEEP_MODES, default=None,
                    help="existing copper to keep as it is: all tracks, arcs and vias, or only the locked ones (the "
                         "default; with --only-nets or --skip-nets the default is all). The router routes around kept "
                         "copper and replaces the rest")
    ap.add_argument("--only-nets", action="append", default=[], metavar="PATTERN",
                    help="route only these nets: a net name, with * and ? as wildcards, or class:NAME for a net class. "
                         "Repeat the option for more. All copper of the other nets stays as it is")
    ap.add_argument("--skip-nets", action="append", default=[], metavar="PATTERN",
                    help="leave these nets out (patterns as for --only-nets). All their copper stays as it is")
    ap.add_argument("--rules-from-copper", choices=("auto", "off"), default="auto",
                    help="auto (the default): a board with no project rules (no .kicad_pro, or only KiCad's defaults, "
                         "and no -c file) gets its track width, via size and clearance from the tracks and vias it "
                         "already has. off: use the router's defaults then (0.25 mm track, 0.6 / 0.3 mm via)")
    a = ap.parse_args(argv)
    a.keep_tracks = a.keep_tracks or ("all" if a.only_nets or a.skip_nets else "locked")
    try:
        if a.constraints is not None and str(a.constraints) == "none":  # the KiCad rules only, nothing inferred
            a.constraints, a.rules, a.rules_name = None, None, None
        elif a.constraints is not None:
            a.rules, a.rules_name = rules_file.load(a.constraints), a.constraints.name
        else:  # (only the voltage clearances are guessed: docs/design/LEGACY_AND_RULES.md says why)
            a.rules, a.rules_name = rules_file.inferred(a.board), rules_file.INFERRED
        a.guide = guides_mod.load(a.guides) if a.guides else None
    except (rules_file.RulesFileError, guides_mod.GuidesError) as e:
        print(f"copperway: {e}", file=sys.stderr)
        return 1
    return stop.guard(lambda: _run(a))


def _run(a) -> int:
    a.fab = a.fab or (rules_file.fab_profile(a.rules) if a.rules else None) or "jlcpcb"
    dst = a.out / a.board.name
    refuse_overwrite(a.board, dst)
    check_destination(a.board, a.out)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent, prefix=".route-", ignore_cleanup_errors=True) as td:
        staged = Path(td) / a.board.name
        with progress_mod.run(a.budget) as progress:
            try:
                rep = _route_board(a, staged, progress)
            except (rules_file.RulesFileError, guides_mod.GuidesError, chosen_mod.NetsError, NeedsMoreMemory) as e:
                print(f"copperway: {e}", file=sys.stderr)
                return 1
        publish(staged, a.out)
    if not a.plain:
        print(json.dumps({k: v for k, v in rep.items() if k != "rounds"}))
    print(rep["result"]["message"])
    return 0 if rep["result"]["ok"] else chosen_mod.EXIT if rep["result"].get("chosen_ok") else 2


def _input_drc(board: Path, applied: dict | None, copper: object = None, timeout: float = 600):
    """KiCad's DRC of the input board. With a rules file: of a copy with the same rules as the output, so that
    an old problem that only the file's rules show is not counted as a routing error."""
    from ..verify import drc_kicad
    if applied is None and copper is None:
        return drc_kicad.run_drc(board, timeout=timeout)
    with tempfile.TemporaryDirectory(prefix="copperway-input-") as td:
        copy = Path(td) / board.name
        for ext in (".kicad_pcb", *COMPANIONS):
            if board.with_suffix(ext).exists():
                shutil.copy(board.with_suffix(ext), copy.with_suffix(ext))
        if copper is not None:  # rules inferred from copper: the same project as the output (a copy, never the input)
            copper_rules.write_project(copy, copper)
        if applied is not None:
            rules_file.write_project(copy, applied)
        return drc_kicad.run_drc(copy, timeout=timeout)


def _load(a, progress):
    """The board, the router and the guides, ready to route: (b, r, guide, name of the rules, seconds)."""
    t0 = time.monotonic()
    if progress.now == "placing":  # `auto` placed this board: the run has passed its reading stage
        progress.stage("routing", "reading the placed board", next=progress_mod.NEXT["reading"])
    else:
        progress.stage("reading", f"loading {a.board.name} and its design rules")
    rules = getattr(a, "rules", None)
    guide = getattr(a, "guide", None)
    name = getattr(a, "rules_name", None) or (a.constraints.name if a.constraints else "rules file")
    b = bmod.load(a.board, a.fab, keep=a.keep_tracks, rules_file=rules, rules_name=name,
                  copper_rules=getattr(a, "rules_from_copper", "off"), only=getattr(a, "only_nets", ()),
                  skip=getattr(a, "skip_nets", ()))
    if c := b.chosen:
        print(f"routing {len(c.routed)} of {len(c.routed) + len(c.left_out)} nets: {', '.join(c.routed[:10])}"
              + (f" and {len(c.routed) - 10} more" if len(c.routed) > 10 else "") + ". All copper of the other nets stays as it is")
        if c.added:
            print(f"also routing {', '.join(c.added)}: the other half of a differential pair that you chose")
    if b.rules.copper:
        print(copper_rules.describe(b.rules.copper))
    if rules is not None and name == rules_file.INFERRED:
        for row in b.rules.audit["rules_file"]["rules"]:
            print(f"rule from the net name: {row['net']} gets {row['mm']:g} mm clearance ({row['source']}). "
                  "Give -c none to use the KiCad rules only")
    if guide:
        errors, warnings = guides_mod.against_board(guide, b.nets, b.copper, a.guides.name)
        if errors:
            raise guides_mod.GuidesError(errors)
        b.rules.skipped += warnings
    for row in b.rules.audit["custom_rules"]:
        if row["status"] != "enforced":
            print(f"rule review: {row['rule']} {row['constraint']} {row['status']} "
                  f"(scope: {row['scope'] or 'none'})")
    pitch = a.pitch or b.rules.pitch()
    try:
        r = Router(b, pitch, a.device, guide)
    except MEMORY_ERRORS as e:
        if not memory_full(e):
            raise
        free_gpu_cache()
        raise NeedsMoreMemory(
            f"This board needs more memory than the device '{a.device}' has ({type(e).__name__}). "
            "Run on the CPU: set COPPERWAY_DEVICE=cpu (or give --device cpu to python -m copperway.router.route). "
            "A larger --pitch makes a smaller grid."
        ) from None
    t_grid = time.monotonic() - t0
    size = f"{len(b.pads)} pads, {len(b.nets)} nets, {len(r.jobs)} connections"
    print(f"{a.board.name}: {size}, {r.g.L} copper layers" if a.plain else
          f"{a.board.name}: {size}, grid {r.g.L}x{r.g.H}x{r.g.W} @ {pitch} mm, rules {b.rules}, setup {t_grid:.1f}s")
    for w in b.rules.skipped:
        print(f"warning: {w}")
    copper = [it for it in b.kept if it.kind != "generated"]
    if copper:
        print(f"keeping {sum(it.kind == 'track' for it in copper)} track(s) and {sum(it.kind == 'via' for it in copper)} "
              f"via(s) as they are ({'all' if a.keep_tracks == 'all' else 'the locked ones, and all of the nets left out' if b.chosen else 'the locked ones'}); routing around them")
    return b, r, guide, name, t_grid


def _route_board(a, dst: Path, progress) -> dict:
    t0 = time.monotonic()
    with stop.interruptible():  # no track yet: a stop ends the run here
        b, r, guide, name, t_grid = _load(a, progress)
    pitch = r.g.pitch
    rep = r.run(a.iters, a.budget, log=lambda _: None, progress=progress)  # (the rounds are in the report)
    if stop.requested() and rep["connections"] and rep["unrouted"] == rep["connections"]:
        raise stop.Stopped  # not one connection has a path: the board would be the input
    search_end = time.monotonic()
    segs, vias = r.items()
    kept = stitching_that_fits(b.kept_vias, segs, vias, b.rules, r.g)
    rep["teardrops"] = write(a.board, dst, segs, vias, b.rules, kept, b.kept)
    rep["stitching_vias"] = _stitch_counts(b.kept_vias, kept)
    rep["kept_copper"] = {"mode": a.keep_tracks, "tracks": sum(it.kind == "track" for it in b.kept),
                          "vias": sum(it.kind == "via" for it in b.kept), "locked": sum(it.locked for it in b.kept)}
    for ext in COMPANIONS:
        if a.board.with_suffix(ext).exists():
            shutil.copy(a.board.with_suffix(ext), dst.with_suffix(ext))
    if b.rules.copper:  # the rules that we routed with go into the output project, so KiCad's DRC judges by them
        b.rules.copper["written"] = copper_rules.write_project(dst, b.rules)
    applied = b.rules.rules_file
    if applied is not None:  # the file's rules go into the output project, so KiCad shows and checks them too
        rep["rules_file"] = {"file": str(a.constraints) if a.constraints else name, **rules_file.write_project(dst, applied)}
    if guide:
        rep["guides"] = {"file": str(a.guides), "first": [b.nets[k] for k in r.g_first],
                         "held": sorted(b.nets[k] for k in r.g_held), "corridors": sorted(b.nets[k] for k in r.g_track),
                         "via_regions": sorted(b.nets[k] for k in r.g_via)}
    rep.update(board=str(a.board), pitch=pitch, setup_s=round(t_grid, 1), segments=len(segs), vias=len(vias),
               device=a.device, skipped_rules=b.rules.skipped,
               rule_audit=b.rules.audit, rules_from_copper=b.rules.copper)
    from . import why
    why_start = time.monotonic()  # (the board is written: nothing here can change a route)
    try:
        rep["open_reasons"] = why.explain(r, a.budget)
    except Exception as e:  # noqa: BLE001: a diagnostic must not fail the route
        rep["open_reasons"] = {"error": f"{type(e).__name__}: {e}"}
        print(f"warning: the reasons for the open connections are not available: {e}")
    verify_start = time.monotonic()
    # all calls of KiCad together get as long as the search had, at least KICAD_S. The user sees whose turn it is
    kicad_end = verify_start + max(KICAD_S, a.budget)
    left = lambda: max(20.0, kicad_end - time.monotonic())  # noqa: E731
    kicad = lambda what, s=None: progress.stage("checking", f"waiting for KiCad: {what} (at most {clock(s or left())})")  # noqa: E731
    progress.stage("checking", "measuring the new board")
    q, d0 = r.quality(segs, vias), design_stats(a.board)
    ours = design_stats(dst)["width"]  # per net, the same median measure as the designer's (a maximum hid necking)
    q.update(designer={"length_mm": d0["length_mm"], "vias": d0["vias"]},
             length_ratio=round(q["length_mm"] / max(d0["length_mm"], 1e-9), 2) if d0["length_mm"] else None,
             # nets the designer ran wider than ours (power, motor phases ...): ours would be undersized
             narrower_than_designer=sorted(n for n, w in d0["width"].items() if n in ours and w > ours[n] + 1e-6))
    rep["quality"] = q
    was_open = None  # KiCad's open connections of the input board (only a run with chosen nets asks)
    if not a.no_drc:
        import os
        from ..verify import drc_kicad
        from ..verify.opens import open_connections
        os.environ["COPPERWAY_REFILL_POURS"] = "1"
        failed = OSError, RuntimeError, ValueError, subprocess.SubprocessError  # (a stopped check leaves the board as written)
        kicad("its design rule check (DRC) of the new board")
        first_start = time.monotonic()
        try:
            d = drc_kicad.run_drc(dst, save=True, timeout=left())
        except failed as e:  # the routed board is there: the user gets it, with a report that says it is not checked
            d, rep["drc_error"] = None, _drc_failure(e)
        # the verdict needs the next two checks. KiCad needs about as long for each as for the first one, so the rest of
        # the shared time can be too short (key-ripper: 200 s for the first, 100 s left)
        first_s = time.monotonic() - first_start
        needed = lambda: max(left(), 1.5 * first_s)  # noqa: E731
    if not a.no_drc and d is not None:
        # a kept stitching or thermal via that KiCad finds open or dangling (a track of the input that held it is gone,
        # or our tracks cut it off its pour) connects nothing: take it out and check again
        drop = loose_kept_vias(kept, d)
        if drop:
            checked_board, fewer = dst.read_bytes(), [v for v in kept if v not in drop]
            write(a.board, dst, segs, vias, b.rules, fewer, b.kept)
            kicad("the check again, without vias that joined nothing", needed())
            try:
                d = drc_kicad.run_drc(dst, save=True, timeout=needed())
                kept = fewer
                rep["stitching_vias"] = _stitch_counts(b.kept_vias, kept)
            except failed as e:  # keep the board that was checked, with these vias and its result
                dst.write_bytes(checked_board)
                print(f"warning: the board without {len(drop)} via(s) that joined nothing was not checked, so they stay: {_drc_failure(e)}")
    if not a.no_drc and d is not None:
        # a starved thermal or a cut pour names the pad / zone, not our track: also count what the input did not have
        kicad("its check of your board before routing, to compare", needed())
        try:  # (never saves the input; with a rules file, a copy of it with the same rules as the output)
            before = _input_drc(a.board, applied, b.rules if b.rules.copper else None, needed())
            was, checked = before.errors, True
            if b.chosen and not before.unconnected_capped:
                was_open = open_connections(before.unconnected)
        except Exception as e:  # noqa: BLE001: a diagnostic must not fail the route
            was, checked = [], False  # nothing to compare with: every error counts
            print(f"warning: DRC of the input board failed, so every error counts as new: {e}")
        ids = input_copper(a.board, b.rules)
        spokes, joined = [], 0
        if checked:
            def check():
                kicad("the check of a repair")
                try:
                    return drc_kicad.run_drc(dst, save=True, timeout=left())
                except failed as e:  # keep the board that was checked
                    print(f"warning: a repair was not checked, so it is left out: {_drc_failure(e)}")
            repair_end = time.monotonic() + REPAIR_S
            d, segs, vias, kept, spokes, joined = repair(
                r, a.board, dst, d, segs, vias, kept, lambda x: drc_new_and_routing(x.errors, was, ids)[0], check,
                lambda turn: time.monotonic() < kicad_end and (turn < 2 or time.monotonic() < repair_end and not stop.requested()))
        if spokes:
            rep["thermal_spokes"] = len(spokes)
        if joined:
            rep.update(rejoined=joined, vias=len(vias), stitching_vias=_stitch_counts(b.kept_vias, kept))
            q.update(r.quality(segs, vias))
            q["length_ratio"] = round(q["length_mm"] / max(d0["length_mm"], 1e-9), 2) if d0["length_mm"] else None
        rep["segments"] = len(segs)
        progress.stage("checking", "measuring the new board")
        new, routing = (Counter(v.get("type") for v in x) for x in drc_new_and_routing(d.errors, was, ids))
        rep["kicad_drc"] = {"version": d.kicad_version, "unconnected": len(d.unconnected), "errors": len(d.errors), "by_type": d.by_type(),
                            "unconnected_capped": d.unconnected_capped,  # KiCad stops at 499: "at least"
                            "capped_types": d.capped_types,  # and at 199 errors of a type: ours may be missing
                            "routing_errors": sum(routing.values()),  # on our tracks / vias, or not in the input
                            "new_by_type": dict(new), "routing_by_type": dict(routing), "input_checked": checked}
        rep["open_connections"] = open_connections(d.unconnected)  # (no key with --no-drc: nobody looked)
        mine = rep["open_connections"]
        if b.chosen:  # the chosen nets first: a summary shows only the first rows
            mine, rest = chosen_mod.split(b.chosen, mine)
            rep["open_connections"] = mine + rest
            for o in rest:
                o["reason"] = {"category": "left_out", "connection": None, "match": None}
        if "error" not in rep["open_reasons"]:
            why.attach(r, mine, rep["open_reasons"])
        theirs, ours = plane_fill(a.board), plane_fill(dst)  # the DRC refilled and saved our board
        rep["quality"]["plane_fill"] = {k: {"designer": theirs.get(k), "ours": v} for k, v in ours.items()}
        from .quality import score  # beyond DRC: pairs, return paths, power widths, decoupling, buses, shape
        scores = {"designer": score(a.board, d0["width"]), "ours": score(dst, d0["width"])}
        if d.unconnected:
            # Partial pair lengths can look better than a complete route.
            scores["ours"].pop("pairs", None)
            scores["ours"]["pairs_unavailable"] = "board has unconnected items"
        rep["quality"]["score"] = scores
    # all vias of the written board (routed + kept stitching) against all of the designer's, after the DRC's drops
    q["via_ratio"] = round(design_stats(dst)["vias"] / d0["vias"], 2) if d0["vias"] else None
    if small := small_via.report(b.rules, vias):
        rep["small_vias"] = small
        print(f"note: {small['message']}")
    if narrow := q.get("below_class_width"):
        least = {n: min(s[6] for s in segs if s[5] == n) for n in narrow}
        warn = "narrower than the net class width: " + ", ".join(f"{n} {mm} mm (down to {least[n]:g} mm wide)" for n, mm in narrow.items())
        rep["skipped_rules"] = [*rep["skipped_rules"], warn]
        print(f"warning: {warn}")
    for pair, x in q.get("pair_gap", {}).items():
        if x["held"] < 0.9 or x["closer_mm"]:
            warn = (f"differential pair {pair}: the {x['gap_mm']:g} mm gap holds on {x['held']:.0%} of its length; "
                    f"{x['closer_mm']} mm is closer")
            rep["skipped_rules"] = [*rep["skipped_rules"], warn]
            print(f"warning: {warn}")
    from ..verify.geometry import geometry  # acute corners, Y joins, slack; never fails the route
    for name, src in (("geometry", dst), ("geometry_designer", a.board if d0["length_mm"] else None)):
        if src is not None:
            try:
                rep[name] = geometry(src)
            except Exception as e:  # noqa: BLE001
                rep[name] = {"error": f"{type(e).__name__}: {e}"}
    if applied is not None:  # the SI checks: pairs, length groups, keep-aways, impedance
        si = rules_file.check_routed(dst, applied)
        from ..verify import si_rules
        rep["rules_file"]["checks"] = si
        if rep["rules_file"]["file"] != rules_file.INFERRED:  # (nobody asked for the rules from net names)
            rep["rules_file"]["not_met"] = si_rules.unmet(si)
        advice = [f"advice: the {part.replace('_', ' ')} check failed (see rules_file.checks in the report)"
                  for part in si_rules.ADVICE if not si[part].get("ok", True)]
        for warn in [f"rule not met: {x}" for x in rep["rules_file"].get("not_met", [])] + advice:
            rep["skipped_rules"] = [*rep["skipped_rules"], warn]
            print(f"warning: {warn}")
    if b.kept:  # never hand back a board whose kept copper changed (KiCad saved it after the DRC)
        rep["kept_copper"]["changed"] = kept_changes(b.kept, dst)
    if a.fab != "none":
        from ..verify import fab as fabmod  # measured on the written board: DRC passes what the board's rules allow
        rep["fab"] = {"profile": a.fab, "violations": fabmod.check(dst, a.fab, a.board),
                      "coverage": fabmod.coverage(a.fab, dst)}
    end = time.monotonic()
    rep["total_s"] = round(end - t0, 3)
    rep["timing_s"] = dict(setup=round(t_grid, 3), route_and_repair=round(search_end - t0 - t_grid, 3),
                           write=round(why_start - search_end, 3),
                           explain=round(verify_start - why_start, 3), verify_and_score=round(end - verify_start, 3))
    if "kicad_drc" not in rep:  # else KiCad made the teardrops again when it refilled the pours
        print(teardrop_notice(rep["teardrops"]), end="")
    if stop.requested():
        rep["stopped"] = stop.info()
    if b.chosen:
        rep["chosen_nets"] = chosen_mod.summary(b.chosen, rep, was_open)
    rep["result"] = outcome(rep)
    (dst.parent / "report.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    raise SystemExit(main())
