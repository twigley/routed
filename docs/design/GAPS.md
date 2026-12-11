# Known gaps (living list)

Status: living list. We rewrote the router section on 2026-12-09. We last reviewed the placement and routing items before
it on 2026-12-04. Each open or done marker is valid for its own date. For the view of a user, read the
[limitations](../LIMITATIONS.md).

This page is for developers. It uses these terms without explanation: DRC (design rule check), PNS (the push-and-shove
router of KiCad), pour, frame (a board file with the outline and the parts you placed), and `dual_smd` (a test board, see
the [example](../../examples/openesc_dual_smd/README.md)).

Legend: open, doing, done (date), parked. Inside each group, the most valuable item is first.

## Placement (schematic in)
**Caveat (2026-11-29):** the dual_smd "hand" layout used as the reference below was itself laid out by Claude
in an earlier session, not by a human, and never fully routed. Rules derived from it (gate resistors at the
gate, amps at the shunt, drivers under the FETs) match standard practice on their own, but its numbers are no
target. Next: judge changes on human-designed, fully routed boards (KiCad demos with schematic + layout).

0. **Schematic placement still routes worse than the hand placement** — open, most valuable (2026-11-29):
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
   courtyards, on purpose). The Claude pass now names them (`escape_room`; on dual_smd it picks exactly the two
   MCUs); without Claude every fine-pitch IC gets it. Routing effect not shown yet: the latest full run (bus rule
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
6g. **Claude's keep-apart distances made placement impossible** — done (2026-11-28): it asked for 8-12 mm
   separations on a 31 x 21 mm board without knowing its size; the summary now carries the outline size, layers,
   sides and pinned parts (now 5-6 mm), and when every seed leaves parts unplaced the placer drops keep-apart
   pairs, then congestion spacing, and logs what it dropped (`dropped_to_fit`).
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
10. `edge_loops` (place/run.py) failed on KiCad 5 arcs (`gr_arc` with centre + angle, no `mid`; ip5328p-powerbank) — done (2026-12-04).

## Routing
8b. **`auto` picked the wrong candidate** — done (2026-11-28). Its 7 first-round attempts on a dual_smd
   placement reached 94-159 unrouted and it kept the 159 one: ranking used PCBWorld's potential Phi, whose
   per-net log barely counts many misses on one net and which charges every via (159 unrouted / 90 vias beat
   94 / 146). Candidates now rank clean first, then fewest problems (unrouted + DRVs), then Phi. Every round,
   revision and agent step used this ranking, so earlier "rounds do not help" conclusions are suspect too.
8c. **Time budget overrun** — partly fixed (2026-11-29): the scripted rounds never checked the overall budget
   (up to 5 rounds of a quarter of it): 30-min runs took up to 36 min. A round now starts only if it fits. The
   older 1498 s on a 450 s budget is still unexplained (not reproduced; steps log `secs`).
8d. **Worker count on hyperthreaded CPUs** — done (2026-11-29): the default was threads - 1; with candidates
   time-boxed, 15 workers on 8 cores left 26 unrouted where 7 workers left 14 (stickhub, same placement). Now
   physical cores - 1. the 3070 machine stickhub_2s rerun: 38.0 -> 17.3 unrouted (laptop: 15.0).
8e. **`pcbroute auto board.kicad_pcb` treated stale pour fills as obstacles** — done (2026-11-29): only the
   schematic path turned pour refill on, so `place` then `auto` on the placed board routed 106 unrouted where
   the one-step run got 60 (same board). `auto` now refills on board input too (`PCBROUTE_REFILL_POURS=0`
   keeps PCBWorld's protocol).
9. Dense boards stay incomplete (dual_smd hand placement 76 %, stickhub two-sided) — open. More threads do
   not help (8d); more physical cores or time per candidate should.
10. Claude planner rounds in routing do no harm but have not improved a result yet — doing (2026-11-28): its
    failures.json was ~9000 lines of attempt logs, it read a quarter and echoed the scripted patch; now one compact
    line per failure (7x smaller). Suite (2026-11-29): 5 of 58 Claude rounds beat the scripted best, by 1-2.
10b. **Revision rounds after the first rarely help** — open (2026-11-29): round 0 was best in 58 of 84
    attempts. Spending that time on more fresh first-round candidates (other seeds / orders) may do better;
    needs an A/B.

## Own router (M10)

See the [M10 report](../history/M10_REPORT.md).
- **Prototype** — doing (2026-11-29): `python -m pcbroute.router.route` — our board reader, GPU raster and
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
    slack against the designer's); Intel GPU (PyTorch XPU) path, [Intel XPU](../platforms/INTEL_XPU.md); the GPU router is the default
    for `pcbroute auto` (2026-12-09; the older router only when `-c`, `--guides` or tracks to keep ask for it);
    a warning when the `--frame` board already has tracks (the GPU router removes them).
  - Open: one via size for the whole board (a Default via over 0.6 mm is shrunk, with a warning) and per-netclass via
    sizes; a Default track width over 0.25 mm is applied only where it fits after routing; power width comes from
    the net name, not from current (IPC-2221 only in the legacy router path); blind / buried / micro vias (through
    only); `.kicad_dru` rules other than clearance, hole_clearance, hole_to_hole and edge_clearance are not used and
    conditions are scanned for names, not evaluated; spreading tracks into free space; return paths (not slicing
    ground pours); merge touching collinear track pieces when writing the board; save the best result on Ctrl+C;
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
- **Broad corpus** — doing (2026-11-29): 122 human designs (2-12 layers, 5-1213 parts, 14 application
  groups) to judge changes on instead of dual_smd; footprint libraries (submodules) being fetched. Next: router
  test (rip the designer's copper, re-route their placement) and placement test (outline + connectors / holes
  pinned, place from the schematic) per board, short budgets.
- **Repeatable A/B suite** — done (2026-11-29), results in the [M9 report](../history/M9_REPORT.md): `python -m pcbroute.bench.suite examples/bench/m9_suite.yaml
  out/` — demos + dual_smd (schematic and hand placement), 3 seeds, escape-room and stacking A/B; results in
  out/results.jsonl + summary.md. Runs from a frozen git worktree so code edits cannot leak into it.

## Parked (by the user)
- M9 learned heuristics.
