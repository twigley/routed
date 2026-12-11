# Review 6 brief: placement generation is the gap. What generates designer-like arrangements? (2026-12-05)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

You are one of two outside reviewers (the other is a different model); both of you reviewed this project before
(docs/history/M9_REVIEW.md, included, has every earlier review and our check of each claim). The owner is new to PCB
design and relies on the assistant (Claude) to steer. Be blunt; say when we are chasing dreams.

## Project, one paragraph
pcbroute: KiCad schematic -> placed board -> routed board. Placer (pcbroute/place/placer.py): netlist roles
(decoupling caps, crystals, satellites, power stages, edge parts), a torch smooth solve (weighted LSE wirelength +
pairwise overlap + bin density), rotation choice, macro-first legalisation of ICs / big parts (grid search with
owned passives, then held), greedy legalisation, local refine. 4 seeds, kept by min weighted HPWL (option: lowest
RUDY among near-shortest). Router: our own GPU PathFinder-style router, 300 s budget, KiCad DRC counts unconnected.

## What we measured since the last reviews (all in docs/history/M9_REPORT.md, last sections)
1. Router is deterministic: re-routing a saved board gives the same count (mushak 52/52, am32 6/6). Seed-to-seed
   placement differences are the noise. Different pod hosts (same 4090) change big boards (ottercast 79 vs 93):
   A/B within one host only.
2. Fair baseline: the designer's positions through our schematic -> board path (pads identical, checked) routes to
   137 on the 14 Tier-1 boards vs 109 for the original boards (the frame drops the designer's outer pours). Our
   placement: 592 / 626 (two seeds), 512 with the RUDY seed pick (one seed). So we are ~3.7x the fair baseline.
3. Bug found by looking at a failure: mushak's motor footprints draw Edge.Cuts; the frame did not pin them, so we
   placed them mid-board and they cut the outline (invalid outline, 48 copper-edge errors). Footprints drawing on
   Edge.Cuts are now pinned (also am32 motor mount, pmw3360 lens, keyboard LEDs).
4. Candidate headroom (8 boards x 4 independent seeds, each routed): min-HPWL pick 208, lowest-proxy-RUDY pick ~190,
   best of four 169, fair designer 35. HPWL pick no better than the median; on bitaxe inverted (shortest wiring 24
   unconnected, longest 7). Selection is worth 10-20 %; generation ~5x.
5. Rotation-aware macro moves (each IC + owned passives tries 4 quarter turns at every grid spot): 880 -> 871 over
   the same 32 placements. No effect.
6. Earlier: bin-density spreading did nothing measurable; designers pack as tight as we do (82-100 % of parts within
   0.3 mm of a neighbour); our placer-RUDY is 1.1-1.5x theirs at the same packing.
7. Per-board, our seeds now (fair designer in brackets): bitaxe 7-24 (0), mushak 23-52 (0), ottercast 62-79 (33),
   pico-ice 58-88 (9), am32 7-16 (0), debugger 6-15 (1), eurorack 1-2 (0), pmw3360 0 (0).
   mushak's best seed fails on sensor-sheet local supplies and signals to pinned sensor connectors; its worst seed
   fails around the MCU (U6) and main ground / 3.3 V.

## Questions
1. Since spreading, selection and rotations each move little, where is the 3.7x? What do designers do that a
   wirelength + overlap solve with roles does not (e.g. pin-escape direction / fanout room under fine-pitch ICs,
   bus ordering and untangling, placing parts so nets don't cross, using both layers deliberately, leaving via
   room, keeping connectors' escape channels clear)? How would you find out cheaply from the data we have
   (the designer's and our routed boards, DRC unconnected lists)?
2. Which generation change would you build next, with the least code, and how would you test it in one round
   (8 boards x 4 seeds, ~1.5 h GPU)? Candidates we see: net-crossing / bbox-overlap penalty in the solve; pin-side
   aware placement (passives on the side of the IC pin they serve); a short GPU route probe feeding congestion back
   into placement (iterate place -> probe -> inflate where overflowed -> re-place); learning from the 100+ designer
   boards (e.g. distance / side statistics per role); something else.
3. Is ~3.7x the fair baseline a reasonable place to be for an automatic placer, or should we expect far better?
   What do commercial / academic PCB auto-placers achieve on routability vs a human layout?
4. Anything in the code that looks wrong (placer.py), or anything we keep measuring that we should stop?
