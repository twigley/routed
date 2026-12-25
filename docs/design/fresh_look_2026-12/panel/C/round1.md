# Panel member C: round 1

Labels: **[P]** published, with link. **[I]** my own idea. **[T]** I tested it here. An idea with no [T] is untested.

## How I frame the problem

"Place and route" hides three different problems.

1. **Topology.** Which side of each pad a route passes, and on which layer. This is discrete. It decides whether a
   solution exists.
2. **Geometry.** Where the copper is exactly. For a fixed topology on one layer this is easy: a cut test decides it
   and the shortest shape is unique [P: [Leiserson and Maley 1985](https://bibtex.github.io/STOC-1985-LeisersonM.html),
   [Maley](https://dspace.mit.edu/handle/1721.1/14657)].
3. **Feedback.** What the router tells the placer. Today it is a score. It should be a reason: a price or a cut.

Grid routers decide 1 and 2 together, one net at a time, so early nets fix geometry that later nets need. Placers
optimise a stand-in (length, crossings) and get no reason back. My ideas attack these three points.

## Test bench (all [T] results use it)

Grid of 38 x 38 cells, 2 layers, one net per cell per layer. 41 parts (2 quad, 9 dual-row, 30 two-pad), 188 pads on
layer 1, 84 two-pad nets that are local in a hidden random placement. Vias cost 4 steps and fit only on every second
row and column. Reference router: negotiated congestion (PathFinder), 60 rounds. Reference placer: simulated
annealing, 100,000 moves. Code: `pr.py`, `expA.py`, `finalA.py`, `expB.py`, `expB_abl.py`, `expC.py`, logs
`log*.txt`, all in `panel/C/`. Limits: a toy. Two-pad nets only, no widths, no fixed parts, small samples.

## Idea 1. Router prices as placement forces [I] [T]

**Idea.** Route for 6 rounds and allow conflicts. Keep the price of each cell (history price times present-use
price). For each end of each net, run one wavefront from that pad over the priced board. The result is a map: "cost
to reach my mate from any cell". To judge a part at a new spot and rotation, add the map values under its pads, plus
the smoothed price of the cells its pads would cover. Move each part to its best legal spot anywhere on the board.
Freeze the parts that share a net with a moved part. Route again. Do 12 rounds and keep the best.

**Why it could work.** Fractional routing is a flow problem, and its dual is a set of prices. At fixed prices the
routability bound improves when (a) priced pad-to-pad distances shrink and (b) pads leave expensive cells. So this
score is the first-order effect of a move on routability, not a stand-in. One routing run ranks every move of every
part. On a GPU the maps are the routing wavefront (2 per net), and scoring one part at all spots is one correlation.
Nearest published work: look-ahead routing inside placement
([SimPLR](https://web.eecs.umich.edu/~imarkov/pubs/conf/iccad11-simplr.pdf),
[CoPR](https://web.eecs.umich.edu/~imarkov/pubs/conf/dac13-copr.pdf)), a router inside annealing
([Independence](https://people.ece.uw.edu/hauck/publications/independenceFPGA05.pdf)), the router as a black-box
judge ([Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf)). I found no use of per-net priced
distance maps.

**Tested.** 15 netlists, 3 router seeds each: 45 routing runs per row. "Fully routed" means no conflict within 60
rounds.

| Placement | Fully routed | Router rounds | Routed length | Vias |
|---|---|---|---|---|
| A: shortest straight length | 66 % | 41.5 | 1506 | 81.5 |
| B: length + 3 x crossings (published kind) | 78 % | 31.1 | 1434 | 78.6 |
| A + price moves | 91 % | 29.1 | 1440 | 71.7 |
| B + price moves | 93 % | 21.8 | 1379 | 70.0 |

"Price moves" are the whole-board moves described above. Against A: better on 5 netlists, equal on 10, worse on
none. The same holds against B. Controls: with prices switched off the moves give little or nothing (-5 points on 7
netlists, +9 on 8 others). The same number of router calls spent on "try a random move, keep it if the routed score
improves" gives nothing (58 % to 58 %). Ablation on 8 netlists: start 58 %, full method 100 %, priced maps only
92 %, straight length plus price under pads 62 to 79 %. Moves limited to 2 cells gave almost nothing (66 % to 71 %):
the gain needs whole-board moves. On a tighter board (36 x 36, 6 netlists) the gain nearly vanishes: fully routed
22 % to 28 %, nets left in conflict 2.9 to 2.0. Parts have few legal spots left.

**What would kill it.** Prices from a heuristic router are noisy and go stale after big moves (prices with a proven
bound exist [P: [resource sharing](https://www.or.uni-bonn.de/home/vygen/files/rs-new.pdf)]). Real boards have
many-pad nets, fixed connectors and pours. A full board leaves no legal spot to move to (seen above; needs swaps).
Missing control: standard congestion-driven spreading inside the annealer.

**Cheapest next test.** Same loop on 5 real boards with the real router's cost map. Count unrouted nets against the
placer alone at equal time.

**Confidence.** 60 % that it helps on real boards. 35 % that it clearly beats crossings plus congestion spreading.

## Idea 2. All nets negotiate at once, with soft footprints [I] [T]

**Idea.** A GPU wants every net to reroute in the same step. If all nets do so against the same snapshot, they swap
corridors for ever. Give each net a soft footprint: a running average of its recent paths
(footprint = 0.3 x old + 0.7 x new path). Every net in conflict reroutes at once against the sum of the other nets'
footprints. Prices rise as in PathFinder.

**Why it could work.** Negotiated routing is a congestion game. One-at-a-time best response settles. Simultaneous
best response can cycle. Playing against the average of past moves ("fictitious play") converges in such games
[P: [Monderer and Shapley 1996](https://www.math.cmu.edu/~af1p/Teaching/INFONET/Papers/EconomicModels/PotGam.pdf),
[a variant with inertia](https://experts.illinois.edu/en/publications/joint-strategy-fictitious-play-with-inertia-for-potential-games-2/)].
Traffic engineers use the same trick. Parallel FPGA routers avoid the issue: they batch only nets whose boxes do
not overlap [P: related work in [this 2024 router paper](https://arxiv.org/abs/2407.00009)]. On a dense board most
boxes overlap.

**Tested.** 10 hard netlists (placement A), 2 seeds, cap 100 rounds.

| Scheme | Fully routed | Nets left in conflict | Rounds |
|---|---|---|---|
| One at a time (PathFinder) | 65 % | 0.55 | 53, each = up to 84 routes in sequence |
| All at once, hard | 0 % | 26.9 | 100 |
| All at once, each net moves with chance 0.5 | 5 % | 11.2 | 97 |
| All at once, soft footprints | 60 % | 0.9 | 58, each fully parallel |

Cost: routed length +3 %, vias +12 %. The averaging weight was tuned on 4 of these netlists.

**What would kill it.** A real GPU router may already batch well enough. Footprint memory is nets x cells unless
stored as paths. The last 1 or 2 nets still need a different tool (Idea 4).

**Cheapest next test.** Put the running average into a real batched router; count rounds and leftover nets.

**Confidence.** 55 % that it removes the need for net ordering and colouring on a GPU. 30 % that it is faster end to
end.

## Idea 3. Topology first at zero width, then inflate [P parts] [I combination]

**Published parts.** Rubber-band sketch: a route is the list of triangulation edges it crosses, geometry comes last
([SURF](https://bibtex.github.io/DAC-1991-DaiDS.html), [TopoR](https://en.wikipedia.org/wiki/TopoR)). Cut test for
one layer (links above). Wires as constraints on part positions in compaction (Maley). Force layout that keeps
topology ([ImPrEd](https://diglib.eg.org/handle/10.1111/v30i3pp1071-1080)).

**Idea.**
1. Start with zero track width and zero clearance. Then only crossings matter. Choose sides to minimise crossings.
   Put crossing nets on different layers. Add a via only where a two-layer split fails.
2. Grow width and clearance from 0 to 100 % in steps. After each step compute the slack of each cut: gap length
   minus the widths that must pass. Negative slack is the only kind of conflict.
3. Repair negative slack by the cheapest of: move parts (each cut is a distance rule between two pads; solve all in
   parallel as cloth simulators do), pass one route on the other side of a pad, change layer.
4. Pull all routes taut once, at the end.

**Why it could work.** Geometry is never searched. Once layers and via sites are fixed, each layer has an exact
polynomial test. So the real search space is (layer, via site, side), far smaller than grid cells. Part moves and
routes obey one set of rules, so they are solved together. Each failure names a cut.

**What would kill it.** Step 1 is crossing minimisation (hard; heuristics may give a poor start). Part moves flip
the triangulation. Many-pad nets, pours, big pads, 45-degree rules. Pointer-heavy data, poor fit for a GPU.

**Cheapest test.** Take 5 routed boards. Record each route's crossing list. Nudge parts by 0.5 to 2 mm. Predict
"still routable" from cut slack alone. Compare with a real reroute and rule check. Above 90 % agreement in
milliseconds makes it worth building.

**Confidence.** 45 % for 2-layer boards under 300 nets. 20 % for dense multi-layer boards.

## Idea 4. Reasons, not scores: store why a net failed [I] [T in part]

**Idea.** When negotiation stalls, extract a small reason and keep it.
- *Wall.* Flood from the stuck pad through free cells. The border is a wall of pads and other nets. Count its gaps
  against the nets that must cross it. Result: "this wall lacks N tracks". The placer must widen it or move a part
  across it. The router must move a named net to another layer.
- *Conflict set.* "Nets a, b, c cannot all use gap g on layer 1." Feed such clauses to a SAT solver that chooses
  layer, side and gap. The geometric router only checks, as in
  [SAT-based escape routing](https://dblp.org/rec/conf/iccad/BaylessHH16) [P] and conflict-based search in robot
  path planning [P: [MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266/21015)].

**Why it could work.** Prices forget. The router finds the same blockage again each round. The last 2 % of nets are
a puzzle, and exact solvers are good at puzzles of that size.

**Tested.** Only the negative half. Repair with no reasons (rip up a net in conflict and its rivals, replan in
random order, keep if no worse) left 4.4 nets in conflict after 5,500 routes. PathFinder left 0.7 after 700
(6 netlists, 2 seeds).

**What would kill it.** Reasons are large, or never apply twice.

**Cheapest test.** On stalled real boards, log the size of the smallest wall for each failed net. If most have
under 10 gaps, continue.

**Confidence.** 40 %.

## Idea 5. Count only the crossings that two layers cannot separate [I] [T]: negative

**Idea.** Crossings of straight net lines are a published placement objective
([Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf),
[NS-Place](https://arxiv.org/abs/2210.14259)) [P]. On two layers a crossing is free if the two nets can sit on
different layers. So count only "frustrated" crossings: those left on one layer after the best split of the nets
over two layers.

**Tested.** 3 netlists, 24 placements each of mixed quality, all routed. Rank correlation with router effort (and
with routed cost): length 0.75 (0.83); crossings 0.73 (0.76); frustrated crossings 0.68 (0.59); worst straight cut
0.65 (0.74); length + 3 x crossings 0.79 (0.86).

**Result.** Frustrated crossings predict worse than plain crossings. I drop the idea. By-product: cheap numbers
tell bad placements from good ones, but they cannot see the last step. The price moves of Idea 1 raised the fully
routed share from 66 % to 91 % while straight length rose 2 % and crossings fell only 6 %.

## Idea 6. A floor and a ceiling for routability, with no search [I]

**Idea.** Use a cheap necessary test (worst cut) and a cheap sufficient test: a rigid route style that needs no
search. A placement that passes the sufficient test is routable for certain. Styles: same-order links between
facing pad rows (river routing); layer 1 horizontal and layer 2 vertical with one via per bend, where the choice
between the two L shapes is a 2-SAT problem
[P: [single bend wiring](https://dblp.dagstuhl.de/rec/journals/jal/RaghavanCS86.html)]. The placer maximises the
number of nets that the style certifies. The general router gets only the rest.

**Why it could work.** The certified part costs no negotiation and cannot fail later.

**What would kill it.** Surface-mount pads block the rigid style near parts. The certified share may be too low.

**Cheapest test.** On real boards, fix all other nets and count the nets that an L or Z route completes. Under
50 % kills it.

**Confidence.** 30 %.

## Idea 7. Gibbs routing: every net as a probability over all its paths [P parts] [I use]

**Idea.** Give each net P(path) proportional to exp(-cost / T). The chance that the net uses a cell, and its soft
cost, come from two linear solves on one sparse matrix
[P: [randomised shortest paths](https://arxiv.org/abs/1806.03232)]. Use it for Idea 2 (footprints with no path
history) and for Idea 1 (the soft cost is smooth, and its slope with respect to a cell price is the footprint, so
slopes reach part positions for all parts at once). Low T gives shortest paths. High T gives current flow, which is
the slime-mould model [P: [Physarum flows](https://arxiv.org/abs/2009.01498)]. It needs no candidate list, unlike
[DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) [P].

**What would kill it.** At useful T the footprint smears over the whole box between the pads. Underflow at low T.

**Cheapest test.** In my bench, swap the running average for Gibbs footprints. It must reach the same success in
fewer rounds.

**Confidence.** 25 %.

## Looked at and set aside

- Message passing for disjoint paths [P: [Altarelli et al.](https://arxiv.org/abs/1503.00540)]: the authors report
  failure to converge on meshes, and a board is a mesh.
- Learned placers ([diffusion](https://arxiv.org/abs/2407.12282)) [P]: need data, give no reason for a failure.
  Could supply starts for Idea 1.
- Bundles: treat nets between the same two parts as one ribbon. Crossing counts already see most of it.

## My ranking for round 2

Idea 1 (tested, largest effect), Idea 2 (tested), Idea 3 (largest possible gain, largest cost), Idea 4, Idea 7,
Idea 6. Idea 5 is dead.

## Honest notes

- All [T] numbers come from one toy and small samples. Treat them as "worth a real test", not as proof.
- One early run of mine broke the memory rule (a bug gave Dijkstra negative weights; the run grew to about 22 GB
  before it ended). I fixed the bug and added a memory guard at 1.2 GB. Other members' timings from about that time may
  have suffered.
