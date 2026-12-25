# Placing parts and routing all nets on a PCB: five ideas that survived testing

## What the evidence is

All tests ran on toy boards: grids of 24 to 64 cells square, 1 or 2 layers, one track per cell, mostly two-pin
nets, a negotiated-congestion router (cell prices rise with overuse, as in
[PathFinder](https://www.esa.informatik.tu-darmstadt.de/archive/twiki/pub/Lectures/AlgorithmenImChipEntwurfDe/router-pathfinder.pdf))
and an annealing placer. Five benches were written independently; a result counts for more when it held in a
second one. No test used a real board, a real router, pours or real pads.

Two facts shape the list. With a via of one cell, almost every routable toy board routes; with a via of 3 x 3
cells, or no layer change, the same router needs 10 to 50 times the work. And several early results vanished
when the baseline got one restart or equal time.

## 1. Restart and run longer before any repair; run seeds as one batch

**The idea.** When a negotiated run ends with a few conflicts, start no repair method. Let it run 3 or 4 times
longer, and run the board again with another net order. On a GPU, run 4 seeds as one batch.

**Claim.** On boards that the router leaves with a few conflicts, 4 seeds finish at least a third, and more
than any local repair at equal work.

**Evidence (tested, four benches).**

- Two layers, no vias, boards with a known answer: one restart finished 17 of 25 failed boards.
- One layer, 71 % of the cells used, known answer: a restart finished 11 of 17; four times the rounds 15; exact
  repair in a box 1 to 5.
- Known answer, no layer change, 46 failed runs: three times the rounds finished 26, a restart 13, exact repair
  in a box 5.
- 3 x 3 vias, nets of 2 to 4 pins: one restart raised a wirelength placement from 20 to 27 of 40 boards.
- Against: restart rates ranged from 22 % to 68 %. In one harder bench 10 of 30 netlists were routed by no
  method, restarts included. Nothing published was checked.

**Killer.** A real route is long, so seeds cost time unless they share a batch. Some failures are structural.

**Real test.** Ten boards that the router leaves unfinished, 4 seeds each. Pass: at least 3 of 10 close.

**Applies to** routing with fixed parts. Work: one or two days. **Confidence:** 60 %.

## 2. Let router prices move the parts, by jumps

**The idea.** After the placer has converged, repeat 12 times:

1. Run about 6 negotiation rounds and allow conflicts. Keep a price for each cell (history price times a capped
   present-use price).
2. For each end of each net, run one wavefront from the pad at the other end over the priced board. This gives a
   map: the cost to reach the mate from any cell. For a net with many pins, make one map for each part.
3. For each free part, score every legal spot and rotation on the whole board: the map values under its pads,
   plus the smoothed price under its pads and at the via sites beside them. Move the part to its best spot.
   Freeze the parts that share a net with it until the next pass.
4. Route again and keep the best layout.

Leave plane nets out of the price map.

**Claim.** On two-layer boards with free area, 12 passes cut the nets that the router leaves open by 30 % or
more, at equal total time.

**Evidence (tested, two benches).**

- 3 x 3 vias, 8 netlists: legal within two tries rose from 12 % to 62 %; nets left in conflict fell from 12.5 to
  2.1. An annealing run 12 times as long (5 netlists) reached 20 % and 11.4.
- Second bench (3 x 3 vias, nets of 2 to 4 pins, 40 netlists): 20 to 30 boards routed (p = 0.03).
- The same with three fixed connectors, a wide rail of 8 pins and a finite outline (30 netlists, one restart
  for each arm): 11 to 18 boards; conflicts left 3.03 to 1.13 (p = 0.003).
- Controls: the same moves with prices off gained nothing (both benches). White space added without prices
  gained nothing; uniform wider spacing lost a board.
- Against: with one-cell vias and equal router work both arms reached 93 %, so the gain there was speed, and a
  simpler form (wirelength plus the price under the pads, inside the annealer) did as well. With little free
  area the gain was 22 % to 28 %. Moves of 1 or 2 cells did nothing in two benches: gradient steps fail.
- Published near it: chip placers with router feedback ([GRADPlace](https://arxiv.org/pdf/2611.27287),
  [RoutePlacer](https://arxiv.org/pdf/2406.02651)). A crossing term as in
  [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) added nothing on top.

**Killer.** Fixed connectors, large parts, little free area; or a placer that already has a congestion term.

**Real test.** Five two-layer boards that the router leaves open. Unlock all parts but connectors. Placer alone
against placer plus 12 passes, equal time, one restart each. Pass: open nets fall by 30 % on 4 of 5 boards and
rise on none.

**Applies to** placement, driven by the router. Work: one to two weeks. **Confidence:** 50 %.

## 3. All nets search at once, with a rule for who may move

**The idea.** In each round every net in conflict searches in one GPU batch against the same snapshot. Then:

- Where a resource holds one track: every net moves, but sees the others as averaged footprints (footprint =
  0.5 x old + 0.5 x new path).
- Where a resource holds several tracks (a coarse stage): build the graph "these two nets share an overfull
  resource". A random maximal set of nets that fits stays; the rest move.
- Cap the present-use price factor.

**Claim.** The batched router finishes the same boards as the one-net-at-a-time router in at most 3 times the
rounds.

**Evidence (tested, four benches; each rule also ran in another author's bench).**

- With no rule it fails everywhere: 0 of 80 boards, 1 of 32, 0 to 45 %.
- One-cell vias: damped rules match the sequential router (34 and 23 of 40 boards against 36 and 23).
- Several tracks for each cell: the stay rule solved 100 % and 97 %, averaging 0 to 50 %.
- Against, tight boards: with no layer change, sequential solved 41 of 96, footprints 40, the stay rule 32.
  With 3 x 3 vias: 12 of 12 against 9 or 10. Parallel rules needed 1.1 to 5 times the rounds.
- Against, vias: sequential used 23 vias (median), the stay rule 51, averaging 83 to 114.
- Against, transfer: with pads on one layer and few via sites the stay rule solved 31 %, footprints 62 %,
  sequential 69 %. The footprint weight needs tuning (0.7 lost 6 to 9 of 40 boards against 0.5).
- Published: GPU routers batch only nets whose boxes do not overlap
  ([FastGR](https://www.cse.cuhk.edu.hk/~byu/papers/J86-TCAD2023-FastGR.pdf),
  [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf)).

**Killer.** Nets with many pins and wide tracks touch many nets, so few can stay. Extra vias cost room.

**Real test.** Replace the net loop on 5 boards. Pass: no more open nets, at most 3 times the rounds, less wall
time, under 10 % more vias.

**Applies to** routing with fixed parts; a speed idea. Work: days. **Confidence:** 45 %.

## 4. Route wide supply nets first, outside the negotiation

**The idea.** Before negotiation, give each supply rail its copper: a pour, a plane or a trunk. Join every pad
of the rail to the nearest reachable copper of its net with one min-cost flow for all pads (the targets are
interchangeable, so a flow is exact; [flow for escape routing](https://arxiv.org/pdf/2401.10703) is standard).
Negotiate the signal nets only.

**Claim.** On two-layer boards with a wide rail, this leaves 30 % fewer open nets than negotiating the rail
with the signals.

**Evidence (tested, one bench only).** 3 x 3 vias, fixed connectors, 30 netlists, one placement routed three
ways: 11 boards with a wide rail of 8 pins; 15 with the rail at normal width; 22 with the rail removed. No
placement idea gained as much there. Against: removing a rail is not routing it on a pour, which needs room.

**Killer.** The router already does it, or the board has no room for a pour.

**Real test.** Five boards with a routed rail: rails negotiated with the signals, against rails first. Pass:
30 % fewer open nets on 3 of 5.

**Applies to** routing with fixed parts. Work: days if pours exist, else a week. **Confidence:** 40 %.

## 5. Measure the gap graph on real boards before building on it

**The idea.** Triangulate pads, vias and corners on each layer. A route is the list of gaps (triangle edges)
that it crosses, with its order among the other routes in each gap. A gap holds its width divided by the track
pitch. First use it only to measure: map finished boards and failed routes onto it.

**Claim.** On routed boards no gap is over capacity, and on failed routes at least half of the open nets touch
a gap that is over 90 % full.

**Evidence.** Published: with the topology fixed on one layer, legal geometry is a
[cut test](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf);
[rubber-band routers](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-92-39.pdf) use it.
No direct test here.

- Against: a capacity plan on coarse blocks never became legal one-track copper (0 of 30). Corridors taken from
  a known legal layout cut completion from 24 to 15 of 30.
- Against: with 3 x 3 vias the worst capacity cut was only 19 to 30 % full on 38 failed boards.
- For: on tight boards the fix needs many nets to shift together (a 9 x 9 box around the conflict had no
  solution in 14 of 17 routable cases). That is one step on gaps and many on cells.

**Killer.** Failures come from net order and layer changes, not from capacity.

**Real test.** Map 5 routed boards and 5 failed routes. Pass: both halves of the claim. If not, stop.

**Applies to** both. Work: days for the measure, months for a router. **Confidence:** 25 % for the measure,
10 % for a router.

## Thrown away

- Soft, Gibbs, mean-field and message-passing routing: two negative tests, 100 times the cost.
- "Easy world first": inflate, route, deflate (worse on dense boards, three benches); thin vias first (no thin
  via survived; no boards gained).
- Layers from straight-line crossings (8 of 24 boards against 24); one sheet with priced crossings (66 of 96
  against 71).
- Crossing term in the placer: +10 of 40 boards, +4 once the baseline had a restart, nothing with fixed
  connectors and a wide rail.
- Placement from a planar sketch, a single-sheet score or a fractional-flow score: wirelength picked the same
  best placement on all 11 boards. Small gradient steps for parts: no gain.
- Exact repair in a box with frozen ends: 12 of 37 failed runs on sparse boards, 5 of 46 and 1 of 17 where over
  half the cells are used; a restart beat it. Its "impossible" proofs were false for the board (14 of 17), so
  they must not become placer rules.
- Repair by re-planning groups of nets, or by picking from earlier routes (0 of 75).
- Capacity cuts as the reason for a failure. Keep them as a check for a board that is too full.

## What a tester must do

- Give every arm equal total time. A method that adds work needs a baseline with the same work.
- Give every baseline a restart with another net order, and report results after it.
- Set no round cap below the work budget: "routed within N rounds" mixes speed with feasibility.
- Report open nets, not only "fully routed".
- Use the real via size and pads on one layer. Thin vias made every method look good.
- Include a wide net with many pins, fixed connectors and a finite outline.
- For synthetic boards, use boards with a known answer.
- Cap the price factor; a price must never pass the "blocked" level.
- Tune on other seeds than the ones reported. Use 3 router seeds or more: routed cost varied by 5 to 10 %.
- Write the prediction first. Repeat each result in a second code base: three results here failed that.
