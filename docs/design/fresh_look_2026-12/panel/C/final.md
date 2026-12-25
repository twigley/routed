# Placing and routing a printed circuit board: five ideas that survived testing

## What the evidence is

No idea below was tested on a real board. All tests ran on small grid models ("toys") in five independent code
bases: cells on two layers, one track per cell, rigid parts, an annealing placer, and a negotiated-congestion router
(nets pay for used cells; prices rise where nets overlap; nets reroute until no cell is shared). A "thin" via
takes one cell. A "fat" via takes 3 x 3 cells on both layers, which is closer to a real board. Each idea lists the
results against it.

## 1. Run several seeds as one batch, for the router and for the placer

**Idea.** (a) When routing ends with open nets, do not start a repair method. Run the router again with another net
order or seed, and with more rounds. On a GPU, run 4 to 8 seeds as one batch and keep the best. (b) Do the same for
placement: make 6 to 13 placements from different seeds, route each for 6 rounds only (overlaps allowed), score it
by nets in conflict, then by length plus 4 x vias, and route the best one fully. (c) Make this the bar: any cleverer
finisher or placer must beat it at equal work.

**Claim.** At equal total time, a batch of seeds leaves fewer open nets than one run, and no repair step beats it.

**Evidence, router restarts (four code bases).** A second run closed 17 of 25 failed runs; 11 of 17 (15 of 17 with
four times the rounds); 13 of 46 and 15 of 37; about half of 14 trials. Exact repair of a small window closed 0 to
5 of those 17, 5 of the 46 and 12 of the 37. Repair by re-planning groups of nets
([published for robot fleets](https://ojs.aaai.org/index.php/AAAI/article/view/21266/21015)) was worse than the
plain router in two code bases.

**Evidence, placement portfolio (one code base, 8 netlists each).** Thin vias: best of 13 placements was legal within
60 router rounds on 88 % of netlists, against 38 % for one placement. Fat vias: nets left in conflict fell from 12.5
to 3.4 (best of 6) and 1.9 (best of 13). One annealing run four times as long left 11.0, so the gain comes from the
short routing run as judge, not from more annealing.

**Against.** With thin vias, best of 4 was no better than one placement. In a model with fixed connectors and a wide
supply track, 10 of 30 netlists were routed by no method, also after restarts. The portfolio is not replicated.

**Killer.** A real run takes minutes, so a batch is costly, and 6 rounds may not rank real placements.

**Real test.** Ten real boards that end with open nets. Four router seeds each; then 8 placements judged by a short
route, against one placement with the same total time. Pass: open nets fall by 30 % in total. Fail: under 10 %.

**Applies to.** Routing with fixed parts, and placement. Days of work.

**Confidence.** 65 %.

## 2. Let the router's prices move the parts

**Idea.** After the placer has converged, repeat 12 times. Route for 6 rounds and allow overlaps. Keep the price of
each cell: (1 + history) x (1 + factor x present use). For each end of each net, run one wavefront from that pad over
the priced board: a map of the cost to reach the pad from any cell. For each part, score every legal position and
rotation on the whole board: the map values of its mates under its pads, plus the smoothed price under its pads.
Move the part to the best spot. Freeze the parts that share a net with it. Keep the best placement seen. Leave
supply nets out. A simpler form: straight-line length plus 4 x the price under the pads.

**Claim.** At equal time, and with restarts for both arms, these rounds leave fewer open nets than the placer alone.

**Evidence (toys).** Published neighbours, not this loop: look-ahead routing inside placement
([SimPLR](https://web.eecs.umich.edu/~imarkov/pubs/conf/iccad11-simplr.pdf)), a router inside annealing
([Independence](https://people.ece.uw.edu/hauck/publications/independenceFPGA05.pdf)).

- Fat vias, 8 netlists of 84 nets: nets left in conflict 12.5 to 2.1; better on 7, worse on none. Controls: annealing
  4 and 12 times as long (11.0, 11.4); the same loop with pad density in place of prices, and uniform wider
  spacing (no gain from either).
- A second code base, 40 unseen netlists, nets of 2 to 4 pads, fat vias: 20 to 30 boards routed; 21 with prices off.
- The same code base, harder model (three connectors fixed at the edges, one wide supply track with 8 pads, one
  restart for every arm), 30 netlists: 11 to 18 boards (8 gained, 1 lost, p = 0.04); conflicts down 63 %.

**Against.** With thin vias and a generous judge (3 tries of 100 rounds) the gain in boards is zero (93 % each);
only router work falls (119 to 72 rounds), and one annealing run four times as long does the same. With fat vias
the portfolio of idea 1 ties with it (1.9 against 2.1 nets left, similar time), and the two did not add on 4
netlists. On a board with no free room the gain nearly vanished. Moves of at most 2 cells did nothing.

**Killer.** The portfolio does as well for less code. Full boards and fixed parts leave nowhere to jump.

**Real test.** Ten real two-layer boards with open nets; unlock all parts but connectors. Compare with idea 1 at
equal time. Pass: 30 % fewer open nets than the portfolio alone. Fail: no fewer.

**Applies to.** Placement, with the router in the loop. One to two weeks.

**Confidence.** 45 %.

## 3. All nets search in one batch, with damping

**Idea.** In each round every net in conflict computes a new path against the same snapshot, as one GPU batch.
Without a rule this fails. Rule for fine grids (one track per resource): each net keeps an averaged footprint,
0.5 x old + 0.5 x new path, and pays for the sum of the other nets' footprints; cap the price factor at 1000. Rule
for coarse resources (several tracks each): of the nets that share an overused resource, a random maximal set with
no shared resource stays; the others take their new paths.

**Claim.** With the right rule, the batch reaches the completion of the one-net-at-a-time router in at most three
times the rounds.

**Evidence (toys, four code bases, with cross-checks).** Published: negotiated routing is a congestion game, and
play against the average of past moves converges
([Monderer and Shapley](https://www.math.cmu.edu/~af1p/Teaching/INFONET/Papers/EconomicModels/PotGam.pdf));
parallel routers batch only nets that do not overlap ([example](https://arxiv.org/abs/2407.00009)). No rule: 0 to
45 % solved. Averaged footprints, one track per cell:
96, 97, 84, 77 % against 97, 97, 88, 83 % sequential (100 unseen problems each); 60 % against 65 % elsewhere.
Four tracks per cell: the stay rule solved 100 % and 97 %; averaging 0 to 50 %.

**Against.** No rule won everywhere: the stay rule fell to 31 % against 69 % where via sites were scarce. When a
layer change is costly, every parallel rule needs 1.1 to 5 times the rounds and solves fewer boards (dense, fat
vias: 2 of 12 sequential, 0 or 1 parallel). Parallel rules add vias (51 to 114 against 23). All tests used nets
with two pads and one width.

**Killer.** Nets with many pads and wide tracks touch many nets, so few can act and the gain in speed is lost.

**Real test.** Replace the net loop of a real batched router on 5 boards. Pass: open nets within 1 of the old loop,
at most 3 times the rounds, lower wall time.

**Applies to.** Routing with fixed parts; speed only. About a week in an existing router.

**Confidence.** 45 %.

## 4. Take wide supply nets with many pads out of the negotiation

**Idea.** Before signal routing, give each supply net its copper: a pour where a layer allows it, with every supply
pad joined to any point of the pour (all pads at once, by one min-cost flow, exact because the targets are
interchangeable); or a wide trunk routed first and reserved. Then negotiate the signal nets only.

**Claim.** Where a supply net is routed as a wide track among signals, treating it first cuts open signal nets.

**Evidence.** Flow is exact for interchangeable targets
([escape routing](https://dblp.org/rec/conf/iccad/BaylessHH16)). One toy test, 30 netlists, the same placements
routed three ways: with one wide supply track of 8 pads, 11 boards routed; the same net at normal width, 15; the
net removed, as if on a plane, 22.

**Against.** One code base, one net, and removing a net always helps. The flow step itself has no test. Ground
pours are already common practice.

**Killer.** A good router already does it; a two-layer board may have no room for a pour.

**Real test.** Five real two-layer boards whose supply nets are tracks: route as given, and with supply nets first.
Pass: 30 % fewer open nets or 30 % less router time.

**Applies to.** Routing with fixed parts. One to two weeks.

**Confidence.** 40 %.

## 5. Measure the gap graph on routed boards before building on it

**Idea.** Triangulate pad corners, vias and outline on each layer. Each triangle edge is a gap; its capacity is its
length divided by the track pitch. A route is the list of gaps that it crosses. Build no router yet. Map finished
boards to gap lists and compute load over capacity for each gap. If full gaps mark where routing fails, use the
graph as a fast check of part moves.

**Claim.** On real boards, gaps above 90 % load mark where nets fail, well enough to rank placements.

**Evidence.** Published: for a fixed topology on one layer, a layout exists exactly when each cut is long enough
([Leiserson and Maley](https://bibtex.github.io/STOC-1985-LeisersonM.html)); rubber-band routers store routes this
way ([TopoR](https://en.wikipedia.org/wiki/TopoR)). Tested in favour: nothing.

**Against.** A capacity plan on coarse blocks, then routing inside the planned corridors: 0 of 30 legal, against 24
of 30 with no plan; corridors from a known legal layout: 15 of 30. Straight capacity cuts did not explain
failures: the worst cut was 19 to 30 % full on 38 failed boards.

**Killer.** Failures come from net order, not from capacity.

**Real test.** Map 10 routed real boards (3 to 5 days). Pass: no gap over capacity on a finished board, and on 5
failed boards 70 % of the open nets touch one of the fullest 10 % of gaps. Otherwise stop.

**Applies to.** Both, as an estimator. A router on it would take months.

**Confidence.** 25 %.

## Thrown away

- Soft paths (each net a probability over all its paths): two tests, no gain, about 100 times the cost.
- "Easy world first, then tighten" (shrink a loose layout; zero track width first; thin vias first): four tests;
  the easy world gives the wrong topology.
- Repair by re-planning groups of nets, or by recombining old routes: worse than the plain router; 0 of 75
  route histories held a legal set.
- Exact repair in a window with frozen ends: lost to a restart everywhere; its "impossible" proofs were false on
  routable boards.
- Layers or topology from straight-line crossings, or routing on one sheet first: no better than a restart.
- A crossing count as the main placement objective: +10 boards of 40, +4 once the baseline had a restart, none
  with fixed connectors and a wide track.
- Uniform extra spacing between parts: no gain on a finite board (two code bases).
- Small steps of parts along a price gradient: no effect in two code bases.

## What a tester must do

- Give every arm the same total time. One gain here (66 % to 91 % of boards) became a tie under this rule.
- Give every arm restarts, and no round cap below the work budget. Report nets left and work, not only "routed".
- Use vias of real size. Results with one-cell vias did not carry over.
- Include fixed parts, nets with many pads and at least one wide net.
- Use boards built from a legal layout, to tell "search failed" from "impossible".
- Write the prediction first. Tune on other netlists. Compare in pairs on 30 netlists or more.
- Check each routed board with an independent rule check.
- Repeat in a second code base. Three toy results here did not survive that step.
