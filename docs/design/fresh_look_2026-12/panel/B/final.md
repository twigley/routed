# Five ideas for placing and routing a board, in order

## How to read this

The problem: place the parts and route all nets of a printed circuit board at once, under fixed rules.
The baseline router is "negotiated congestion" ([PathFinder](https://www.esa.informatik.tu-darmstadt.de/archive/twiki/pub/Lectures/AlgorithmenImChipEntwurfDe/router-pathfinder.pdf)):
every net takes its cheapest path, shared cells get a price that rises each sweep, and nets route again until no
cell is shared.

All tests below are **toys**: grids of 24 to 64 cells square, one or two layers, mostly two-pin nets, one track
width, no pours, on five separate test benches. A "thin via" takes one cell. A "fat via" takes 3 x 3 cells on
both layers, which is nearer to a real via. No idea here has been tested on a real board. Confidence = it helps
a good existing router on real boards.

## 1. Restarts and longer runs first: several seeds as one batch

**Idea.** Run the router as K copies with different net orders or random seeds. On a graphics card the copies are
one batch. Stop when one copy is legal. If none is, give the copy with the fewest conflicts up to 4 times the
sweeps. Use any other repair method only after that.

**Claim.** At least half of the runs that one attempt leaves unfinished are finished by 4 seeds or 4 times the
sweeps.

**Evidence (tested).**
- One layer, 24 x 24, 122 boards with a known answer: 17 unfinished. Another seed finished 11. Four times the
  sweeps finished 15. An exact solver in a 9 x 9 window finished 1.
- Two layers, 40 x 40, known answers: a second run with another net order finished 17 of 25.
- Two layers, 32 x 32: a restart finished 15 of 37, an exact window 12. Without vias: restart 13 of 46, more
  sweeps 26 of 46, window 5 of 46.
- Against: on a harder bench (fixed connectors, a wide supply net with 8 pins, fat vias), 10 of 30 boards were
  routed by no method, restarts included.

**Killer.** Real failures have a cause in the placement or in wide nets. No seed removes that.

**Real test.** 10 boards that the router leaves unfinished, 4 seeds each. Pass: 3 or more boards finish, or open
nets fall by half in total.

**Where and cost.** Routing with fixed parts. Days.

**Confidence.** 60 %.

## 2. All nets search in the same sweep, with a rule for who may act

**Idea.** In one sweep every net searches a new path against the same snapshot of the board. That is one parallel
batch. Then apply a rule, chosen for each kind of resource:
- **One track for each resource, tight board:** all nets take their new path, but each net sees the other nets as
  a running average (footprint = 0.5 x old + 0.5 x new path). Cap the price factor (about 1000).
- **Several tracks for each resource, or cheap layer changes:** nets on no overused resource stay. Of the others,
  a random set that fits under the capacity stays. The rest take their new path.

**Claim.** The parallel form reaches the completion of the one-net-at-a-time router within 3 times the sweeps.

**Evidence.**
- Published: parallel routers for programmable chips split nets into regions instead
  ([example](https://arxiv.org/abs/2407.00009)). Play against the average of past moves converges in such games
  ([Monderer and Shapley](https://www.math.cmu.edu/~af1p/Teaching/INFONET/Papers/EconomicModels/PotGam.pdf)).
- Tested, no rule: 11 to 45 % solved against 83 to 97 % sequential (100 boards for each row); 0 of 40; 1 of 32.
- Tested, averaging, one track: 96, 97, 84, 77 % against 97, 97, 88, 83 % sequential, with 0.9 to 1.3 times the
  sweeps.
- Tested, four tracks for each cell: the random-set rule 100 % and 97 % (10 to 35 sweeps; sequential 5 to 7).
  Averaging 0 to 50 %. A second bench: 12 of 12 against 6 and 0 of 12.
- Against: the best rule changed with the bench three times. On tight boards every parallel rule needs 1.1 to 5
  times the sweeps. With fat vias at 60 % fill: sequential 2 of 12, parallel 0 or 1. Parallel rules add vias (51
  to 114 against 23).

**Killer.** Nets with many pins and wide tracks touch many other nets, so few can act at once. Extra vias cost
room. It is a speed idea: nobody measured more boards finished.

**Real test.** Replace the net loop in the real router on 3 to 5 boards. Pass: open nets not higher, and wall time
to the same completion at least 1.5 times shorter.

**Where and cost.** Routing. One to two weeks.

**Confidence.** 50 %.

## 3. The router's prices move the parts, by jumps

**Idea.** After the placer has converged on wire length, repeat 12 times:
1. Route for 6 sweeps and allow conflicts. Keep the price of each cell.
2. For each end of each net, compute a map "priced distance to this pad from any cell" (one wavefront).
3. For each movable part and each legal spot and rotation on the whole board: add the map values under its pads
   and the smoothed price of the cells its pads would cover. Include the price of the via sites it needs.
4. Move each part to its best spot. Parts that share a net with a moved part wait for the next pass.

Keep the best state. Small steps do not work; the moves must be jumps.

**Claim.** At equal total time, with restarts for both arms, open nets fall on two-layer boards.

**Evidence.**
- Published relatives: [SimPLR](https://web.eecs.umich.edu/~imarkov/pubs/conf/iccad11-simplr.pdf) (routing
  estimates inside placement), [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf).
- Tested, fat vias, 8 netlists: nets left in conflict 12.5 to 2.1; legal within two tries 12 % to 62 %. Twelve
  times more annealing gave 20 %. Spreading the parts without prices gave nothing.
- Tested in a second bench, 40 netlists, nets of 2 to 4 pins, fat vias: 20 to 30 boards routed. With prices
  switched off: 21.
- Tested with fixed connectors and a wide supply net, 30 netlists, one restart for every arm: 11 to 18 boards
  (8 gained, 1 lost, p = 0.04); conflicts left fell 63 %. Uniform extra spacing: 10.
- Against: with thin vias and equal time the gain is speed only (93 % for both arms). On a board with little
  free area: 22 % to 28 %. Moves of 2 cells or less gave nothing in two benches.

**Killer.** A full board or fixed parts leave no spot to jump to. A converged placer and a router with restarts may
erase the gain.

**Real test.** 5 two-layer boards with open nets. Unlock the parts that are not connectors. The baseline gets the
same extra time as annealing, and 4 seeds. Pass: open nets fall by 30 % in total and no board gets worse.

**Where and cost.** Placement, with the router in the loop. Two to three weeks.

**Confidence.** 45 %.

## 4. Supply nets leave the negotiation: one flow for all their pads

**Idea.** Do not route ground and supply nets as tracks among the signals. Put them on a plane or pour. For every
supply pad, list the legal via sites within reach. Build one min-cost flow: pad to via site, cost = stub length
plus the price of the site, one pad for each site. One solve connects all pads, exactly and with no net order. Fix
the stubs and vias, then negotiate the signals. Use the same pattern wherever connections are interchangeable:
escape from a fine-pitch part to a ring, pins that may be swapped.

**Claim.** Removing supply nets from the negotiation finishes more signal nets than any placement change of
this list.

**Evidence.**
- Published: exact methods for escape routing ([example](https://websrv.cecs.uci.edu/~papers/aspdac08/pdf/p244_3A-4.pdf));
  flows for pin grids are standard (from memory, no link).
- Tested, one bench, 30 netlists, the same placement routed three ways: 11 boards with one wide supply net of 8
  pins as a track; 15 with that net at normal width; 22 with the net removed, as if on a plane.
- Against: one bench and one net. The flow itself has no test.

**Killer.** A two-layer board with no room for a pour. Vias that are fixed first can block signal escapes.

**Real test.** 5 boards, supply nets as tracks in the negotiation against pour plus flow first. Pass: open signal
nets fall by 30 %, with no new rule violations.

**Where and cost.** Routing. One to two weeks.

**Confidence.** 45 %.

## 5. Room for vias is a placement variable; measure it first

**Idea.** A via needs a legal site on every layer. Step 1 is a measurement: route the same boards with the via
at 50 %, 100 % and 130 % of its real size, and change nothing else. If completion moves with via size, add a
placer term: for each part, the legal via sites within reach must cover the pads that need a layer change.
Idea 3 can carry this as the price of via sites.

**Claim.** On two-layer boards with surface-mount parts, free via sites near the pads limit completion more than
board area does.

**Evidence (tested).**
- Via size alone, boards that need no via, 60 % fill: thin vias 24 of 24, fat vias 19 of 24, at 10 to 50 times
  the work.
- A second bench: all boards routed with thin vias. With fat vias 50 % at part spacing 3 and 88 % at spacing 6.
  Board size had no effect.
- Against: uniform extra spacing on a board of fixed size made things worse (8 against 11 of 30). "Route with
  thin vias first, then grow them" failed: no thin via kept its site (18 to 20 of 24 against 19 direct).

**Killer.** Four or more layers, small vias or vias in pads remove the limit.

**Real test.** 5 two-layer boards at the three via sizes. Pass: open nets at half size are under half of those
at full size. If not, drop the placement term.

**Where and cost.** Step 1: routing, one day. The placement term: one to two weeks.

**Confidence.** 50 % on two-layer boards, 25 % with four or more layers.

## What was thrown away, and why

- **Shrink a loose routed layout to size:** 1 win in 9 in one bench, 37 % larger in another, stalls on dense boards.
- **Probability-weighted ("soft") paths for all nets:** no gain in two benches at about 100 times the cost.
- **Exact solver in a small window around the last conflicts:** 1 of 17 on dense boards; a restart did better in
  every bench. Its "impossible" proofs were false for boards that are routable.
- **Repair by re-planning groups of nets, or by picking from old routes:** worse than more sweeps (0 of 75).
- **Layers or topology from straight-line crossings:** 8 of 24 against 24 of 24. A crossing term in the placer:
  its lead fell from 10 boards to 4 when the baseline got a restart.
- **A drawing without crossings as the placer:** plain wire length picked the same best placement on 11 of 11 boards.
- **A coarse plan on the gaps between pads by capacity, then copper inside the plan:** 0 of 30 against 24 of 30
  with no plan. A router that keeps the order of nets in each gap is untested.
- **Capacity cuts as the reason for a failure:** failed boards with fat vias had a worst cut of 0.19 to 0.30 of
  capacity.

## What a tester must do

- Give every arm the same total time. The baseline gets the extra time as more annealing, more sweeps or restarts.
- Give every arm a restart. Set no sweep limit below the work budget. Report conflicts left too.
- Use the real via size, and at least one wide net with many pins.
- Include boards with a known legal answer, and check every result with an independent rule check.
- Tune on other netlists than the ones reported. Write the prediction before the run.
- Cap price factors: in one bench an uncapped price passed the "blocked" level and dropped nets.
- Repeat a result in a second bench before a ranking is believed.
