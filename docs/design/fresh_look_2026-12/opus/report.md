# PCB placement and routing from scratch

A fresh look, 25 December 2026. I did not read the repository, its notes or its memory.

Every claim below is marked as one of three kinds:

- **Published**: somebody else's result, with a link and a note on how much of it I read.
- **Tested**: I ran it here, on small random boards, with my own code.
- **Idea**: not tested.

## 1. The short version

The usual picture is "find N paths through a grid without collisions". I think a better picture is this:

1. Connecting everything is never the hard part. If tracks had no width, any set of connections could be drawn on one layer without a crossing. **Room is the only scarce thing.**
2. So a routed board has two separate layers of information. The first is the *topology*: which side of each pad, via and other track a track passes. The second is the exact geometry.
3. Once the topology is fixed, tracks stop being objects. Each one only adds to a rule of the form "the gap between these two pads must be at least this wide".
4. Those rules contain only the positions of pads and vias. A via is one more small part that can move. **Placement and routing become one small problem: move the parts and vias until every gap is wide enough.**

I built this and it worked on small boards:

- 45 single-layer boards: 23 clean with the parts held still, **37 clean when the parts could move**. The average part moved 0.19 of a track pitch.
- 16 two-layer surface-mount boards with vias: 0 clean with the parts held still, **15 clean when they could move**.
- When the gap rules said "this fits", an exact clearance check agreed 58 times out of 58 on the single-layer boards.

Three other ideas failed or showed no gain. They are in section 4.

The main limits: the boards are synthetic, with at most 48 two-pin nets and 20 parts. I have not tried a real board, a large board, planes, wide power nets or matched lengths.

## 2. What is published

"Read" means I read a good part of the paper. "Summary" means I only saw the abstract or a search summary, so check it before you rely on it.

### 2.1 How good are routers now?

- [PCBWorld](https://arxiv.org/html/2607.05915) (read in part) tests routers on 679 real open-source boards. On its 292 large boards, Freerouting finishes 48 % cleanly and the learned router 2 %.
- [PCBRouteAgent](https://arxiv.org/pdf/2611.08175) (read in part) lets a language model plan and KiCad's own engine draw. It finishes 4 of 10 large boards, against 3 of 10 for Freerouting.
- [CADET](https://arxiv.org/abs/2611.16913) (summary) trains on 100,000 synthetic boards with example routes. It lifts clean routing on real test boards from 38.0 % to 67.2 %, about level with Freerouting.

Large boards are still an open problem for everybody who publishes. Learned routers do not beat a good classical one there.

### 2.2 Placement that knows about routing

- [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) (read in part): GPU placement for PCBs with a penalty for crossing nets.
- [NS-Place](https://arxiv.org/pdf/2210.14259) (abstract): pushes nets apart like a support vector machine. It reports 79 % fewer rule violations than manual and shortest-wire placements.
- [GRADPlace](https://arxiv.org/pdf/2611.27287) (read in part): for chips. It moves cells down the slope of the routing demand.
- [Simultaneous packing and routing by geometric projection](https://dicelab.ae.gatech.edu/files/2022/10/MD_19_1788___Simultaneous_Packing_and_Routing_using_Geometric_Projection_Method_paper.pdf) (summary): real joint placement and routing, for a few pipes and devices in mechanical systems.

I found no published PCB method that moves the parts *while* it holds the routes as exact constraints.

### 2.3 Topology first: the old theory that supports section 1

- [Circular Frame](https://arxiv.org/pdf/2105.07892) (read): states that a full topological connection is always possible for two-point nets. It ignores room.
- [Maley, compaction with automatic jogs](https://apps.dtic.mil/sti/pdfs/ADA169679.pdf) (summary): squeezes a layout in one direction and treats the wires as constraints between the parts. **This is the closest ancestor of my main idea.**
- [Routability of a rubber-band sketch](https://dl.acm.org/doi/pdf/10.1145/127601.127623) (summary): a sketch can be routed if, across every cut, the flow does not exceed the capacity.
- [Schrijver, disjoint homotopic paths](https://doi.org/10.1007/BF02574704) (summary): with the topology given, finding the paths takes polynomial time. The hard part is choosing the topology.
- [Drawing with fat edges](https://www.cs.arizona.edu/~kobourov/fatedges.pdf) (summary): finds the thickest tracks that a given topology allows.
- [A two-dimensional topological compactor](https://bibtex.github.io/DAC-1991-DoodWLS.html) (title only) and [Su and Dai, 1997](https://cecs.uci.edu/~papers/compendium94-03/papers/1997/iccad97/pdffiles/11c_1.pdf) (summary): move wires and vias after routing while the topology stays the same.

### 2.4 The closest recent work

[Haas, "Whole-route planning of a memory bus"](https://arxiv.org/pdf/2610.35601) (October 2026, read in part) plans every net of a bus between two chips before it draws any copper:

- An exact solver chooses where the tracks cross, in what order, and where each one changes layer.
- A linear program then sets the positions. Rules that it must break go back to the solver as new constraints.
- On two real boards it used no more vias than the human designer (80 against 88, and 62 against 100). Freerouting completed none of those cases.

This is strong evidence for "topology first". It covers one bus between two chips, and the parts do not move.

[TopoR](https://en.wikipedia.org/wiki/TopoR) is a commercial topological router. A [product listing](https://topor-lite.software.informer.com/) says that it can shift components on a routed board and keep the layout intact. I could not open its manual, so I do not know how this works. **Treat "move parts on a routed board" as prior art.**

### 2.5 Other fields with the same problem

| Field | What it offers | Source |
|---|---|---|
| Many robots in one warehouse | Accept collisions first, then repair small groups | [MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266/21015) (summary) |
| Same, applied to PCBs | Conflict-based search for via routing | [MLV-CBS](https://www.sciencedirect.com/science/article/abs/pii/S0167926025001907) (summary) |
| Cloth and rod simulation | Contact that never lets two things pass through each other | [Codimensional IPC](https://arxiv.org/pdf/2012.04457) (summary) |
| Computer graphics | Curves that repel each other and untangle | [Repulsive curves](https://arxiv.org/pdf/2006.07859) (summary) |
| Physics of polymers | Message passing for paths that share or avoid nodes | [Yeung, Saad and Wong](https://arxiv.org/pdf/1309.0745) (summary) |
| Chip global routing | All nets at once, with prices on scarce room | [BonnRoute resource sharing](https://www.or.uni-bonn.de/home/vygen/files/rs-new.pdf) and [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) (summaries) |
| Graph drawing | Many edges in ordered bundles through gaps | [Ordered bundles](https://arxiv.org/pdf/1209.4227) (summary) |

## 3. The main idea: tracks as gap rules

### 3.1 How it works

1. Draw triangles between all pads and vias on each layer.
2. Store each net only as the list of triangle edges that it crosses.
3. Each edge gets a rule. The two pads must be far enough apart for the tracks between them: pad sizes, plus track widths, plus clearances.
4. Route by topology. A net that needs a full gap pays a price, and prices rise until the nets spread out.
5. Move the parts and vias to widen the gaps that are too narrow. The triangles are updated on the way, so no track ever jumps over a pad.
6. Repeat steps 4 and 5. Draw the real tracks only at the end.

A gap between two pads of the *same* part can never get wider, so it costs more. A gap between two different parts can.

### 3.2 What I tested

Units: 1 pitch = one track width plus one clearance. "Clean" means every net is connected and passes an exact distance check between the final tracks, pads and vias. For the grid router, "clean" means that it is legal on its own grid of a quarter pitch.

**Is the bookkeeping right?** Yes, in two checks. After 267 triangle updates and a return trip, every net had its original topology. The strand counts matched a real update in 176 of 176 cases.

**Single layer.** 45 boards: 15 random part sets at three densities. "Grid" is my own negotiated grid router with 500 sweeps, not a production router.

| Part area / board area | Boards | Grid, parts fixed | Gap rules, parts fixed | Gap rules, parts move | Grid again, at the moved positions |
|---|---|---|---|---|---|
| 35 % | 15 | 13 | 9 | **15** | 14 |
| 45 % | 15 | 11 | 10 | **14** | 14 |
| 55 % | 15 | 6 | 4 | **8** | 8 |
| All | 45 | 30 | 23 | **37** | 36 |

- The last column matters most. The *same* independent router goes from 30 to 36 clean boards after moves that average 0.19 pitch.
- With fixed parts, my topology search is **worse** than the grid router (23 against 30). The gain comes from the moves, not from a better search.
- The median time was 0.8 s in plain Python, on one thread.
- The dense boards stay hard: 7 of 15 are not clean at 55 %.

**Is it only the extra space?** It seems not. As a control I spread the parts apart evenly, with no knowledge of the routes, and ran the same grid router. This covers only the first 7 of the 15 boards at 55 %, because I stopped it for time.

| Same 7 boards, same grid router | Clean boards | Nets left, total | Average move |
|---|---|---|---|
| Parts not moved | 4 | 6 | none |
| Parts spread evenly | 0 | 15 | 0.86 pitch |
| Parts moved by the gap rules | **6** | **1** | 0.20 pitch |

Blind spreading made these boards worse. I tried only one strength in full, so a gentler spread could do better.

**Does the gap test tell the truth?**

| Gap test says | Cases | Exact check clean |
|---|---|---|
| It fits | 58 | 58 |
| It does not fit | 32 | 2 |

**Two layers with vias, surface-mount pads.** 16 boards, 40 to 48 nets, 8 to 26 vias each. Every via is a free part that the method can add, remove and push.

| | Clean boards | Time per board |
|---|---|---|
| Parts fixed, vias free | 0 of 16 | 10 to 33 s |
| Parts and vias move | **15 of 16** | 2 to 12 s |

- The gap test said "fits" on all 16, so it was wrong once. Two tracks on that board end up crossed. I did not find out whether my code or the final drawing step is at fault.
- I have no grid router result for these boards, so there is no outside comparison.

**Two earlier sets** used an older, rougher checker:

- Two layers, no vias, through-hole pads: 11 of 12 clean with moves, 5 of 12 without.
- Mixed through-hole and surface-mount: 12 of 12 with moves, 1 of 12 without.

### 3.3 What to be careful about

- **I changed the checker after I saw results.** The first version drew tracks with long straight pieces and could not separate two tracks once they crossed. With it, the gap test looked right only 42 times out of 54. The new one uses shorter pieces and compares all pairs. A pass still means that real tracks exist with the right distances (to within 0.02 pitch), so the change cannot create a false pass.
- At the same time I added a second set of gap rules (the other diagonal of each pair of triangles). I cannot say how much these help by themselves.
- The final check covers tracks, pads and vias. It does **not** test tracks against the board edge; the drawing step only pushes them away from it.
- The grid router had a slightly relaxed clearance to pads (0.1 pitch), to make up for its grid. This favours the grid.
- The parts keep their rotation. Only their positions change.

### 3.4 Verdict on this idea

- **Why it could work.** It is small: hundreds of positions instead of millions of cells. It says exactly which gap is short, and by how much. Placement and routing share one set of numbers.
- **What would most likely kill it.** Finding a good topology on a big board. My search is weaker than a grid router already at 40 nets. Next in line are fixed parts such as connectors, wide power tracks, planes, and part swaps that no small push can reach.
- **Cheapest next test.** Take real boards that a grid router leaves with a few open or illegal nets. Turn its routes into this form, let the free parts move by up to one pitch, and route again with the same router. Count the clean boards before and after.

## 4. Ideas that failed or gave nothing

These are all **tested**, on small random boards.

### 4.1 Route in "x-ray" view, then solve the layers exactly: failed

The idea was to route on one flat map where two tracks may overlap, then let an exact solver choose the layers.

- With 80 nets on a 60 × 60 grid it used 159 to 170 vias. Normal two-layer routing used 117.
- It took 210 to 315 s, against 0.8 s.
- The flat view hides the cost of a crossing until it is too late.

The run was cut off before the 90-net and 100-net sizes.

One small useful result: the exact layer solver as a *last step* on normal routes cut the vias from 952 to 912 over 15 boards, which is 4 %. The tracks stayed where they were.

### 4.2 One electrical solve for all nets at once: no gain

Treat the board as a sheet of resistors. One matrix factorisation then serves every net (31 to 45 ms for about 90 nets). As a forecast of where the router will struggle, it scored 0.91. A simple bounding-box estimate also scored 0.91. Drop it.

### 4.3 Many short runs instead of one long run: worse

With the same total work, one run of 360 sweeps finished all 12 boards, both times I tried. The best of 12 runs with 30 sweeps left 1.67 nets on average. This covers only runs that are stopped early. It says nothing about restarts of full-length runs.

**Lesson for any benchmark:** a router that is stopped early looks much worse than it is. My own early comparisons had this fault, and I reran the main one with 500 sweeps.

### 4.4 One flood prices every position of a part: accurate, but no proven benefit

A grid router floods prices outward from each pin. The same flood also gives the routing cost of a part at *every* position on the board at once.

- The price matched a real re-route very well (rank correlation 0.998). Plain distance reached 0.988.
- Pricing all positions took 11 ms, the same as one real trial at one position.
- In a full loop it did not beat plain distance: 9 of 12 clean boards against 10 of 12, with 8 of 12 for no moves. That run used only 60 sweeps, which section 4.3 shows is too few, so the counts prove nothing either way.

- **Why it could still work.** A GPU router computes these floods already, so the prices are nearly free.
- **What would most likely kill it.** After a decent placement, few single-part moves are worth making.
- **Cheapest test.** Repeat the loop with 500 sweeps and a poor starting placement. Also try swaps of two parts.

## 5. Ideas I did not test

### 5.1 Grid router to search, gap rules to finish

Let a strong GPU grid router find the topology, even if some tracks are too close. Convert its result to gap rules, then move the parts, vias and tracks until it is legal.

- **Why it could work.** The two halves are good at opposite things. In my table the grid searches better, and the moves repair better.
- **What would most likely kill it.** Bad grid routes often *cross*, and no push can fix a crossing. Those nets must first be rerouted.
- **Cheapest test.** Look at the failed results of an existing router. Count how many problems are "too close" and how many are "crossed". If most are crossed, stop.

### 5.2 Short gaps as feedback to placement, or to the user

Each gap that is too narrow is a clear message: "U3 and U7 need 0.4 mm more between them for 5 tracks".

- **Why it could work.** It is exact for the given topology, and a person can act on it.
- **What would most likely kill it.** The message is true only for that topology. Another route may not need the gap at all.
- **Cheapest test.** On failed boards, apply only the largest few messages by hand and route again.

### 5.3 Exact solving in small windows

Pick the area around the shortest gaps, free all its nets, and solve the topology there exactly. This extends the Haas model from one bus to a general area.

- **Why it could work.** Robot path planning gained a lot from repairing small groups together. Haas shows that an exact solver can handle about 50 nets in a corridor.
- **What would most likely kill it.** A general area has many corridors, and the solver may slow down sharply.
- **Cheapest test.** Take the 8 unsolved boards from section 3.2 and solve windows of 5 to 10 nets with CP-SAT.

### 5.4 Grow the tracks from zero width

Start with zero-width tracks, where a full solution always exists. Then grow widths and clearances slowly while everything pushes everything else. The result is a number, "legal up to 87 % of full width", instead of pass or fail.

- **Why it could work.** The board is always fully connected, and progress is smooth.
- **What would most likely kill it.** The board jams in a poor topology, like grains in a pipe.
- **Cheapest test.** In my existing test bench, grow the width in ten steps and compare the 55 % boards with the direct method.

### 5.5 Every cell belongs to a net

Treat each layer as a map of countries, one per net. Change single cells, but never in a way that cuts a net in two. A net changes route when it grows a loop and then drops the old side.

- **Why it could work.** Every rule is local, so it suits a GPU, and no net is ever open.
- **What would most likely kill it.** Speed: shifting one long track means thousands of small changes.
- **Cheapest test.** Two layers, 20 nets, 64 × 64 cells. Compare the time with a normal router.

### 5.6 Sweep across the board, not net by net

Move a line from left to right and extend all nets together. Keep the best few thousand states at each step.

- **Why it could work.** No net is first or last, so the net order stops mattering.
- **What would most likely kill it.** The line cannot see trouble ahead, and real boards have no natural direction.
- **Cheapest test.** 15 nets on a 30 × 30 grid with a known solution.

## 6. What I would bet on, in order

1. **Tracks as gap rules, with movable parts and vias (section 3).** It is the only idea here with solid numbers behind it. Use it first as a repair step on almost-finished boards, not as a complete router.
2. **Grid router to search, gap rules to finish (5.1).** This is probably the right shape for a real product. Do its cheap count first, because that decides both bets 1 and 2.
3. **Short gaps as feedback (5.2).** It comes almost free with bet 1, and it helps a person even when the board fails.
4. **Exact solving in small windows (5.3).** This is my choice for the dense boards that small moves cannot fix.
5. **Growing the tracks from zero width (5.4).** It is cheap to try once bet 1 exists.

I would drop x-ray routing, the electrical solve and short restarts. On the published numbers I would also not bet on a purely learned router for large boards.

## 7. What was cut short

- The work was stopped once by accident. The two main runs in section 3.2 still finished completely: 45 of 45 and 16 of 16 boards.
- The x-ray run stopped before its two largest sizes.
- The control in section 3.2 (parts spread evenly) covers 7 of the 15 dense boards. I stopped it for time.
- Not done at all: real boards, more than 48 nets in the gap method, nets with more than two pins, part rotation, planes, different track widths, length matching.
- I read few papers in full. Section 2 marks which ones.

The code and logs are in the `exp` folder beside this file. The main ones are `topo.py` and `pnr.py` (method), `via2.py` (vias), `exact3.py` (final check), `m3_0.log` and `m3_1.log` (single layer) and `via2_smd.log` (vias).
