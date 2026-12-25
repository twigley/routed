# Reviewer 3: blind review of lists R, T, Q, S, P

**Overall.** The five lists are nearly one list. They quote the same toy runs (identical numbers), so their agreement
adds nothing. No idea is new in principle. Two are worth real time: judge many placements with a short route, and
router seeds as the bar to beat. The rest are cheap tests or should go.

Facts I checked that matter most:

- **Seeds have a real-board number, and all five lists missed it.** In [PCBWorld](https://arxiv.org/pdf/2607.05915),
  Freerouting passes 75 % of 99 small real boards with one run and 80 % with the best of five; on 10 medium boards
  64 % and 78 %. So four extra runs close about 20 % and 39 % of the failures, not "half".
- **The supply-rail idea is contradicted inside the set.** R reports, on what looks like the same bench: rail routed first and
  frozen, 1 of 30 (11 when negotiated); rail on a plane with one via per pad, 12 of 30. T, Q, S and P sell the idea
  with "22 of 30 with the rail removed" and do not mention either result.
- **The price-moves idea has a tie that only T reports.** Best of 13 placements, judged by a 6-round route, left
  1.9 nets against 2.1 for price moves, in similar time. R, Q, S and P compare only with longer annealing.
- **The discarded crossing term has real-board evidence.** [NS-Place](https://arxiv.org/pdf/2210.14259), 14 PCB designs,
  routed with FreeRouting: about 75 % fewer rule violations plus unrouted nets than the same flow without the net
  separation term. All five lists threw this family out on toy results.

## 1. The documents (read in the order R, T, Q, S, P)

| List | Sound | Useful | Best point | Worst fault |
|---|---|---|---|---|
| R | 8 | 7 | Prints results that hurt its own ideas: rail frozen 1 of 30, plane with vias 12 of 30, restart gains 0 of 19 on the most realistic toy | Omits the portfolio that ties with idea 2. Gives restarts 65 % although its best bench shows no gain. Its [FCCM 2025](https://infoscience.epfl.ch/handle/20.500.14299/247877) source blames poor route trees, not net order, so it does not support restarts |
| T | 7 | 8 | The router-judged placement portfolio, and the honest tie with price moves | Idea 4 offers "a wide trunk routed first and reserved", which scored 1 of 30. It cites a SAT paper (Bayless and others) as proof that a flow is exact |
| Q | 6 | 6 | Notes that 14 of 17 routable failures had no fix inside a 9 x 9 box: many nets must shift together | Its escape-flow link ([2401.10703](https://arxiv.org/pdf/2401.10703)) is a paper on SAT proofs. That paper says the flow is optimal on one layer and that wide vias make several layers hard: the opposite of the use made of it. Says "gradient steps fail" next to GRADPlace, a gradient method with published gains |
| S | 6 | 6 | Via-size sweep: one day, clear stop rule | Claims that supply removal beats any placement change, from one test that deleted a net. Its "exact" source is for *ordered* escape, the reverse of interchangeable targets. Ranks a speed idea second |
| P | 5 | 5 | Good negative controls; admits that some baselines were under-annealed | Claims that one restart finishes "at least half"; its own rows give 28 % (13 of 46) and 35 % (7 of 20). Row (e) shows only the priced arm (14 to 18); R shows that the plain arm gained nothing. Idea 4 is three ideas, one of them refuted by R |

Faults common to all five:

- **The 40-netlist result is not at equal restarts.** Price moves gave 20 to 30 boards, but one restart alone gave
  20 to 27. No list says what price moves give after a restart there. The fair result is the 30-netlist one (11 to
  18, p = 0.04), which is one of several measures looked at.
- **The tests are too weak.** "3 of 5 boards improve" happens by chance half the time, "4 of 5" 19 % of the time.
- **The fat via is too fat for via beside via.** Exclusive 3 x 3 cells put via centres 3 track pitches apart. A 0.6 mm
  via with 0.2 mm track and clearance needs 2.0; a 0.45 mm via at 0.127 mm rules needs 2.3 (my arithmetic). This
  overstates via shortage, on which three of the ideas depend.
- **Fictitious play is over-claimed** (R, T, S). The theorem is for a fixed game and a true long-run average. The
  lists use a fixed 0.5 blend while prices rise, and an equilibrium is not a legal routing.

## 2. The distinct ideas

Probability = helps a good existing GPU grid router on real boards.

| Idea | Status | Evidence 0-5 | Prob. | Verdict | Why |
|---|---|---|---|---|---|
| Several router seeds, longer runs (all) | Known, common practice | 3 | 55 % | KEEP, as the baseline | Closes 20 to 40 % of failures on small real boards. Not an invention; it is the bar for everything else |
| Many placements, each judged by a short route (T only) | Known, underused | 2 | 45 % | KEEP | Least code, no new theory, tied with the clever method. One bench, 8 netlists |
| Router prices move parts by jumps (all) | Known in chips, underused on boards | 2 | 30 % | TEST CHEAPLY | Never shown to beat the portfolio. The chip relative [CR&P](https://past.date-conference.com/proceedings-archive/2022/html/0201.html) gained 2.06 % vias and 0.14 % length. Jumps break part groups |
| Via-size sweep, as a measurement (R, S, P) | Known | 2 | 45 % that it changes a decision | TEST CHEAPLY | One day; tells if via room is the limit |
| Via-site count as a placement cost (R, S, P) | Known but underused | 0 | 25 % | TEST CHEAPLY, only if the sweep passes | The cure is untested; uniform spacing hurt |
| All nets at once with damping (all) | Parts known (averaging, random subset) | 2 | 20 % | TEST CHEAPLY, last; speed only | 2 to 5 times the vias, no many-pin nets tested, the best rule changed with the bench |
| Pour or plane for supply nets (T, Q, S, P) | Common practice | 1 | 35 %, only if pours are missing | KEEP as a feature check | Every board designer does this. Not an idea |
| Wide rail routed first and frozen (T, Q, P) | Known | 1, against | 10 % | DISCARD | 1 of 30 against 11 |
| One min-cost flow from pads to via sites (T, Q, S) | Known for one layer | 0 | 10 % | DISCARD | Neighbour via sites exclude each other. A plain flow cannot state that, so "exact" is false |
| Gap graph as an estimator (all) | Known since the 1980s; the theorem is quoted correctly | 1, against | 10 % | DISCARD | Their own failures had cuts at 19 to 50 %. A finished board under capacity proves nothing |
| Net crossing or net separation term (thrown out by all) | Known but underused | 3, mixed | 35 % | TEST CHEAPLY | NS-Place is strong, but with one weak router; [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) matched, not beat, humans on routability and had no routed ablation; toys fell from +10 to +4 to 0 |

I agree with these discards: soft paths at toy scale, inflate then shrink, thin vias first, window repair as the
finisher, layers from straight-line crossings, small steps on a coarse grid. The soft-path verdict holds only for
these toys: [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) reports 1 to 4 % shorter wires with it in chip global routing.

## 3. My shortlist

**1. Seeds and longer runs, on real boards with a known answer.** Take finished boards, remove the tracks, and keep
20 that the router does not finish. Compare 4 seeds and 4 times the rounds with one run.
*Decides:* seeds close 25 % or more of the open nets: ship it as the default. Under 10 %: the failures are
structural, and work goes to placement, fanout and rules. Two to three days.

**2. Placement portfolio with a short route as the judge.** First check the judge. 5 boards, 12 placements each: score with a
short route and with a full route.
*Decides:* median rank correlation 0.5 or more, and the judge's pick has 30 % fewer open nets than the median
placement. Below 0.3, stop, **and drop number 3 too**, because it uses the same short-route signal. Two to three days.

**3. Price-driven jumps.** Only after number 2 passes, and against number 2, not against annealing. Keep functional groups together (a
decoupling capacitor stays at its pin). 10 boards, equal wall time, equal seeds.
*Decides:* 20 % fewer open nets in total than the portfolio, and better on 8 of 10 boards (5 % by chance). Otherwise
keep the portfolio. One to two weeks.

**4. Net separation term with free rotation in the placer.** One extra cost in an existing placer. 10 boards, term on and
off, equal seeds, same router.
*Decides:* 20 % fewer open nets, or 15 % fewer vias with no more open nets, on 8 of 10 boards. Three to five days.

**5. Via-size sweep.** Same boards and placements as number 1, via at 70, 100 and 130 %, tracks unchanged.
*Decides:* open nets at 70 % are under half of those at 100 %: write the via-site cost, or offer smaller vias. A
change under 10 %: drop the subject for that board class. One day.

Do them in the order 1, 5, 2, 4, 3. Damped batching is not on the list: first profile the real router. If the net loop is
under half of the run time, or batches of non-overlapping nets already fill the GPU, forget it.

## 4. What is missing from all five

1. **Real boards.** PCBWorld-Bench offers 679 open KiCad boards with
   legal human tracks: a "known answer" set without toys. On its 292 large boards the best of five Freerouting runs
   passes only 48 %.
2. **A warning from a real GPU router.** In the same paper OrthoRoute, a GPU negotiated router, passes 2 % of the
   small boards against 80 % for Freerouting. (Its author says that it is not a general router.) Pad access and rule
   legality can matter far more than any idea here.
3. **Better trees for nets with many pins.** The FCCM 2025 paper, cited by R, finds that greedy connection-by-connection
   trees cause failures on solvable problems; a simple fix cut wirelength by 6.4 % (FPGA, not boards). First test:
   re-route whole trees of the many-pin nets in the last 20 % of rounds on the 20 failed boards; keep it if open
   nets fall by 15 %. It is my first reserve.
4. **Shove:** pushing tracks and vias aside. Q's finding (14 of 17 repairs need more than a 9 x 9 box) points there.
5. **Fanout and pad access as a planned stage:** fine-pitch escape, neck-downs, dog-bones, vias in pads.
6. **Real placement rules:** decoupling, crystals, thermal parts, connector side, height, the second side of the
   board. They remove most of the freedom that jumps need.
7. **Free variables in the netlist:** pin, gate and connector swap.
8. **Differential pairs and length matching.** No toy had them. A result on open nets alone can be useless.
9. **Broken pours.** Two-layer tests must count cut ground pours, or "more nets routed" can mean a worse board.

**Limits of this review.** I read the main sources, not all of them. I could not open the Monderer and Shapley file or
the dblp record; for those I relied on secondary sources. PCBWorld selects the best of five by its own score, and its
medium sample is 10 boards. The probabilities are judgement.
