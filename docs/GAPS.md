# Known gaps (living list)

Status: open / doing / done (date) / parked. Most valuable first within each group.

## Placement (schematic in)
0. **Schematic placement still routes worse than the hand placement** — open, most valuable (2026-11-29):
   dual_smd 76 vs 54.5 unrouted over 6 runs on two machines (hand: 53-56 every time). Escape room and stacking
   are not the cause (A/B below). Found so far by comparing part by part with the hand board:
   - gate resistors 2-7 mm from their gates (hand 1.3 mm): owner rule, side lock, zero gap to the owner,
     pads-only pours / track keep-outs, closed obstacle outlines (M9_REPORT) — done: laptop 70.7 -> 59.7 +- 0.6
     (pre-fix rerun), but the 3070 machine 69.7 -> 71.3, no gain; the machine difference is unexplained;
   - current-sense amps away from their shunts (5 / 24 mm, hand 1.8) — shunt rule puts them at 1-3 mm, but the
     routes worse with it on both machines: laptop 70.7 +- 4.5 vs 59.7 (seed 0 shared the CPU with my tests),
     the 3070 machine 74.3 +- 4.6 vs 71.3 +- 0.6; the long sense / BEMF signals to the MCUs fail. Practice score better
     (Kelvin breaches 12 -> 0 over 6 runs). Decided: kept, for about 7 more unrouted pooled (M9_REPORT). Knockout (laptop, 2 seeds, designer's positions pinned for one group,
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
9. Dense boards stay incomplete (dual_smd hand placement 76 %, stickhub two-sided) — open. More threads do
   not help (8d); more physical cores or time per candidate should.
10. Claude planner rounds in routing do no harm but have not improved a result yet — doing (2026-11-28): its
    failures.json was ~9000 lines of attempt logs, it read a quarter and echoed the scripted patch; now one compact
    line per failure (7x smaller). Suite (2026-11-29): 5 of 58 Claude rounds beat the scripted best, by 1-2.
10b. **Revision rounds after the first rarely help** — open (2026-11-29): round 0 was best in 58 of 84
    attempts. Spending that time on more fresh first-round candidates (other seeds / orders) may do better;
    needs an A/B.

## Standards and good practice
- **Fab profiles** — done (2026-11-29): JLCPCB (default) / PCBWay standard minimums from their capability pages
  become board-setup floors in the working copy (only raised), so PNS and DRC enforce them; netclasses below
  them are flagged. dual_smd as designed: JLCPCB 0 breaches, 18 extra-cost vias; PCBWay 90 (its 0.15/0.35 vias
  are below PCBWay's 0.15 mm ring / 0.45 mm pad).
- **IPC-2221B voltage clearance** — done (2026-11-29): B2 column by default, voltages from constraints or
  `+48V`-style net names. Open: B1 on inner layers and A6 at component leads (needs per-layer DRU rules; B2
  everywhere is conservative inside, slightly loose at leads 16-30 V); the table is single-sourced
  (protoexpress.com), cross-check against the standard itself.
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
- **Repeatable A/B suite** — done (2026-11-29), results in docs/M9_REPORT.md: `python -m pcbroute.bench.suite examples/bench/m9_suite.yaml
  out/` — demos + dual_smd (schematic and hand placement), 3 seeds, escape-room and stacking A/B; results in
  out/results.jsonl + summary.md. Runs from a frozen git worktree so code edits cannot leak into it.

## Parked (by the user)
- M9 learned heuristics.
