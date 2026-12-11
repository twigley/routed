# M10: pcbroute's own router (GPU, negotiated congestion)
Status: reference (2026-12-03). Design and results of the GPU router; the CLI route to it is `pcbroute auto ... --router gpu` (README). Numbers are for the dates given.

Goal (user, 2026-11-29): our own code does the routing, optimised for speed, multi-core and GPU, instead of
KiCad's push-and-shove router (single-threaded C++, built for interactive use). KiCad stays the file format and
the referee: every result is judged by `kicad-cli pcb drc` (unconnected items and errors).

## Why
The corpus pilot (22 human-designed, fully routed boards; KiCad's router through `pcbroute auto
--rip-existing`, 10 min each, designer's own placement and rules) left 6-826 connections on 17 of the 18
boards that loaded; only a 43-part board finished. On big boards most connections were never even attempted
(HackRF One: 826 unrouted, 0 vias). dual_smd hid this because nothing ever finished it.

## Design (`pcbroute/router/`)
- `board.py`: the KiCad file read by our s-expression parser: pads with real shape, absolute rotation and
  layers, holes, local clearance overrides, Edge.Cuts outline, keep-outs, rules (.kicad_pro).
- `grid.py`: raster per copper layer of which net may put a track centre in each cell (FREE / one net /
  BLOCKED: clearance + track/2 + half a cell from other-net pads, holes, keep-outs, the edge band, outside the
  outline); the same for through vias. `search()` routes a batch of connections at once, each in its own
  window, padded into one (B, L, H, W) tensor: 8-neighbour Bellman-Ford relaxation (no corner cutting) plus
  through vias, then a lockstep backtrace.
- `route.py`: nets -> 2-pin connections (spanning tree over pads); PathFinder negotiation: a cell inside
  another net's footprint (track + clearance around its centre line) costs (1 + history) x (1 + present x
  others), present cost x1.6 per round, history grows where conflicts persist; leftovers are ripped and
  re-routed one by one around everything committed; tracks merged into straight / 45-degree runs and written
  into the board (old tracks and vias removed).

## First results (the 3070 machine, RTX 3070 Laptop, CUDA)

| board | layers / parts | ours: unconnected / routing errors / time | KiCad router (10 min) |
|---|---|---|---|
| sparkfun-veml7700 | 2 / 43 | 0 / 0 / 16 s | 0 unrouted |
| olimex-rvpc | 2 / 38 | 0 / 0 / 44 s | 6 unrouted, 3 DRV |

Errors counted are routing errors; designer-board issues that exist before routing (veml7700 courtyard
overlaps, rvpc fiducials near holes) are excluded. Fixes on the way: pad / footprint clearance overrides
(mounting holes 1.85 mm), track ends kept half a track inside their pad, netclass default widths capped (a
0.762 mm default cannot leave a 0.5 mm LED pad; KiCad's DRC only enforces the board minimum).

## Fixes found on real boards (2026-11-29)
- **Pad / footprint clearance overrides** (olimex-rvpc mounting holes: 1.85 mm) were ignored: 16 hole-clearance
  errors. Read from the pad, else the footprint (`clearance` / `local_clearance`).
- **Track ends inside the pad by at least half a track**: an end at the pad edge pokes its round cap into a
  neighbour's clearance, and source cells carry no cost, so negotiation could never clear it.
- **Netclass default widths are KiCad's interactive defaults**, not DRC rules: rvpc's 0.762 mm default cannot
  leave a 0.5 mm LED pad. Width capped at 0.25 mm (board minimum respected); 1 mm default vias -> 0.6 / 0.3
  where the minimums allow.
- **Margin**: half a cell was far too much. Cell legality uses the exact pad distance, and a segment between two
  legal cell centres (no corner cutting) comes at most pitch^2 / (8 R) closer to an obstacle: margin = 0.01 mm +
  pitch^2 / (4 R). With half a cell, 0.25 mm tracks could not leave 0.5 mm-pitch pads at all (aioc: 43
  connections without a path). Grid pitch (track + clearance) / 8.
- **Inner planes**: an inner pour covering >= 40 % of the board is a plane; other nets' tracks stay off that
  layer, its SMD pads fan out to a via inside the plane outline, its THT pads need nothing.
- **Through-hole pads** change layers for free (no extra via).
- **Solder-mask openings** drawn as shapes (aioc: an exposed rectangle on B.Mask) block tracks on that side
  and vias (8 mask-bridge errors).
- **Routing errors** are now counted as KiCad errors that involve one of our tracks or vias; the designer's own
  issues (connector holes, fiducials, courtyards, thermals) are reported but not ours.

## 16 corpus boards, 5 min each (the 3070 machine, 2026-11-30, before the fixes below)
Ours (5 min) left fewer unconnected than KiCad's router (10 min) on 10 of 15 boards (aioc 20 vs 24, libresolar
84 vs 211, mp2-esc 53 vs 149, olimex-rvpc 0 vs 6, otter-iron 19 vs 41, tzarc-ghoul 256 vs 390) and more on 5
(bluescsi 110 vs 66, openeuroboard 159 vs 82). HackRF One timed out (15 min). But ours had routing errors that
the designers' boards do not have, found by reading every violation:
- **hole_to_hole** (buspirate 21, pico-ice 10): two same-net vias side by side, often GND fan-outs. Now merged
  when closer than drill + hole-to-hole: the dropped via's tracks get a stub to the kept one, inside both via
  pads (`route.merge_vias`).
- **shorts / clearance at fan-out vias** (mikoto 3 shorts): a plane fan-out ends in a via, but its end cell was
  reached by a track step and never paid or checked the via. The end cell's via cost (inf where no via fits)
  now counts when the search picks its target.
- **hole_clearance at slots** (bluescsi 10): oval drills were read as round (short side). Holes keep their
  w x h and are drawn as slots.
- **clearance at custom pads** (otter Q2): the primitives' bounding box was centred on the anchor; it reached
  0.27 mm further on one side. Now centred on the box.
- **dangling vias in split planes** (moteus +3V): a higher-priority pour of another net on the plane layer
  fills there, not the plane. Planes now subtract those pours.
- **solder-mask bridges** (mp2-esc 199): drawn mask openings (fix above, not yet in that run).

Unrouted, two separate causes (`diag_static`: is a connection's source joined to its target through cells
legal for its net, ignoring other routes?):
- **fine-pitch pins**: aioc 19 of 23 and mikoto 27 of 40 unrouted connections have a pin whose only legal
  cell is its centre and no legal neighbour. 0.5 mm pitch, 0.3 mm pins, 0.2 clearance: a 0.25 mm track
  fits on the pin's centre line with 0.025 mm to spare, less than a 0.056 mm cell. Designers route those on
  the exact centre line or neck down (aioc's designer: 0.25 / 0.3 and 0.2 mm at U2). Now: **neck-down** to the
  board's minimum width (>= 0.127 mm) where the full width does not fit: a second raster for narrow tracks,
  narrow cells cost x2, footprints and written widths follow per step. 83 of 120 corpus boards set a minimum
  below their default width.
- **slow negotiation**: bluescsi has no blocked connection at all, but one round took 70 s (4 rounds in the
  budget). The search relaxed one cell per step (a 50 mm path = ~900 steps over the whole window). Now on
  CUDA: **directional min-plus scans** in Triton (`router/sweep.py`), one lane per row / column / diagonal, so
  a round covers whole straight runs; the CPU keeps the plain relaxation; a test checks both give the same
  distances. Triton needs a C compiler (installed gcc into the env on the 3070 machine).

## After those fixes (rt4, 2026-11-30, 300 s budget; KiCad's router had 600 s)

| board | unconnected before -> now | KiCad router | routing errors now | time |
|---|---|---|---|---|
| torvalds-guitarpedal | 20 -> **0** | 19 | 0 | 34 s |
| olimex-rvpc | 0 -> 0 | 6 (+3 DRV) | 0 | 6 s |
| sparkfun-veml7700 | 0 -> 0 | 0 | 0 | 6 s |
| aioc | 20 -> 5 | 24 | 2 (mask web, fixed since) | 30 s |
| bluescsi-v2-desktop | 110 -> 3 | 66 | 5 (footprint keep-outs, pad offsets: fixed since) | 187 s |
| otter-iron | 19 -> 9 | 41 | 0 | 83 s |
| mikoto-nrf52840 | 36 -> 13 | 34 | 0 | 109 s |
| buspirate5-rev10 | 272 -> 54 | 371 | 0 | 264 s |
| mp2-esc | 53 -> 51 | 149 | 3 (net-tie copper: fixed since) | 198 s |
| moteus-r5 | 81 -> 62 | 108 | 0 | 250 s |
| pico-ice-rev3 | 155 -> 66 | 168 | 0 | 261 s |
| sparkfun-iot-redboard-rp2350 | 141 -> 18 | 159 | 0 | 270 s |
| openeuroboard | 159 -> 7 | 82 | 0 | 301 s |
| tzarc-ghoul | 256 -> 24 | 390 | 13 (NPTH local clearance, copper logo: fixed since) | 284 s |
| libresolar-bms-c1 | 84 -> 46 | 211 | 1 (net tie: fixed since) | 172 s |
| hackrf-one (437 parts, 4 layers) | timed out -> 44 | 826 | 201 (via hole clearance: fixed since) | 300 s |

All 16 boards: as few or fewer unconnected than KiCad's router on every board, in half its time. HackRF: KiCad's rule set has a hole clearance (0.254 mm) larger
than a via's copper clearance (annulus 0.10 + 0.127), so vias now keep max(copper, hole) clearance from other
copper; an NPTH pad's local clearance counts from its shape, not its drill.

Speed: the Triton scans cut search time 10-36x (veml7700 69 s -> 1.9 s, aioc 186 s -> 18 s). Found in this run
and fixed since: keep-outs drawn inside footprints (Pico antenna / test-point keep-outs) were not read, and
keep-outs only stopped track *centres* (a track's edge could cross by half its width); pad shapes offset from
their hole (`drill (offset ...)`) sat 0.8 mm off; copper drawn as graphics (net ties, `fp_poly` on F.Cu) was
invisible, so a via landed in a net tie; the board's minimum solder-mask web (`solder_mask_min_width`) applies
around drawn mask openings. Speed / convergence since: per-connection footprints cached (bluescsi spent 59 s
re-drawing whole-net footprints), all conflicts checked in one pass, and the final one-by-one pass rips up
what blocks a connection (its least-conflicting path; each connection ripped at most 3 times).

## rt5 (all fixes above, 2026-11-30)
Routing errors: 0 on 14 of 16 boards (was 201 on HackRF: via hole clearance). Left: HackRF 4 mask bridges at
a mask-only test-point pad (an F.Mask aperture with no copper: now a mask opening, widened by the pad's mask
margin / the board's pad-to-mask clearance); redboard 1 not reproducible in a re-run (its other bridges are the
designer's mask polygons). Unconnected: tzarc 24 -> 3, openeuroboard 7 -> 1, redboard 18 -> 6, moteus 62 -> 55,
HackRF 44 -> 67 (vias now keep hole clearance: bigger, more congestion).

Negotiation stall (pico-ice: ~130 connections in conflict from round 10 on): not windows (132 of 133 stuck paths
well inside theirs). Every conflicted connection of a round was routed against the previous round's paths, so
two nets fighting for a corridor both moved and met again. Now from round 1 a batch holds only connections whose
windows do not overlap, and the occupancy is refreshed after each batch (sequential PathFinder, the GPU still
runs independent connections together): pico-ice 66 -> 40 unconnected, rounds 13 s -> 6-7 s.

## rt6: sequential batching (2026-11-30, 300 s budget; KiCad's router 600 s)

| board | unconnected | KiCad | time |
|---|---|---|---|
| bluescsi-v2-desktop | **0** | 66 | 24 s |
| openeuroboard | **0** | 82 | 28 s |
| olimex-rvpc / sparkfun-veml7700 / torvalds-guitarpedal | **0** / **0** / **0** | 6 / 0 / 19 | 3 / 3 / 12 s |
| otter-iron | 1 | 41 | 19 s |
| aioc / tzarc-ghoul | 2 / 2 | 24 / 390 | 8 / 102 s |
| sparkfun-iot-redboard-rp2350 | 6 | 159 | 93 s |
| mikoto-nrf52840 | 13 | 34 | 21 s |
| buspirate5-rev10 | 18 | 371 | 138 s |
| moteus-r5 | 40 (33 at net ties against shunt pads, see GAPS) | 108 | 100 s |
| mp2-esc | 41 | 149 | 48 s |
| pico-ice-rev3 | 40 | 168 | 233 s |
| libresolar-bms-c1 | 44 | 211 | 21 s |
| hackrf-one | 48 | 826 | 300 s |

Routing errors: 0 on 15 of 16 (redboard: 1 mask bridge, the designer's mask polygons). Most leftovers that
finish early are pins no track can legally reach under our rules. libresolar (U4, a 0.5 mm TSSOP), mp2-esc and
mikoto were all caused by the "largest netclass clearance for every net" shortcut: libresolar's HV class (0.3)
applied to a 0.2 mm Default net, mp2-esc's HV 0.5. Now **per-netclass clearance**:
- nets get their class from the class's net list (KiCad 6), netclass_assignments or wildcard netclass_patterns
  (largest clearance if several);
- one raster set per clearance value in use. A pad keeps max(router class, the pad's class, its local
  override), as KiCad takes the larger of the two items' clearances;
- footprint kernels per class. A higher-class connection widens the others' occupancy by the difference, so a
  pair keeps the larger clearance from either side.

Scan kernels, measured: one round is 0.9 ms on a 300 x 300 window and 3.9 ms on 1200 x 1200, latency-bound
(~0.4 us per sequential step). 16 windows of 300 x 300 cost 1.7 ms, so batching is what fills the GPU.
Software pipelining (`tl.range(num_stages=3)`) gave +15-20% on single windows and -10% batched, so it was not
kept. Searches now stop once every job's best target distance has held for two rounds.

## rt7: per-netclass clearance + early stop (2026-11-30)
**0 routing errors on all 16 boards.** 7 of 16 fully routed (bluescsi, mp2-esc, olimex-rvpc, openeuroboard,
sparkfun-veml7700, torvalds-guitarpedal, tzarc-ghoul). Unconnected: mp2-esc 41 -> 0, libresolar 44 -> 4, HackRF
48 -> 8 (KiCad's router: 826), tzarc 2 -> 0, moteus 40 -> 33 (all at the shunt net ties), buspirate 18 -> 15,
pico-ice 39 (all reachable: negotiation), mikoto 11, redboard 6, aioc 2, otter 2. Early stop: 20-45 % fewer
scan rounds per search.

Leftovers traced since:
- **Custom pads were their bounding box**: mikoto's antenna (AE1, a meandered 0.2 mm trace) became a solid
  11.9 x 8.6 mm block over U6 and the caps beside it. Custom pads are now the union of their primitives
  (polygons, lines / arcs with width, circles, rectangles) and the anchor, by exact signed distance.
- **Footprint mask openings** (SparkFun's DFN-8: one F.Mask polygon per pad, pads on F.Cu only) shut tracks out
  of the pads they expose. Inside a footprint's own opening, cells claimed by its pads' nets stay open; drawn
  board openings and bare test points still block everything.
- **Exposed pads** (QFN / DFN thermal pads): no via spot within 2.5 mm around them, all pin clearance. A plane
  fan-out may now put its via in the pad (>= 1.5 mm both ways, footprint with >= 6 pads); other pads still
  get no via-in-pad (solder wicks into it).

## rt8 / rt9: shapes, numerics, planes that carry signals (2026-11-30)
- rt8 (custom pad shapes, footprint mask openings, thermal pads): mikoto 11 -> 4, redboard 6 -> 0,
  libresolar 4 -> 1.
- **Numerics**: late in negotiation, searches started returning no path (pico-ice 0 -> 39 failures from
  round 13, buspirate 0 -> 14), although every connection was reachable. The present-cost factor grew x1.6 a
  round to ~1e6, and float32 path costs lost unit steps, so the trace's strictly-decreasing guard stopped. It
  is now capped at 1000 (VPR's max_pres_fac); a free layer change inside a connection's own THT pad costs 0.5
  instead of 1e-3, so it stays visible.
- **Plane layers carry signals**: the designers route a lot on the inner layers we treated as solid planes
  (pico-ice: 576 mm on its +3V3 "plane", a third of all its track; buspirate: 808 + 526 mm on its two GND
  "planes"). Plane layers are now routable at twice the cost; the pour flows around the tracks on refill.
- rt9: pico-ice 36 -> 21 (and 174 -> 88 s), buspirate 14 -> 7, HackRF 11 -> 5, mikoto 4 -> 0, otter 4 -> 2.
  **9 of 16 boards fully routed**; routing errors 0 except one mask bridge on redboard (a track through a
  neighbouring pin's mask opening: footprint openings now only admit the nets of the pads inside them).

| board | ours rt9 (300 s budget) | KiCad's router (600 s) |
|---|---|---|
| bluescsi, mikoto, mp2-esc, olimex-rvpc, openeuroboard, redboard, veml7700, guitarpedal, tzarc | **0** | 66, 34, 149, 6, 82, 159, 0, 19, 390 |
| libresolar-bms-c1 | 1 | 211 |
| aioc / otter-iron | 2 / 2 | 24 / 41 |
| hackrf-one | 5 | 826 |
| buspirate5-rev10 | 7 | 371 |
| pico-ice-rev3 | 21 | 168 |
| moteus-r5 | 30 (net ties against shunt pads) | 108 |

## rt10: planes cut by signal tracks (2026-11-30)
With plane layers routable, our tracks can cut a pour into islands, and a plane-net via or through-hole pad on
a small island connects to nothing (pico-ice: KiCad counted 13 more unconnected than our router, all on +3V3 /
GND). Now after routing:
- each plane net's pour is computed as routed (its outline minus other nets' claims and our footprints);
- fan-outs whose via sits off the main island re-route to a via inside it;
- through-hole pads off it get a track onto it;
- a fan-out with nowhere for its via tries 6 mm, then connects to the nearest pad of its net.

rt10: libresolar 1 -> 0, HackRF 5 -> 2, moteus 30 -> 27, pico-ice 21 -> 19. **10 of 16 fully routed.** Found
in rt10, fixed since:
- redboard's mask bridges (1 -> 5): KiCad grows a footprint's drawn mask openings by the board's
  pad_to_mask_clearance (0.05 mm), so that expansion now counts.
- pico-ice still has 9 more unconnected than our count: KiCad's fill drops necks thinner than the zone's
  minimum width, so the islands are computed after the same opening.

## rt11: more rounds (2026-11-30)
Negotiation now runs up to 100 rounds (the budget still stops it); several boards had stopped at 40 with
time to spare. buspirate 7 -> 3, otter 2 -> 1, pico-ice 19 -> 15, and pico-ice's router count now matches
KiCad's (the plane-island model with the zone's minimum width agrees with the fill). Regression found and
fixed since: with the mask expansion, the band around a pin's own mask opening reached past the pin's
clearance zone, so its free cells walled the pin in (redboard U8: 4 pins unreachable). An opening that exposes
one net's pads now gives that band to that net (others stay out): redboard 4 -> 1, 0 bridges.

## rt12 (2026-11-30): 0 routing errors on all 16 boards
10 of 16 fully routed. Left: redboard 1, otter-iron 1, aioc 2, HackRF 2, buspirate 3, pico-ice 15, moteus 26
(KiCad's router, 600 s: 24-826 on the same boards). Times 3-197 s. Full test suite on the 3070 machine: 95 passed,
16 skipped.

## Broad run: all 111 designer-routed corpus boards (2026-11-30/12-01, in progress)
Smallest first, 300 s per board, same scoring (KiCad DRC after a pour refill; routing errors = violations
involving our tracks / vias). **First 51 boards: 34 fully routed and DRC-clean.** It found new cases, fixed
as found (each with a test):
- custom rules (.kicad_dru), the part that raises clearances: rules naming nets / netclasses (the smaller side
  of an A/B pair), rules by item type (via-to-track, track-to-track, ...), hole_clearance and hole_to_hole
  (Jetson Orin PoE 0.5 mm; werkzeug via-to-track 0.2: 152 errors -> 0);
- text drawn on copper (a board title on F.Cu) is no-net copper, as a generous box;
- the via's annular ring minimum (ikoka-nano: 24 errors);
- outlines with arcs (KiCad 7+ zones: a round keep-out made only of arcs was read as empty: two crashes and
  quiver-fc's 71 keep-out errors);
- board paths with spaces (batch script).

**The biggest remaining class is RP2040-style 0.4 mm-pitch QFNs with 0.2 mm clearance** (asac-fc 46,
twistedfields 40, trackball2 37 unreachable connections). A 0.2 mm pin with 0.2 mm gaps leaves exactly zero
slack for a 0.2 mm track on the pin's centre line: designers route those on the exact axis. On a grid the
pin's only legal cell is its (forced) centre, up to half a cell off the axis, so the pin is unreachable or the
track misses clearance by 0.003-0.016 mm (asac-fc: 12 errors). Next: exact escape stubs along the pin axis out
of the pin field, then grid routing from the stub's end.


## External review (2026-12-01)
A full review by another model, with our point-by-point assessment and plan: docs/history/M10_REVIEW.md.

## Test hygiene (review T3, 2026-12-01)
- **Held-out set:** 25 of the 77 designer-routed corpus boards that neither the pilot nor any investigation
  had touched, drawn with a fixed seed (random.Random(0)):
  antmicro-poe-usbc-pd antmicro-sodimm-ddr5-tester anyshake-explorer axxsolder corne-cherry-hotswap cynthion glasgow-revc3 libresolar-uext-esp32-c3 librevna machdyne-blaustahl machdyne-kolsch machdyne-sechzig-mx2 moteus-x1 olimex-gatemate-a1-evb olimex-rp2350-pico2-xxl opentendo-motherboard piantor-left rootthecause-dcdc sparkfun-hstx-dvi sparkfun-ideal-diode starlighteye stm32-quadcopter tesla-m3du-logic torvalds-1590a-compressor twistedfields-driver-module.
  Evaluated only at milestones. A failure seen there is logged, and fixed only once it reproduces on a board
  outside the set.
- **Deterministic A/B:** compare changes with the round count fixed and a long budget
  (`--iters 40 --budget 3600`), so a busy or throttled GPU changes the time, not the result. The 300 s runs
  stay the headline numbers.

## rt16-rt18 (2026-11-30): escapes, two hard-routing fixes, faster footprints
Same 16 pilot boards plus the three RP2040 boards from the broad run, 300 s, KiCad DRC after a pour refill
(unconnected / routing errors). Details and causes in M10_REVIEW ("Progress on the plan").

| Board | rt16 (RP2040 boards: broad run) | rt18 | s (rt16 -> rt18) |
|---|---|---|---|
| aioc | 2 / 0 | 2 / 0 | 21 -> 23 |
| buspirate5 | 3 / 0 | 3 / 0 | 121 -> 86 |
| hackrf-one | 3 / 0 | 3 / 0 | 188 -> 158 |
| moteus-r5 | 24 / 0 | 20 / 0 | 227 -> 199 |
| otter-iron | 1 / 0 | 1 / 0 | 18 -> 17 |
| pico-ice | 16 / 1 | 13 / 0 | 107 -> 95 |
| tzarc-ghoul | 0 / 0 | 0 / 0 | 136 -> 112 |
| the other 9 pilot boards | 0 / 0 | 0 / 0 | |
| asac-fc | 45 / 12 | 6 / 0 | |
| twistedfields-rp2040-debugger | 33 / 6 | 1 / 0 | |
| mnt-reform2-trackball2 | 36 / 3 | 6 / 0 | |

Pilot total 49 -> 42 unconnected, 1 -> 0 routing errors; 0 routing errors on all 19. Length and via ratios
against the designer unchanged on the pilot (e.g. hackrf 0.74x length, buspirate 0.75x vias). What changed: exact
escapes for zero-slack pins, plane repair after the improvement pass, no free start on a blocked terminal, no
cheap via in an own through-hole pad where another net's footprint covers a layer, sparse footprints and a
one-pass rip-up check (same results, 10-30 % faster), a deterministic improvement pass. 114 tests pass on the 3070 machine.


## Held-out set, first evaluation (2026-11-30, rt18 code, 300 s)
25 untouched boards (Test hygiene above), scored once. Per the rule, failures are logged here and fixed only once
they reproduce on a board outside the set.
- **Fully routed, DRC-clean (10):** libresolar-uext-esp32-c3, machdyne-blaustahl, opentendo-motherboard,
  piantor-left, sparkfun-hstx-dvi, sparkfun-ideal-diode, starlighteye, stm32-quadcopter,
  torvalds-1590a-compressor, twistedfields-driver-module.
- **Routing errors on one board only:** axxsolder, 6 copper-to-edge clearance (4 unconnected).
- **A few left (0 routing errors):** anyshake-explorer 1, antmicro-poe-usbc-pd 3, librevna 7, machdyne-kolsch 12,
  rootthecause-dcdc 10, cynthion 17, machdyne-sechzig-mx2 18, moteus-x1 16, corne-cherry-hotswap 26,
  olimex-rp2350-pico2-xxl 38.
- **Failures, logged:**
  - glasgow-revc3: 783 of 797 connections find no path in round 0 (no conflicts at all), 499 unconnected. The
    rt16-era code does the same, so not a regression; cause not yet looked at.
  - tesla-m3du-logic: 4 x 5290 x 7667 grid; round 0 alone takes 295 s of the 300 s budget (942 left).
  - olimex-gatemate-a1-evb: 182 unconnected (FPGA board), over budget (310 s).
  - antmicro-sodimm-ddr5-tester: no result; the log ends after setup (12 layers, 4191 x 5602 cells at
    0.025 mm, about 280M cells per raster: most likely out of memory).
- Length / vias against the designer where routed: 0.73-1.34x length, 0.12-3.1x vias (piantor-left 3.1x: a
  keyboard half with few designer vias).

## Broad run 2 (2026-11-30/12-01, rt18 code, 300 s): the 77 other designer-routed boards
Smallest first; pilot, RP2040 and held-out boards excluded. 75 reported; thunderscope-rev53 and
antmicro-jetson-agx-thor-baseboard (10 layers, 4081 x 7281 cells at 0.025 mm) did not finish (killed at the
time limit / likely out of memory).
- **Fully routed and DRC-clean: 28 of 75.** A few left (1-55 unconnected) and no routing errors: 26 more.
- **Routing errors on 10 boards** (new classes to trace): zynq-som-pinguz 499 clearance, pocketmage-v36-keyboard
  207 (clearance, mask bridges, shorts), quiver-fc 83 items_not_allowed, zynq-sdr-dongle 36, antmicro-scalenode-cm4
  25 shorting_items, eurorack-pmod 22 (mask bridges, hole clearance), cm5-minima 8 hole_clearance, sethernet-se30
  2 items_not_allowed, olimex-esp32-poe2 1 hole_clearance, twistedfields-rp2040-base 1 track_dangling.
- **Too big for the budget (scale, not a routing bug):** quiver-main, mnt-reform2-motherboard30,
  antmicro-kria-k26-devboard, antmicro-jetson-orin-baseboard: every connection gets a path in round 0, but
  that round alone takes 140-460 s (grids of 50-150M cells), so 300 s ends before negotiation; 265-499
  unconnected. Same class as tesla-m3du-logic in the held-out set. glasgow-revc3's "no path in round 0" did not
  reproduce here.
- FPGA / dense boards over budget with tens to hundreds left: butterstick 208, ebaz4205 221, zynq-sdr-dongle
  368, glasgow-revd1 112, zynq-som-pinguz 122, kimchi-micro 53, olimex-esp32-p4-pc 47, ov9281-camera 40.

## Routing errors traced (2026-12-01/02)
The 12 boards with routing errors in broad run 2, re-run after each fix (300 s; unconnected / routing errors):

| board | broad run 2 | now | cause, fixed |
|---|---|---|---|
| zynq-som-pinguz | 122 / 499 | 47 / 0 | custom rule `A.Pad_Type == 'SMD'` -> clearance 0.127 was ignored |
| quiver-fc | 3 / 83 | 0 / 0 | round keep-outs written as one arc with start == end read as a 6 mm line |
| antmicro-scalenode-cm4 | 2 / 25 | 3 / 0 | plated spacer pads listing B.Cu only are copper on every layer for KiCad's DRC |
| eurorack-pmod | 18 / 22 | 19 / 0 | hole clearance of plated pads on every layer; text on a mask layer is an opening |
| cm5-minima-rev3 | 0 / 8 | 0 / 0 | hole clearance of plated pads barely wider than their drill |
| sethernet-se30 | 1 / 2 | 0 / 0 | a pad half under a keep-out started at its forced centre; legal pad cells first |
| olimex-esp32-poe2 | 0 / 1 | 0 / 0 | (hole clearance, as above) |
| twistedfields-rp2040-base | 26 / 1 | 24 / 0 | Steiner joins on the middle of a track: split there (KiCad: dangling end) |
| pocketmage-v36-keyboard | 37 / 207 | 42 / 26 | KiCad 9 shapes on several layers; arcs sampled to 1 um. The rest: the footprint's no-net contact rings overlap pads of other nets (the designer's own board has 37 such violations) |
| zynq-sdr-dongle | 368 / 36 | 365 / 25 | the board has no .kicad_pro: KiCad judges it by defaults the designer never used (0.1 mm tracks against a 0.25 mm default). Excluded from samples |
| i3cblaster (sample) | 4 / 0 | 0 / 0 | pads drawn larger with board-level rectangles (copper + mask): a board shape over one net's pads is that net's |
| cm4-baseboard (sample) | 37 / 22 | 14 / 0 | custom rule `edge_clearance` 0.4 mm was ignored |

Each fix has a test. Also from these: board shapes carrying a net (KiCad 9) are that net's.

## Rust core and GPU pods (2026-12-02/03)

**Why.** A py-spy profile of hw-pdnode on a rented RTX 4090 showed the GPU 11 % busy: the run was bound by Python
issuing small GPU operations (55 % Python / numpy, 31 % PyTorch dispatch, 12 % launches, 2 % waiting on the GPU).
The owner chose Rust for the compiled core (PyO3 + maturin, `cudarc`), kernels in CUDA C compiled at first use by
NVRTC (torch's own libnvrtc, no CUDA toolkit), launched on PyTorch's stream with tensors passed as device pointers.

**What moved** (`rust/pcbroute-core`, loaded by `pcbroute.router.core`; `PCBROUTE_CORE=0` keeps the torch / Triton path):

| step | what | check | effect |
|---|---|---|---|
| 1 (17f4390) | scan / via / trace kernels ported from Triton | bit-identical distances and paths (tests/test_core.py) | — |
| 2 (7518938) | whole search loop in Rust, stop rule on the GPU, rounds queued in chunks; scans per direction; tiled transpose | route digests identical | small windows 7x, search -14..17 % |
| 3 (ca6ac64) | a batch's cost maps in one kernel (was ~25 torch ops per connection) | cost maps equal torch's (soft / hard, wide net) | costs 4-5x faster |
| Python | per-net via cache, hole check filtered to the window, search setup in one transfer (a9d811f, c704885) | digests identical | costs, search setup |

the 3070 machine, 10-round digest runs, identical routes: hackrf 94.8 -> 66.7 s, buspirate 49.6 -> 34.2 s, mp2-esc 24.4 -> 17.6 s.
Second profile (4090, after steps 1-2): GPU 21 % busy; the search loop 19.7 %.

**Tried and dropped.** Skipping jobs at their fixed point (identical, no gain: the target-held rule stops a batch
before jobs settle). A per-job stopping rule (each job stops as if searched alone; search -6 %): changed routes and,
over 9 boards, m2-pcie 0 -> 7 and pico-ice 5 -> 7 unconnected, eurorack 17 -> 433 rounds: reverted.
Straightening batched by window levels (c255fc6): same results, 2-8 % on small boards (windows mostly overlap).

**Pods.** Runpod, image `ghcr.io/<owner>/pcbroute-pod:k10-torch2150` (official torch 2.15 / CUDA 13.2 image + KiCad
10, built by `.github/workflows/pod-image.yml`), up in ~4 min; `pcbroute/bench/pod_run.sh` copies code, boards and the
Rust wheel, runs, fetches results. A 4090 routed hw-pdnode in 47 s vs the 3070 machine's 336 s; host CPU clock matters (a
2.4 GHz EPYC host ran 1.7-2x slower on the same GPU).

## 40-board check s40d (2026-12-03, the 3070 machine, 300 s; code b3a76d3: straightening, stall nudge, pair tuning, netclass
## regex / tuning-profile widths, Rust search loop and cost maps)

| | s40c (0b1c560) | s40d |
|---|---|---|
| fully clean | 25 | **28** |
| unconnected | 1408 | **1146** |
| routing errors | 16 | 16 (pocketmage, as the designer's board) |
| time | 4348 s | **3682 s** (-15 %) |

quiver-main 208 -> 0 (139 s); buspirate, mushak -> 0 (the stall nudge); classic-repair 499 -> 450, ottercast 37 -> 24,
pico-ice 10 -> 5, cm4 22 -> 17. Worse: butterstick 182 -> 201, twistedfields-rp2040-base 19 -> 26.

Pairs (10 pair boards, pod, 4090): length matched within 0.04 mm on 9 of 10 (cm5 0.42), e.g. otter-iron 1.97 -> 0.02,
gmsl 1.08 -> 0.01 mm; coupling lower than the old pair run on otter-iron (0.90 -> 0.21), hackrf, hdmi, bm-badge (being
traced: bumps placed on uncoupled runs first made no difference).

## 40-board check s40k (2026-12-03, the 3070 machine, 300 s; code c18c51a: legalise widens its window when negotiation ended
## early, best-round restore only when not stopped on time)

| | s40d | s40i (+ decoupling-forced MST) | s40k |
|---|---|---|---|
| fully clean | 28 | 27 | **30** |
| unconnected | **1146** | 1207 | 1158 |
| time | 3484 s | 3719 s | 3523 s |

faderbuddy, kicad-keyboard-tutorial -> 0. Worse: cm4-baseboard 17 -> 23, pico-ice 5 -> 7, ottercast 24 -> 26.
Routing each decoupling cap straight to its IC pin (forced MST edges) cost 61 unconnected (pico-ice 5 -> 17,
antmicro and machdyne lost their clean finish): dropped; tight decoupling has to come from placement.

## Stalls with time to spare, and 43-board check s40l (2026-12-03, the 3070 machine, 300 s; code c1c046a)

Boards that stopped well inside their budget with connections left, traced one by one:

- clearbell: a `.kicad_dru` clearance rule with `A.Type != 'pad'` was applied to pads too. Now a separate pad
  clearance per net (`Rules.net_pad_clr`, grid classes keyed on (track, pad) clearance). 1 -> 0 unconnected.
- eurorack-pmod: a pad at the board edge needed the 0.5 mm via (ring <= 0.1) and an explicit 0 edge clearance read
  as the 0.3 floor, not as the 0.5 default. 1 -> 0 unconnected.
- pico-ice: plane-repair jobs failed when tried only after the improvement pass; repair now also runs inside the
  negotiate/legalise loop.
- every board: while under half its budget, negotiation restarts from the legal state on what is left unrouted,
  keeping the better of the two (`RETRY_BEFORE`).
- twistedfields-debugger: a real congestion cycle (12-13 conflicts); retries do not help it.

s40k -> s40l (same 43 boards, same machine): unconnected 1158 -> 1119, fully connected 30/43 -> 32/43, DRC errors
1118 -> 1119. cm4-baseboard 23 -> 10, butterstick (ButterStick) 200 -> 194, classic-repair-toolbox (Open128, a C128
motherboard) 452 -> 435, clearbell (ClearBell_V0.2_Innen) and eurorack-pmod 1 -> 0.

Still unconnected after s40l (KiCad count / connections; corpus slug, board file):

| slug | board file | unconnected | connections |
|---|---|---|---|
| classic-repair-toolbox | Open128 | 435 | 1793 |
| zynq-sdr-dongle | zynq_sdr_dongle | 331 | 1075 |
| butterstick | ButterStick | 194 | 1218 |
| zynq-som-pinguz | Zynq_SoM | 49 | 1173 |
| pocketmage-v36-keyboard | einkPDA_keyboard | 39 | 392 |
| twistedfields-rp2040-base | RP2040_base | 25 | 739 |
| ottercast-audio-v2 | OtterCastAudioV2 | 24 | 586 |
| pico-ice-rev3 | pico-ice | 10 | 315 |
| cm4-baseboard | cm4-baseboard | 10 | 1428 |
| twistedfields-rp2040-debugger | RP2040_debugger | 1 | 153 |
| bread-modular-4mix | 4mix | 1 | 318 |

One regression: pico-ice 7 -> 10. The retry routed two more signals (router 9 -> 2 unrouted) but put more tracks on
In2 and cut its +3V3 pour into two halves ~21 mm apart (KiCad refill: 10 fill polygons), out of reach of the
plane repair (4-12 mm). Tried: counting plane vias/pads stranded on an island and adding them to the retry's
comparison. The router's island model (stricter than KiCad's fill) saw 22 stranded pieces in the first pass's state,
where KiCad found 7 unconnected, so the count cannot pick the better state; 3-5 board reruns were noise
(69 -> 70, 45 -> 48). Reverted. Open: keep signal routes from splitting a plane (plane-layer cost that rises
with the cut, or an island check that matches KiCad's fill).

Long runs (3600 s, s40long on the 3070 machine before these fixes; unconnected at 300 s -> at 3600 s): cm4-baseboard 23 -> 3
(done in 811 s), ottercast-audio-v2 26 -> 16, twistedfields-rp2040-base 26 -> 14, zynq-som-pinguz 50 -> 43,
pocketmage 39 -> 38. Pod (4090, 3600 s): classic-repair-toolbox (Open128) 0, butterstick 67, zynq-sdr 334 (unfinished);
pocketmage with c1c046a: router 64 -> 54 unrouted, KiCad 37, in 1900 s. Large boards improve with time but do not
finish within an hour: speed and congestion, not one stall.
