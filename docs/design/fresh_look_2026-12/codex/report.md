# Choosing parts and copper together

25 December 2026

**My recommendation is to make a placement compete on the routes that can coexist around it.** Keep several ways out of each crowded pad group. Drop a route from the current list when it collides with every remaining alternative of another required connection. Repeat. Try the surviving positions first. When this fails, use the specific lost alternatives to decide where to search for more copper space or which part to move.

There is a trap. A bad list of routes can make a good placement look impossible. In my small, deliberately restricted experiment, testing compatibility before picking a placement found a solution on the first choice for **109 of 110 solvable boards**, against 52 for estimated wire length alone. With two bend locations missing from the filter, treating its rejections as final would have lost **11 of those 110 boards**. That is the most useful result here. Use two different standards of evidence for *where to look first* and *what to rule out forever*.

The figures are from synthetic problems. I did no production-board trials. This is a selective literature investigation, three small CPU experiments and a set of proposals. I make no claim of priority for the proposals.

## 1. First principles — my interpretation

A net specifies which pads must end up electrically connected. It rarely specifies a sequence of point-to-point journeys. A branch shared by three sinks costs copper once. A route can connect to a tree anywhere the rules permit. A part position changes both the destinations and the obstacles, sometimes for nets that never touch that part.

Consider a single-layer rectangular passage with no way around the ends.

```text
left edge       right edge      left edge       right edge
    A ------------- A               A               B
    B ------------- B               B               A
    C ------------- C               C               C
         possible                         impossible
```

Both demand three tracks. On the right the four endpoints of A and B alternate around the boundary. Any path joining one pair separates the other pair. Adding width inside the rectangle cannot fix it. Changing the approach order, going outside, or providing a legal layer change can. In contrast, three parallel tracks of widths 0.20, 0.50 and 0.20 with two 0.15 spaces need 1.20 of clear span even in the good order, measured after wall allowances. A 1.19 gap fails. Moving the right obstacle by 0.01 could matter more than shortening every wire. Passing this width test says nothing about fitting the turns at the entrance.

Three things therefore deserve separate accounting.

* **Room** includes usable width, legal drill locations and space on every affected layer. A via spends space in several places at once.
* **Order and connectivity** specify which pad reaches which side of a gap, in which sequence and on which layer. An ordinary flow can deliver the right number of paths to the wrong pins.
* **Remaining choices** matter because two equally short layouts can leave the next pad ten exits or none. Count distinct ways around obstacles and distinct via sites. A hundred small variations through the same hole offer little insurance.

I would define success as all required connections present, no unintended connections and all supplied hard rules met on the final geometry. Compare successful layouts on the requested quality goals. In their absence I would report via count, copper length, bends and clearance margin separately. A partial layout is useful search state. No amount of saved length pays for a short. If electrical, mechanical or assembly constraints are absent, a geometric pass says nothing about those omitted requirements.

## 2. What others have established

The results below belong to their authors. The transfer judgments are mine. The works use different rules, hardware, benchmarks and meanings of routability, so I would not rank them by their reported speedups.

### Board placement, escape and detailed routing

* [Cypress, ISPD 2025](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) adapts continuous chip placement to PCBs with several costs and automated tuning. [Modern Automatic PCB Placement With Complex Constraints](https://ieeexplore.ieee.org/abstract/document/11195800) combines pad alignment, power-flow anchors, force-directed placement and local legalization. Both give useful ways to propose locations. The difference between aligning the pads and aligning the bodies matters most when a rotation reverses a whole row of exits.
* [Özdal and Wong on simultaneous escape and layer assignment](https://doi.org/10.1109/TCAD.2005.857376) separate the dense area under components from the space between them. They coordinate escapes to reduce crossings and give an exact algorithm for a particular single-layer subproblem. [Bus-aware ordered escape routing](https://ieeexplore.ieee.org/document/10955254) also deals with required directions. Solving the two ends independently can spend all the room in the middle on undoing their choices.
* [Simultaneous Power and Signal PCB Routing](https://doi.org/10.1109/TCAD.2025.3596537) uses A* with checks at the expanding search frontier for mixed widths and clearances, and decomposes multi-pin nets with power constraints. This addresses the cost of generating legal alternatives. Joint support for net classes does not in itself imply a simultaneous global optimum.
* [Single-Layer Global Routing](https://research.ibm.com/publications/single-layer-global-routing) studies path classes around obstacles. [JITX's engineering documentation](https://docs-testing.jitx.com/en/latest/essentials/physical_design/autorouter.html) describes searching these classes before realizing precise geometry, and explicitly discusses failures of realization. This distinction is valuable when a whole bundle could slide sideways without changing who passes whom.
* [MLV-CBS](https://www.sciencedirect.com/science/article/pii/S0167926025001907) already brings conflict-based multi-agent search to PCB routing, including line-to-line connections, partitioning and negotiated ordering. In a simple conflict, branch on which of two incompatible uses must give way. Broad clearances can produce thousands of versions of the same conflict. Branching on a more general restriction is safe only if the branches together still cover every valid solution.

### Which decisions can be made together?

* [PathFinder](https://janders.eecg.utoronto.ca/1387_2015/readings/pathfinder.pdf) lets FPGA nets temporarily share resources and raises costs for present and repeated contention. This helps the net with a cheap alternative yield to one with no easy detour. For copper, temporary sharing belongs inside the search.
* [GRIP](https://jlinderoth.github.io/papers/Wu-Davoodi-Linderoth-10-PP.pdf) is particularly close to the problem. It generates multi-layer candidate routes using prices from a linear program, then uses integer decisions to choose routes together. [The Bonn routing survey](https://www.or.uni-bonn.de/~held/publications/VLSI_Routing.pdf) explains the related fractional packing and rounding view. Half of each of two trees can describe demand. It cannot manufacture a connection. Selecting compatible routes from a pool is established work.
* [SP&R](https://cseweb.ucsd.edu/classes/fa23/cse248-a/papers/cells/SMT-Based.pdf) puts transistor placement, pin allocation and routing into one constraint solver for standard cells. It is evidence for tight coupling in small regions. A board with freely moving footprints has a vastly larger set of locations and access geometries.
* [DGR, DAC 2024](https://wadmes.github.io/cv/raw/DAC24.pdf) stores alternative chip routing trees and paths in directed graphs and optimizes relaxed choices together. The [DiffRouter preprint](https://arxiv.org/abs/2610.33510) takes continuous optimization back to discrete FPGA resources. These are attractive ways to distribute demand across many nets early. A narrow PCB passage that can fit just one via is where rounding can destroy the result.
* [Joint PCB placement and routing with causal transformers](https://ieeexplore.ieee.org/abstract/document/11751505) encodes geometry, components and routing decisions as one sequence. [PCBWorld](https://arxiv.org/html/2607.05915v1) instead makes native routing operations and rule feedback available to agents and supplies 679 real boards alongside synthetic ones. [PCBRouteAgent](https://arxiv.org/abs/2611.08175) separates global guidance from local execution and feeds failures back. On its **ten** large two-layer test boards, the authors report 94.9% mean routability and only four clean passes. Those placements were given. These 2026 preprints illustrate both the value of external checking and the danger of averaging away the final conflicts.

### Other fields that change how I would attack it

| Published technique | What carries over | Where the analogy breaks |
|---|---|---|
| [Constraint propagation and arc consistency](https://www.cs.ubc.ca/~poole/aibook/html1e/ArtInt_79.html) | Repeatedly discard choices that lack support in another variable's remaining choices. | Each neighbor can offer a different, mutually inconsistent promise. Three mutually interfering wires each able to use either of two lanes pass this test. |
| [Robot path planning with branch, cut and price](https://www.ijcai.org/Proceedings/2019/179) and [MAPF-LNS2](https://doi.org/10.1609/AAAI.V36I9.21266) | Generate paths when needed and reopen a group of conflicting paths while leaving the rest alone. | Robots can wait. Copper occupies its space permanently. Layers are connected only by legal vias. |
| [Optical routing and spectrum assignment](https://openproceedings.org/2022/conf/inoc/INOC_2022_paper_4.pdf) | A demand needs contiguous slots along a route. Several small gaps can have enough total capacity and still fail. | Traces can shift laterally where the bend fits. Identical slot indices along the entire route would be too restrictive. |
| [Logic-based Benders decomposition in scheduling](https://johnhooker.tepper.cmu.edu/bendersCOPLAS.pdf) | A detailed scheduler can explain which allocation choices together make work impossible. Likewise a routing subproblem can return a reason to revise placement. | A failed heuristic or incomplete route list gives no proof that the allocation is impossible. |
| [Interacting polymers and London Underground routes](https://arxiv.org/abs/1309.0745) | Local messages estimate how a path choice alters the cost of everyone else's options. This can express attraction as well as repulsion. | Short loops make local estimates interdependent. Sharing is useful within a branching net and illegal between unrelated copper shapes. |

## 3. What I tested

I wrote all the experiments here using standard-library Python, one CPU thread, no downloaded code. Results count **whole synthetic boards** with solutions under each model's rules. The first experiment below has an exhaustive reference. The next two measure success within a search budget. I present the placement experiment first because its result is the strongest.

### A. Can we recognize a useful part position before finishing the routes?

I made 500 instances with five two-pin nets connecting two rows of pads. The left row is fixed. The right part has ten poses, meaning two orientations and five vertical offsets. A random permutation determines which pad connects to which. One net is wide. Seven randomly placed layer-specific obstacles can overlap. There are no body collisions in the permitted poses.

In units of grid pitch the pad columns are 0 and 8, with nominal rows 2, 3, 5, 7, 8. The shift ranges from −2 to +2. Pad and obstacle radii are 0.30, track widths 0.40 and 0.82, via diameter 1.10 and required edge gap 0.22. Each route runs horizontally, changes row at one of columns 2 through 6, then runs horizontally again. It can stay on top or use the bottom between two vias at columns 1 and 7. Thus at most ten patterns per net. Tracks have round ends. Via copper occupies both layers. The drill has no additional rule in this model.

I checked every pose with exact backtracking over those patterns. A separate implementation using distances between line segments and disks agreed on all 5,000 results, including the individual-access tests. **282 poses on 110 boards worked.** The remaining 390 boards are impossible only in this little pattern family.

For each filter I ranked the surviving poses by sum of pin-to-pin Manhattan distances, also called half-perimeter wire length for two-pin nets. Ties keep the original orientation first and shift order 0, −1, +1, −2, +2. I then asked how often the first one or two poses contained an actual solution.

| Filter before ranking | Poses left of 5,000 | Boards solved with first pose | With up to two |
|---|---:|---:|---:|
| None | 5,000 | 52 | 82 |
| Reject a reversed triple | 1,775 | 52 | 82 |
| Every net has a route on its own | 2,474 | 80 | 106 |
| Repeated pairwise compatibility checks | 321 | 109 | 110 |
| Compatibility and reversed-triple test | 288 | 109 | 110 |

The order test works here because each trace stays on one layer across the inner rectangle. If three nets are in reverse order, at least two must share a layer and cross. Additional vias inside the rectangle would invalidate that argument. It saved candidate poses but gave no first-choice improvement alone.

The compatibility test is the published arc-consistency algorithm applied to route choices. For example, erase a path for A if **every** remaining path for B hits it. Recheck neighbors after each deletion. Reject the pose for this list if any net runs out. No path belonging to a full solution can be the first one deleted, because its fellow paths supply support. The converse fails. Even after both tests, six surviving poses had no solution.

For seed 3070 the original pose scored 46 and every net had access, yet no combination worked. Shifting the row by −1 raised the score to 47 and worked. Shifting by +1 also scored 47 and failed. Compatibility distinguished all three. Across the 110 solvable boards, even trying **every** minimum-length tie solved only 52.

**Deliberately weaken the route generator.** I repeated the compatibility filter using only bend columns 2, 4 and 6, keeping the full five-column solver as the judge. It lost 47 of the 282 feasible poses and every feasible pose on 11 boards. This is why I would regenerate paths before rejecting a part location.

This experiment pays to construct and compare routes at all ten poses. It measures discrimination, not speed. For only five nets, directly solving everything may be faster. The simple geometry and limited patterns favor local reasoning.

### B. Do useful paths occur in different passes? Does moving a part beat restarting?

I used 300 different seeds, each with seven shuffled two-pin connections across a 14 by 11 grid on two layers. One pad bank could move by 0 or ±2 rows. Each board had ten randomly placed 2 by 2 single-layer blocks. A step costs 1 and a via costs 4. Vias are forbidden in both end columns and columns 6 and 7. Sharing a grid vertex on a layer is illegal. A via takes both vertices. **This model has no extra clearance halo**, diagonal steps, component bodies or mixed widths.

My baseline is a small negotiated router inspired by PathFinder. Each pass shuffles the nets, removes each old path in turn and finds a least-cost replacement with Dijkstra's algorithm. Entering a vertex adds its history plus (2 + pass number) times the current number of other users. After the pass, add twice the excess use to history. Pads of other nets are always blocked. I kept the first collision-free pass and also stored distinct path footprints per net. The pool test exhaustively picks one per net with no shared vertex, trying the most constrained net first.

| Search budget | Any clean pass | A compatible selection from stored paths |
|---|---:|---:|
| Six passes at the minimum-length pose | 176 | 183 |
| Eighteen passes at that pose | 264 | 265 |
| Three six-pass restarts at that pose | 256 | 259 |
| Six passes at each of three poses | 257 | 261 |

Each restart or pose has its own pool. The minimum-length pose is selected separately on every board, with ties favoring 0, then −2, then +2. I used the same order sequence across poses and different ones for restarts. Budgets match passes in the last three rows, not elapsed time.

At six passes the median pool had 19 paths total. Selecting a combination took a median 0.040 ms against 5.70 ms to generate the six passes, including path storage. Pooling recovered seven extra boards but only one after eighteen passes. Changing positions beat restarts on 20 boards and lost on 18. **I see no convincing general advantage to blind movement here.** Seed 1006 is an exception worth examining. All three runs at the pose scoring 115 failed even after eighteen passes. The +2 pose scoring 117 worked by pass six. Failure within budget does not prove it needed moving.

### C. Can a near-solution guide the next search?

On 600 fresh seeds with the same grid rules I used the minimum-length pose. Pooling six passes solved 363. On the other 237 I compared three continuations from the same state.

For the two repair methods, take turns leaving one net out. Find the first compatible assignment for the other six from the allowed paths. If one exists, lock its occupied vertices and search the **entire remaining grid** for the omitted net. Stop at the first success. There are at most seven new path searches. No alternative assignment of those same six is tried in that turn.

| Continuation | Extra boards solved out of 237 | Total out of 600 | Median extra time per failure |
|---|---:|---:|---:|
| Seventh negotiated pass and repack all seven passes | 40 | 403 | 1.023 ms |
| Hold six paths from the last pass only | 46 | 409 | 0.195 ms |
| Choose six paths across all passes | 58 | 421 | 0.265 ms |

The pooled repair won 34 cases the seventh pass missed and lost 16 in return. It used 420 new path searches in total versus 1,659 for a full pass per failure. On 23 failures no choice of six was possible. In 12 cases the last-pass repair won where the larger pool failed. A larger pool changes which six get frozen first. Trying only one assignment makes that choice consequential.

This suggests a cheap early repair attempt, followed by ordinary negotiation if necessary. It does **not** establish that the repair wins against a tuned router at equal elapsed time. Times are single-run local measurements. The seven-net search can grow exponentially, and these tests measure feasibility without a length or via-quality comparison.

### Reproduction

The raw rows are [banks.csv](banks.csv), [study.csv](study.csv) and [repair.csv](repair.csv). Seeds are 3000–3499, 1000–1299 and 2000–2599 respectively. I used a ten-seed pilot for the negotiated router, excluded from the tables. These are exploratory comparisons on one generator per geometry, not independent samples of commercial layouts.

Run the following in this folder with CPython 3.14 in PowerShell. Times will vary. The scripts use assertions for checks. The repair script imports the local study file.

```powershell
python -I -B -S banks.py | Set-Content -Encoding ascii -LiteralPath banks.csv
python -I -B -S banks_summary.py
python -I -B -S check_banks.py
python -I -B -S study.py 1000 300 6 | Set-Content -Encoding ascii -LiteralPath study.csv
python -I -B -S summary.py
python -E -B -S repair.py | Set-Content -Encoding ascii -LiteralPath repair.csv
python -I -B -S repair_summary.py
```

In the study output, “center” denotes the pose with minimum estimated length, which can be off center. A zero in the first-pass field means no clean pass. In the repair table the three method flags include the shared six-pass successes. Timing fields are nanoseconds.

## 4. What I would build and what might kill it

These are my proposed combinations and extensions. Only the narrow mechanisms described in section 3 have been tested here. The solver building blocks predate this report.

### 1. Offer a part together with several ways to wire it

For a difficult region, make one variable per movable part with a short list of legal positions, rotations and permitted sides. Make another per net with a list of **complete local copper alternatives**. A choice records its required endpoint poses and the exact pads, tracks, layer spans and via sites it uses. A multi-pin alternative is a connected tree or a connection to previously verified branches. A tightly constrained pair can be a single choice containing both traces.

Select exactly one pose for each part and one alternative for each net. A route implies the poses at its ends. Forbid any two choices that collide, including a route and an unrelated part whose new pad or keep-out blocks it. Represent a body courtyard and a copper exclusion separately. Do not infer a ban on tracks under every body. Check other joint constraints, such as total lengths of several members of a group, on the combined selection.

Start with several legal placements from coarse wire length and spacing optimization. Around each congested area, add poses just across a meaningful threshold, such as enough displacement to admit another via. Generate routes diverse in exit, obstacle side and layer transition. Use a spatial index to find possible collisions, then exact shape tests. For round tracks the required centerline distance is the two half-widths plus the applicable pair clearance. For a via check its actual pads, drill and keep-outs on all relevant layers. A single universal inflation can both lose routes and accept violations.

Run compatibility pruning across **both** poses and copper. If a choice loses its last supporting route, remember which shapes killed it. Ask for a fresh route avoiding those shapes, or a move of the blocking part. Restore and recheck earlier deletions when lists grow. Solve surviving small groups by backtracking or an integer solver. Split independent groups only if no remaining constraint couples them.

**Why it could work.** The placement decision includes the cost of blocking another net's only exit. The exact part of the search concentrates on a small number of mutually dependent moves. Experiment A shows how much more information compatibility can carry than distance.

**Likely killer.** With many movable ends, even listing every pose combination for a tree can dominate solving it. A weak generator can systematically discard the one useful pose.

**Cheapest test.** Add a second movable row and an unrelated movable obstacle to A. Compare exhaustive enumeration, pruning and pruning with regeneration on the same instances. Count geometry checks, time to the first solution and lost feasible poses against a richer reference. Drop the pruning stage if direct solving is faster at the intended window size. Never use incomplete lists as a permanent veto.

### 2. Leave one connection free and ask what actually blocks it

Use C's repair when negotiation stalls. Improve the choice of the frozen routes by examining failure. Flood the space reachable from the missing pad under its own width, layers and via rules. Record which selected routes form the blocked boundary. Try another assignment of the other nets that changes at least one of those boundary blockers. Skip assignments that merely rearrange distant copper. If no six fit, reopen two or more interacting nets at once.

For example, if all exits from a pad pocket touch one through-via and two sections of the same wide trace, there are two owners to reconsider. A net passing nearby on a free layer need not be disturbed. Include part poses among the owners when they determine pad or keep-out positions. Keep the whole replacement tentative until it reconnects every affected branch.

**Why it could work.** A spare exit anywhere in the reachable boundary can enable a path the candidate generator never visited. Changing choices elsewhere cannot open that boundary on a fixed graph. C found extra solutions cheaply and also showed the price of freezing the wrong six.

**Likely killer.** Several independent barriers may have to move together. The boundary could include almost the whole board. If the search omits legal angles or via types, the apparent barrier may be a modeling artifact.

**Cheapest test.** Replay C's 237 failures with two extra trials per omitted net. Compare random alternative assignments, assignments that change a boundary blocker and straight negotiation at equal measured time. Evaluate on new seeds after tuning. Abandon the extra logic if random alternatives do just as well.

### 3. Give each narrow passage a small table of what it can actually carry

Cut the board at a few genuine necks, such as between two rows of through-holes. For each small region, enumerate possible boundary arrangements. Each entry names an ordered list of nets on each layer, widths, allowed positions at the boundary and which terminals connect inside. Store an actual local wiring example and its via usage. Adjacent regions must agree on the same coordinates, directions and identities. Leave enough shared border to check spacing across the join.

Pay particular attention to reversed orders. In a strip with fixed endpoints and no interior layer changes, connect every pair that reverses order in a conflict graph. Each layer is a color. A reversed triple needs at least three colors. With two available, at least one member must change its approach, leave the strip or use an internal transition. Try reserving a **specific feasible pair of via sites** for such a detour before filling the surrounding space. One detour may resolve several reversals. The order argument alone never proves that a given via pair will work.

**Why it could work.** The internal maze can be reused across placement changes that preserve its interfaces. A placement can be rejected in a restricted model by a tiny ordering argument. A table also captures fragmentation and corner geometry that a single capacity number loses.

**Likely killer.** Boundary permutations grow factorially. Two individually good entries may demand the same via just outside the join. Broad open areas have too many arbitrary cuts.

**Cheapest test.** Split A into three strips, then allow one optional internal detour. Compare a track count, the order test and tables with actual via positions against exhaustive enumeration. Count false accepts, rejected feasible joins and table size for three through eight tracks. Retain tables only at necks where reuse repays construction. In A, order alone helped pruning but did not improve the first pose.

### 4. Return small, conditional explanations to placement

Maintain a deliberately **optimistic** routing model alongside the real route lists. For a separator that every path between two regions must cross, count each distinct net with terminals on both sides once. Bound available span from above and required widths and gaps from below. Include every usable layer, any escape around the ends and legal layer transitions. If even this generous model falls short, record just the pose conditions needed for the shortage.

For example, suppose four distinct nets must cross one window. The only legal layer offers at most 1.10 of usable width while two particular parts remain in place. At minimum width 0.20 and minimum inter-net gap 0.12, four crossings need at least 1.16. Provided the separator and endpoint conditions hold, the solver can require one of those conditions to change. Keep that explanation even when unrelated parts move. If either part alone still blocks enough space, shrink the explanation further.

**Why it could work.** A single reason can eliminate many repeated failures. The optimistic model can justify hard exclusions while the detailed route lists supply constructive solutions. The gap between them marks uncertainty.

**Likely killer.** A missing bypass, assuming an optional keep-out is permanent, double-counting branches, or using a grid that omits real paths can make the explanation unsound. Safe bounds may also be too weak to prune anything.

**Cheapest test.** Plant single and double bottlenecks with known feasible bypasses. Exhaust every placement in the small reference model and check every exclusion. A single false rejection disqualifies that rule from hard pruning. Measure revisits avoided per unit of extra computation.

### How I would connect the pieces

1. Generate several legal starting placements. Use coarse capacity estimates and congestion prices to propose broad corridors, retaining different approaches to expensive gaps.
2. Generate real copper choices near pad groups and congested passages. Solve interacting part and route choices together as in idea 1. Preserve fixed external connections at the boundaries. If the same boundary repeatedly causes failure, enlarge the region or reopen its interface.
3. Try idea 2 before a full rip-up. Use idea 3 selectively where order or via scarcity dominates. Only a verified argument such as idea 4 can exclude an entire class of placements. Cap time and memory, keep the best verified result and report unresolved nets honestly.
4. Rebuild connectivity and run an independent design-rule check on the final geometry, including any refilled planes. Check that every named pad is attached, different nets remain separate, and the actual layer, width, hole, keep-out and placement rules hold. Recheck after shortening, smoothing or moving vias. A local success can disconnect a remote branch.

For a first realistic comparison I would use paired board instances with unchanged rules, several seeds, equal CPU time and identical legal placement freedom. Include fixed-placement controls, movable passives near large packages, opposing buses, mixed power widths, and boards with restricted via spans. Compare against negotiated routing with restarts and against the same placer with direct local routing. Separate complete, clean boards from the percentage of connected pads. Report time to first clean result, memory, length and vias on boards both methods finish. Count candidate-generation time and final verification. Keep board families separate between tuning and evaluation. The key transfer risk is whether a small local route list retains enough of the real design space.

## 5. My bets, in order

1. **Choose part poses and compatible escapes together, then regenerate missing alternatives.** This had the strongest placement signal. The thin-list failure is the reason regeneration belongs in the first prototype.
2. **Repair a nearly complete group by leaving one net free and changing its actual blockers.** The simplest version already recovered extra boards. It is the cheapest addition to an existing negotiated router.
3. **Reserve order and concrete via sites at the few tightest passages.** Use this where dense pin rows force crossings. I would wait for evidence of repeated placement failures before building a general system for reusable impossibility proofs.
