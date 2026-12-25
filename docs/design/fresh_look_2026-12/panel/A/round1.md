# Panel member A, round 1

## The view I argue for

On a board with few layers, **area is not the scarce thing. Crossings are.** Two nets that must cross need a second
layer at that spot, and a via that is about three track pitches wide on every layer. Almost every "many nets at
once" method (negotiated congestion, flow relaxations, differentiable global routing) puts a price on *cells*. A
cell price cannot say "you two nets must swap sides". So I looked for ways to make crossings, and the room that vias
need, the thing that the placer and the router share.

## 1. Published work (not mine)

- **Negotiated congestion** (PathFinder) drives most routers, also the new GPU ones
  ([OrthoRoute](https://github.com/bbenchoff/OrthoRoute)).
  [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) relaxes the route choice of millions of nets at once on a GPU.
  All are capacity models. An
  [FCCM 2025 paper](https://infoscience.epfl.ch/handle/20.500.14299/247877) builds problems that have a solution by
  construction, and PathFinder still fails on them.
- **Theory.** For disjoint paths in a planar grid, the capacity (flow) relaxation can be wrong by a factor √n. If
  every edge may carry two paths, the error is only a constant
  ([Chekuri, Khanna, Shepherd](https://www.cis.upenn.edu/~sanjeev/papers/stoc06_planar_edp.pdf)). So one layer is a
  topology problem, many layers with cheap vias are a capacity problem, and a PCB is between the two.
- **One layer has an exact theory.** For a fixed topology, a legal geometry exists if and only if every straight cut
  between two obstacles is long enough for the wires that cross it
  ([cut condition](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/HomotopicOneLayerRouting.pdf),
  [Yu and Dai](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf)). Rubber-band
  routers use this: SURF, [TopoR](https://en.wikipedia.org/wiki/TopoR), [Topola](https://nlnet.nl/project/Topola/).
- **Crossing-aware placement** exists: [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf)
  (ISPD 2025, GPU, claims 1 to 5.9 times higher routability), [NS-Place](https://arxiv.org/abs/2210.14259).
- **Exact models.** SAT escape routing
  ([MonoSAT](https://www.cs.ubc.ca/labs/isd/Projects/monosat/sam_bayless_thesis_2017.pdf)); column generation for
  global routing ([GRIP](https://jlinderoth.github.io/papers/Wu-Davoodi-Linderoth-09.pdf));
  [Haas 2026](https://arxiv.org/abs/2610.35601) plans every crossing and layer change of a memory bus with constraint
  programming, then negotiates to clean copper, and uses fewer vias than the human. Via minimisation for a fixed
  topology is a maximum-cut problem ([Liers et al.](https://kups.ub.uni-koeln.de/55018/1/zaik2011-630.pdf)).
- **Other fields.** [MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266/21015) repairs a colliding
  multi-robot plan by re-planning small groups. [Max-sum message passing](https://arxiv.org/abs/1712.07041) packs
  Steiner trees. [Codimensional IPC](https://arxiv.org/abs/2012.04457) simulates thick rods that provably never
  touch. Graph drawing has
  [optimal edge insertion with port constraints](https://jgaa.info/index.php/jgaa/article/view/paper160).
  [PEKO](https://cecs.uci.edu/~papers/compendium94-03/papers/2003/aspdac03/pdffiles/07b_1.pdf) makes placement
  benchmarks with a known optimum.
- **Products** ([Quilter](https://quilter.ai/), DeepPCB, tscircuit) publish claims, not methods that I could check.

## 2. Tests that I ran (toy, CPU, one thread)

The toy: grid, 2 layers, pads on top only, rigid parts, random netlists with locality (22 or 36 parts, 40 to 75
nets), annealing placer, PathFinder router, independent connectivity check. It has no real rules, pours or widths.
The final runs use netlists that I did not use for tuning.

| Test | Result |
|---|---|
| **T1** Crossing term in the placer. Via = 1 cell. 24 netlists, 36 parts. | Ratsnest crossings −30 %, HPWL +8 %. All boards routed in both arms. Router iterations fell 13 to 28 % on the tighter board (p = 0.02 to 0.002), no change on the looser one. Crossings and RUDY predict router effort twice as well as HPWL (rank correlation 0.40 to 0.46 against 0.20). |
| **T1b** The same, via = 3×3 cells. 40 netlists, 22 parts, 3 part spacings. | Routed 97 of 120 (weight 8) and 100 of 120 (weight 20), against 82 of 120 without the term (sign test p = 0.008 and 0.001). At the tightest spacing: 30 of 40 against 20 of 40. HPWL +6 % and +14 %. |
| **T2** Inflate, route, deflate (idea 2). 12 netlists. | As a post-pass on the best normal layout: area −8 % (range −4 to −11 %), always legal. As a flow from a loose start: 37 % *larger* than the normal flow (median; never better). |
| **T2b** Outlines with a known legal answer, made by T2. 15 netlists. | The normal flow (place inside the outline, then route) solved 32 of 123 placements that fitted (26 %). For 4 of 15 netlists it found no answer in 12 attempts. |
| **T3** Keep every route that negotiation ever made, then pick one per net with an exact solver. | Negative. In 25 runs that converged, the pool held no legal set at 25, 50 or 75 % of the iterations (0 of 75). It rescued 0 of 8 runs that did not converge in 150 iterations. The solver needed under 4 s. |

Two things I did not expect:

- With 3×3 vias, a wirelength placer packs parts so close that no via fits. Board size did not matter. Only part
  spacing did (50 % routed at spacing 3, 88 % at spacing 6). White space for vias must be a placement variable.
- T3 says that the last conflicts need *new* routes. They are not hidden in the history.

## 3. Ideas

### 1. Crossings and via room as the placement objective

**Idea.** Cost = wirelength + λ × (number of crossing pairs among the straight spanning-tree lines of all nets), with
rotation as a normal move. Run wirelength first, then add the crossing term at low temperature. From scratch, the
annealer got stuck on tight boards. λ is 8 to 20 track pitches. Then add spacing where crossings remain.
**Status.** Published as an idea (Cypress). T1 and T1b are my tests.
**Why.** Every crossing that is left costs a via footprint on all layers.
**Killer.** Straight-line crossings mean nothing for power nets and pours (exclude them). With more signal layers,
crossings get cheap and the effect probably falls to the T1 level. A gradient placer needs a smooth version.
**Cheapest test.** On 20 real 2-layer boards, switch the term on and off in the real placer and count nets completed
by the real router. One day.
**Confidence.** 65 % on 2-layer boards, 30 % on boards with more layers.

### 2. Stay legal and shrink ("inflate, route, deflate")

**Idea.** Do not repair conflicts. Start loose, where routing is easy, and shrink while the layout stays legal. Grid
form: remove a "seam", a chain of cells from one board edge to the opposite edge that crosses only empty cells or
wires that run straight across it. Parts and vias stay rigid.
**Status.** My idea in this form. Relatives: 1970s compaction, seam carving for microfluidic chips. T2 is my test.
**Verdict.** The flow is dead in the rigid form: a topology made on a loose board has too many bends and vias. Two
parts survive: (a) a cheap squeeze pass (−8 % area); (b) **boards with a known answer**: deflate, remove the copper,
give outline and netlist to any tool. This is a ruler for every other idea on this list.
**Untested stronger form.** Elastic wires with thickness, rigid parts, a contact barrier as in codimensional IPC, and
an outer loop for topology changes.
**Confidence.** Flow 15 %. Benchmark maker 80 % useful.

### 3. One main layer plus hops

**Idea.** Stage 1: route all nets on one virtual layer. Parallel overlap is forbidden. A crossing is allowed at a
price. Negotiate until the number of crossings stops falling. Stage 2: choose the layer of every wire piece between
crossings with an exact solver. Crossing pieces must differ; each layer change costs a via and needs room. Feed the
crossings that were expensive back to stage 1 as prices.
**Status.** Parts are published (via minimisation as maximum cut; Haas 2026 for one bus). The board-wide loop is mine.
Untested.
**Why.** Stage 1 has half the nodes and its hardest rule is now a soft count. Stage 2 is global where a normal router
places vias greedily, net by net. It fits the common board with a ground pour on the back.
**Killer.** It wastes capacity where wires must run in parallel on both layers. Three nets that all cross each other
need a third layer or a detour. Via room can be absent where the crossing is.
**Cheapest test.** Project 10 finished 2-layer boards onto one plane. Solve the layer assignment exactly for the same
geometry. If the exact answer needs under 80 % of the real vias, stage 2 alone is worth it. One to two days.
**Confidence.** 40 %.

### 4. One topological state for placer and router ("wires push parts")

**Idea.** State per layer: a triangulation over pads, vias and outline; each net is the list of triangle edges that
it crosses; each edge keeps the order of its wires. The layout is legal if each edge is long enough for the widths
and clearances that cross it. Routing is a shortest path in a graph with about 3 edges per pad, not millions of cells.
The placer gets an exact force: full cuts push parts apart, empty cuts let them close in. The topology stays valid
while parts move.
**Status.** The routing half is published (rubber-band routers). The shared state and the placement force are mine.
Untested.
**Why.** No grid, any angle, exact rules, one model for both tools.
**Killer.** Engineering: edge flips when parts move, nets with many pins, vias as new vertices, 45° output. Other
teams needed years.
**Cheapest test.** Use it first as an estimator only. On 10 routed boards, compute load against length for each
triangulation edge. Then check on failed autoroutes that overfull edges are where nets failed. Two days.
**Confidence.** 55 % as estimator and placement force, 25 % as a full router.

### 5. Planar map first (from graph drawing)

**Idea.** Parts are vertices with a fixed pin order; nets are edges. Find a drawing with few crossings with no
geometry at all: take a largest planar part of the netlist, then insert each other net along the shortest path
through the faces. Each face border crossed is one hop. The result holds all parts and all nets at once: who is next
to whom, the wire order in each gap, where the hops are. Then give it sizes.
**Status.** The algorithms are published for diagrams. The use for boards is my proposal. Untested.
**Killer.** The size step: real part sizes, a fixed outline, fixed connectors, nets with 50 pins.
**Cheapest test.** For 10 small netlists, compare the crossing count of this map with the hop count of the human
layout. If the map needs clearly fewer, use its neighbour relations as the start for the normal placer.
**Confidence.** 25 % as a full flow, 45 % as a start for placement.

### 6. Contract 2-pin parts

**Idea.** A series resistor is a vertex of degree 2 in the net graph. Removing it does not change the crossing
number. So place only the parts with 3 or more pins, with 2-pin parts merged into their nets. Route this skeleton.
Then put each 2-pin part on its route (decoupling capacitors beside their pin) and reserve its pad room.
**Status.** Mine. Untested.
**Why.** Most parts on a board have 2 pins. The search gets much smaller, and such parts can then never cause a
crossing. People work this way.
**Killer.** The skeleton route did not reserve body room. Some 2-pin parts have their own rules.
**Cheapest test.** In the toy: flat placement against skeleton placement plus insertion; compare completion and vias.
Half a day.
**Confidence.** 50 %.

### 7. Exact windows that teach the placer

**Idea.** When negotiation stops with a few conflicts (the toy typically stops with 1 to 5 cells), cut a window
around each, freeze the points where nets enter it, and solve the window exactly (SAT or constraint programming). If
it is solvable, paste the result. If it is proven impossible, the proof names the nets that cannot share the window.
Grow the window, or turn the proof into a placer rule ("more room between these two parts"). This is conflict
learning across the border between placement and routing.
**Status.** Parts are published (MonoSAT, MAPF-LNS2). The feedback of proofs to the placer is mine. T3 tested a
cheaper relative and it failed, so the exact step must search for new routes.
**Killer.** Free angles and mixed widths do not fit a grid model. Windows may have to be large.
**Cheapest test.** Toy: 16×16 windows around the conflicts of failed runs; count repairs and proofs. One day.
**Confidence.** 50 %.

### 8. Wildcard: message passing for all nets at once

**Idea.** Each grid edge keeps a small message for each nearby net. Max-sum updates run for all nets in parallel,
with a reinforcement term that forces a decision. There is no net order, and the updates are local, which fits a GPU.
**Status.** Published for Steiner tree packing, where it beat greedy methods. Untested by me.
**Killer.** Convergence on grids, memory (nets × edges), the via footprint as a constraint over many cells.
**Cheapest test.** 30×30×2 toy with 2-pin nets against PathFinder at equal run time. Two to three days.
**Confidence.** 15 %.

## My order for round 2

Idea 1 (tested, positive), then 7, 4 and 3 (untested, each with a test of one or two days), then 6. Idea 2 lives on
only as a squeeze pass and as the maker of test boards. Ideas 5 and 8 are long shots.

## Files

The files of this member are not kept here. They were: `pcb_toy.py` (generator,
placer, router, checker), `seam.py` (deflation), `exp1.py`, `exp1b.py`, `exp2b.py`, `exp2c.py`, `exp3.py`,
`exp3b.py`, and the `*.jsonl` result files.
