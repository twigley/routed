# Placing parts and routing all nets of a circuit board: five ideas worth a real test

**Status of the evidence.** Every test below ran on small grid models ("toys"): 24 to 64 cells square, one or two
layers, mostly 2-pin nets of one width, in several independent code bases. No test used a real board. A "board with
a known answer" is made from a legal layout, so a failure is the fault of the method. "Negotiation" is negotiated
congestion routing: nets share cells at a price that rises until no cell is shared.

The main lesson: with layer changes that cost one cell, negotiation solved every board with a known answer (132 of
132). The difficulty comes from large footprints (real vias, wide tracks) and from placement. Most clever repairs
lost to "run it again".

## 1. Restart first: several seeds as one batch, and longer runs, before any repair

1. **Idea.** When a routing run ends with open nets, run the same router again with other net orders or seeds. On a
   graphics card, run 4 copies as one batch. Stop on a work budget, not on a fixed count of rounds. Keep the best.
   Accept any other finisher only if it beats this at equal work.
2. **Claim.** On a routable placement, one more run with another net order finishes at least half of the boards
   that the first run left open.
3. **Evidence (tested, toys).** Five benches. (a) 96 two-layer boards with a known answer and no layer changes: the
   first run solved 71; of the 25 failures, a second run with shuffled order solved 17. A new method built for these
   boards solved 16. (b) One layer, 17 failures: another seed fixed 11, four times the rounds 15, exact windows 0
   to 5. (c) 46 failures without vias: a restart fixed 13, three times the rounds 26, exact windows 5. (d) With
   3 x 3 vias and nets of 2 to 4 pins: 20 of 40 boards became 27. (e) With fixed connectors and a wide rail: 14 of
   30 became 18. **Against:** in (e), 10 of 30 netlists were routed by no method, with restarts.
4. **Killer.** A real run is long. Nets that are impossible for the placement stay open.
5. **Real test.** 10 boards that the router leaves open, 4 seeds each at equal budget. Pass: 3 or more boards
   finish, or the median count of open nets falls by 30 %.
6. **Where.** Routing with fixed parts. Days of work.
7. **Confidence.** 60 %.

## 2. Let router prices move the parts, by jumps across the board

1. **Idea.** Let the placer converge on wire length. Then route for about 6 rounds and allow conflicts. Keep the
   price of each cell. For each pin, compute the priced distance to its net from every cell (the router's own
   wavefront). For each part that may move, score every legal spot and rotation: the distances under its pads plus
   the smoothed price of the cells that its pads would cover. Move each part to its best spot anywhere on the board.
   Freeze the parts that share a net with a moved part. Route again. Do 12 passes and keep the best. Use the real
   via size. Leave supply nets out of the price map.
2. **Claim.** At equal total time, and with restarts for both, this leaves fewer open nets than the placer alone, on
   boards where parts have free spots.
3. **Evidence (tested, two code bases).** With 3 x 3 vias, 8 netlists: boards legal within 2 tries rose from 12 %
   to 62 %, nets left in conflict fell from 12.5 to 2.1. Annealing 4 and 12 times as long gained nothing. The same
   moves with prices switched off gained nothing, with more white space. Second code base, 40 netlists: 20 routed
   became 30; with prices off, 21. A harder bench (connectors fixed at three edges, one wide rail of 8 pins, 30
   unseen netlists, one restart for every arm): conflicts left fell from 3.03 to 1.13 (p = 0.003), boards routed
   from 11 to 18 (p = 0.04); uniform extra spacing gave 10. **Against:** with one-cell vias the gain
   was speed only: with three tries every arm reached about 93 %, and longer annealing did as well. On a tight
   board the gain was 22 % to 28 %. Moves of 1 or 2 cells did nothing in two benches. Some baselines were
   under-annealed. Published relative: [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf)
   places board parts on a graphics card, without router prices.
4. **Killer.** A full board with fixed connectors has no free spot to jump to.
5. **Real test.** 5 two-layer boards that the router leaves open; all parts but connectors unlocked; placer alone
   against placer plus 12 price passes, equal total time, 3 seeds each. Pass: fewer open nets on 4 of 5 boards and
   a median cut of 30 %.
6. **Where.** Placement, with the router in the loop. One to two weeks.
7. **Confidence.** 45 %. A speed gain is more likely than more boards routed.

## 3. All nets search at once, with a rule for who may move

1. **Idea.** In each round every net in conflict searches against one snapshot: one batch. Never let all of them
   take their new path. Where a resource holds one track: each net keeps a footprint (half the old footprint, half
   the new path), nets see the sum of the other footprints, and the price factor has a cap. Where a resource holds
   several tracks (a coarse graph): nets with no conflict stay; nets in conflict join the staying set in random
   order while they fit; the rest move.
2. **Claim.** Completion equals the one-net-at-a-time router within 3 times the rounds.
3. **Evidence (tested, four benches).** With no rule: 0 to 45 % solved (1 of 32 in one bench). One track, one-cell
   vias: every rule solved 15 or 16 of 16; footprints in 16 to 26 rounds against 8 to 20 in sequence. One layer,
   100 unseen problems per row: footprints 77 to 97 %, sequential 83 to 97 %. Four tracks per cell: the staying-set
   rule 12 of 12 in 9 rounds (sequential: 5 rounds); footprints 6 and 0 of 12. A second bench agrees. **Against:**
   on tight boards (no vias, or 3 x 3 vias) every parallel rule needed 1.1 to 5 times the rounds and solved fewer
   inside a limit (9 or 10 of 12 against 12). The rules add vias (51 to 114 against 23). The best footprint weight
   differed between benches. No test had nets with many pins. Published relative: routers on graphics cards batch
   nets whose boxes do not overlap ([FastGR](https://www.cse.cuhk.edu.hk/~byu/papers/J86-TCAD2023-FastGR.pdf)).
4. **Killer.** Wide tracks and nets with many pins touch most other nets, so few may move in a round.
5. **Real test.** Change only this rule in the real batched router, 3 boards. Pass: no more open nets, at most
   10 % more vias, less wall time.
6. **Where.** Routing with fixed parts; a speed idea. Days of work.
7. **Confidence.** 50 %.

## 4. Large footprints first: real via size everywhere, supply rails out of the negotiation

1. **Idea.** (a) Use the real via footprint, with clearance on every layer, in every test and every placement
   score. (b) Do not negotiate wide nets with many pins. Put them on a plane or pour and join each pad to a legal
   via site with one assignment for the whole board, or route them first as a trunk and freeze them. (c) Count the
   legal via sites near each part with many pins inside the price map of idea 2.
2. **Claim.** On two-layer boards, taking the supply rails out of the negotiation finishes more boards than any
   change of the placement objective.
3. **Evidence (tested, toys).** 72 boards that need no via: with one-cell vias 24, 24, 24 of 24 at 50, 55 and 60 %
   fill; with 3 x 3 vias 24, 24, 19 and 6 to 20 times the work; with no layer change 24, 19, 14. A second bench:
   every board routed with one-cell vias; with 3 x 3 vias 50 % at tight part spacing and 88 % at wide spacing, and
   board size had no effect. The harder bench of idea 2, same placements: 11 of 30 routed; 15 with the wide tracks
   at normal width; 22 with the 8-pin rail removed. **Against:** that last result is one bench and one rail.
   Uniform spacing on a board of fixed size routed fewer boards (8 against 11). "Route with small vias, then grow
   them" gave nothing (18 to 20 of 24 against 19).
4. **Killer.** A good router already has real vias and pours. Then only (c) is new, and (c) has no test of its own.
5. **Real test.** 5 two-layer boards, same placement, 3 seeds: rails as tracks against rails on a pour. Pass: 30 %
   fewer open nets on 3 boards. For via room: route with the via at 70, 100 and 130 % of its size; a change under
   10 % in open nets means via room is not the limit there.
6. **Where.** Both. Days for (b) if pours exist; a week for (c).
7. **Confidence.** 45 %.

## 5. The gap graph, as an estimator only (long shot)

1. **Idea.** For each layer, triangulate pads, vias and outline. Each triangle edge between two obstacles is a gap
   with room for a known count of tracks. Map every track of a finished board to the gaps that it crosses. Use load
   against room per gap to predict where routing fails. Build no router on it yet.
2. **Claim.** On failed real runs, half of the open nets have a pad beside a gap in the fullest tenth.
3. **Evidence.** Published: on one layer with the topology fixed, a legal layout exists exactly when every cut has
   room ([proof](https://people.mpi-inf.mpg.de/%7Emehlhorn/ftp/HomotopicOneLayerRouting.pdf),
   [routability check](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf)).
   Tested for it: nothing. **Against:** a plan made on room alone, then turned into tracks, gave 0 of 30 legal
   boards where plain negotiation gave 24; 28 of 30 plans held a crossing that no layout can avoid. On 43 failed
   toy boards with 3 x 3 vias the fullest cut was at 19 to 50 % of its room: failures on routable boards have no
   full cut.
4. **Killer.** The same: nothing is overfull where the router fails.
5. **Real test.** One finished board: no gap may be over its room, else stop. Then 5 failed runs. Pass: 50 % of open
   nets beside a gap in the fullest tenth. Fail: under 30 %.
6. **Where.** Placement estimate first. Three days. A router on it is months.
7. **Confidence.** 25 % as an estimator, 15 % as a router.

## Thrown away, and why

- All nets move at once with no rule: 0 to 45 % solved.
- Soft or probabilistic paths: two negative tests at about 100 times the cost.
- "Easy world first, then tighten" (inflate and shrink, zero width first, small vias first): the easy world
  teaches the wrong topology.
- Layers chosen from straight-line crossings: 8, 1, 0, 0 of 24 against 24, 22, 13, 6.
- A crossing count as the main placement goal: its gain of 10 boards of 40 fell to 4 when both arms got a restart.
- Repair by re-planning small groups, or by picking from old routes: worse than plain negotiation.
- Exact solving of a window with frozen ends: lost to a restart everywhere; its "impossible" proofs were false on
  14 of 17 routable boards.
- Proofs from windows or cuts as rules for the placer; small gradient steps for parts: no effect.

## What a tester must do

- Real via footprint; at least one wide net with many pins; fixed connectors.
- Boards with a known answer, and an independent legality check.
- No cap on rounds below the work budget. One such cap changed a headline here from 6 to 14 of 24.
- Equal time and equal restarts for every arm; an "only more time" arm for any method that adds work.
- A control with the signal switched off (prices off, blind moves).
- Report conflicts left, not only "fully routed". Tune on other seeds.
