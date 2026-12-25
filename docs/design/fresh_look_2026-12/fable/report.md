# PCB placement and routing: a fresh look

Date: 2026-12-25. Scope: a clean investigation, made without the repository, its notes or its memory.

This report keeps three things apart:

- **Published**: what other people wrote, with links (section 3).
- **Tested**: what I measured myself in small CPU experiments (section 4).
- **Idea**: what is only my proposal (section 5). Each idea says why it could work, what would most likely
  kill it, and the cheapest test.

Section 6 gives the few ideas that I would bet on, in order. Section 7 lists the files.

Where a statement in section 3 has no link, it comes from my background knowledge and I did not check it today.

## 1. Short answer

1. **Placement on a board with few layers is mostly about crossings, not about wire length.** In my test, the
   number of crossings between straight pin-to-pin lines predicted routing difficulty better than wire length
   did. When the crossings were known, wire length added nothing. A placer with a crossing term routed 54 % of
   its boards. The same placer without it routed 17 %, at the same wire length.
2. **"Many routes at once" fails if every net moves at once, and works again with a small amount of
   randomness.** When all nets in conflict rerouted together, only 57 to 63 % of the boards finished. When a
   random part of them moved, 100 % finished, in 2.5 to 3 times fewer parallel rounds than a batched sequential
   router. The best rule that I found lets a net move when its gain, times a random number, beats the nets that
   it conflicts with.
3. **A board is a topology plus a geometry, and only the topology is hard.** Published theory shows this for
   one layer. The practical form is a router whose state is the gaps between features, not cells. I did not
   build one, but one of my failed tests points to the same conclusion (section 4.4, part 4).
4. **Wires can be treated as taut strings and relaxed all at once.** My toy solver shortened grid routes by
   22 % with the clearances kept. When the parts moved in the same solver, the wires became 19 % shorter again.
   It is a finishing and compaction step, not a placer.
5. **Two of my ideas failed their first test.** A layer plan made from crossings did not help the cell router.
   Routing with small rules and then growing the rules never produced a legal board. Both are reported in full.

## 2. The problem from first principles

### 2.1 What a finished board is made of

A routed board is two different things in one:

- **Topology.** For each net: which gaps between pads it passes through, in which order it lies among the other
  tracks in each gap, on which layer each piece runs, and where it changes layer. These are discrete choices.
- **Geometry.** The exact coordinates of each track. These are continuous.

A grid router decides both at the same time, cell by cell. That is simple, but it hides a strong fact from the
theory (section 3.4): **with the topology fixed, one layer can be checked and drawn in polynomial time.** The
check is a cut condition: for each straight cut between two features, the tracks that must pass need less width
than the cut has. All the hard search is in the topology and in the layer changes.

### 2.2 What the rules are

Width and clearance rules look like geometry, but they act as **capacities**. A gap of length `g` between two
pads carries `floor((g - clearance) / (width + clearance))` tracks, and no more (`g` is the free width between
the pad edges). A keep-out is a gap with capacity zero. A net class with a larger width uses more of the capacity. So the rules
can be compiled once into numbers on gaps. A rule change does not change the search space, only the numbers.

### 2.3 Two different scarce resources

- **Room**: the capacity of gaps. Conflicts about room are solved when tracks move sideways.
- **Crossings**: two nets on the same layer cannot cross. A crossing conflict is solved only by a different
  path around a pad, or by a layer change. A via costs room on every layer that it passes through.

Chips have many layers with fixed directions, so chip routers think mostly about room (congestion). A board
has 2 to 8 layers, large vias and pads that block all layers. On a board, crossings are the scarcer resource.
My experiment 2 agrees with this.

### 2.4 Where placement and routing meet

A part position does two things. It sets the sizes of the gaps (the supply of room). It sets where the nets
must go (the demand for room, and the crossings). So placement and routing meet at the gaps and the crossings.
Wire length is only an indirect sign of both.

### 2.5 The usual framings that I question

| Usual framing | Other view |
| --- | --- |
| Routing is path search on a grid. | Routing is a choice of topology; geometry follows. The solution has about 10^3 to 10^4 numbers. A 0.1 mm grid on a 100 mm board has 10^6 cells for each layer. |
| Place first, route after. | On a board there are 10^1 to 10^3 parts. Routing inside the placement loop is affordable, and parts can move while the routes stay attached. |
| One net at a time. | "At once" has four meanings: parallel moves, fractional flows, a joint physical relaxation, joint generation by a model. They behave very differently (experiment 1). |
| Rules are checked on geometry. | Rules are capacities of gaps. They can be exact before any geometry exists. |
| Wire length is the placement goal. | Crossings and gap capacity are the goal. Wire length follows. |

## 3. What is published

### 3.1 Placement

- **Analytical placement on a GPU.** The parts are charges that repel each other, the nets are springs, and a
  gradient method balances them. [DREAMPlace](https://github.com/limbo018/DREAMPlace) is the usual open code.
- **Cypress (2025)** applies this to boards. Its objective has an orientation-aware wire length, a density
  term and a **net crossing** term. It reports 1 to 5.9 times higher routability on its own open benchmark, and
  it won the best paper award at ISPD 2025.
  [Cypress paper](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf),
  [Cypress code](https://github.com/NVlabs/Cypress),
  [award note](https://zhang.ece.cornell.edu/news/cypress_ispd_bpa.html).
- **NS-Place (2022)** makes routability a matter of keeping nets apart in the plane, then makes the placement
  legal with a mixed-integer program. [NS-Place on arXiv](https://arxiv.org/abs/2210.14259).
- **Crossings as a proxy.** A patent on board design names crossings as a common routability proxy and warns
  that the crossing map changes much when vias and layers are assigned.
  [US 12223248](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12223248).
- **Routing inside the placement loop.** Nag and Rutenbar did it for FPGAs in 1998: an annealing placer that
  runs fast, complete routing for each move, with up to 33 % better wirability.
  [Nag and Rutenbar record](https://dblp.uni-trier.de/rec/journals/tcad/NagR98.html). Newer chip placers use a
  learned or geometric model of the router to get gradients:
  [RoutePlacer](https://arxiv.org/abs/2406.02651), [GRADPlace](https://arxiv.org/pdf/2611.27287).
- **Reinforcement learning for chip macros.** The results are disputed. See the
  [assessment by Cheng and others](https://arxiv.org/pdf/2302.11014v3), the critique
  ["The False Dawn"](https://arxiv.org/pdf/2306.09633v1) and the reply
  ["That Chip Has Sailed"](https://arxiv.org/html/2411.10053v1). For a small team I read this as: a tuned
  annealer is a hard baseline to beat.
- **Diffusion models for chip placement** place a new circuit with no training on that circuit, after training
  on synthetic data. [Chip Placement with Diffusion Models](https://arxiv.org/abs/2407.12282).
- **Commercial board tools.** Quilter says that it makes many fully placed and routed candidates in parallel
  and scores them with physics checks. This is marketing text, with no method detail.
  [Quilter technology page](https://quilter.ai/technology).

### 3.2 Routing many nets

- **One net at a time, with rip-up.** Freerouting searches with A* through free-space rooms that it makes on
  demand, with exact shapes and no grid. The cost to rip up a track grows with the pass number.
  [Blog that reads the Freerouting source](https://tinycomputers.io/posts/the-mathematics-of-pcb-trace-routing.html).
  KiCad's interactive router pushes and shoves tracks and vias one at a time.
  [KiCad shove source](https://docs.kicad.org/doxygen/pns__shove_8h_source.html).
- **Negotiated congestion (PathFinder).** All nets are routed and may overlap. Each shared resource gets a
  price from its present use and its history. Nets reroute until no resource is shared.
  [PathFinder lecture copy](https://www.esa.informatik.tu-darmstadt.de/archive/twiki/pub/Lectures/AlgorithmenImChipEntwurfDe/router-pathfinder.pdf).
- **Flows with prices and rounding.** BonnRoute solves global routing as a resource sharing problem, gets a
  fractional solution that is provably near the optimum, then rounds it at random.
  [BonnTools overview](https://www.or.uni-bonn.de/research/bonntools.pdf).
- **GPU global routers for chips.** [FastGR](https://www.cse.cuhk.edu.hk/~byu/papers/J86-TCAD2023-FastGR.pdf)
  and [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf) route batches of nets that cannot disturb
  each other. [GANGR](https://arxiv.org/pdf/2511.17665) reports that making these batches costs up to 17.2 % of
  the run time and that the conflict test is too careful.
  [DGR](https://dblp.uni-trier.de/rec/conf/dac/0159LAYHRR24.html) relaxes the discrete choice of each net into
  probabilities over candidate trees and optimises all nets together by gradient descent. HeLEM-GR uses a
  "linearized exponential multiplier" price update (I saw only the
  [title record](https://api.openalex.org/works/doi:10.1145%2F3676536.3676650)).
- **Parallel FPGA routers.** Most route nets in regions that do not overlap.
  [Open parallel router for commercial FPGAs](https://arxiv.org/abs/2407.00009). A deterministic variant runs
  rounds, and each round is an independent set of nets that did not touch the same resource.
  [Deterministic parallel routing](https://infoscience.epfl.ch/record/266882/files/Moctar18%20Deterministic%20parallel%20routing%20for%20FPGAs%20based%20on%20Galois%20parallel%20execution%20model.pdf).
  An auction-based FPGA router also exists.
  [QUARK](https://link.springer.com/content/pdf/10.1007%2F978-3-540-45234-8_14.pdf).
- **GPU routers for boards.** [OrthoRoute](https://github.com/bbenchoff/OrthoRoute) runs PathFinder on a
  Manhattan lattice on a GPU. Its author says it is for very large, regular backplanes, not for general boards.

### 3.3 Topology-first routing

- **SURF (1990s)** keeps each layer as a "rubber-band sketch": each wire is a taut band over a triangulation
  of the features. Routability is checked by cuts: the flow of a cut is the width that its wires need, the
  capacity is its length. [Cut-based routability check](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf),
  [layer assignment for the rubber-band router](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-93-04.pdf).
- **TopoR** is a commercial topological router: any angle, arcs, no preferred direction. When a part or a via
  moves, it recomputes wire shapes with the clearances kept. It optimises several variants at once and drops
  the worst. [TopoR on Wikipedia](https://en.wikipedia.org/wiki/TopoR).
- **Open work.** The old gEDA PCB "toporouter" follows Dayan's thesis (same Wikipedia page). A recent KiCad 10
  plugin named GridLess builds a planar topology first.
  [GridLess forum post](https://forum.kicad.info/t/gridless-a-gridless-topor-style-autorouter-for-kicad-10/72497).
  The tscircuit autorouter divides the board into mesh cells with capacities and routes through them.
  [tscircuit autorouter wiki](https://github.com/tscircuit/tscircuit-autorouter/wiki).
- **Substrate routing** for chip packages uses the same topological view.
  [Topology for Substrate Routing](https://arxiv.org/pdf/2105.07892).

### 3.4 Exact methods and theory

- **One layer, topology given: polynomial.** Leiserson and Maley test routability of a planar layout through
  cuts, in O(n^2 log n). Maley showed that only the shortest cuts and wires need a check, and used the same
  inequalities to compact a layout with its wires in place.
  [Leiserson and Maley record](https://researchr.org/publication/LeisersonM85),
  [summary in the SURF report](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf).
- **Disjoint paths with given homotopy in a planar graph: polynomial.**
  [Schrijver 1991](https://doi.org/10.1007/BF02574704).
- **Thick paths in the plane.** The shortest non-crossing paths with a width are fast to compute "once the
  threadings among the holes are specified". Without them the cost grows as a factorial of the number of holes.
  [Mitchell and Polishchuk](https://researchconnect.stonybrook.edu/en/publications/thick-non-crossing-paths-and-minimum-cost-flows-in-polygonal-doma/).
  This is the same message: the topology is the hard part.
- **Vias.** With the track geometry fixed, the 2-layer assignment that minimises vias is a maximum cut on a
  planar graph, which is polynomial. If the topology is free, the problem is NP-hard.
  [Via minimisation by planar max-cut](https://kups.ub.uni-koeln.de/55018/1/zaik2011-630.pdf).
- **SAT.** Escape routing from dense packages has been solved exactly with SAT at industrial sizes.
  [Bayless, Hoos and Hu record](https://dblp.org/rec/conf/iccad/BaylessHH16),
  [SAT for ordered escape](https://scholars.hkbu.edu.hk/en/publications/on-using-sat-to-ordered-escape-problems/).

### 3.5 Learning methods for board routing

- **PCBWorld (2026)** is a KiCad-based benchmark with 679 real boards. Its abstract says that learning-based
  methods "still lag behind rule-based routers". [PCBWorld](https://arxiv.org/abs/2607.05915).
- **PCBRouteAgent (2026)**: a language model plans the order, corridors and layer changes; KiCad's own router
  executes. It passes 95 to 100 % of three test sets and 40 % of the hardest.
  [PCBRouteAgent](https://arxiv.org/abs/2611.08175).
- **RouteDiff (2026)**: a diffusion model draws one net at a time as an image; a later step turns the image
  into tracks. Its abstract compares with other learned methods only, not with a classical router.
  [RouteDiff](https://neurips.cc/virtual/2026/161614).
- **DeepPCB** is a commercial reinforcement learning router.
  [Altium article on DeepPCB](https://resources.altium.com/p/ai-pcb-routing-without-epic-fails-inside-deeppcb).

My reading: learned routers do not yet beat classical search on real boards. Where they help, they give a plan
(order, corridor, layer) to a classical engine.

### 3.6 Other fields with the same problem

- **Robots on a grid (multi-agent path finding).** Many agents, no collisions. The methods that scale start
  from paths that collide, then replan a small group of agents again and again
  ([MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266); the site blocked my reader, so I
  did not open this page today), or search over priority orders
  ([priority-based search](https://arxiv.org/abs/1812.06356)), or search configurations lazily
  ([LaCAM](https://arxiv.org/pdf/2305.03632)). This is the same move that routers made from "legal but
  incomplete" to "complete but not yet legal". The same methods were carried to pipe routing.
  [From multi-agent path finding to pipe routing](https://arxiv.org/pdf/1905.08412).
- **Game theory.** Nets that share priced cells play a congestion game. One player at a time always reaches
  an equilibrium. Players that all move together can cycle for ever.
  [Simultaneous best response in potential games](https://arxiv.org/html/2505.10378v1),
  [limit cycles and chaos with multiplicative weights](https://arxiv.org/pdf/1703.01138v1).
- **Auctions.** Bertsekas' auction algorithm lets all bidders bid in parallel and still converges, because a
  price rises by the bidder's regret. [Auction algorithm survey](https://www.mit.edu/~dimitrib/Auction_Survey.pdf).
- **Graph drawing.** The best practical way to draw a graph with few crossings is "planarisation": insert one
  edge at a time through the faces of the drawing, by a shortest path in which a crossing costs 1.
  [Inserting an edge into a planar graph](https://www.ac.tuwien.ac.at/files/pub/Gutwenger01.pdf). Planarity can
  be tested in linear time when each node has a fixed order of its edges, which is exactly a part with a fixed
  pin order. [Planarity with embedding constraints](https://jgaa.info/index.php/jgaa/article/download/paper160/2805).
  PrEd and ImPrEd are force-directed layouts that never let a node cross an edge, so the topology is kept.
  [ImPrEd](https://diglib.eg.org/items/e23fd89f-be51-4223-906a-cf0a7e2c3b85).
- **Slime mould flows.** A network of pipes that grow where flow is high finds shortest paths, and a version
  for many commodities builds shared networks. [Physarum multi-commodity flow](https://arxiv.org/abs/2009.01498).
- **Game physics.** Position-based dynamics solves thousands of distance and contact constraints in parallel.
  [XPBD paper](https://matthias-research.github.io/pages/publications/XPBD.pdf). An older patent moves track
  nodes by forces to smooth tracks and repair rule errors.
  [US 6862727](https://patents.google.com/patent/US6862727). KiCad developers discussed a shove of whole parts
  with a rigid-body engine. [KiCad mailing list](https://lists.launchpad.net/kicad-developers/msg34732.html).
- **Packing.** The Lubachevsky-Stillinger method grows hard particles until they jam.
  [Lubachevsky-Stillinger algorithm](https://en.wikipedia.org/wiki/Lubachevsky%E2%80%93Stillinger_algorithm).

### 3.7 What the literature does not settle

- No public comparison shows a topological router against a GPU grid router on the same real boards.
- Parallel routers avoid conflicts with batches. I found no router paper that lets nets in conflict move
  together under a random rule, although game theory says that this should work.
- Cypress shows that a crossing term helps. I found no study of how much of routability the crossings explain
  alone.

## 4. What I tested

### 4.1 Set-up and limits

All tests are toys. They run on a CPU, one thread for each run, at most 4 runs at once.

- Router: my own small grid router (`gridrouter.py`). Cells have capacity 1. Moves are in 4 directions. A via
  costs 3 steps. Sequential negotiated congestion is the reference.
- Nets have 2 pins. Pins are surface pads on layer 0.
- No real boards, no multi-pin nets, no pours, no differential pairs, no 45 degree style.
- The sizes are small: 40 x 40 cells, 2 layers, 70 to 110 nets.

So each result shows a mechanism. It does not show a size of gain on real boards.

### 4.2 Experiment 1: what happens when many nets move at once

Question: a GPU can search for all nets in one dispatch. Can all nets also *move* in the same round?

Method: 30 random instances for each density, on 40 x 40 x 2. Settings were tuned on 12 other instances.
"Depth" is the number of parallel rounds. For the sequential router, depth is the number of batches when nets
with separate bounding boxes share a batch, which is the usual way to run it on a GPU. "Searches" is the number
of single-net searches. Budget: 150 sweeps for sequential, 1200 rounds for the others.

| Rule | 70 nets: solved, depth, searches | 90 nets | 100 nets | 110 nets |
| --- | --- | --- | --- | --- |
| Sequential (reference) | 100 %, 52, 229 | 100 %, 90, 354 | 90 %, 149, 459 | 87 %, 310, 704 |
| All nets move | 100 %, 138, 9625 | 63 %, 352, 31680 | not run | not run |
| All nets in conflict move | 100 %, 104, 1586 | 57 %, 219, 3035 | not run | not run |
| Nets in conflict move with probability 0.75 | 100 %, 22, 538 | 100 %, 31, 860 | 83 %, 49, 1111 | 53 %, 60, 1380 |
| ... with probability 0.5 | 100 %, 24, 396 | 100 %, 35, 630 | 100 %, 52, 768 | 93 %, 113, 1196 |
| ... with probability 0.25 | 100 %, 28, 274 | 100 %, 48, 428 | 100 %, 102, 619 | 87 %, 269, 1021 |
| Random rank, the local winner moves | 100 %, 24, 326 | 100 %, 42, 514 | 100 %, 66, 656 | 90 %, 173, 1191 |
| Fractional loads (each net keeps an average of its paths) | 100 %, 25, 1250 | 100 %, 36, 2300 | 100 %, 58, 3688 | 97 %, 195, 13358 |

Second part (`exp1_gain.py`): every net in conflict computes its best new route each round. Then a rule picks
who takes it. "Gain" is the old cost minus the new cost at the present prices.

| Rule (who moves) | 90 nets: solved, depth | 100 nets | 110 nets | Wire length and vias at 110 |
| --- | --- | --- | --- | --- |
| Probability 0.5 | 100 %, 35 | 100 %, 52 | 93 %, 113 | 1771, 170 |
| Random rank, local winner | 100 %, 42 | 100 %, 66 | 90 %, 173 | 1821, 190 |
| Largest gain, local winner | 100 %, 30 | 97 %, 61 | 70 %, 71 | 1674, 148 |
| **Gain times a random number, local winner** | 100 %, 34 | 100 %, 50 | **100 %**, 130 | 1773, 168 |
| Smallest gain, local winner (control) | 3 % in 300 rounds | not run | not run | not run |

Fairness check: with 600 sweeps and its best setting, the sequential router also solves 100 % at 100 and 110
nets (93 % at 110 nets with its two other settings). At 110 nets it then needs a depth of 370 and 834 searches.
The "gain times random" rule needs a depth of 130 and 2504 searches. So the parallel rules do not solve more
boards than a patient sequential router. They solve the same boards in fewer rounds.

What this shows:

- Moving all nets at once is not a slower form of the same method. It fails. Two nets that share a cell both
  leave, meet again, and both return.
- A little randomness repairs it fully. The parallel rules then need 2.5 to 3 times fewer rounds than the
  batched sequential router and 1.7 to 3.5 times more searches. On a GPU the rounds are the cost.
- Who moves matters a great deal. The wrong rule (smallest gain) almost never finishes. The pure best rule
  (largest gain) gives the shortest wires but cycles on dense boards, because it has no randomness. Gain times
  a random number kept both properties.
- Fractional loads also work, as the flow theory says, but cost 4 to 10 times more searches.

What it does not show: behaviour with multi-pin nets, real pad shapes, or more than 110 nets.

### 4.3 Experiment 2: which cheap number predicts routability of a placement

Question: before routing, which number tells whether a placement will route on 2 layers?

Method: 4 netlists, each with 40 parts (2, 4 and 8 pins) and 76 nets on 40 x 40 x 2. For each netlist, 72
legal placements of very different quality from an annealer (300 to 40 000 moves; one third of them with a
crossing term). Each placement was routed by the same sequential router. "Difficulty" is the number of sweeps,
or 60 plus the cells still shared when the router fails. Only 47 of the 288 placements routed, so the boards
are near the limit.

Rank correlation with difficulty (1.0 is a perfect predictor), for the 4 netlists:

| Number computed from the placement | All placements | Only long annealing runs |
| --- | --- | --- |
| Wire length (pin to pin) | 0.71, 0.74, 0.70, 0.65 | 0.58, 0.55, 0.62, 0.63 |
| **Crossings of straight pin-to-pin lines** | 0.85, 0.91, 0.86, 0.82 | 0.81, 0.85, 0.82, 0.86 |
| Bounding-box demand map, worst 5 % of cells | 0.68, 0.75, 0.75, 0.71 | 0.81, 0.79, 0.84, 0.84 |
| Shared cells when each net takes its own shortest route | 0.63, 0.70, 0.58, 0.44 | 0.39, 0.49, 0.41, 0.42 |
| Shared cells after 3 real router sweeps | 0.84, 0.92, 0.88, 0.78 | 0.81, 0.92, 0.87, 0.85 |

More results from the same data:

- A rank regression of difficulty on wire length and crossings gave weights of -0.20 to +0.05 for wire length
  and +0.79 to +1.08 for crossings. When the crossings are known, wire length adds nothing. The two numbers are
  strongly related (rank correlation 0.76 to 0.87), so read the exact weights with care.
- Among the long annealing runs, placements made **with** the crossing term routed in 26 of 48 cases (54 %).
  Placements made **without** it routed in 16 of 96 cases (17 %). The mean wire length was the same (1395 and
  1392). The mean crossings were 342 and 484.

What this shows: over all placements the crossing count is the best cheap predictor, as good as 3 real router
sweeps. Among good placements only, the bounding-box demand map does equally well. Wire length is the weakest
of the three, and routes without prices are worse still. This agrees with the published crossing term of
Cypress, and goes one step further: on these 2-layer toys the crossings carry almost all of the signal that
wire length has.

What it does not show: boards with 4 or more layers, where the patent in section 3.1 warns that the crossing map
loses meaning; multi-pin nets; fixed connectors.

### 4.4 Experiment 3: all wires as taut strings, with the parts in the same solver

Question: after a router has fixed the topology, can one solver move every wire, and also the parts, with the
rules kept and no change of topology?

Method (`exp3_relax.py`): one layer, continuous coordinates. Track width 0.4, clearance 0.4, round pads of
radius 0.3, in units of the router pitch. Each wire is a chain of nodes 0.25 apart. Each round pulls each node
toward the middle of its neighbours (tension) and then pushes apart all pairs that are too close. A step limit
stops a node from a jump across another wire. Parts are rigid; the tension of their wires pulls them and
contacts push them. An exact check at the end measures every segment against every other net's segments and
pads. The node spacing limits the accuracy to about 1 %.

1. **Wires only** (10 boards that route on one layer after a tight placement): the length fell by 22.5 %
   against the grid routes. No crossings. Smallest wire-to-wire distance 0.787 (rule 0.80), wire-to-pad 0.886
   (rule 0.90), which is inside the error of the node spacing.
2. **Parts also move** (same 10 boards): the length fell by a further 19.1 %. No crossings. Worst wire-to-pad
   distance 0.864, on one board: a wire was left pressed between two parts. A last phase in which parts move
   only when wires push them repaired most of these cases, not all.
3. **It does not replace a placer.** On 4 boards I compared a loose placement followed by this relaxation with
   a tight annealed placement followed by wire relaxation only. The mean lengths were 144 and 101. The
   relaxation keeps the topology, so it finds only the nearest local optimum.
4. **Grow the rules: failed.** On boards that the grid router could not finish at the true pitch, I routed at
   half pitch (tracks 0.5 apart, which breaks the rules but shares no cell) and then grew the clearances from
   55 % to 100 %. Result: 0 of 8 boards became legal, with fixed or with movable parts. On 5 boards the wires
   stayed about 0.5 apart. I examined 4 of them (`exp3e_why.py`): every tight spot was between two pads with
   room for one track, where the half-pitch router had put two. Each board had such a spot between two pins of
   the same part, and no motion of parts can repair that. On the other 3 boards a node was pushed through
   another wire, so the topology broke.

Speed: 3 to 12 s for a board with 700 to 1000 nodes and 400 to 1600 rounds, in plain numpy on one thread.

What this shows: the mechanism works where there is room, and it keeps the topology when it is not under high
pressure. Part 4 shows two limits. A route made without the true gap capacities can have a topology that can
never be legal. A solver that tests only nodes loses the topology under pressure.

### 4.5 Experiment 4: decide the crossings first

Question: does a global layer plan made from crossings help the cell router?

Method (`exp4_crossplan.py`): draw each net as a straight line. Choose the nets for layer 1 so that few
crossing pairs share a layer (a small max-cut problem, solved by local search). Give each net its planned layer
as a soft preference (the other layer costs 1.3 or 2 times more). Route with the sequential router.

| Plan | 90 nets: solved, sweeps, cost | 100 nets | 110 nets |
| --- | --- | --- | --- |
| No plan | 100 %, 10, 1697 | 100 %, 22, 1976 | 90 %, 31, 2230 |
| Crossing plan, soft (1.3) | 100 %, 9 to 10, 1674 to 1689 | 97 to 100 %, 20, 1987 to 1990 | 77 to 83 %, 40 to 45, 2230 to 2268 |
| Crossing plan, strong (2.0) | 100 %, 10, 1731 to 1740 | 90 to 93 %, 27 to 29, 2001 to 2072 | 67 to 77 %, 35 to 65, 2293 to 2358 |
| Random plan, soft | 100 %, 10, 1722 | 93 %, 20, 2000 | 87 %, 44, 2287 |

What this shows: this cheap form of the idea does not help, and it hurts on dense boards. The cell router
already finds layer choices at least as good. A crossing count is a strong *measure* of a placement
(experiment 2) but a straight-line crossing plan is a poor *instruction* to a router.

## 5. Ideas of my own

Each idea has a status: **tested** (see section 4) or **not tested**.

### Idea A: parallel moves ranked by gain times a random number (tested, experiment 1)

Each round, every net in conflict searches for its best new route in one GPU dispatch. A net takes the new
route only if its gain, times a random number, is larger than that of every net that it shares a cell with.
The other nets keep their routes for this round. Prices then update as usual.

- **Why it could work.** It is the parallel form of "the net that can leave most cheaply leaves", which is the
  logic of an auction. The random factor breaks the cycles that game theory predicts for moves made together.
  It needs no batches made from bounding boxes, so the number of rounds does not grow with crowded areas.
- **What would kill it.** Multi-pin nets and wide nets make the conflict graph dense, so few nets move in
  each round. On a real GPU router the cost of the conflict graph could exceed the gain. An existing router
  may already do this in another form.
- **Cheapest test.** In any GPU router that reroutes in batches: search for all nets in conflict in one
  dispatch, apply the rule, count rounds and wall time to a legal result on 10 real boards. One day of work.
- **Novelty.** Parallel routers with independent sets and auction routers are published (section 3.2). I did
  not find this exact rule. Treat it as a variation, not a discovery.

### Idea B: crossings as the placement objective, with wire length as a tie-break (tested, experiment 2)

Score a placement by the crossings of its pin-to-pin lines first. Use wire length only between placements
with equal crossings. For the last few candidates, run 3 real router sweeps and take the lowest count of shared
cells.

- **Why it could work.** Experiment 2: the crossing count explains difficulty, and wire length adds nothing
  on top. Cypress publishes a crossing term with good results on real boards.
- **What would kill it.** With 4 or more layers the crossings are cheap, and room matters more. Multi-pin
  nets and power nets do not have one line; the choice of tree changes the count. Fixed connectors and
  decoupling rules can leave little freedom.
- **Cheapest test.** On 20 open boards, compare three placements of the same parts: the human one, one from
  wire length only, one from crossings first. Route all with the same router. Count unrouted nets and vias.
- **Novelty.** The term is published. My part is the claim that it should lead, not assist, on boards with 2
  layers, and the evidence from the toy.

### Idea C: the gaps between features as the state of the router (not tested)

Build a triangulation of all pads, vias and board corners for each layer. Each edge is a gap with an exact
capacity from the rules. A route is a sequence of gaps, with its position among the other wires in each gap.
Negotiate with prices on gaps, not on cells, with the rule of idea A. Draw the geometry last, with the string
relaxation of idea D.

- **Why it could work.** The theory says that this state holds all of the hard part (section 3.4). The state is
  about 100 times smaller: a board with 2000 pads has about 6000 gaps for each layer, against 10^6 cells. The
  rules are exact by construction, and a rule change only changes numbers. A failure names a gap ("5 tracks
  needed between U3 and J2, room for 4"), which a person and a placer can both use. Part 4 of experiment 3
  shows what goes wrong without true capacities.
- **What would kill it.** The work. TopoR and SURF took years. The exact test needs every shortest cut
  between two features that see each other, not only the edges of one triangulation, so a simple version is
  only nearly exact. A via changes the triangulation of every layer during the search. Large pads and polygons need more than a point model. The order of wires in a gap must be
  kept consistent, which makes the search graph larger than the gap graph. Irregular data is a poor fit for a
  GPU; but with a state this small, a GPU may not be needed.
- **Cheapest test.** One layer, round pads, no vias. Route 100 random boards on the gap graph and on a fine
  grid. Compare which boards each one finishes, the time, and whether every gap-graph result is legal after
  the geometry step. Two to three weeks.
- **Novelty.** The model is published. Prices on gaps with parallel ranked moves, and the link to placement
  in idea E, are my additions.

### Idea D: all wires as taut strings, with parts in the same solver (tested, experiment 3)

After a router has found a legal result, relax every wire at once under tension and clearance. Let the parts
move as rigid bodies in the same solver. A via is a small disc that exists on all its layers and joins two
strings. A differential pair is two strings with a spring between them.

- **Why it could work.** Experiment 3: 22 % shorter than grid routes, then 19 % shorter again with moving
  parts, with the rules kept. Each round is a set of local operations on nodes, which is ideal for a GPU. It
  gives any-angle geometry from any grid router, and it compacts a board with its routes in place.
- **What would kill it.** Designers may want 45 degree tracks; a snap step after the relaxation could bring
  the errors back. Under pressure, a solver that tests only nodes loses the topology (experiment 3, part 4), so
  it needs a continuous collision test on segments. Real boards have fixed connectors, so the parts may have
  little freedom. It is local: it does not find a better topology.
- **Cheapest test.** Export a routed 2-layer board from any router. Run the wires-only relaxation. Check the
  result with a real design rule checker. Count the errors and the change in length. About one week with vias.
- **Novelty.** Force-based track adjustment is patented (section 3.6), and TopoR recomputes wires when
  parts move. Parts and all wires in one position-based solver is, as far as I found, only a feature request.

### Idea E: router prices as forces on the parts (not tested)

The price of a gap says how much the router wants more room there. Treat the price as a pressure that pushes
the two features of the gap apart. Treat each routed wire as a tension that pulls its two parts together, along
the direction in which the wire leaves the pin. Move the parts a small step, keep the topology, repeat.

- **Why it could work.** It is the exact gradient: the change of the routed cost for a small part move is the
  wire tension at the pins plus price times the change of capacity. No approximation by bounding boxes is
  needed. It is the chip method of "inflate cells where the router is congested", but with a direction.
- **What would kill it.** The step is local, as in experiment 3. Prices from a negotiation are noisy and
  depend on the history. On a grid router the prices sit on cells, and the mapping to a force on a part is
  not exact.
- **Cheapest test.** In the toy of experiment 2: after a failed route, move each part by a small step along
  the gradient of the price map over its outline, route again, repeat 10 times. Count how many failed
  placements become routable, against the same number of random small moves.

### Idea F: exact repair of small windows (not tested)

When the negotiation stalls on the last few nets, cut out a small window around the conflict. Fix the entry
points of all tracks on the window border. Solve the window exactly with a SAT or integer solver, including
"no solution exists".

- **Why it could work.** Modern solvers handle windows of some thousand cells and tens of nets. Stalls are
  local in most cases. A proof that no solution exists stops wasted rounds and tells the placer where to act.
  Robot path planning made the same move with large neighbourhood search (section 3.6).
- **What would kill it.** The stall may need a change far away. Fixed entry points can make a solvable
  window unsolvable. The window may need to be too large for the solver.
- **Cheapest test.** Take 50 stalled toy instances from experiment 1 at 120 nets. Give the smallest window
  that holds each conflict to a SAT solver. Count how many are solved, how many are proved impossible, and
  the time.

### Idea G: a lower bound on crossings from the pin order (not tested)

Each part has a fixed order of pins around its outline. Planarity with such fixed orders can be tested in
linear time (section 3.6). So, before any placement, compute how many nets must be removed to make the netlist
planar with these pin orders. That number is a lower bound on the layer changes that any placement needs.

- **Why it could work.** It tells early whether a design can be routed on 2 layers at all. It gives the
  placer a target: a placement whose crossing count is near the bound cannot be improved by more search.
- **What would kill it.** Power nets and nets with many pins make most netlists far from planar, so the
  bound may be loose and useless. The largest planar subgraph is NP-hard; only heuristics give the number.
- **Cheapest test.** For 20 open boards, compute the bound without the power nets and compare it with the
  via count of the human layout.

### Idea H: decide the crossings first (tested in a cheap form, failed, experiment 4)

The full idea is larger than what I tested: insert nets into a planar sketch one at a time, where a crossing
has a price that stands for a via pair, as graph drawing does; then solve the layer assignment as a cut problem.

- **Why it could still work.** The test used straight lines and gave only a soft layer wish. It did not say
  where to cross. The full form chooses the crossing places.
- **What would kill it.** Experiment 4 already shows that the cell router finds layer choices at least as good
  as a simple plan. The burden of proof is on the idea.
- **Cheapest test.** The same as experiment 4, but the plan gives a via region for each crossing.

### Idea I: route with small rules, then grow the rules (tested, failed, experiment 3 part 4)

- **Why it could still work.** Only if the first route respects the true gap capacities. Then it is idea C
  with idea D, and the growth step adds nothing.
- **Verdict.** Dead in the form that I tested. I keep it here so that nobody tries it again without capacities.

### Idea J: the layer as a continuous coordinate (not tested, speculative)

Give each wire node a height between 0 and the number of layers. Two wires may cross in plan view if their
heights differ by one layer. Relax all wires in 3 dimensions, then round the heights; a via appears where the
height changes.

- **Why it could work.** In 3 dimensions wires can pass each other, so a continuous solver can change the
  topology, which idea D cannot.
- **What would kill it.** The rounding step: a wire with a slow change of height becomes many vias or none.
  Pads on one layer and through-hole pads need special terms. Many local optima.
- **Cheapest test.** 20 two-pin nets with forced crossings, 2 layers. Count the vias against the grid router.

## 6. The ideas that I would bet on, in order

1. **Crossings first in placement (idea B).** The evidence is the strongest: my test and a published best
   paper agree. The cost is a few lines in a placer's cost function. The risk is that the effect is smaller on
   boards with 4 or more layers.
2. **Parallel moves ranked by gain times a random number (idea A).** It speaks directly to "many routes at
   once". The toy result is clear: moves made together fail; random ranked moves solve the same boards as a
   sequential router in 2.5 to 3 times fewer rounds. It is one day of work to try in a real GPU router.
3. **All wires as taut strings, with parts in the solver (idea D).** It works in the toy, it gives
   any-angle geometry and compaction, and it fits a GPU. It needs a segment collision test before it can be
   trusted. It is a finishing step, so its value does not depend on the other bets.
4. **The gaps as the state of the router (idea C), with prices as forces on parts (idea E).** This is the
   largest change and has the highest ceiling: exact rules, a state 100 times smaller, failures that name a
   gap, and a clean link between placement and routing. I have no test of my own, and the build is long. I
   would start with the one-layer test before any larger step.
5. **Exact repair of small windows (idea F).** Low novelty, likely useful for the last few nets, and it adds
   the one thing that a negotiation cannot give: a proof that a region has no solution.

I would not spend more time on idea I (grow the rules) or on the cheap form of idea H (crossing plan as a
hint). Both failed a fair first test.

## 7. Files

All files are in this folder. The data file `exp2_rows.npy` is not kept.

| File | Content |
| --- | --- |
| `report.md` | This report. |
| `gridrouter.py` | The small grid router (A* search, sequential negotiated congestion). |
| `exp1_parallel.py`, `exp1_eval.py` | Experiment 1: rules for parallel moves. Logs: `exp1_tune.log`, `exp1_eval.log`. |
| `exp1_gain.py` | Experiment 1, second part: who moves. Logs: `exp1_gain.log`, `exp1_gain_mix.log`, `exp1_gs_budget.log`. |
| `exp2_proxy.py` | Experiment 2: predictors of routability. Log: `exp2.log`. Data: `exp2_rows.npy`. |
| `exp3_relax.py` | Experiment 3: the string solver. |
| `exp3b.py`, `exp3c.py`, `exp3d.py`, `exp3e.py` | Experiment 3: loose start, comparison of flows, tight start, grow the rules. Logs: `exp3b.log`, `exp3c.log`, `exp3d.log`, `exp3e.log`, `exp3e_loose.log`. |
| `exp3e_why.py` | Experiment 3: where the grown boards stay illegal. Log: `exp3e_why.log`. |
| `exp4_crossplan.py` | Experiment 4: crossing plan as a hint. Log: `exp4.log`. |
| `smoke.py` | First check of the router. |

To run one again: `NUMBA_NUM_THREADS=1 python exp1_eval.py` (and the same for the other files) in that folder.
