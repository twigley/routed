# Review 3 brief: are we chasing our tail? (placement + routing direction, 2026-12-04)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

You reviewed this project twice before (router design, then speed / GPU use). This time the owner asks for a
second pair of eyes on **direction**, not code style: are the current aims and experiments sound, or are we
going round in circles? Be blunt. The owner is new to PCB design and relies on the assistant (Claude) to steer.

## The project
pcbroute: KiCad 10 schematic -> placed board -> routed board, automatically (an optional Claude pass can add
intent). Router: GPU PathFinder-style negotiation on a 0.05 mm grid, then legalise / retry / plane repair, KiCad
DRC as the judge. Placer (pcbroute/place): netlist roles (function.py: decoupling caps, crystals, satellites,
power stages, edge / corner parts), a torch smooth solve of weighted wirelength + density (placer.Problem.solve),
rotation choice, greedy legalisation (largest first, spiral search for the nearest legal spot), then refine
(local moves toward each part's weighted-median target, same-size swaps). Several seeds; the lowest weighted
wirelength is kept.

## Agreed aims (with the owner, 2026-12-03)
- 100 % routed on the owner's kind of boards: 2-4 layer hobby / mid-size. Big BGA/DDR boards (ButterStick,
  Zynq) are not chased.
- Placement gets equal focus with routing; they have to work together.
- Quality over speed. Judge on many human-designed boards, not on one reference (an earlier reference layout
  turned out to be Claude's own; tuning on it was a mistake).

## How we measure placement
43 public KiCad designs (schematic + designer's board). Frame = the designer's outline, inner planes, mounting
holes and mechanical parts (connectors, switches, keys, pots, displays, anything reaching over the outline) at
the designer's spots; we place the rest from the schematic, then route with the same router and 300 s budget as
the designer's own placement (tracks ripped). The difference in KiCad "unconnected" is what our placement costs.
One run per board (each takes 5-45 min to place + 5 min to route on one machine).

## Results so far (KiCad unconnected after a 300 s route; hand = designer's placement)
- Start of today: 38 of 43 boards failed to place or left parts out. Now 41 of 43 place every part.
- Run 1 (all-parts placement): 42 boards, fully routed hand 32 / ours 18; small+mid boards hand 110 / ours 1509.
- Run 2 (+ pair weights 0.3x, crystal/ground fix, card-edge fix): small+mid 1509 -> 751 (hand 110), fully routed
  still 18. Per board (hand / ours): cm4 10 / 220, RP2040_base 25 / 64, ottercast 24 / 52, pocketmage 39 / 105,
  mushak 0 / 61, buspirate 0 / 113 (a panel: our outline included the rails), pico-ice 10 / 58, hw-pdnode 0 / 14,
  am32 0 / 12, debugger 1 / 10, bitaxe 0 / 8, lpddr4 0 / 7, faderbuddy 0 / 6, pmw3360 0 / 6, m2-pcie 0 / 5;
  18 boards 0 / 0.
- Noise: one board (mushak) gave 30 and 61 for two placements that differed only by an unrelated fix. Single
  runs swing a lot per board; we read the totals.

## What we are trying right now (uncommitted unless stated)
1. Affinity-pair weights (decoupling cap <-> IC pin etc.) cut to 0.3x (committed): on human boards the old ones
   traded ~1.3-1.8x the designer's signal wirelength for caps hugging pins. 3-board A/B 1x / 0.3x / 0.1x: mushak
   34 / 30 / 47, am32 18 / 7 / 15, buspirate 114 / 100 / 112. Practice (good-practice distance) breaches stayed
   low at every weight.
2. Congestion estimate (RUDY) used copper-1 routing layers; cm4 has 6 layers, all 4 inner are planes, so it
   assumed 5 routing layers for 2. Fixed to count only inner layers planes cover < 50 % (uncommitted). cm4 then
   routed 254 (vs 220): no gain, because the congestion response only inflates part spacing by <= 1 mm
   ("spread"), far too little for a 2.3x over-subscription.
3. A/B running: spread cap 1 mm vs 2.5 mm on cm4, pico-ice, RP2040_base.
4. The owner's observation: we cluster everything centrally; designers group parts around their IC / static parts.
   Measured: passives sit as close or closer to their owning IC than the designer's (cm4 median 4.3 vs 5.5 mm),
   but schematic sheets (functional blocks) are spread wider: median distance to the sheet centre, designer / ours:
   cm4 11.7 / 17.3, hw-pdnode 8.9 / 15.2, ottercast 8.5 / 10.4, eurorack 10.9 / 10.5, mushak 3.0 / 4.8. Added
   sheets-as-blocks: each sheet becomes a weighted HPWL "net" over its parts' centres (W 0.5). mushak 4.8 -> 3.1;
   ottercast / eurorack barely move even at W 2.0. cm4 running.

## Questions for you
1. Direction: given these numbers, is the placer's architecture (flat global wirelength solve + greedy
   legalisation + local refine) a dead end for "designer-like" placement? Would you instead floorplan blocks first
   (schematic sheets / netlist clusters as macro rectangles placed against the fixed connectors and ICs), then
   place parts inside each block? What would you build, in what order, with the least code?
2. Congestion: RUDY + capped spacing inflation is clearly weak (cm4). What do you recommend that is proven and
   cheap: routability-driven placement with a real demand map from a quick global route (the router has a GPU
   global/negotiation stage), cell inflation with no cap, whitespace allocation, or something else?
3. Measurement: is the corpus test (designer frame, our placement, same router, unconnected count, one run per
   board) a sound judge? How would you cut the noise cheaply (seeds, shorter budgets, a placement-only proxy that
   predicts routing outcome)? Is "unconnected after 300 s" the right target vs. e.g. routed % at a longer budget?
4. Are we chasing our tail anywhere? Point at experiments in the history (M9 report updates) that look like
   circular tuning, and at fixes that look like per-board patches rather than general rules.
5. Weights and constants: W_DECOUPLE etc., GAP, EDGE_MARGIN, SILK_REACH, the 0.3 mm overhang rule, the < 50 %
   plane rule: which look arbitrary or risky to you?
6. Routing side, briefly: with placement now the larger gap, should routing work pause, or are there router
   changes that would make it more tolerant of mediocre placement?
7. What should the next two weeks look like, concretely?

Material: this brief, the placement sections of the M9 report, GAPS.md, and the placer source (placer.py,
function.py, run.py; the working tree, including the uncommitted items 2 and 4).
