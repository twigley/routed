# Blind review 1

**In short.** The five lists hold about six distinct ideas, nearly all of them known. Every test is on toy grids. Two ideas deserve building effort: judge several placements with a short real route, and move parts by router prices. Two cheap measurements should come first. The gap graph, the frozen supply trunk and the "exact flow" should go.

I read Cypress, InstantGR, GRADPlace, the SAT paper, the cut theorem and Monderer-Shapley in part, and the other linked papers as abstracts or search results only. The dblp, UCSC and ASP-DAC 2008 links did not open for me. I cannot check the authors' own toy results.

## 1. The documents

| List | Soundness | Usefulness | Best point | Worst fault |
|---|---|---|---|---|
| P | 5 | 6 | Gives results against each idea; insists on real via size and on no round cap | Reports the restart result selectively (fault A) |
| Q | 4 | 5 | Best rules for a fair test | Three citations do not support their claims (fault D) |
| R | 7 | 8 | The only list with the two results that undo the supply-net idea (fault B) | Ranks restarts first at 65 %, although a restart gained nothing on its own most realistic bench |
| S | 5 | 6 | Via-size sweep as a one-day measurement | Its boldest claim (idea 4) rests on its weakest evidence |
| T | 6 | 7 | The placement portfolio, and the admission that it ties with price moves | The portfolio has 8 netlists and one code base, and was not tried on the harder bench |

### Faults that matter

**A. Restarts are oversold.**
- On the bench with fixed connectors and a wide rail, R says that a restart left the ordinary placement at 11 of 30. That is 0 of 19 failures fixed, so the true rate there is probably below 15 %.
- P reports "14 of 30 became 18" from what looks like the same bench. By R's numbers, that is the arm whose parts were already moved by prices. P does not say so.
- Q, S and T say only that 10 netlists were never routed.
- P claims "at least half" of open boards finish. Its own cases (c) and (d) give 28 % and 35 %.
- Most of the good numbers come from boards built to have an answer. There, every failure is a search failure by design. Real open boards are not selected that way.

**B. The supply-net evidence is not what four lists say it is.**
- P, Q, S and T lean on "11 boards routed, 22 with the rail removed". S and T add "as if on a plane".
- R did the honest version: rail on an inner plane, one real via beside each pad. Result: 12 of 30, not 22.
- P, Q and T also offer "route it first as a trunk". R tested that: 1 of 30, against 11.

**C. Price moves have a rival that four lists do not mention.** T reports that the best of 13 placements, judged by a 6-round route, leaves 1.9 conflicts against 2.1 for price moves, at similar time. P, Q, R and S omit this. The best result for price moves (11 to 18 boards, p = 0.04) is one bench of 30, after many ideas were tried. It is promising, not proven.

**D. Citations that do not carry the claim.**
- Q cites [arXiv 2401.10703](https://arxiv.org/pdf/2401.10703) for "flow for escape routing is standard". The paper is about proofs for SAT solvers. It says in passing that max-flow solves the *single-layer* case. It then says that the multi-layer case is hard because vias are wider than wires. That is evidence against Q's idea.
- T cites Bayless et al. for "flow is exact". The title is "Scalable, high-quality, *SAT-based* multi-layer escape routing".
- Q cites [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf) for batching only nets whose boxes do not overlap. Its contribution is the opposite: it batches nets whose boxes do overlap, if their route graphs do not.
- Q calls [RoutePlacer](https://arxiv.org/abs/2406.02651) a placer with router feedback. It uses a trained network in place of the router.
- R, S and T cite [Monderer and Shapley](https://tildesites.bowdoin.edu/~mirfan/files/3210/Monderer_Shapley_1996_Potential%20Games.pdf) for damping. The theorem covers a fixed game and the average of *all* past moves. It promises an equilibrium, not a legal route. A 0.5 running average with rising prices is a different process.
- Sound: the cut theorem, the FCCM 2025 paper and Cypress say what the lists report.

## 2. The distinct ideas

"Chance" is my probability that the idea helps a good existing GPU grid router on real boards.

| Idea | Lists | Status | Evidence (0-5) | Chance | Verdict | Why |
|---|---|---|---|---|---|---|
| Placement portfolio, judged by a short real route | T | Known, underused | 2 | 45 % | KEEP | Simple, suits a GPU, uses the real goal as judge. [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) also searches many settings, but picks by wire length |
| Router prices move parts, by jumps | all | Known for chips, underused for boards | 3 | 35 % | KEEP | Two benches and good controls, but it must beat the portfolio |
| Measure how via size limits completion | P, R, S | Known, underused | 3 | 55 % (that it changes a decision) | KEEP | One day of work; tells you what to build |
| Via-room term in the placer | P, R, S | Known, underused | 1 | 20 % | TEST CHEAPLY | Only if the sweep passes; no test of the term exists |
| Router seeds or longer runs as a batch | all | Known | 3 | 30 % | TEST CHEAPLY | A fair baseline, not an idea |
| Supply nets on a pour or plane first | P, Q, S, T | Known; common practice | 1 | 25 % | TEST CHEAPLY | Only if the router now routes rails as tracks |
| Supply trunk first, then frozen | P, Q, T | Known | 1, against | 5 % | DISCARD | 1 of 30 against 11 |
| One "exact" flow or assignment for all supply vias | P, Q, S, T | Known | 0 | 10 % | DISCARD | Not exact: neighbouring via sites block each other through clearance, and stubs can cross |
| All nets move at once, with damping | all | Known, underused | 3, mixed | 15 % | DISCARD | Speed only. With real via size it solved fewer boards. It adds 2 to 5 times the vias |
| Gap graph as an estimator | P, Q, R, T | Known since 1985 | 1, mostly against | 10 % | DISCARD | The lists' own tests found the worst cut at 19 to 50 % full on failed boards |
| Gap-graph router | P, Q, R, T, as a later step | Known (rubber-band routers, TopoR) | 1 | 3 % | DISCARD | Months of work with a negative first sign |

### Notes on the table

- **Price moves are less new than they look.** The [ICCAD 2020 contest](https://api.crossref.org/works/10.1145%2F3400302.3415738) was "routing with cell movement", and a line of papers followed. No list mentions it. The board-specific part, whole-board jumps scored with the router's own distance maps, may be new.
- **Price moves have a trap on real boards.** P, Q and T leave supply or plane nets out of the maps. A decoupling capacitor has only supply nets. It then has no pull at all and may jump away from its chip. Such parts must move with their chip or stay fixed.
- **Damping has a published relative that no list cites.** [SPRoute](https://csl.yale.edu/~rajit/abstracts/sproute.html) routes nets at the same time, detects livelock, then lowers the parallelism. On hard cases it was 4.5 times faster, with 7 % more overflow. T's claim that parallel routers batch only nets that do not overlap is therefore wrong. Reopen this idea only if a profile shows that the one-by-one net loop takes over half of the run time.
- **The gap graph test is weak in both directions.** The negative results used coarse blocks and rectangular cuts, not pad-to-pad gaps. The theorem holds for one layer with the topology already fixed, which is the part that a router must find.
- **"Repair never works" is not shown.** The lists tested windows with frozen ends and re-planning of net groups. They did not test shove repair, which slides existing tracks aside.

## 3. My shortlist

Use the same 10 real boards throughout. All must end with open nets. Give every arm equal total time. Use 3 seeds where seeds are not the subject.

1. **Diagnose the failures first, with a via-size sweep.** Route each board with vias at 70, 100 and 130 % of size. Also list which nets stay open over 4 seeds.
   - *Decides:* if open nets fall by 30 % or more from 100 to 70 % via size on at least 5 of 10 boards, via room is the limit. Then build the placer term.
   - *Decides:* if 60 % or more of the open nets are the same in all 4 seeds, placement or escape is the cause. Then stop work on restarts.
2. **Placement portfolio with a short route as judge.** Make 8 placements for each board. Score each with about 10 % of a full route, then route all 8 fully once, to test the judge.
   - *Decides:* a median rank correlation of at least 0.5 between short and full route, **and** 30 % fewer open nets than one placement given the same total time. If the correlation is under 0.3, drop it.
3. **Price moves, against the portfolio and not against the plain placer.** Fixed connectors; decoupling parts tied to their chips.
   - *Decides:* 20 % fewer open nets than the portfolio, and better on at least 7 of 10 boards. If they tie, keep the portfolio: it is less code.
4. **Supply copper before signals,** only on boards where rails are now tracks. Count the real stubs, vias and pour islands. Never score "net removed".
   - *Decides:* 30 % fewer open signal nets in total, no open supply pad, no new rule error.
5. **Four router seeds as one batch,** against one run with four times the rounds. Item 1 already gives most of the data.
   - *Decides:* 3 or more of 10 boards finish: ship it. None or 1: stop. 2: run 10 more boards.

Start with items 1 and 5, which share runs.

## 4. What is missing from all five

- **Real boards.** Each list admits that it used none. None mentions the open sets. [PCBWorld](https://arxiv.org/abs/2607.05915) has 679 real KiCad boards with rule-checked scores. The small Cypress set (41 to 476 parts, modelled on commercial designs) is open too. More toys are not worth paying for.
- **Better trees for nets with many pins.** R cites the [FCCM 2025 paper](https://infoscience.epfl.ch/handle/20.500.14299/247877) to show that negotiation fails. It leaves out the cause that the authors found: greedy pin-by-pin routing builds wasteful trees. Their simple fix cut wire length by 6.4 %; the abstract does not claim better completion. It is cheap to try, and I would put it sixth.
- **Fanout as its own stage.** Fine-pitch parts need planned escapes before general routing. S gives this one line.
- **Congestion-driven spreading as a baseline.** Chip placers inflate parts where the router reports congestion. The lists tested *uniform* spacing and pad density. That is not the standard method, so price moves have not met their strongest simple rival.
- **More freedom for the same netlist.** Use of the back side, pin and gate swaps, and narrower tracks near pads may free more room than any price formula.
- **Differential pairs, length matching and return paths.** No toy had them. In [PrimePCB](https://www.alphaxiv.org/abs/2612.31262), 44.1 % of boards that passed the 2D rule check still failed physical rules, mostly broken ground returns and connector clearance. "All nets routed" is not enough as a score.
- **Placement rules that jumps can break.** Decoupling distance, power loops, heat and assembly. A mover that sees only router prices will trade these away without a warning.
- **Cost on a real grid.** One full-board wavefront per pin, 12 times, is trivial on 64 x 64 cells. On a fine board grid it may cost more than several full placements. No list estimates it.
