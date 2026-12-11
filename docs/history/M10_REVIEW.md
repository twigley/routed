# M10 external review (2026-12-01)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

Reviewer: `google/gemini-4-neon` via OpenRouter, given the router code (`pcbroute/router/`), its tests,
`docs/history/M10_REPORT.md`, the router part of `docs/design/GAPS.md` and a brief on goals, method, results and plans
(personal details and the corpus boards were not sent). Cost about $1. The review is kept verbatim below;
first our assessment of each point, checked against the code.

## Our assessment and plan

| # | Point | Verdict | Plan |
|---|---|---|---|
| Q5 | Footprints sharing a reference (blank, `REF**`) merge nets in net-tie / mask-opening exceptions | **Confirmed** | fix: per-footprint pad lists |
| Q6a | Plane repair rips fan-outs before the budget check | **Confirmed** | fix: check first, rip one at a time |
| Q6b | Keep-outs with `copperpour not_allowed` not removed from plane areas | **Confirmed** | fix |
| Q4 | Via merge stub can leave the via pads (custom hole_to_hole); a pad's only via can be dropped | **Confirmed** | fix: merge only when the stub is legal; never drop a via no track ends at |
| Q1 | Plated holes guard other nets only via pad copper; a plated pad not on every layer leaves inner layers open | **Confirmed** (rare: most PTH pads are on all layers) | fix |
| Q10 | Output keeps the designer's stale pour fills | **Confirmed** | fix: drop filled polygons on write |
| Q8 | Higher-clearance nets widen footprints that already carry their clearance (HV next to HV: 0.8 instead of 0.5) | **Confirmed**, wastes room, safe | later: per-class occupancy |
| Q2 | One track width for every net (power nets undersized, DRC still passes) | **Known gap** | per-netclass widths |
| Q9 | Forced pad-centre cell causes the 0.003-0.016 mm RP2040 errors | **Known** | exact pin escapes |
| Q3 | Full-width diagonal across a narrow-only corner | **Doubtful**: the margin bounds a segment between two legal cell centres against any convex pad | test before changing |
| Q7 | Early stop: one unreachable job disables it for the batch; fan-out targets ignore via cost when judging "stable" | Correct, by design / minor | later |
| T2 | Only completion and DRC are measured, not route quality | **Agree, important** | wire length, vias vs the designer, neck share, power-net width, plane damage in every report |
| T1 | KiCad's PNS is not an autorouter; FreeRouting is the fair baseline | **Agree** | FreeRouting on the pilot set, if Specctra export works headless |
| T3 | Held-out set; round-capped deterministic runs | Agree | held-out set; `--iters`-capped A/B runs |
| P1 | Horizontal scan uncoalesced; use a blocked `tl.associative_scan` over (min, +) | Agree | try, measure |
| P2 | Host syncs every scan round and in footprints | Agree | changed flag, fewer syncs |
| P3 | CPU A* for small batches | Plausible | measure after P1/P2 |
| P4/P5 | Step tensors, launches, aspect-ratio batching, coarse-to-fine | Agree | after P1-P3 |
| M1-M4 | Preferred layer directions, growing windows, cleanup pass, same-net Steiner sharing | Agree | after the metrics show their effect |
| D | Keep GPU negotiation; add a coarse global stage; exact geometry for escapes / diff pairs | Agree in direction | escapes first, coarse stage with the performance work |

## Progress on the plan (2026-12-01)
- **Done, each with a test:**
  - Q1, Q4, Q5, Q6a, Q6b, Q10, as planned.
  - Also from the broad run: KiCad's 0.5 mm default edge clearance when the project sets none.
  - Net-tie copper exemptions only for declared net ties (`net_tie_pad_groups` / NetTie footprints).
    Solder-jumper copper is no net's.
  - The stricter via merge (Q4) left hole-to-hole errors (mikoto), so same-net vias are now kept apart
    while routing: forbidden in the search, a conflict in negotiation. Sharing one via cell stays allowed.
- **T2, done:** every report.json has `quality`:
  - length and vias, with their ratio to the designer's own routing;
  - the share of track length that is necked;
  - nets narrower than the designer ran them, by the designer's length-weighted width per net;
  - nets in a wider netclass;
  - each plane's share left as one connected pour, before and after our routing.
- **Q2, done:** per-netclass track widths for deliberately defined classes (Default's width is only KiCad's
  interactive default). A wide net costs x1 at its own width, x1.5 at the normal width, and x2 at the neck,
  so it narrows only where it must. Footprints use width + clearance, so the wider net of any pair covers
  the gap.
- **T1, first pass done:** FreeRouting 2.6.0, approved by the owner. Our input board (tracks, vias and fills
  stripped) -> Specctra DSN (KiCad 10 pcbnew) -> FreeRouting headless (300 s, 7 threads) -> session imported
  by pcbnew -> the same DRC and quality scoring. 16 pilot boards (unconnected / routing errors; ours = rt16):

  | Board | FreeRouting | Ours |
  |---|---|---|
  | veml7700 | 0 / 0 (7 s) | 0 / 0 |
  | openeuroboard | 0 / 1 | 0 / 0 |
  | torvalds-guitarpedal | 0 / 3 | 0 / 0 |
  | mp2-esc | 0 / 36 | 0 / 0 |
  | olimex-rvpc | 2 / 3 | 0 / 0 |
  | bluescsi-v2-desktop | 18 / 6 | 0 / 0 |
  | aioc | 8 / 196 | 2 / 0 |
  | sparkfun-iot-redboard-rp2350 | 5 / 8 (149 s) | 0 / 0 |
  | hackrf, libresolar, moteus, otter-iron, pico-ice, tzarc, buspirate, mikoto | no result in 300 s | 3, 0, 24, 1, 16, 0, 3, 0 unconnected; 0 errors except pico-ice 1 |

  - FreeRouting writes its session only at the end and has no time-limit option, so 8 boards produced
    nothing. Re-run with 1800 s (6x our budget): hackrf 6 / 264 in 1114 s and otter-iron 15 / 13 in 1038 s
    (ours at 300 s: 3 / 0 and 1 / 0); libresolar, moteus, pico-ice and tzarc still produced nothing.
  - FreeRouting's errors are mostly rules Specctra does not carry: aioc 115 track-width and 81 solder-mask
    bridges, mp2-esc 30 mask bridges, then hole clearance, annular width and edge clearance. It had no
    copper-to-copper clearance errors. Unconnected count is the fairer comparison.
  - Where it finishes it uses fewer vias (0.14-0.63x the designer's; ours 0.07-0.78x) at similar length.
  - Three boards first hung in our harness: a KiCad warning ("Board outline is malformed") opened a modal
    dialog in the headless pcbnew process. Fixed by sending wx logging to stderr; re-run (rows above).
- **P2, done:** the scan kernels set a "changed" flag, so a round needs one host read instead of a full-tensor
  clone, a compare and the early-stop syncs. Horizontal scans run on a transposed copy through the coalesced
  kernel. End-to-end relax: 7-10 % faster on small / batched windows, 21 % on a 4-layer batch, 3 % slower on
  one 1200 x 1200 window; per round within +-13 %. Modest: real searches take 10-30 rounds.
- **Setup speed (found on Jetson Orin):** keep-out, copper-shape and mask-opening dilations ran over the whole
  board for every clearance class, about 700 passes over 8 x 6.5M cells. They now run over each shape's own
  box, and the edge band is computed once. The rasters are bit-identical; grid builds are 3-5x faster, and
  Orin's went from more than 15 min to 31 s.
- **M3 + M4, done:** an improvement pass after legalisation. Each connection of a multi-pin net is re-routed
  hard from anywhere on one side of its net's tree to anywhere on the other (pads and tracks: Steiner points)
  and kept if cheaper; connections something has joined are frozen.
- **First quality numbers (rt14) found a real problem:** our signal tracks on plane layers break planes up on
  dense boards. On pico-ice, only 21 % of GND and 22 % of +3V3 remains one connected pour (72 % before
  routing); on moteus, +3V drops from 84 % to 51 %. They pass DRC but are electrically poor (return paths).
  The 2x plane-layer cost looked too cheap, **but the metric itself was wrong**: the raster island model
  blocks an extra half track around every track. KiCad's own fill (our board as refilled by the DRC, against
  the designer's file) shows our planes as whole as the designer's or better on 5 of 6 boards (e.g. buspirate
  GND 0.75 / 0.83 vs 0.59 / 0.79; moteus GND 0.59 vs 0.55). The exception is pico-ice's GND plane (0.23 vs
  0.66; its +3V3 plane is fragmented for the designer too: 0.17, ours 0.21). Reports now use KiCad's fill
  (`quality.plane_fill`). Plane cost 6x was mixed (pico-ice GND 0.27, moteus +3V worse), so it stays at 2x.

- **The improvement pass broke connectivity at first (rt15).** Unconnected rose on 10 boards with 0 routing
  errors (HackRF 2 -> 10, aioc 2 -> 8, veml7700 0 -> 1). It took a connection's two sides from the original
  pad tree, but after an earlier connection had moved onto a Steiner point the copper no longer matched that
  tree. On veml7700, SDA's R6-U1 connection saw both sides share a cell, took a one-cell "path" and cut R6
  off. Now each connection records what its ends attach to (a pad or another track), and the sides are found
  by walking those attachments; a connection something hangs on is not moved, and loops are left alone. A
  grid-level connectivity check on veml7700 and aioc confirms it; a test covers a star-shaped net.
- **rt16 (fixed improvement pass + window growth), 16 pilot boards:** 0 routing errors except pico-ice 1,
  as in rt14. Unconnected: tzarc 1 -> 0; hackrf, moteus and pico-ice +1 each. Shorter and fewer vias on 13 of
  16. A round-capped A/B (the same route written before and after the pass, both checked by KiCad DRC) shows
  the pass keeps every net's own copper connected; the +1s come from pours:
  - moteus: +3V's tracks and vias are identical before and after, but other nets moved, and KiCad's refill of
    the small +3V pours on B.Cu (not planes in our model) split one of them;
  - hackrf: the same on the VCC plane (In2.Cu): plane repair ran before the pass, so tracks it moved could cut
    the plane again. Plane repair now runs after it.
  - pico-ice: no change (17 / 17).
- **Q9 / exact pin escapes, done (`router/escape.py`):** a zero-slack pin (no legal cell of its own: 0.2 mm
  pins at 0.4 mm pitch with 0.2 / 0.2 rules) gets an exact escape before routing: a stub on its axis, a
  45-degree leg, and a jog onto a cell centre. This copies the asac-fc designer's fan (stub lengths stepping
  by 0.17 mm per pin, then a turn). Pins of one chip side split into two halves by where their nets go; each
  half is planned from its outer end in, so stubs stagger. Every piece is checked exactly against other nets'
  pads (sampled every 5 um) and earlier escapes (segment distance), and the end cell must leave room for the
  pins still to come. Escapes are claimed in every raster like pad copper; a pin's connections start at the
  end cell, and the escape is written only if a route uses it. 300 s runs (unconnected / routing errors):
  asac-fc 45 / 12 -> 6 / 0, twistedfields-rp2040-debugger 33 / 6 -> 1 / 0, mnt-reform2-trackball2 36 / 3 ->
  6 / 0, pico-ice 16 / 1 -> 13 / 1; buspirate and redboard unchanged. Setup +3-4 s on these boards (planner
  vectorised: 41 s at first).
- **Found while validating escapes: hard routing could start on a blocked terminal.** The search seeded every
  source cell at distance 0, even one inside another net's footprint, so legalisation could keep a path
  whose first cell is a conflict (asac-fc: RX1 / TX1 escape ends, 0.198 mm for 0.2). Sources now have to be
  passable; such a connection falls back to the soft path and rips its blocker like any other.
- **And a via could land on a blocked cell (pico-ice's one clearance error since rt12).** A layer change set
  the distance on every layer of the cell without checking the cell was passable there. Normally the via's own
  legality covers that, but inside a net's own through-hole pad vias cost a flat 0.5, so a plane-repair
  fan-out of GND changed layer in a GND header pin and left on B.Cu from a cell inside /ICE_3's footprint
  (0.1198 mm for 0.127). Vias now land only on passable cells. A per-stage check (conflicts after
  legalisation, the improvement pass and plane repair) is 0 / 0 / 0 on pico-ice and asac-fc; both bugs have
  tests.
  A first version made the search check every via landing per round: exact, but 2.3x slower per scan round
  on hackrf (full-size tensors every round; rt17 hackrf ran out of budget, 3 -> 18 unconnected). The bypass is
  only the cheap via in an own through-hole pad (elsewhere a via's legality already covers a track there), so
  now that cheap via is offered only where a track may sit on every layer; same result, no slowdown.
- **Footprints and rip-up, faster with identical results:** a connection's footprint was a dense conv2d per
  layer over its path's box (mostly empty for long paths) and waited on the GPU in `nonzero`; it is now the path
  cells plus the kernel's offsets, then `unique`. The rip-up pass checked each nearby connection with four
  `isin` calls and a host sync; it now checks all candidates at once against dense masks. Checked against the
  old code on buspirate: all 636 footprints and all 57 blocker lists during a route identical. A 10-round
  buspirate route: 98 -> 57 s.
- **The improvement pass was not deterministic:** it gathered each side's copper from a set holding
  `id()`s (memory addresses), so iteration order, and with it which connection owns a shared cell, changed
  from run to run. Fixed order now; three runs identical, and equal to the old code's.
- Escape end-cell variants, round-capped A/B on the four boards with escapes: the 3 x 3 end block with a 3 mm
  stub cap left 3 / 5 / 16 / 1 unconnected (asac-fc, trackball2, pico-ice, twistedfields), 4 neighbours with a
  5 mm cap 8 / 12 / 16 / 5. Kept the 3 x 3 block.
- **M2, done:** a connection with no path at all gets its window widened (twice at most: half its larger
  side + 2 mm each way); negotiation keeps going while windows grow. Tested with a wall whose only gap lies
  outside the first window.
- **T3, done:** held-out set of 25 untouched boards and round-capped A/B runs (M10_REPORT, Test hygiene).
- **M1 (preferred layer directions), deferred:** our via counts are below the designer's on 12 of 16 boards
  (0.07-0.79x), so crossings are not the problem the metrics show. It also needs the direction factor in the
  trace kernel, or the trace can pick a wrong predecessor.

## The review (verbatim)

This is a strong, disciplined prototype: you have a real corpus, an independent referee (`kicad-cli` DRC), and a tight root-cause debugging loop that already gets 10/16 pilot boards and 34/51 broad-corpus boards to 0 DRC errors.

That said, the current architecture has several **hard correctness bugs** (some producing electrically invalid boards even when DRC passes), **severe GPU under-utilization** driven by uncoalesced memory access and host synchronization, and **architectural ceilings** that will hit hard as you move to finer pitch, power nets, diff pairs, and larger boards.

Below is a direct, ranked review across the five areas requested.

---

## 1. Direction & Architecture: Where This Design Hits a Ceiling

Using PathFinder negotiated congestion is a sound algorithmic foundation for PCB routing, and using exact pad SDFs with a narrow-track fallback is pragmatic. However, **uniform fine-grid Bellman-Ford on a GPU is the wrong workhorse for the whole routing problem**, and you are already seeing its ceilings:

1. **Uniform raster scaling & grid aliasing (already hitting the wall)**
   - Memory and work scale as $O(A / p^2)$ per layer per clearance class. At `pitch = (track+clearance)/8`, a 0.1 mm/0.1 mm HDI board (`pitch = 0.025 mm`) of 150×150 mm × 6 layers is 216M cells (~2.6 GB for one clearance class's 3 `int32` maps). Adding per-netclass track widths will create a `(width, clearance)` combinatorial explosion in `Grid.__init__`, blowing past your 8 GB VRAM.
   - Zero-slack fine pitch (0.4 mm QFN at 0.2 mm clearance on `asac-fc` / `twistedfields` / `trackball2`) is a fundamental grid-aliasing failure. Adding exact on-axis escape stubs will fix standard QFNs, but will not generalize to rotated fine-pitch footprints, arbitrary-angle connectors, or dense BGAs without an off-grid detailed router or local sub-grid.

2. **Full-window GPU Bellman-Ford vs. Multi-Resolution + CPU A\***
   - Commercial and strong academic PCB routers (Allegro/Specctra, FreeRouting, TopoR, academic two-stage routers) **never** run uniform fine-grid Bellman-Ford across full net bounding boxes:
     - **Two-stage (Global + Detailed) / Coarse-to-Fine**: Routing a 60 mm trace at 0.05 mm pitch explores a ~1200×1200 window when 95% of the path is open space. Solving congestion on a 4×–8× coarser global grid first (16×–64× fewer cells) and then restricting the fine-grid search to a narrow corridor around the global path is the standard way to scale.
     - **A\* vs. Bellman-Ford on small batches**: Once you switch to `apart=True` (round 1+) or legalisation (`B=1`), GPU Bellman-Ford relaxes every cell in the window in serial-latency-bound sweeps. A multi-threaded C++/Rust/Cython **A\*** with octile heuristic on your 8-core i7 visits $O(\text{path length})$ cells instead of $O(H \cdot W)$ — typically 50–500× less work per net. GPU Bellman-Ford only wins when `B` is large (round 0, non-overlapping short nets) or for multi-target fan-outs.
     - **No push-and-shove / topological elasticity**: A raster grid cannot nudge a trace by 0.05 mm to let another pass. PathFinder compensates by ripping whole nets, which works well on low/medium-density boards, but stalls on tight channels (e.g., `pico-ice` FPGA-to-header still has 15 unrouted even though all are statically reachable).

3. **Rigid 2-pin MST decomposition (`route.py:_mst`)**
   - Splitting an $N$-pad net into $N-1$ independent 2-pin Euclidean MST edges prevents Steiner T-junctions, wastes routing area with parallel same-net traces, and ignores obstacles and layers. In a grid router, making all already-routed cells of the same net $D=0$ sources/targets is cheap and significantly improves routability and wirelength.

4. **Roadmap mismatch (diff pairs, length matching, power nets, HDI)**
   - **Power widths**: Adding multiple widths multiplies raster maps and footprint kernels.
   - **Diff pairs & length matching**: Coupled differential pairs and meander length matching are fundamentally **shape/geometry operations**. Trying to shoehorn them into a uniform raster Bellman-Ford will be painful and fragile.

**Recommendation on direction**: Keep the GPU raster + PathFinder engine as your **global / bulk-negotiation router** (ideally coarse-to-fine), pair it with a **fast CPU A\*** for small batches/legalisation, and plan for a **shape-based / off-grid detailed & post-route layer** for pin escapes, diff pairs, and cleanup.

---

## 2. Code Quality & Correctness Risks (Ranked by Impact)

### Critical / Electrical & DRC Bugs

1. **PTH drill holes do not block other-net tracks on copperless layers or when `hole_clearance` dominates (`grid.py:_raster`)**
   - `self._hole_all(ot, ...)` and `self._hole_all(on, ...)` are only called inside `if p.npth:`.
   - For a plated through-hole pad that has `layers = ("F.Cu", "B.Cu")` on a 4-layer board (or `remove_unused_layers` in KiCad), or where `hole_clearance > clearance + annular_ring`, `ot` and `on` do **not** block other nets' tracks from running right through the drill hole on inner layers (or violating `hole_clearance` on outer layers). This causes shorts or `hole_clearance` DRC errors.

2. **All nets silently capped at 0.25 mm track width (`board.py:_rules`)**
   - `r.track = max(min(default.get("track_width") or 0.25, 0.25), mins.get("min_track_width") or 0)` forces high-current power and motor-phase nets (`mp2-esc`, `moteus-r5`, `libresolar-bms-c1`) to ≤ 0.25 mm.
   - This passes KiCad DRC only because KiCad DRC enforces `min_track_width`, not netclass `track_width`. Electrically, these boards would fuse traces on power-up.

3. **Full-width diagonal segments can cut corners where only a narrow track fits (`grid.py:search` + `route.py:items`)**
   - In `grid.py:search`, `passable = torch.isfinite(C)` uses the **narrow-track** legality (`on`), so `diag_ok` permits a 45° step whenever the two orthogonal corner cells are narrow-legal.
   - In `route.py:items`, `w = r.neck if step and (nk[t - 1] or nk[t]) else r.track` emits a **full-width** diagonal segment if both endpoints are full-width legal — ignoring that the orthogonal corner cell it cuts across was only narrow-legal. That can produce clearance DRC violations.

4. **`merge_vias` can create clearance violations and disconnect thermal pads (`route.py:merge_vias`)**
   - The comment assumes the stub lies inside the two via pads. That is **false** when `lim = via_drill + hole_to_hole` approaches or exceeds `via_d` (e.g., a `.kicad_dru` rule with `hole_to_hole = 0.5 mm` and `via_drill = 0.3 mm` gives `lim = 0.8 mm > via_d = 0.6 mm` — the two pads don't even touch!). Even at `lim = 0.55 mm < 0.6 mm`, the pinch waist of two 0.3 mm-radius disks is $2\sqrt{0.3^2 - 0.275^2} = 0.24\text{ mm} < 0.25\text{ mm}$ track width. The added stub is never checked against other nets' clearances.
   - If a thermal pad has a single-cell via-in-pad (0 segments), `ends.get((x, y, n))` is empty. If `merge_vias` drops that via in favor of a nearby same-net via, the thermal pad is silently left unconnected.

5. **Footprint `ref` collision corrupts net ties and mask openings (`board.py:load`)**
   - Inside `for fp in root.children("footprint"):`, `own` and `mine` filter the global `pads` list by `q.ref == ref`.
   - Any two footprints sharing a reference (empty `""`, `REF**`, fiducials, logos, unannotated parts) merge each other's nets into `own` and `mine`. Collect `fp_pads` per footprint instead.

6. **`_repair_planes` destroys existing fan-outs on budget timeout and ignores pour keepouts (`route.py:_repair_planes`, `board.py:load`)**
   - `_repair_planes` rips all `todo` fan-outs (`j["path"] = None`) *before* checking `if time.monotonic() - t0 > budget_s: break`. If the 300 s budget was already reached during legalisation, it deletes valid fan-outs and exits without re-routing them.
   - `board.py:load` does not parse `copperpour not_allowed` in keepout zones, and `Grid.__init__` does not subtract keepouts from `plane_mask` / `plane_layers`. A plane fan-out can therefore drop a via into a keepout where KiCad will not pour copper.
   - `board.py:load` sets `rules.zone_min` to the `max` across *all* zones rather than per-zone, and ignores per-zone `clearance` overrides.
   - When a net has multiple plane layers (e.g. `In1.Cu` and `In2.Cu` both GND), `_repair_planes` unions their largest islands without verifying they are stitched together, and only checks `l = next(iter(isl))` for THT pads.

### Medium-Impact Correctness & Numerical Risks

7. **Early-stop bugs in `grid.py:relax`**
   - `bool(torch.isfinite(now).all())` means if **one** job in a batch is unreachable (`INF`), early stopping is disabled for the *entire batch*, forcing full fixed-point convergence.
   - For plane fan-outs (`via_end=True`), `search()` minimizes `D + CVb` at targets, but `relax()` only tracks `D` at `tgt`. `D` can stabilize at a track-reachable cell whose `CVb` is `INF` or expensive, stopping early before a slightly longer path reaches a legal/cheaper via cell.

8. **Multi-class clearance double-dilation (`route.py:_costs`)**
   - When a high-clearance net `k` (e.g., 0.5 mm HV) queries `others_t`, `max_pool2d` dilates *all* entries in `occ_t` by `cl_k - cl_0` (0.3 mm).
   - Another 0.5 mm HV net *already* stamped a 0.5 mm footprint into `occ_t`, so it gets dilated to **0.8 mm** (and with a square `max_pool2d` kernel, **1.13 mm** on diagonals!). This wastes routing area between same-class HV nets.

9. **Forced pad centre opening intentionally creates DRC violations (`grid.py:__init__`)**
   - When `not len(cells)`, forcing `on[l, i, j] = k` overrides `BLOCKED` cells inside a neighbor's clearance zone, directly causing the 0.003–0.016 mm DRC errors you saw on `asac-fc`.

10. **Board parsing & output gaps (`board.py`, `route.py:write`)**
    - `_shapes()` skips `gr_line`/`gr_arc`/`fp_line`/`fp_arc` on copper and mask layers (missing drawn copper antennas/net-ties/mask slots) and treats unfilled outlines (`fill none`) as solid filled polygons.
    - `_dru()` regex scraping will misinterpret `!=`, boolean negation, layer-scoped rules, area/courtyard-scoped rules (like BGA clearance relaxations), and rule priorities/severities.
    - `write()` strips tracks/vias but leaves stale `(filled_polygon ...)` inside zones. Opening the output file in KiCad without running a pour refill shows shorts everywhere.
    - `planes()` ignores outer-layer (`F.Cu`/`B.Cu`) pours, which matters heavily on 2-layer boards.
    - Minor code-quality issue: `grid.STATS` is a process-global mutable dict that accumulates across calls in the same process.

---

## 3. Testing, Methodology & Blind Spots

### What you are doing right
Using 111 real human-designed boards, using `kicad-cli` DRC as an independent referee, splitting failures with `diag_static`, and writing a unit test for every root-caused bug is exemplary.

### What is flawed or missing

1. **The KiCad PNS comparison is not a fair benchmark**
   - KiCad's PNS is an *interactive* single-net push-and-shove engine, not an auto-router. Driving it headless (where it placed 0 vias on HackRF and left 826 unrouted) sets an artificially low bar.
   - **Action**: Benchmark against **FreeRouting** (the de facto open-source KiCad auto-router) on the same 16-board pilot set with the same 300 s budget. That will give you an honest baseline for completion rate, speed, and route quality.

2. **You are only measuring completion and DRC errors — not route quality or electrical sanity**
   A router can score "0 unconnected, 0 DRC errors" while producing a terrible PCB. Add these metrics to `report.json` and compare them against the **human designer's original board**:
   - **Total wirelength** (ratio to designer's wirelength and to HPWL/MST lower bound).
   - **Via count** (ratio to designer's via count — grid routers routinely place 2–4× too many vias).
   - **Plane integrity**: How much copper area was removed from inner planes, and how many cuts/slots were introduced in the GND return plane?
   - **Neck-down fraction**: % of track length routed at `r.neck` vs `r.track`.
   - **Power net compliance**: % of power/high-current nets routed at their netclass width (currently 0% if > 0.25 mm!).

3. **Experimental hygiene**
   - **Held-out set**: Tuning `pres`, `hist_inc`, `PLANE_COST`, `via_cost`, and `max_cells` directly against the 16-board pilot and then the broad corpus risks overfitting. Freeze a 20–30 board held-out set that you only evaluate on milestones.
   - **Wall-clock non-determinism**: Running 300 s budgets on a laptop GPU under WSL2 (subject to thermal throttling and Windows scheduling jitter) makes results non-deterministic (as you already saw on `redboard`). Track deterministic iteration-capped runs alongside wall-clock runs.
   - **Missing unit tests**: Add targeted tests for PTH inner-layer hole clearance, full-width diagonal over narrow corner, `merge_vias` with `lim > via_d` and thermal via-in-pad, duplicate footprint refs, and `relax()` with one unreachable job in a batch.

---

## 4. GPU & CPU Performance (Concrete Wins, Ranked by Impact)

### 1. Fix uncoalesced memory access and serial latency in `_scan_horizontal` (`sweep.py:57`)
- `_scan_horizontal` indexes `off = base + row * W + j` where adjacent threads in a warp hold adjacent `row` values. That is **stride-`W` uncoalesced global memory access** — up to 32× memory-bandwidth waste on 2 of the 8 sweeps!
- Furthermore, looping `for t in range(0, W)` has $O(W)$ sequential global-memory latency (1200 dependent loads/stores on a 1200×1200 window).
- **Fix**: The recurrence $d_t = \min(d_t, d_{t-1} + w_t)$ is an **associative scan** over the 2-tuple $(a, b)$ representing $f(x) = \min(a, x + b)$, with composition:
  $$(a_1, b_1) \circ (a_2, b_2) = (\min(a_2, a_1 + b_2),\ b_1 + b_2)$$
  Implementing `_scan_horizontal` with `tl.associative_scan` along contiguous row tiles (100% coalesced loads/stores, $O(\log W)$ depth inside each tile) will dramatically cut both bandwidth and latency. You can apply the same blocked associative scan to `_scan_vertical` when `B * L` is small.

### 2. Eliminate CPU–GPU synchronizations in the hot loops (`grid.py:relax`, `route.py:_job_foot`, `route.py:_net_foot`)
Right now you are stalling the CUDA command queue constantly:
- **`grid.py:relax`**: Every single scan round (0.9 ms!) executes `D.clone()`, `torch.equal(D, old)`, `torch.where(tgt, D, INF).amin(...)`, and `bool(torch.isfinite(now).all())` — **2 full host syncs + a full-tensor copy per round**.
  - *Fix*: Check convergence only every 4–8 rounds, OR pass a single 1-element `changed` int32 flag into the Triton kernels (`tl.atomic_or` only when a lane actually improves `D`) so you eliminate `D.clone()` and `torch.equal()` completely.
- **`route.py:_job_foot` & `_net_foot`**: `_neck()` calls `.cpu().numpy()`, then immediately uploads back to GPU; `_job_foot` calls `torch.nonzero()` twice (each forces a CUDA sync to know output size); `_net_foot` calls `torch.unique()` twice (2 more syncs). That is **~5 full GPU–CPU syncs per connection** on every `_refresh`!
  - *Fix*: Keep `P` on GPU (avoid `.cpu().numpy()` in `_neck`), and either batch footprint convolutions across all changed jobs in a batch, or store per-net footprints as dense bounding-box masks and scatter-add directly into `occ_t` without `nonzero`+`unique` round-trips.

### 3. Hybrid CPU/GPU split: Use CPU A\* for small batches and legalisation
- When `apart=True` degrades to `B = 1..4` (late negotiation, legalisation, `_repair_planes`), GPU Bellman-Ford is doing 100× more work than necessary while paying WSL2 CUDA launch overhead (~15–30 µs × ~14 launches × 20 rounds ≈ 5–10 ms of pure launch overhead per net).
- **Fix**: Keep the GPU Triton scanner for large batches (round 0, early negotiation, multi-target plane fan-outs), and dispatch `B <= 4` (or `hard=True` legalisation) to a **C++/Rust/Cython multi-threaded A\*** on your 8-core CPU. For single-net searches, CPU A\* with octile heuristic will routinely run in < 1 ms. (I am unsure of your exact Python-to-C++ build tolerance, but even a small pybind11/Cython/Numba kernel would pay off massively here.)

### 4. Cut DRAM footprint & kernel launches in `grid.py:search` and `sweep.py:relax`
- `search()` allocates 4 full `(B, L, H, W)` tensors for diagonal `step[(dy, dx)]` plus 4 `diag_ok` bool tensors, and `relax()` launches 9 separate kernels per round.
- **Fix**: Pass `C` directly to `_scan_vertical` and compute `diag_ok` + `SQ2 * C` on the fly (eliminating 4 full-size tensors and halving DRAM traffic). Fuse forward+backward sweeps (or at least fuse the through-via relaxation into a Triton kernel with the sweep).
- In `sweep.py:trace`, `cells.cpu().numpy()` copies the entire `(B, 8*(Hb+Wb)*L)` buffer (mostly uninitialized garbage!) over PCIe. Slice `cells[:, :int(n.max())].cpu().numpy()` instead. Also note `_trace` runs 1 thread per job — fine if `B` is large and paths are short, but slow for long paths with `B=1`.

### 5. Coarse-to-fine routing & better batch packing (`route.py:route_batch`)
- **Aspect-ratio-aware batching**: `route_batch` sorts by area `h * w`. Packing a 1000×50 job with a 50×1000 job pads the batch tensor to 1000×1000 (**20× wasted cells**). Sort/bucket by `(h, w)` similarity (e.g., max-side and aspect ratio) and use largest-degree-first graph coloring on the overlap graph for `apart=True`.
- **Coarse-to-fine**: A 4× coarser grid pass (~16× fewer cells, ~4× fewer scan steps) to produce a guide corridor, followed by a fine-grid search in a ±1.5 mm band around that corridor, will cut `Hb * Wb` by 5–20× on long nets.

---

## 5. Missing Points & Blind Spots

1. **No preferred routing direction (H/V layer bias)**: Real PCB routers bias layers (e.g., `F.Cu` horizontal, `B.Cu` vertical, alternating inner layers) with a small wrong-way penalty (~10–20%). This is ~3 lines in `grid.py:search` (`step`) and drastically reduces planar blocking, vias, and negotiation rounds.
2. **Static routing windows never expand (`route.py:_pair`)**: A connection's window is fixed forever at `bbox + max(2 mm, 30% span)`. If a large keepout, board cutout, or congested bus forces a detour outside that box, the net can *never* route. Expand the window progressively when a job fails or stays conflicted across rounds.
3. **No post-routing cleanup / rip-and-reroute optimization**: Once conflicts reach 0, the router stops — keeping every ugly detour and extra via introduced during high-`pres` negotiation. A single fast pass at the end re-routing each net with `pres=0, hist=0, hard=True` (keeping the new path if shorter / fewer vias) plus collinear/45° smoothing will noticeably improve route quality at minimal time cost.
4. **Same-net Steiner sharing**: Allowing connections of a multi-pin net to connect to any already-routed cell of that net (not just the original MST pad pair) will cut wirelength and congestion, especially on bus/power/clock nets.
5. **WSL2 kernel-launch tax**: WSL2 adds measurable CUDA launch latency compared to native Linux. Because your current `relax()` and `_job_foot()` are launch- and sync-heavy, you are paying a hidden WSL2 tax on top of the sync stalls. Worth benchmarking one board on native Linux if you haven't already.
6. **Bridging to Placement (Milestone 6)**: If you plan to build a placer next, don't couple it to the fine-grid detailed router — it will be far too slow for a placement inner loop. A 4×–8× coarse global router (which you already want for speed anyway) is the exact congestion estimator a placer needs.
## Quality beyond DRC (2026-12-01)
The owner's point: speed only matters if the routing is good, and DRC only says a board is legal. So a scorer
(`router/quality.py`) now reads any routed board file (ours, the designer's, FreeRouting's) and reports:
differential pairs (share run side by side, P/N length mismatch), return paths (signal length with a pour on an
adjacent layer; signal length on plane layers), power (our width over the designer's per net; decoupling path
from each capacitor to the nearest IC pin of its supply), numbered buses (skew), and shape (segments per 10 mm,
short pieces, corners sharper than 90 degrees). Every report.json has it, ours and the designer's side by side,
and the FreeRouting harness scores its boards the same way.

**First comparison (rt18, 10 boards both routers finished):**
- pairs side by side: designer 0.41-0.92, ours 0.00-0.24, FreeRouting 0.00-0.38. Neither router paired.
- signal on plane layers: designer 0-28 %, ours 0-5 %, FreeRouting 50-61 % (it cuts its planes up).
- power: on boards with no power netclass we ran supplies at signal width (width ratio 0.4-0.8 of the
  designer's), as did FreeRouting.
- decoupling path: ours usually the shortest of the three.
- shape: ours 10-24 segments per 10 mm, designer 4-10, FreeRouting 2-7: a grid staircase.

**What changed, and what it did (round-capped or 300 s runs, no new routing errors):**
- *Staircase:* the backtrace now treats predecessors within 1e-5 (relative) as tied and keeps the last
  direction: equal-cost grid paths differ only in float rounding, which made them zigzag. Segments per 10 mm
  roughly halved (rvpc 10.5 -> 4.7, designer 4.6; mp2-esc 14.5 -> 6.8; veml7700 13.3 -> 7.5); unconnected
  unchanged or better (hackrf 3 -> 2 in a round-capped A/B).
- *Power:* supply / ground nets the board gives no wider netclass get twice the track width (at least 0.5 mm,
  at most 1 mm). They route at the normal width and widen afterwards wherever the wide track fits (raster room,
  and outside every other net's footprint grown by the extra width, so no conflict can result). Routing them
  wide from the start cost connections on dense boards (hackrf 3 -> 6); widening afterwards costs none (hackrf
  2, redboard 0). Width ratio: aioc 0.81 -> 0.88, otter 0.82 -> 0.89, bluescsi 0.67 -> 0.83, hackrf 0.52.
  Found on the way: a wide net widened the others' footprints by half its extra width, while its own footprint
  reached the full width; legalisation then left conflicts it could not settle (otter: a via 0.07 mm from a
  pad). Fixed by the after-widening design.
- *Differential pairs:* pairs by name (_P/_N, +/-, DP/DM; not supplies). After legalisation the second net
  re-routes hard with cells right beside its partner at half cost (kept if at most 1.5x its old cost), then the
  shorter of the two gets rectangular bumps until the lengths differ by at most 0.1 mm (the designers' tuning
  patterns in the corpus mostly target exactly this: in-pair skew within +-0.1 mm). Pairs coupled: mp2-esc
  0.10 -> 0.68 (designer 0.92), redboard 0.24 -> 0.74 (0.73), hackrf 0.18 -> 0.53 (0.69), torvalds 0 -> 0.42
  (0.41), otter 0.03 -> 0.18 (0.71). P/N mismatch: redboard 0.02 mm (designer 0.76), otter 0.04, hackrf 0.24.
- *Return paths:* on a 2-layer board with a large ground pour on one side only (33 of 130 two-layer corpus
  boards), that side costs signals 1.5x, so they keep the pour whole where the other side has room. On 8 such
  boards (300 s each) the share of signal length over a return pour rose on every one (adsbee 0.60 -> 0.82,
  designer 0.92; mobile-whip 0.52 -> 0.75 / 0.78; msxpi 0.28 -> 0.49 / 0.54; rx 0.17 -> 0.33 / 0.42), for about
  1 % more length and a few vias.
- *Found by the grown corpus:* sf-motion draws solder-mask openings as lines; lines and arcs were skipped as
  shapes, so our tracks ran under them (19 mask bridges -> 0). Lines and arcs now count (as zero-area outlines,
  rasterised along their edges), on mask and copper layers.
- *Tried and dropped:* a geometric straightening pass after routing (one or two 0 / 45 / 90-degree pieces through
  free cells). It saved only 1-6 % of segments on top of the trace fix and first broke Steiner attachments
  (connections ending on a moved track: aioc 2 -> 7 unconnected until guarded). Not worth a stage.
- Still open: a real pair router (pairs routed together from the start, the designer's gap); shape (we are
  still 1.3-2x the designer's segments per 10 mm, mostly short pieces at pads and width changes); small outer pours split by wider tracks (aioc +1 unconnected); bus length targets from the
  designers' tuning patterns (only 2 corpus boards state length rules).

## Corpus grown (2026-12-01)
The owner: a larger pool to draw from, so key issues are not missed. The same tools and checks as before
(text only, nothing downloaded executed; open licences; KiCad 6+; designer-routed; at most two boards per
repo), from the earlier GitHub search plus 49 new searches aimed at FPGA, DDR, PCIe, USB 3, HDMI, BGA, 6-8
layers, RF, motor, power and audio: 122 -> 282 boards (279 designer-routed). `python -m pcbroute.bench.pool
manifest.json --n 30 --seed N` draws a set across category x layers x size; the 25 held-out boards
(`bench/heldout.txt`) are excluded unless `--heldout` is given.

**40-board check (2026-12-01):** a stratified draw from the grown corpus (`pool.py --n 40 --seed 2`, held-out
excluded), each board routed at 300 s with the rt18 code and with the current code, KiCad DRC and the scorer.

| | rt18 | now | designer |
|---|---|---|---|
| fully routed and DRC-clean | 21 / 40 | 23 / 40 | |
| unconnected, total | 1835 | 1732 | |
| routing errors, total (boards) | 256 (4) | 158 (5) | |
| pairs side by side | 0.12 | 0.35 | 0.70 |
| P / N mismatch, mm | 6.98 | 2.14 | 1.65 |
| return path covered | 0.60 | 0.64 | 0.69 |
| signal on plane layers | 0.039 | 0.037 | 0.086 |
| power width / designer's | 0.75 | 0.86 | 0.95 |
| decoupling path, mm (median) | 13.1 | 12.7 | 15.0 |
| segments per 10 mm | 14.6 | 8.8 | 6.1 |
| short pieces (share) | 0.66 | 0.45 | 0.31 |
| length / designer's | 0.83 | 0.83 | 1 |
| vias / designer's | 0.88 | 0.91 | 1 |

Worse on 5 boards (logged, to trace): imu-array-sensor 1 -> 6 unconnected, machdyne-werkzeug 1 -> 4, buspirate
3 -> 5, cm4-baseboard 27 -> 37, quiver-main 0 -> 1 routing error (its unconnected 265 -> 138).
