# Known gaps (living list)

**Since 2026-12-25, we track open work, ideas and bugs as [GitHub issues](https://github.com/twigley/copperway/issues).** Do not add new items here. This
page stays as the history of the older items. If an issue and this page differ, the issue is right.

Status: living list, brought up to date on 2026-12-22 with the [project assessment](../ASSESSMENT.md) and the
[legacy router and rules note](LEGACY_AND_RULES.md#update-2026-12-22-the-legacy-router-is-removed). The GPU router is the
only router. The legacy router (the PCBWorld engine, the KiCad PNS workers) and the Claude and AI steps are removed.
Commit `938b28b` is the last version that has them. Each open or done marker is valid for its own date. Numbers of
2026-11-28 to 2026-12-04 come from the legacy router and the Claude steps, so they do not describe the code now. We keep
them with their dates as history. For the current numbers, read the [assessment](../ASSESSMENT.md#current-benchmark). For
the view of a user, read the [limitations](../LIMITATIONS.md).

This page is for developers. It uses these terms without explanation: DRC (design rule check), PNS (the push-and-shove
router of KiCad, used by the removed legacy router), pour, frame (a board file with the outline and the parts you placed), and `dual_smd` (a test board, see
the [example](../../examples/openesc_dual_smd/README.md)).

Legend: open, doing, done (date), parked. Inside each group, the most valuable item is first.

## Placement (schematic in)
**Caveat (2026-11-29):** the dual_smd "hand" layout used as the reference below was itself laid out by Claude
in an earlier session, not by a human, and never fully routed. Rules derived from it (gate resistors at the
gate, amps at the shunt, drivers under the FETs) match standard practice on their own, but its numbers are no
target. Next: judge changes on human-designed, fully routed boards (KiCad demos with schematic + layout).

0. **Schematic placement still routes worse than the hand placement** — open, most valuable (2026-11-29, routed with the
   legacy router; the current state is in the [assessment](../ASSESSMENT.md#1-placement-is-the-weaker-half): from a
   schematic with a frame, 8 of 28 runs (seeds 0 and 1) and 7 of 28 runs (seeds 2 and 3) were fully connected on
   2026-12-21 and 2026-12-22):
   dual_smd 76 vs 54.5 unrouted over 6 runs on two machines (hand: 53-56 every time). Escape room and stacking
   are not the cause (A/B below). Found so far by comparing part by part with the hand board:
   - gate resistors 2-7 mm from their gates (hand 1.3 mm): owner rule, side lock, zero gap to the owner,
     pads-only pours / track keep-outs, closed obstacle outlines (see the M9 report) — done: laptop 70.7 -> 59.7 +- 0.6
     (pre-fix rerun), but the 3070 machine 69.7 -> 71.3, no gain; the machine difference is unexplained;
   - current-sense amps away from their shunts (5 / 24 mm, hand 1.8) — shunt rule puts them at 1-3 mm, but the
     routes worse with it on both machines: laptop 70.7 +- 4.5 vs 59.7 (seed 0 shared the CPU with my tests),
     the 3070 machine 74.3 +- 4.6 vs 71.3 +- 0.6; the long sense / BEMF signals to the MCUs fail. Practice score better
     (Kelvin breaches 12 -> 0 over 6 runs). Decided: kept, for about 7 more unrouted pooled (see the M9 report). Knockout (laptop, 2 seeds, designer's positions pinned for one group,
     the rest ours): amps 90.5, MCUs 79.5, regulators 125 (112 on the clean seed), all worse than our own 59.7.
     The designer's positions only work together, so no single group is "the" fix; amps at their shunts cost
     routing unless the MCUs and the sense routes are arranged around them;
   - by area (KiCad DRC, 3 runs each): ~30 unrouted on the power-stage half for both placements; the logic half
     has 23-25 (hand) vs 26-31 (ours). +5V fails 2-3 times in every one of our runs, never on the hand board: our
     buck sits by the power connector under the power stage, the designer's by the LDO and MCUs — next to try;
   - still to look at: silk overlaps rose 6 -> 11.
1. **Escape room around fine-pitch ICs** — done (2026-11-29), kept on; no measurable routing effect. Fan-out margin on the IC's side and, per the
   designer's `above_check` rule, no other-side courtyard over a pin centre (bodies may overlap). Each IC steps
   its own room down only if it fits nowhere (logged in placement.json). Which ICs need it is design intent: an
   MCU does, a gate driver under its FET row does not (the hand board has driver pins 1.4 mm inside the FET
   courtyards, on purpose). A Claude pass named them (`escape_room`; on dual_smd it picked exactly the two
   MCUs). That pass is removed (2026-12-21), so every fine-pitch IC gets it. Routing effect not shown yet: the latest full run (bus rule
   on, escape room for one MCU) left 94/242 unrouted vs 76 for a run with the bus rule silently off and no
   escape room; single runs, so within noise. Suite A/B (2026-11-29, 6 runs each): dual_sch 76.2 with, 75.5
   without; stickhub_2s laptop 15.0 with, 19.0 without.
2. **Constraint files use the frame's net names** — done (2026-11-28): translated through the same rename map. With `--frame`, frame copper is renamed to the
   schematic's nets, but a `-c rules.yaml` naming the old nets (via_necks `M1_LS`) silently stops applying.
3. **Frame vias left dangling** — done (2026-11-28): removed after the refill check, count reported. Frame vias whose parts the placer moved away stay behind, unconnected
   (DRC "via not connected"); drop them from the output board and say so.
4. **Track keep-outs in a frame** — done (2026-11-28): they block SMD parts on their side. Rule areas forbidding tracks are not placement obstacles, so an SMD
   part can land where none of its pads can be reached on its own layer.
5. **Silkscreen on dense frames** — mostly done (2026-11-28): frame silk text blocks placement, labels never
   below the project's minimum text height (hidden when nothing fits). dual_smd: 40 silk issues -> 9.
6. **No relax loop with a frame** — done (2026-11-28): a second attempt with 1.6x spacing (escape room,
   congestion cap) and another seed; best of the two kept. The outline is fixed, so an incomplete route gets no second
   placement; vary spacing / seeds instead.
6b. **Pinned frame parts were re-created from the library** — done (2026-11-28): kept exactly as drawn (custom
   silk / Fab edits survive), only pad nets and the schematic link update.
6d. **Legalisation never tried the other side** — done (2026-11-28): a two-sided part that fits nowhere on its
   side now tries the other before giving up.
6c. **Satellites on the other side of their pin** — done (2026-11-28): a gate resistor landed 0.3 mm under its
   FET gate pin on the bottom, needing a via exactly there; pin-attached parts now prefer their pin's side.
6e. **Frame retry starved routing** — done (2026-11-28): two attempts in 30 min gave each ~3.5 min per routing
   try on dual_smd (191 unrouted, most connections never attempted); a frame retry now only runs when each
   attempt still gets >= 20 min.
6f. **Placement slow when escape room steps down** — done (2026-11-28): legalisation screens whole rings of
   candidate spots with numpy and only runs the exact shape / obstacle test on survivors (identical answers,
   4.6x faster on a dual_smd sample; more for parts that fit nowhere). The tightening pass is still point by point.
6g. **Keep-apart distances made placement impossible** — done (2026-11-28): the Claude step (removed 2026-12-21) asked
   for 8-12 mm separations on a 31 x 21 mm board without knowing its size. The placer still drops keep-apart pairs
   when every seed leaves parts unplaced, then congestion spacing, and logs what it dropped (`dropped_to_fit`).
6h. **Drivers drifted away from their FETs** — done (2026-11-28): power-stage stacking (driver pulled to,
   and on two-sided boards under, the transistors it drives; exempt from the clear-pins rule). On dual_smd the
   drivers had landed 11-13 mm from their FET rows (hand board: 2 mm). A/B in the m9 suite (`no_stack`): 76.2 with, 76.2 without
   (6 runs each); kept for the layout.
6i. **Frame obstacles too strict** — done (2026-11-28): inner-layer track keep-outs had blocked both outer
   sides (walled off the In4 bus / VBAT copies: every dual_smd frame run since gap 4 was handicapped), and
   vias blocked whole courtyards; vias now only clash with pads. All four hand-placed IC spots are legal again.
7. Thermal (hot parts, copper for heat), component height / mechanical keep-outs, SI-aware placement (diff
   pairs, matched groups kept short and straight) — open.
8. Two-sided parts on 2 copper layers at stickhub density — open (needs area or routing time).
9. **Parts that cut the board** — open (2026-12-04): a footprint drawing on Edge.Cuts (motor cut-outs, an optical
   sensor's lens aperture, keyboard LEDs under a slot) defines the board's shape. The corpus frame now pins them
   (mushak's two motors had been placed mid-board, cutting the outline: invalid outline, 48 copper-edge errors);
   the placer itself still treats such a part as movable when there is no frame. It should hold it, or ask for its spot.
9b. **Footprint lookup on a designer's board** — done (2026-12-22): `--fp-board` finds a footprint by its id, by its name
   without the library and by its reference, and it reads the reference of a KiCad 6 board (`fp_text`). Every footprint
   that is found nowhere is named in one message (`axxsolder`, `piantor-left`).
10. `edge_loops` (place/run.py) failed on KiCad 5 arcs (`gr_arc` with centre + angle, no `mid`; ip5328p-powerbank) — done (2026-12-04).

## Routing

The items 8b to 10b of 2026-11-28 and 2026-11-29 were about the legacy router, its candidate ranking and the Claude
planner. They are removed with that code (2026-12-22) and do not apply to the GPU router. We keep the measured results
as history.

- **Removed (2026-12-22): candidate ranking, scripted rounds, worker count** (was 8b to 8d). `auto` ranked candidates
  clean first, then fewest problems (unrouted plus DRVs), then PCBWorld's potential Phi (2026-11-28: it had kept a
  159-unrouted candidate over a 94 one). The default worker count was physical cores minus 1 (2026-11-29: 15 workers on
  8 cores left 26 unrouted where 7 left 14). A round started only if it fitted the budget. The GPU router has one run
  and a budget, with no candidates.
- **Removed: stale pour fills** (was 8e, 2026-11-29). `auto` on a board input refilled the pours, because a stale fill
  had made 106 connections unrouted where the one-step run left 60 (same board). The switch was for the legacy router.
- **Removed: Claude planner rounds** (was 10 and 10b). 5 of 58 Claude rounds beat the scripted best, by 1-2
  (2026-11-29). Round 0 was best in 58 of 84 attempts. The Claude step is removed (2026-12-21). Do not add it again
  without new evidence ([assessment](../ASSESSMENT.md#work-we-do-not-recommend-now)).
- **Dense boards stay incomplete** — open (2026-12-22). More threads do not help. More search time helps some boards
  only: `cm4-baseboard` went from 23 open connections to 3 with 3600 s, `pocketmage` from 39 to 38. See
  [dense boards](DENSE_BOARD_SPEED.md) and the [assessment](../ASSESSMENT.md#2-dense-and-large-boards).
- **No record of why a connection fails** — done (2026-12-23). The report gives a reason and a place for each open connection
  ([open reasons](OPEN_REASONS.md)).
- **Length tuning counts no vias** — open (2026-12-23). The router makes the tracks of a length group equal, but KiCad and the
  check of the rules file count each via with its length (1.6 mm). On `fpga_bga_6layer` the tracks of the ten LVDS nets
  agree within 0.4 mm, and the check still finds 6.7 mm, because three of them have 2 or 4 vias. Since 2026-12-24 the pair tuning and
  the pair check use one measure (`quality.pair_lengths`). The group tuning (`_tune_groups`) still adds up the tracks only, so this
  gap stays open for length groups.
- **Held pairs are taken apart when time gets short** — open (2026-12-23). A pair is routed first and held. If another
  connection finds no legal way, the router lets go of all pairs. On `fpga_bga_6layer` this gives fewer open connections, but the
  pairs then run side by side on 12 % to 59 % of their length.
- **Short pairs with many pads are mostly not coupled** — open (2026-12-23). Five causes are known, first a class width that the
  search counts twice between the halves of a pair. A trial raised the coupled share from 0.27 to 0.38 on 13 boards, but it failed its
  rule on `machdyne-werkzeug` (7 open connections against 4), so it is not in the code. See
  [pairs side by side](PAIR_COUPLING.md). The first cause is corrected since
  2026-12-24. The [trial](trials/pair_width/README.md) shows a clear gain on one board of eight.
- **Deadline inside a search of the Rust core** — open (2026-12-22). `classic-repair-toolbox` overran its 300 s budget by
  about 290 s in one round.

## Own router (M10)

See the [M10 report](../history/M10_REPORT.md).
- **Prototype** — doing (2026-11-29): `python -m copperway.router.route` — our board reader, GPU raster and
  batched negotiated-congestion search, KiCad DRC as referee. First boards fully routed and DRC-clean where
  KiCad's router was not (olimex-rvpc: 0 unconnected in 44 s vs 6 unrouted + 3 DRV in 10 min).
- Found in the pilot (KiCad's router on 22 designer placements, 10 min): 1 of 18 loadable boards routed clean,
  6-826 connections left on the rest; most connections never attempted on big boards (HackRF: 0 vias).
- 16-board runs (2026-11-30): first run fewer unconnected than KiCad's router on 10 of 15, with routing errors
  the designers do not have; every error type traced and fixed (M10_REPORT); fine-pitch pins neck down; CUDA
  search uses Triton scans (10-36x); legalisation rips up blockers. Fourth run: as few or fewer unconnected than
  KiCad on all 16 (HackRF 44 vs 826, bluescsi 3 vs 66), routing errors down to causes fixed since. rt9: 9 of 16
  fully routed, the rest 1-30 left (KiCad: 6-826), routing errors 0 but 1 (M10_REPORT).
- Broad corpus run (111 designer-routed boards, stopped at 68): 42 fully routed and clean.
  **Exact pin escapes** for zero-slack fine pitch — done (2026-11-30, `router/escape.py`): the three RP2040
  boards went from 33-45 unconnected with clearance errors to 1-6 unconnected with none (M10_REVIEW, Q9).
  Custom-rule conditions are scanned for names, not evaluated (relaxations ignored).
- External review ([M10 review](../history/M10_REVIEW.md)): bug fixes, quality metrics, per-netclass widths, scan / sync work,
  Steiner improvement pass, window growth, escapes done; FreeRouting baseline run (it finishes 8 of 16 pilot
  boards in 300 s; on those, as many unconnected as ours on 4 (all 0) and more on 4). Open there: CPU A* for small batches (P3), preferred
  directions (M1), per-class occupancy (Q8), small outer-layer pours split by our tracks (moteus +3V).
- **Router status, 2026-12-09** (replaces the 2026-11-29 "open" list, which had gone stale):
  - Done since: differential pair coupling and length tuning (`_couple`, `_tune_pairs`); per-netclass clearance and
    widths; plane repair (`_repair_planes`: pads a track cut off a pour); skipped-rule reporting (`skipped_rules`,
    [DRU audit](DRU_AUDIT.md)); supply nets found by name (`infer.is_power`, [power widths](POWER_WIDTHS.md)); via clean-up pass
    (`_unvia`: werkzeug 72 -> 63 vias, the designer has 41); geometry report in report.json (acute corners, Y-joins,
    slack against the designer's); Intel GPU (PyTorch XPU) path, [Intel XPU](../platforms/INTEL_XPU.md); the GPU router became the default
    for `copperway auto` (2026-12-09) and the only router (2026-12-22); a warning when the `--frame` board already
    has tracks (the GPU router removes them unless you keep them).
  - Done since (2026-12-20 to 2026-12-22, see the [assessment](../ASSESSMENT.md#what-changed-on-this-branch)): a net
    class via size is used for the nets of that class ([limitations](../LIMITATIONS.md)); locked tracks and vias are kept
    as fixed copper (`--keep-tracks`); the rules file (widths, currents, voltages, impedances, pairs, length groups,
    keep-away, `via_necks`) and the guides file run on the GPU router; rules from the existing copper
    (`--rules-from-copper auto`); memory use of the pour to edge check; a search that skips a connection with no way
    (about half the time on dense boards); board import of other formats through `kicad-cli`.
  - Open: a Default via over 0.6 mm is shrunk, with a warning; a Default track width over 0.25 mm is applied only where it
    fits after routing; power width comes from the net name unless a rules file gives the current; blind / buried / micro vias (through
    only); `.kicad_dru` rules other than clearance, hole_clearance, hole_to_hole and edge_clearance are not used and
    conditions are scanned for names, not evaluated; spreading tracks into free space; return paths (not slicing
    ground pours); merge touching collinear track pieces when writing the board;
    big FPGA / SoC / DDR boards are not qualified ([thread follow-ups plan](../history/THREAD_FOLLOWUPS_PLAN.md)).
  - Open, older and still valid: custom pads as bounding boxes; the negotiation does not always settle (rvpc: 2
    connections conflict for 40 rounds, then the one-by-one pass); the densest boards (pico-ice 21 left,
    FPGA-to-header channel); net ties placed against other pads (moteus Kelvin shunts: 0.254 mm pads 0.254 mm apart,
    inside each other's clearance) cannot be reached legally, the designer's own board has shorts there (33 of
    moteus's connections); short dangling stubs on inner layers inside a net's own THT pads (mp2-esc: 10 warnings;
    likely pads without inner copper); a pour-fan-out can find no via spot within 2.5 mm (mikoto C22).

## Standards and good practice
- **Fab profiles** — done (2026-11-29): JLCPCB (default) / PCBWay standard minimums from their capability pages
  become board-setup floors in the working copy (only raised), so PNS and DRC enforce them; netclasses below
  them are flagged. dual_smd as designed: JLCPCB 0 breaches, 18 extra-cost vias; PCBWay 90 (its 0.15/0.35 vias
  are below PCBWay's 0.15 mm ring / 0.45 mm pad).
- **IPC-2221B voltage clearance** — done (2026-11-29): B2 column by default, voltages from constraints or
  `+48V`-style net names. Open: B1 on inner layers and A6 at component leads (needs per-layer DRU rules; B2
  everywhere is conservative inside, slightly loose at leads 16-30 V); the table is single-sourced
  (protoexpress.com), cross-check against the standard itself.
- **Practice limits from human boards** — done (2026-11-29): 122 public, openly licensed KiCad projects
  (`.work/corpus`, manifest with sources / commits / licences; 111 fully routed by KiCad DRC). Run over them,
  the dual_smd-tuned checks flagged 60 of 122 human designs, mostly detection bugs, now fixed: crystal checks
  ran on case / supply pins (10168 bogus load-cap hits), decoupling asked "is each cap near an IC" instead of
  "does each IC power pin have a cap" (caps at connectors), bulk caps have no distance rule, buck pins are found
  by name (SW / LX / VIN / FB) instead of by shape (an RP2350 ADC divider was a "feedback divider"), connectors
  and FETs are not chips. Limits are now the 90th percentile of the human boards (practice.LIMIT); 35 of 111
  human boards have a breach (median 0). Open: shunt limit rests on 4 boards; the decoupling tail (p95 11.6 mm)
  still mixes in pins whose cap legitimately sits elsewhere.
- **Good-practice score** — done (2026-11-29): `practice` in report.json and the suite summary (must / should).
  Placement distances (decoupling, crystal, Kelvin shunt, buck input cap / inductor / feedback) with limits set
  so the dual_smd designer's board passes (0 should). Open: post-route checks (sense traces joining the shunt
  pad, not the power copper; feedback trace away from the switch node; tracks under crystals; acid traps;
  fast signals over plane gaps), PTH annular rings, silk text.
- **Buck converter rule** — open (2026-11-29): input caps and inductor get the full decoupling pull (a 10 uF
  input cap had been treated as bulk). No measured effect: buck breaches 5 -> 7 over 6 runs, routing 72.5 ->
  72.0 pooled (laptop 76.3, the 3070 machine 67.7). Kept only so the 10 uF fix does not weaken buck input caps. Open: the input cap still lands 3.6-8.4 mm from
  the regulator in 2 of 3 runs (designer 2.7); in one it is on the other side. Keeping a buck's caps on its
  side is the next thing to try (not every decoupling cap: under-the-IC on the far side is normal practice).

## Benchmarking
- **Current numbers** (2026-12-21 and 2026-12-22, `c9dc387`, 300 s search, one run per board, RTX 3070 Laptop GPU): of
  the 43 development boards, 27 are fully connected and 22 are routing-clean. Of the 25 held-out boards, 10 are fully
  connected and 7 are routing-clean. See the [benchmark](BENCHMARK_2026-12-21.md) and the
  [assessment](../ASSESSMENT.md#current-benchmark).
- **Benchmark seeds** — done (2026-12-22): the default seeds of `copperway.bench.paired` are 0, 4, 8 and 12. The placer tries
  seeds s to s+3, so results with seeds 0 to 3 are not independent samples
  ([protocol](BENCHMARK_PROTOCOL.md#seeds)).
- **Broad corpus** — doing (2026-11-29): 122 human designs (2-12 layers, 5-1213 parts, 14 application
  groups) to judge changes on instead of dual_smd; footprint libraries (submodules) being fetched. Next: router
  test (rip the designer's copper, re-route their placement) and placement test (outline + connectors / holes
  pinned, place from the schematic) per board, short budgets.
- **Repeatable A/B suite** — done (2026-11-29), results in the [M9 report](../history/M9_REPORT.md): `python -m copperway.bench.suite examples/bench/m9_suite.yaml
  out/` — demos + dual_smd (schematic and hand placement), 3 seeds, escape-room and stacking A/B; results in
  out/results.jsonl + summary.md. Runs from a frozen git worktree so code edits cannot leak into it. The numbers of
  this suite were routed with the legacy router.

## Parked (by the user)
- M9 learned heuristics.

## Open, from the assessment (2026-12-22)
- Rank the three placement experiments on enough boards ([placement trials](PLACEMENT_TRIALS.md)).
- Measure `--rules-from-copper auto` on more boards: only `zynq-sdr-dongle` changed.
- Test the board import on one real board of each format.
- Delete `Roles.apart`, `Roles.escape` and `Roles.notes` in the placer. They are always empty now.
- Check the licence of the KiCad demo boards in `tests/fixtures/`. The owner decides.
