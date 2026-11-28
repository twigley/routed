# Known gaps (living list)

Status: open / doing / done (date) / parked. Most valuable first within each group.

## Placement (schematic in)
1. **Escape room around fine-pitch ICs** — doing (2026-11-28). Fan-out margin on the IC's side and, per the
   designer's `above_check` rule, no other-side courtyard over a pin centre (bodies may overlap). Each IC steps
   its own room down only if it fits nowhere (logged in placement.json). Which ICs need it is design intent: an
   MCU does, a gate driver under its FET row does not (the hand board has driver pins 1.4 mm inside the FET
   courtyards, on purpose). The Claude pass now names them (`escape_room`; on dual_smd it picks exactly the two
   MCUs); without Claude every fine-pitch IC gets it. Routing effect not shown yet: the latest full run (bus rule
   on, escape room for one MCU) left 94/242 unrouted vs 76 for a run with the bus rule silently off and no
   escape room; single runs, so within noise.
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
   drivers had landed 11-13 mm from their FET rows (hand board: 2 mm). A/B in the m9 suite (`no_stack`).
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
8c. **Time budget overrun** — not reproduced (2026-11-28): one planner-ordered attempt ran 1498 s on a 450 s
   budget; the same run repeated took 463 s with no step over 1.2 s. Steps now log their duration (failure
   packets: `secs`) so the next occurrence can be traced.
9. Dense boards stay incomplete (dual_smd hand placement 76 %, stickhub two-sided) — open; more cores / time
   is the known lever (NVIDIA machine, pending setup).
10. Claude planner rounds in routing do no harm but have not improved a result yet — doing (2026-11-28): its
    failures.json was ~9000 lines of attempt logs, it read a quarter and echoed the scripted patch; now one compact
    line per failure (7x smaller). Effect unproven until the benchmarking.

## Benchmarking
- **Repeatable A/B suite** — running (2026-11-28): `python -m pcbroute.bench.suite examples/bench/m9_suite.yaml
  out/` — demos + dual_smd (schematic and hand placement), 3 seeds, escape-room and stacking A/B; results in
  out/results.jsonl + summary.md. Runs from a frozen git worktree so code edits cannot leak into it.

## Parked (by the user)
- M9 learned heuristics; the NVIDIA machine test.
