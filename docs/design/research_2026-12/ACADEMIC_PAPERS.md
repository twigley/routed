# Academic papers on board and package routing

Status: design note (reference), 2026-12-24. For developers. A search of outside sources by an AI agent. We ran no router for it, and we did not
open the sources again. The [summary](README.md) has the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. "Our data" is `trials/grid_cells/rows_3.jsonl`.

**Main finding.** [Dense boards](DENSE_BOARDS.md) and [Neighbouring fields](NEIGHBOURING_FIELDS.md) expect little from sharing a net's own copper
during the negotiation. Neither study read that source in full. Its evidence is about convergence, not only wire length (technique B).

**Limits.** Work from Japan, Russia and Korea is covered thinly.

"Text" means that the extracted text was read, sometimes without the appendix. "Page" is a page through a summarising tool.

## 1. Best sources

"Text" = I read the extracted text, sometimes without the appendix. "Page" = read through a summarising tool. "Abstract" = abstract only.

| Source | Date, type | Read | Idea for us |
|---|---|---|---|
| [Guaranteed Yet Hard to Find](https://infoscience.epfl.ch/handle/20.500.14299/247877) (code BSD-3) | 2025, FPGA paper | Text | Negotiation fails on solvable problems because net trees grow |
| [IPAG slides](https://www.aspdac.com/aspdac2024/archive/pdf/9D-3.pdf) | 2024, chip router | Text of slides | Keep old routes, then choose the best set together |
| [Selecting Nets to Rip Up via SAT](http://www.cse.cuhk.edu.hk/~byu/papers/J166-TCAD2026-SATRoute.pdf) | 2026, chip paper | Text | Rip only the nets that cannot coexist |
| [Whole-Route Planning of a Memory Bus](https://arxiv.org/pdf/2610.35601) (code open source, by the KiCadRoutingTools author) | Oct 2026, preprint | Text | Decide all crossings and layer changes before copper |
| [Length matching for any-direction traces](https://arxiv.org/pdf/2407.19195) | 2024, DAC | Text | Dynamic programming places the bumps |
| [TopoR and ball grids](https://cloud.cta.ru/clouds/1/iblock/b82/b8216179e2451dbe2ee350416e12d5b2/200807044.pdf) (commercial, Russian) | 2008, vendor article | Text | Each ball owns one via place |
| [TopoR from the inside](https://www.electronics.ru/journal/article/112) (commercial, Russian) | 2010, vendor article | Page | Layers reassigned for all nets together |
| [Advances in PCB Routing](https://www.jstage.jst.go.jp/article/ipsjtsldm/5/0/5_0_14/_pdf/-char/en) | 2012, survey | Text | Best map of the classic work |
| [Negotiated congestion for escape](https://doi.org/10.1109/isqed.2010.5450514) | 2010 | Abstract | Solved 7 of 14 industrial cases |
| [Boundary routing](https://doi.org/10.1109/tcad.2010.2097173) | 2011 | Abstract | Hugging the edge solved all its cases |
| [Disjoint-path and golden-pin routing](https://doi.org/10.1109/DAC56929.2023.10247728) | 2023, DAC | Abstract | Chooses what to rip by minimum vertex cover |
| [MegaRoute](https://doi.org/10.23919/date64628.2025.10993225) | 2025, DATE | Abstract | Claims over 98 % routability on hundreds of real boards |
| [Complete PCB routing methodology](https://doi.org/10.1109/DAC18074.2021.9586143) | 2021, DAC | Abstract | Layers and escape order first; finished 7 commercial boards |
| [Power and signal routing with arbitrary widths](https://doi.org/10.1109/tcad.2025.3596537) | 2025 | Abstract | Wide and thin nets in one search |
| [Power rail routing](https://doi.org/10.1145/3649329.3663494) | 2024, DAC | Abstract | Rail width is a variable |
| [Rail-signal co-design](https://doi.org/10.1145/3770743.3804027) | 2026, DAC | Abstract | Rails and signals share one plan |
| [Revisiting PathFinder](https://doi.org/10.1145/3490422.3502356) | 2022, FPGA | Abstract | Variation between net orders falls by up to 96.2 % |
| [Two-stage routing with tree search](https://past.date-conference.com/proceedings-archive/2023/DATA/603.pdf) | 2023, DATE | Text | A cost near pads keeps them reachable |

## 2. Techniques most worth taking

### A. Keep every route found, then choose the best set together (struggles 1 and 5)

- **How:** each negotiation round finds new paths and we discard the old ones. IPAG keeps them. An integer program then picks at most one path per connection so that no two clash.
- **Evidence (measured, chips):** fewer violations than TritonRoute-WXL after every pass on the design shown. The solver took "only a fraction" of the time. No board evidence.
- **Have it?** No. `snap` (`route.py:1557` onwards) keeps one whole round. `COMMERCIAL_TOOLS.md` B picks only from the final state.
- **Fit (inference):** good. Clearance conflicts are pairwise, and the GPU already computes footprints. SciPy, which we use, includes a solver (`milp`).
- **Caution:** the SAT paper gave 3.8 % fewer violations than ripping everything, but its greedy version gave 1.2 % more. So "a greedy choice is enough" in `COMMERCIAL_TOOLS.md` needs a test.
- **Cheap test:** the `TRACE` hook (`route.py:1602`) already sees all paths each round. Save them on three dense boards. Offline, compare the largest legal set from all rounds with the largest from the last round only. **Stop if the gain is under 15 %.**

### B. Let a net reuse its own copper during negotiation (struggle 1)

- **How:** later connections of a net join its existing tracks, so the net takes less room.
- **Evidence (measured, FPGA):**
  - The authors restricted each net to a region that surely holds a legal solution. Negotiation still failed on 11 of 12 designs after 1,000 rounds.
  - Tuning the costs did not fix it.
  - Trying several branch orders and keeping the smallest tree raised the solved designs from 1 to 5 (their table; their text says 6). The rest fell to 3 to 12 overused nodes at the end.
- **Have it?** Only after legalisation (`_improve`, `route.py:2240`). Before that, each connection runs pad to pad on a fixed tree (`_mst`, `:119`), and `_costs` gives no discount on the net's own tracks.
- **This contradicts our notes.** `DENSE_BOARDS.md` expects little because only nets with three or more pads gain. From `corpus_table.csv` I calculate that such nets hold at least 49 to 71 % of the connections on eight dense development boards. That includes ground and supply nets, so the useful share is lower.
- **Fit:** good. Footprints are merged per net (`_net_foot`, `:838`), so shared cells really free space.
- **Cheap test:** first count open connections by pads per net, without plane nets. If nets with three or more pads hold under a third, stop. Otherwise make the net's own track cells cost 0.2 in the PyTorch path (`COPPERWAY_CORE=0` in both arms), with fixed rounds and three orders.

### C. Give each ball its own via place (struggles 1 and 2)

- **How:** TopoR treats the space between four balls as a cell. It assigns cells to balls optimally, and marks each as own, foreign or free.
- **Evidence:** vendor claim with one 1,020-ball example, no comparison. It says ordinary rip-up can block pads: 4 tracks escaped on one layer where 28 fit. Our data agrees on the place: 760 of 831 blocked connections stop at a pad.
- **Have it?** No. The proposed pad cost in the history map (`COMMERCIAL_TOOLS.md` C) does not price vias. I confirmed that the via cost has no history term (`route.py:1042`, `kernels.cu:319`).
- **Difference from our escape trial:** this reserves a place at a price and fixes no copper.
- **Fit:** one static map of owned places per via size, and one extra factor in the via cost.
- **Cheap test (CPU, saved boards):** for each connection blocked at a pad, ask if another net's via took its last legal via place, and if that net had another place. **Stop below 20 %.** The same matching also proves when balls outnumber via places.

### D. Place length bumps by dynamic programming (struggle 4)

- **How:** cut a straight run into small steps. For each pair of feet and each side, find the tallest bump that fits. Dynamic programming picks the best combination.
- **Evidence (measured by the authors):**
  - In four dense cases the mean length error was 1.3 to 1.8 %, against 8.7 to 14.2 % for Allegro's automatic tuning.
  - At the tightest spacing it added 327 % length, against 80 % with fixed positions.
- **Have it?** No. `_bump` (`route.py:2082`) tries three positions on six runs with one fixed width.
- **Fit:** runs on the CPU after routing, using our cost map to see what is free.
- **Cheap test:** on saved boards with length groups, compute the length each method could add. Correct the via length measure first (`DIFFERENTIAL_PAIRS.md`).

### E. Plan layers and crossings for a bus (struggles 1 and 2)

- **How:** the order of nets at both chips fixes which nets must cross. An exact solver places all crossings and layer changes, and the normal router follows.
- **Evidence (measured, two public boards):**
  - 51 nets with 80 vias, against 88 by the designer and 319 by the same toolkit without this step.
  - It took 290 s on a laptop.
  - It matches no lengths, and its constants were tuned on those two boards.
- **Have it?** No, but `guides.py` can carry such a plan.
- **Cheap test:** for pairs of parts that share eight or more nets, compare our vias with the paper's lower bound: 2 × (nets − longest run already in order). It assumes both ends on the same layer. **Drop it if we are within twice the bound.**

**Order:** the counts for B and C first, then A. All three need no GPU.

## 3. What sources agree on, and where they contradict us

**They agree**
- **Choose what to rip as a group.** Three separate works do this (IPAG, SAT, DAC 2023).
- **Protect pads from passing tracks.** TopoR, the 2023 tree-search router and EAGLE all do.
- **Power and signals belong in one search.** Three papers from 2024 to 2026 say so. I read only abstracts.

**They contradict us**
- **Escape and layer planning.** Most board papers plan these first and claim full completion. Our trial says a separate stage does not help. Their boards are private, and I could not check their numbers.
- **Negotiation alone.** On 14 industrial escape cases, negotiation and Allegro each solved 7, but together 11. A different method helped where neither did alone.
- **Fast cost growth.** In the constrained setting, growth of 1.3 per round left 58.7 % more overuse than a fixed factor of 5. We use 1.6.

**A sharper version of a planned test.** `DENSE_BOARDS.md` Proposal 3 guides nets along the designer's tracks at four times the cost elsewhere. Make the corridor hard instead. If our router then fails, and the rules match the designer's, space is not the cause.

## 4. Dead ends and unopened sources

**Dead ends**
- **Any-angle routing for packages:** 15.7 % less wire than a traditional router (2023). A [2024 router](https://doi.org/10.1145/3649329.3657371) with only 90- and 135-degree turns then matched it at 55 times the speed.
- **Integer programs for ball escape:** [MORE-Router+](https://numbda.cs.tsinghua.edu.cn/papers/isqed24_2.pdf) took up to 266 s on random cases, with the commercial Gurobi solver.
- **[3D LineExplore](https://pmc.ncbi.nlm.nih.gov/articles/PMC12913939/) (2026):** no rip-up, 98 % routed, and 87 vias on average against 25 for FreeRouting.
- **Joint layer reassignment to save vias:** exact for two layers, but on our pilot boards we already use fewer vias than the designers (`M10_REVIEW.md:74`).
- **Contests:** the ICCAD lists for 2012 to 2026 have no board problem. The nearest is bus routing on chips (2018).
- **Data sets:** [PCBBenchmarks](https://github.com/aspdac-submission-pcb-layout/PCBBenchmarks) has 11 boards with 15 to 99 nets, and a licence per board. Too small for us.
- **[UCSD PcbRouter](https://github.com/The-OpenROAD-Project/PcbRouter)** (BSD-3): a grid router with 20 rip-up rounds. The readme gives no results.
- **[Chinese bus-group routing](https://crad.ict.ac.cn/cn/article/pdf/preview/10.7544/issn1000-1239.202440069.pdf) (2025):** 100 % on its own cases, but only for groups of parallel nets.

**Could not open**
- **MegaRoute, full text:** the most useful gap, because it reports large real boards. The DATE 2025 archive does not list papers.
- **ACM pages (403), marked open access:** the 2026 rail-signal paper, [length matching by area](https://doi.org/10.1145/3795795) (2026), [Lin et al.](https://doi.org/10.1145/3394885.3431568) (2021) and Revisiting PathFinder. A person with a browser can probably open them.
- **UCSC rubber-band report** (certificate error), **Illinois theses** (403), and **Cologne via minimisation** (timeout).
- **A Japanese project (IPA, 2024)** that picks among candidate routes with an annealing machine, close to technique A: the text could not be extracted.
