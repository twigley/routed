# Routing in neighbouring fields: chips, FPGAs and robots

Status: design note (reference), 2026-12-24. For developers. A search of outside sources by an AI agent. We ran no router for it, and we did not
open the sources again. The [summary](README.md) has the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. "Our data" is `trials/grid_cells/rows_3.jsonl`.

## 1. Best sources

"Text" means I extracted the text and read the relevant sections. "Page" means I read it through a summarising tool.

| Source | Date, type | Read | Idea for us |
|---|---|---|---|
| [OpenROAD PR 6213, "Stubborn Tiles"](https://github.com/The-OpenROAD-Project/OpenROAD/pull/6213) (BSD-3) | 2024, chip router | Page | With 11 or fewer violations left, try up to 45 variants per hot spot and keep the best |
| [OpenROAD PR 12138](https://github.com/The-OpenROAD-Project/OpenROAD/pull/12138) | Dec 2026 | Page | Stop a variant that gets much worse |
| [OpenROAD PR 11868](https://github.com/The-OpenROAD-Project/OpenROAD/pull/11868) and [issue 11813](https://github.com/The-OpenROAD-Project/OpenROAD/issues/11813) | Oct 2026, open | Page | Choose the next pass from progress, not from the round number |
| [MAPF-LNS2](https://par.nsf.gov/servlets/purl/10350621) (code: USC Research License) | 2022, robots | Text | Three ways to choose what to remove, weighted by success |
| [BALANCE](https://ar5iv.labs.arxiv.org/html/2312.16767) | 2023, robots | Page | Learn the group size during the run (2 to 32) |
| [DROP-LNS](https://arxiv.org/pdf/2402.01961) | 2024, robots | Text, part | Repair many groups in parallel |
| [Nagata and Bräysy slides](https://www.sintef.no/project/VIP08/Nagata-slides.pdf), [2011 follow-up](https://delibra.bg.polsl.pl//Content/77009/BCPS-86388_2011_An-improved-route-mi_0000.pdf) | 2008, 2011, vehicle routing | Text | Remove what has been easiest to put back |
| [Rubin and DeHon](https://ic.ese.upenn.edu/pdf/pathfinder_noise_fpga2011.pdf) | 2011, FPGA | Full | Fast cost growth makes results noisy |
| [Zha and Li](https://dl.acm.org/doi/10.1145/3490422.3502356) | 2022, FPGA | Abstract, and two citing papers | Fixed present cost, growing history |
| [PathSteiner](http://www.shashwatshrivastava.com/documents/FCCM26_PathSteiner.pdf) | 2026, FPGA | Text | Change method when overuse falls by less than 10 % |
| [BFG-R](https://web.eecs.umich.edu/~imarkov/pubs/conf/ispd10-bfgr.pdf) | 2010, chip | Text | Legal results need a slowly rising penalty |
| [Offline learning for detailed routing](https://arxiv.org/pdf/2512.03594) | 2025, chip | Text, part | Random cost weights are mostly worse |
| [Bet-and-run](https://cs.adelaide.edu.au/users/markus/pub/2017aaai-restarts.pdf) | 2017 | Text | Many short starts, continue the best |
| [Rapid restarts for robots](https://cdn.aaai.org/ojs/18469/18469-77-21985-1-2-20210717.pdf) | 2018 | Full | Restarts stop helping on the hardest cases |
| [To race or not to race](https://arxiv.org/pdf/2611.16543) | Nov 2026, integer programming | Text, part | Extra seeds help few instances |
| [Reproducible but not robust](https://arxiv.org/pdf/2612.09567) | Dec 2026, chip flows | Text | Noise threshold, paired test, "null tuner" |
| [Campelo and Takahashi](https://ar5iv.arxiv.org/html/1808.02997) | 2018, statistics | Page | Boards and repeats are separate sample sizes |
| [Pipe routing survey](https://www.math.vu.nl/~mei/articles/2023/survey.pdf) | 2023 | Text, part | Thickest pipe first is the most common order |

## 2. Techniques most worth taking

### A. Several variants for each stuck spot, keep the best (struggles 1 and 2)

- **How:** OpenROAD groups the last violations into regions. Each region is repaired with 5 window positions x 3 violation costs x 3 history costs, and the best result is committed.
- **Evidence:** A follow-up, [PR 9198](https://github.com/The-OpenROAD-Project/OpenROAD/pull/9198), claims that it clears all stubborn violations on the project's gf12 designs. Neither page gives a table.
- **Safety stop (measured by the author of PR 12138):** A variant stops when its violations exceed 10 times the start plus 20. One design went from 45 to 10 minutes with an identical result.
- **On a board:** I expect it to survive. Through vias block all layers, so a window must hold all layers. Wide tracks need a larger window. OpenROAD starts at 11 violations; we have 24 to 145 open, so we would start per spot.
- **GPU fit (inference):** Good, because variants of one window have equal size. But `route_batch` reads one shared occupancy map, so each variant needs its own small copy.
- **Have it?** No. `NUDGE_MAX` (`route.py:102`) is one global change of tie-break. This adds variants and a stop rule to Proposal 1A.
- **Cheap test:** From one saved state after negotiation, repair each spot with 1 and then 9 variants, one after another. Count the spots that only a later variant closes. If there are few, do not build the batch.

### B. Choose victims by how hard they are to put back (struggle 1)

- **How:** Each connection has a counter that starts at 1. When a connection cannot be inserted, its counter rises by 1. The method then ejects the set with the lowest sum of counters. The last ejected connection is tried first. If the attempt fails, the start state returns.
- **Evidence (from the authors' abstract):** On 300 vehicle routing benchmarks it matched all best-known route counts and improved 18.
- **Fixes from the follow-up:** Do not eject anything inserted in the last 4 to 5 steps. Limit the pool size. Use a random start order. Without these, the same items cycled.
- **On a board:** Partly proven only. A customer is one item, but a track blocks along its whole length. The counter still works, because it needs only a list of victims.
- **Have it?** No. We take one least-overlap path, rip all it hits, and refuse after 3 rips (`RIP_LIMIT`, `route.py:104` and `1653-1665`). Victims go to the back of the queue. The overlap cost counts cells, so a long overlap with one easy net costs more than short crossings of three hard nets.
- **GPU fit (inference):** Search several soft paths at different overlap costs in one batch. Take the one with the lowest counter sum. No kernel change is needed.
- **Cheap test:** First read `rip_limit` in the stored `report.json` files. If it is rare, the gain is small. Then compare both rules from one saved state for equal seconds.

### C. Slower growth of the present cost (struggles 1 and 5)

- **How:** The conflict price rises slowly, and history separates the nets.
- **Evidence (measured):** Rubin and DeHon routed 20 designs with 1,000 net orders each. Growth of 1.1 instead of 1.3 narrowed the spread of delay on 18 of 20 designs (my reading of their Table 1). They still call the noise significant.
- **Ours:** 1.6 per round, cap 1000 (`route.py:1582, 1625`). The cap comes at round 17. At 1.3 it comes at round 29, and at 1.1 at round 80.
- **On a board:** Survives only if the pace follows time. Older profiles show 13 to 31 rounds on four dense boards. FPGA routers get far more; Zha and Li allow 1,500.
- **What I add to Proposal 2:** This may also reduce our noise, so the test must report the spread and not only the mean. The sources measured delay, not open connections.
- **Cheap test:** Change one constant, 1.6 to 1.3, on `kimchi-micro`, `ebaz4205` and `zynq-som-pinguz`, five orders. Compare mean and standard deviation.

### D. A stall rule that can fire (struggle 1)

- **Finding in our code:** Negotiation stops for a stall only after at least 100 rounds without a new best (`PATIENCE`, `route.py:1616`). A board that gets 13 to 31 rounds can never reach that. It always uses 80 % of the budget.
- **Others:** PathSteiner changes method below a 10 % fall in overuse. OpenROAD's proposal uses 15 % per pass, or two passes without progress.
- **On a board:** Survives. The numbers need tuning, because our progress comes in steps (comment at `route.py:1616`).
- **Cheap test, no new run:** Replay the rule on the `rounds` lists in stored `report.json` files. Count the seconds it frees and the later progress it would lose. This gives Proposal 1B a trigger in place of a fixed 0.6.

### E. Judge a change over all boards together (struggle 5)

- **How:** Shuffle results between versions inside each board, and test the total.
- **Our data:** With three orders per version, one board can never show a chance value below 10 %, because there are only 20 ways to split six runs. Over 29 boards, the same three orders of the grid trial give about 0.005 %, the lowest my 20,000 shuffles can show.
- **Our data:** The same order in both versions does not reduce noise. The correlation inside boards is -0.20, so treat runs as independent.
- **Our data:** 11 of 29 boards had the same count in every order. One order is enough there. Spend the time on boards that move.
- **From the 2026 chip flow study:** At least 10 pairs. A gain is "clear" only above the noise threshold, with a signed-rank test and 80 % of pairs in the same direction. New signal names sometimes moved results more than new seeds, so seeds alone can hide noise. For us, a shifted grid origin or a mirrored board could do the same job (inference).
- **Have it?** Partly. `scripts/compare_versions.py` tests one board at a time.
- **Cheap test:** Add the pooled test, then apply it to stored trials.

## 3. What sources agree on, and where they contradict us

- **Repair beats restart on hard cases.** On a crowded map with 300 robots, repair solved all cases and random restarts none. Restarts help near the limit of what is solvable, and then stop.
- **Restarts have a low ceiling for us (our data).** The best of three full runs has 538 open connections against a mean of 585, so 8 % fewer for three times the compute. Short starts inside 300 s would gain less. This supports the decision against a candidate portfolio in `ASSESSMENT.md`.
- **Do not accept a worse result blindly.** OpenROAD and MAPF-LNS2 check each repair. The ejection method allows a worse state for a time but can return. Our legalisation does neither.
- **Slow cost growth.** Rubin and DeHon, Zha and Li, Potter, BFG-R and PathSteiner all point away from fast growth. We are at 1.6.
- **No single removal rule wins.** Mixing three rules solved 88 % of the hardest robot cases. The best single rule solved 76 %, and random choice 48 %. Useful sizes are about 8 to 16.
- **Random cost weights are dangerous.** In the offline learning study they were worse much more often than better, and good weights for one design often failed on another. So use variants only inside a repair with undo.
- **Wide first.** Our legalisation sorts by number of pad cells, not by width (`route.py:1642`). A sort by width is a one-line trial for struggle 3.
- **History should fade or start late.** OpenROAD decays it (0.95 to 0.999). PathSteiner got shorter wires when it switched history off in its first stage. Ours never fades. The evidence is on wire length and convergence, not on boards.

## 4. Dead ends and unopened sources

**Dead ends**
- **GPU detailed routers for chips, and GPU group repair for robots:** I found none. The nearest is GPU [track assignment](https://yibolin.com/publications/papers/ROUTE_ICCAD2025_Zhao.pdf) (2025), which needs fixed tracks.
- **[DiffRouter](https://arxiv.org/pdf/2610.33510) (Oct 2026):** Gradient-based global routing for FPGAs. Conflicts still go to a normal router.
- **Exact solvers:** [MonoSAT](https://www.cs.ubc.ca/labs/isd/Projects/monosat/sam_bayless_thesis_2017.pdf) finds ball grid escapes with fewer layers than layer-by-layer routing, and can prove a layer count minimal. The largest part took almost 2 hours. [BonnRoute](https://ispd.cc/slides/2026/protected/slides_4_3.pdf) uses integer programming only for the hardest small cases and calls it slow.
- **Ship pipes and cable harnesses:** Mostly ordering, one pipe at a time. Harness work rewards shared paths, the opposite of our problem.
- **Better starting trees (PathSteiner):** About 6 % less wire. No evidence on completion.
- **Congestion-aware first round:** VPR's maintainers [proposed it](https://www.github.com/verilog-to-routing/vtr-verilog-to-routing/issues/2494) in 2024 and closed it in 2026 without a result.
- **Learned rip-up choice:** Needs trained models, and the abstracts show chips only.

**Could not open**
- Zha and Li, full text (403). This is the most useful gap: it bears directly on technique C.
- Keith So, FPGA routing with congestion compared before length (ISPD 2007 and thesis, 403). A search excerpt claims 18 new solutions to instances that were unroutable before.
- The AIR and VTR 8 papers (404, timeout).
- "Pre-loading congestion information" for FPGAs, 2022 (403).
- Reinforcement learning for window selection, DAC 2025 (403).
- The first use of robot conflict search for circuit boards ([2025](https://dl.acm.org/doi/abs/10.1016/j.vlsi.2025.102533)): search result only.

**Suggested order:** read `rip_limit` and replay the stall rule on stored reports first, because both need no GPU. Then C, then A and B inside Proposal 1A, all judged with E.
