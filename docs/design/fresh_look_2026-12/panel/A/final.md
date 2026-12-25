# Five ideas for placing and routing a printed circuit board, ranked by evidence

## Read this first

No result below comes from a real board. The tests ran on five separately written toy benches: a grid, two
layers, one net for each cell and layer, with a negotiated-congestion router (PathFinder) as the reference.

- **Thin via:** one cell. **Fat via:** 3×3 cells on both layers. A real via is 2 to 3 track pitches wide, so the
  fat via is on the large side.
- **Realistic toy:** finite outline, three connectors fixed at the edges, 22 free parts, about 49 nets of 2 to 4
  pins, one supply rail of 8 pins as a wide track, pads on the top layer only, fat vias.

The main finding: with thin vias, negotiation solves almost every board and placement changes only the speed.
With fat vias it does not. The scarce thing is room for layer changes near the parts.

## 1. Run several router seeds as one batch, and restart before any repair

**Idea.** A negotiated router has a noisy tail: the last 1 to 5 conflicts depend on the net order. Do not repair
a failed run. Run it again with another net order (a "restart"), or for three times the rounds. In a GPU router,
run 4 net orders as one batch and stop when one is legal.

**Claim.** On boards that one run leaves unfinished, a second run finishes at least one board in three.

**Evidence.** Published: PathFinder fails on problems built to have a solution
([FCCM 2025](https://infoscience.epfl.ch/handle/20.500.14299/247877)). Tested in five benches. Examples: one restart
fixed 17 of 25 failed runs on boards with a known answer. In a dense one-layer bench another seed fixed 11 of 17 and
four times the rounds 15; an exact solver in a window around the conflict fixed 1 to 5. In a third bench, three
times the rounds fixed 26 of 46 and a restart 13. With fat vias on an empty board a restart raised 20
routed boards of 40 to 27. Against: on the realistic toy a restart gained nothing for a wirelength placement (11
of 30 stayed 11), and no placement method routed 10 of the 30 netlists.

**Killer.** The open nets of a real board sit where the placement leaves too little room. No seed helps there.

**Real test.** Ten boards that the router leaves unfinished, four net orders each. Pass: 3 or more boards finish.
Fail: 1 or none.

**Where, work, confidence.** Routing with fixed parts. One to three days. 65 %.

## 2. Let router prices move the parts

**Idea.** After the placer has converged, repeat 12 times:

1. Route 6 negotiation rounds and allow conflicts. Keep the price of each cell: (1 + history) × (1 + factor ×
   present use). Carry half of the history into the next repeat.
2. For each net and each part on it, run one wavefront from the net's other pins with the router's own cost model,
   via footprint included. The result is a map: the priced cost to reach the net from any cell.
3. Take the free parts in random order. Score every legal spot and rotation on the whole board: the map values
   under the part's pins plus the smoothed price under its pads. Move the part to the best spot if that is 1 %
   better. Freeze the parts that share a net with it until the next repeat.
4. Keep the placement with the fewest conflicts after its 6 rounds.

**Claim.** On boards with free spots this at least halves the conflicts that the router leaves, and neither more
white space nor more annealing does the same.

**Evidence.** Published relative: routing inside the placer
([SimPLR](https://web.eecs.umich.edu/~imarkov/pubs/conf/iccad11-simplr.pdf)). Tested in two benches:

- 41 parts, 84 two-pin nets, thin vias: 66 % to 91 % fully routed in 60 rounds, but 93 % for both arms with
  three tries of 100 rounds. So with thin vias the gain is speed only (119 to 72 rounds).
- The same bench with fat vias, 8 netlists: nets left in conflict 12.5 to 2.1. Annealing for 4 and 12 times as
  long: 11.0 and 11.4. The same moves without prices: no gain.
- Empty board, nets of 2 to 4 pins, fat vias, 40 netlists: 20 to 30 boards routed (14 gained, 4 lost, p = 0.03).
  Prices switched off: 21. Uniform spacing with more area: 27.
- Realistic toy, 30 netlists: conflicts left 3.03 to 1.13 (p = 0.003); routed 11 to 14 (not significant), and
  11 to 18 after one restart (p = 0.04). Annealing for the same time (20 times the moves, wirelength 9 % shorter): 10 routed, 12
  after a restart, 2.50 conflicts left.

Against: on a tight board with few free spots the gain was 22 % to 28 %. Moves of at most 2 cells did nothing in
two benches: it is not a gradient method.

**Killer.** A full board, a well-converged commercial placer, large parts, planes.

**Real test.** Five two-layer boards that the router leaves open; unlock all parts but the connectors. Arm 1:
placer plus extra annealing. Arm 2: placer plus price moves. Equal total time, one restart each. Pass: open nets
fall by 30 % or more on 3 boards and rise on none.

**Where, work, confidence.** Placement, with the router in the loop. One to two weeks. 50 %.

## 3. Treat via room near parts as a placement variable, and test with vias of real size

**Idea.** Mark every legal via site of a placement: the whole via with its clearance fits on every layer. For
each part, compare the legal sites within two via diameters of its pads with the number of its pads that need a
layer change (first guess: pads whose straight connection crosses another net). Add the shortage to the placement
cost. In idea 2, compute the maps with the full via footprint, so that the price carries via room.

**Claim.** With real via sizes, completion on two-layer boards is limited by via sites near the parts, not by
board area.

**Evidence for the problem** (three benches). Boards that need no via at all: 24 of 24 routed with thin vias, 19
with fat ones. In a second bench every board routed with thin vias and 50 % with fat ones; board size did not
matter there, part spacing did (88 % at twice the spacing). On the realistic toy, deletion of the supply rail
raised 11 routed boards to 22. With the rail on an inner plane and one via beside each of its 8 pads, 12 routed:
eight vias near pads cost nearly all of the gain.

**Evidence for a cure: mixed.** Uniform extra spacing helped on the empty board and hurt on the finite one (8
against 11 of 30). "Thin vias first, then grow them" gave no gain (18 to 20 against 19 of 24). Only priced room
(idea 2) has worked. The via-site term itself is untested.

**Killer.** Smaller vias, vias in pads, four or more layers.

**Real test.** Route five two-layer boards with the via at 70, 100 and 130 % of its size. Pass (build the term):
open nets differ by 30 % or more between 70 and 130 % on 3 boards.

**Where, work, confidence.** Placement, and a rule for every routing test. Two to four days. 50 % on two layers,
25 % on four or more.

## 4. Damped all-at-once negotiation for a batched router

**Idea.** In each round, every net in conflict searches at the same time against one snapshot. Then limit who
acts. Rule A, where a resource holds one track: each net sees the others through an averaged footprint (0.5 ×
old + 0.5 × new path), with a capped price factor. Rule B, where a resource holds several tracks: a random set
of nets that fit together stays, the others take their new paths.

**Claim.** With damping, a batched router reaches the completion of the one-net-at-a-time router in at most
three times the rounds.

**Evidence.** Published: play against the average converges in congestion games
([Monderer and Shapley](https://www.math.cmu.edu/~af1p/Teaching/INFONET/Papers/EconomicModels/PotGam.pdf)).
Tested in four benches. No rule: 0 to 45 % of the boards. A rule and thin vias: about the same boards as
sequential, with 2 to 5 times the vias. Against: no rule won everywhere. With four tracks per cell rule B solved
97 to 100 % and rule A 0 to 50 %. On tight one-track boards rule B solved 56 to 81 % and rule A 77 to 97 %. With
fat vias the parallel rules solved 9 to 10 of 12 boards against 12 sequential. All tests had 2-pin nets only.

**Killer.** Wide nets and nets with many pins touch most other nets, so few can stay. The extra vias cost room.

**Real test.** Replace the net loop of a real batched router on three boards. Pass: open nets do not rise and
run time falls by 30 %. Fail: open nets rise, or vias rise by more than 15 %.

**Where, work, confidence.** Routing. A few days. It is a speed idea only. 45 %.

## 5. The gap graph, first as a measuring tool

**Idea.** On each layer, triangulate pad corners, vias and outline. Each triangle edge between two obstacles is a
gap; its capacity is the number of tracks that fit. A route is the list of gaps that it crosses, and each gap
keeps the order of its routes. Build only the measuring tool first: map routed copper to gap lists and report
load against capacity.

**Claim.** On real boards, nets that fail to route touch gaps that are full or nearly full.

**Evidence.** Published: for a fixed topology on one layer, a legal layout exists if and only if no cut is
overfull ([proof](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/HomotopicOneLayerRouting.pdf)). Tested: nothing
for the tool. Against its capacity-only forms: a plan on coarse blocks, then negotiation
inside the corridors, gave 0 of 30 legal boards, against 24 with no plan. A rectangle capacity cut on 38 failed
fat-via boards: worst ratio 0.19 to 0.30, far from 1 and almost the same as on routed boards.

**Killer.** Failures have no overfull gap. Each via changes the triangulation.

**Real test.** Map five finished boards: no gap may be over capacity. Then five boards with open nets. Pass: 60 %
of the open nets touch one of the fullest 10 % of gaps.

**Where, work, confidence.** Both, as a diagnostic. One week for the tool; a router on it takes months. 25 %.

## Thrown away

- All nets move at once with no rule: 0 to 45 % completion.
- Soft paths, mean-field, message passing: two negative tests at about 100 times the cost.
- "Solve an easy world, then tighten": inflate, route, deflate (37 % more area than the normal flow); thin vias
  first.
- Repair by re-planning groups of nets; a pick among all routes of earlier rounds (0 of 75 tries).
- Exact window repair as the finisher: it lost to a restart in every bench; its "impossible" proofs were false on
  routable boards.
- Layers chosen from straight-line crossings (8 of 24 against 24); one sheet with priced crossings (no better
  than a restart).
- A crossing-count term as the main placement objective ([published](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf)):
  +10 boards of 40 on the empty board, +4 when both arms got a restart, none on the realistic toy.
- Supply rail routed first and frozen: 1 of 30 routed, against 11 when it negotiates with the other nets.

## What a tester must do

1. Equal total time for every arm, plus an arm that spends that time on more annealing or more rounds.
2. The same number of restarts for every arm. No round cap below the work budget.
3. Report conflicts left and router work, not only "fully routed".
4. Real via footprint, pads on one side, fixed connectors, one wide net with many pins.
5. Boards with a known legal answer, to tell "slow" from "impossible".
6. A control with the active part switched off (prices off, moves without prices).
7. Boards not used for tuning, the prediction written first, paired tests on 30 boards or more.
8. An independent check of every result. A cap on the router's price factor.
9. A second code base before a ranking is believed: rankings flipped three times here.
