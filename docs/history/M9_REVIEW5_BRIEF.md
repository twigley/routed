# Third-opinion brief: PCB auto-placer direction (2026-12-04)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

You are a third reviewer. Another model (Gemini) reviewed this project's placement direction twice today; both
reviews and our checks of them are in docs/history/M9_REVIEW.md (included). Judge independently: are we, and is the other
reviewer, right? Are we missing something, going in circles, or chasing dreams? Be blunt. The owner
is new to PCB design and relies on the assistant (Claude) to steer.

## What was done against the first review's plan
1. Failure taxonomy (done, in M9_REVIEW.md follow-up): failures sit where pads are 1.5-3x denser than median.
2. Benchmark: a placement-only proxy on 41 boards (see M9_REPORT, last section). Spearman with our extra unconnected
   (ours - hand): RUDY p95 ratio ours/hand 0.47, over-capacity bin share 0.72, absolute RUDY p95 0.77, signal-HPWL
   ratio 0.36, pad-density ratio -0.09. Tier-1 set of 14 small/mid boards defined (buspirate panel out).
   Per-board the proxy moved in the same direction as the real route on all 5 boards that changed between two runs
   (bitaxe rudy95 2.16 -> 2.26, peak 3.25 -> 5.14, unconnected 8 -> 18; ottercast 5.44 -> 6.01, 52 -> 70; am32
   3.63 -> 3.08, 12 -> 6; mushak 4.01 -> 3.40, 61 -> 52; pico-ice ~same, 58 -> 50).
3. Speed: not done. Profile of a 113-part board (64 s total): ~16 s torch import, ~18 s autograd backward
   (9000 steps, 2 ms each), 9 s refine. Tier-1 placements take 40-700 s each; the 300 s routes dominate the loop.
4. Placer core (commit 0cc838c): bin-density term in the solve (ePlace-lite, separable box overlap, target fill
   max(min(0.7, 1.25 util), 1.05 util), weight max(lam, 1)); pair terms move only the follower (IC end detached);
   macro-first: ICs and parts >= 25 mm^2 grid-searched with their owned passives, legalised alone, held while the
   rest re-solves; pinned parts whose courtyard is mostly off-board block by pads only (mushak's root cause: four
   93x40 mm motor footprints blocked the designer's MCU spot). Mid-solve rotations: not done.
   RUDY in the placer now has the multi-pin factor and skips power nets (matches the proxy). Pad blockage: not done.
   Seed pick on congestion: SEED_SLACK (among seeds within X of the best weighted HPWL keep the lowest RUDY p95),
   off by default.
5. Block pull / prune rules: sheet-blocks (W_BLOCK 0.5) still on; not ablated yet.

## Real routing results (Tier-1, KiCad unconnected after 300 s, one run each)
hand 109 / run 2 603 / after 0cc838c 592. Per board hand/run2/new: am32 0/12/6, m2-pcie 0/5/5, bitaxe 0/8/18,
werkzeug 0/0/0, mushak 0/61/52, ottercast 24/52/70, pico-ice 10/58/50, pmw3360 0/6/0, stereo-hat 0/1/1,
debugger 1/10/10, pocketmage 39/105/103, eurorack 0/1/1, RP2040_base 25/64/61, cm4 10/220/215.
Same code, placement seed 10 instead of 0 (route unchanged), without cm4 (still routing): seed 0 total 377, seed 10
total 414. Per board seed0/seed10: am32 6/11, m2 5/4, bitaxe 18/15, werkzeug 0/0, mushak 52/48, ottercast 70/81,
pico-ice 50/63, pmw3360 0/4, stereo 1/0, debugger 10/9, pocketmage 103/98, eurorack 1/7, RP2040_base 61/74.
So per-board seed noise is as large as most of the effects we were chasing. SEED_SLACK 0.1 is routing next.

## Local proxy A/Bs (12 Tier-1 boards, no routing; RUDY p95 ours/hand, geomean; lower is better)
RESULTS_TABLE

## Our reading and questions
- Total 603 -> 592 is noise-level, despite large wirelength / proxy wins on some boards. Density + macro-first did not
  move the needle. Is that expected (the router, not placement, limits the rest?) or a sign the changes miss the cause?
- Inflation (cell spacing from RUDY) barely triggers: few bins exceed absolute capacity, yet we are ~1.3x the
  designer's RUDY. Is "match the designer's demand level" the right target, and how do we get there without the
  designer's board (a relative target? a whitespace budget? a real GPU global-route demand map)?
- We are about to pick knobs (INFLATE_AT, SEED_SLACK) by the proxy. Is optimising a 0.47-correlated proxy the
  tail-chasing you warned about?
- The 300 s budget: our layouts may just need longer. Should we measure at a longer budget before more placer work?
- cm4 (220 vs 10) and pocketmage dominate the total. Different problem? Should they leave Tier-1 totals?
- Anything in the code (placer.py density / macro_search / attempt) that is wrong or wasteful?
- What should the next few days be, concretely? What should we stop doing?

Material: this brief, docs/history/M9_REVIEW.md (your earlier review + taxonomy), the last two M9_REPORT sections, and the
placer source (placer.py, run.py).

## Since the second review
- The second review said post-solve steps (macro_search, refine) undo the density spreading. Measured per stage on
  3 boards: refine does tighten (debugger: parts within 0.3 mm of a neighbour 28 % -> 80 %), but the designers'
  own layouts pack as tight or tighter (mushak 82 %, ottercast 100 %, debugger 72 %, median gap 0.14 vs our
  0.24 mm). Placer-RUDY p95 at the same packing: designer / ours mushak 0.56 / 0.62-0.70, ottercast 1.14 /
  1.24-1.30, debugger 0.45 / 0.66. Our reading: the gap is arrangement (which parts neighbour which, pin
  orientation, net crossings), not whitespace. Is that right? If so, what placement method attacks arrangement
  most directly for 50-300-part 2-4 layer boards, with the least code (e.g. seed pick by a short GPU negotiation
  probe; rotation-aware moves; net-crossing / bbox-overlap penalties; min-cut / cluster-based floorplanning;
  simulated annealing on a routability cost; something else)?
- Is the measurement plan sound (Tier-1 without pocketmage, 2-3 seeds, report boards at 0 / excess without cm4 /
  cm4)?
