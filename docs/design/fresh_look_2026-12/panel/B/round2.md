# Panel member B: round 2

## 1. The other members

### A

- **Strongest:** A1 with its by-product. T1b is the best-controlled placement test of the panel (40 netlists, same
  spacing in both arms, sign test). The finding "board size did not matter, only part spacing" is new: room for vias
  is a placement variable.
- **Strongest objection:** D's fact (a planar netlist can be drawn without crossings for any positions) means that
  a crossing term cannot create or destroy a legal topology. It only shortens detours. E's T5 found 20 to 49
  straight-line crossings on boards that need none. C raised full routing from 66 % to 91 % while crossings fell
  6 %. So the count is a rough signal, and T1 (thin vias) shows no gain in completion at all.
- **Not carried:** "predicts router effort twice as well as HPWL" (0.40 to 0.46 against 0.20). All three numbers
  are weak, and C and D measure 0.75 to 0.88 for plain length. The difference is the spread of the sample, not the
  score. Also "benchmark maker, 80 % useful": such boards carry the style of the router that made them.

### C

- **Strongest:** C1. It is the best-tested idea of the panel and it is my B4 done on cells, with the controls I
  would have asked for (prices off, random moves).
- **Strongest objection:** on the tight board the gain is 22 % to 28 %. Those are the boards that fail. The
  argument "first-order effect, not a stand-in" holds for small moves, and C found small moves useless (66 % to
  71 %). What works is whole-board re-placement guided by a priced map. That is a heuristic, not a gradient.
  One control is missing: the same router calls spent on fresh annealed placements, best kept.
- **Not carried:** C2 "removes the need for net ordering". My round 1 data: averaging solves 50 % and 33 % when a
  cell holds four tracks, against 100 % sequential. C's coin-flip result (5 %) conflicts with D (32 of 40 against
  36 of 40) and with mine (64 to 97 %). One bench has a bug or a very different regime.

### D

- **Strongest:** D1. No step size, and it matched sequential in D's bench. D's framing fact (Pach and Wenger) is
  the most useful piece of theory in the five reports.
- **Strongest objection:** it does not carry to a tight topology. I ran it (section 2): 56 to 93 % against 83 to
  97 % sequential on one layer. Reason: nets outside a conflict never move, and there they must.
- **Not carried:** D5 "a naive force failed". The force fired 0, 0, 0, then 1, 0, 2 moves on six boards. A method
  that did not act cannot refute C1. D2's 0.95 correlation: D says himself that the scores did not differ at the top.
- **D3 against D's own fact:** if every placement admits the planar routing, the sketch buys only short wires and
  room. D's data say that plain wirelength already picked the best placement on all 11 boards.

### E

- **Strongest:** T3. At 60 % fill: thin vias 24 of 24, no vias 6 of 24, fat vias 14 of 24. This says where the
  difficulty is: not "many paths at once" but the cost of a layer change. T1 (a rectangle cut explains 20 of 22 failures, no
  false alarm) is the only test of a proof method in the panel.
- **Strongest objection to E2:** E's own numbers. Thin-via runs use 10 to 22 vias, successful fat-via runs 2 to 5.
  The thin answer is a different topology. Three tests (A T2, E T8, my experiment 2) show that "solve the easy
  world, then tighten" stalls when the topology must change.
- **Not carried:** E4. The 20 proofs are for random boards that are too full. For boards that are routable but
  unsolved (T7), the cut proves nothing. Theory agrees: on one layer the flow bound can be wrong by √n (A's
  citation). E8 "robot methods do not beat PathFinder" rested in round 1 on E's own simplified re-planning only; my
  experiment 3 now supports it.

### Where the tests agree and conflict

| Topic | Tests | Reading |
|---|---|---|
| All nets move at once, no rule | B, C, D: 0 to 45 % | dead |
| A stay rule repairs it | B2, C2, D1 | yes; the rule depends on the regime |
| Soft or Gibbs paths | B and D7 negative; C7, E7 untested | drop for routing |
| Shrink from a loose start | B7, A T2, E T8 negative on dense boards | drop as a flow |
| Crossing term | A T1b yes; C small; D none; E T5 warns; B one netlist | cheap add-on |
| Router prices move parts | C1 yes; D5 no (weak) | C leads |
| Repair by re-planning | E T2 and T4, C4, A T3, my experiment 3: all negative | negotiation is hard to beat |
| Gap graph (A4, B1, C3, D4, E1) | none | five votes, zero tests |

## 2. Open disputes

1. **Exact windows** (A7, B5, C4, D6, E3): five proposals, no test. I ran it (below).
2. **Which stay rule** (B2, C2, D1). I ran D1 in my bench (below).
3. **C1 against D5:** C1 against fresh placements at equal router calls, on the tight board (C).
4. **Coin flip, 5 % (C) or 80 % (D):** one shared board file (C and D).
5. **A3 and D2 against E T5:** layers chosen from *routed* crossings, on E's fat-via boards (D).
6. **E2 against direct fat-via routing** (E).
7. **Gap graph:** needs real boards (A4's estimator test). Not possible under the panel rules.

### Experiment 3: exact repair around the last conflict (`exp3_window.py`, `exp3b_subset.py`, `exp3_prediction.txt`)

Bench of round 1: 24 x 24, one layer, about 42 nets, 71 % fill, every problem routable by construction. The
sequential router failed on 17 of 122 problems in 150 sweeps (1 or 2 overused cells left). On each failure I tried:

- **Box:** remove every net piece inside a box around the conflict; the cells where pieces cross the box edge stay
  ("frozen ports"). Solve the box exactly (integer program in SciPy, 30 s limit). Check the whole board.
- **Net group:** remove the k nets nearest to the conflict completely; all other copper stays. Solve exactly.
- **Controls:** the router again with another seed; the router for 600 sweeps.

**Predicted before the run** (file with date): a box of margin 4 repairs about half; a large box (margin 9; I
ran 8) about 80 %; net groups of up to 4 repair about 40 %.

| Repair | Repaired | Proven impossible | Time-out |
|---|---|---|---|
| Box, margin 2 (5 x 5 around one conflict cell) | 0 of 17 | 16 | 1 |
| Box up to 9 x 9 (14 % of the board) | 1 of 17 | 14 | 2 |
| Box up to 13 x 13 (29 %) | 3 of 17 | 4 | 10 |
| Box up to 17 x 17 (50 %) | 5 of 17 | 0 | 12 |
| Up to 4 nets removed | 1 of 17 | 14 | 2 |
| Up to 8 nets removed | 2 of 17 | 4 | 11 |
| Up to 12 nets removed | 4 of 17 | 0 | 13 |
| Router again, other seed | 11 of 17 | | |
| Router, 600 sweeps | 15 of 17 | | |

My predictions were far too high. What the result says:

- The last conflict is not local. In 14 of 17 cases the 9 x 9 box has no solution. In 14 of 17 the 4 nearest nets
  have no new routes. The repair needs many nets to shift, some far away. The plain router finds that shift when it
  runs longer.
- **A window proof is true for the window and false for the board.** All 17 boards are routable. A flow that
  turns such proofs into placement rules (A7, C4, D6, E3 with E4) would teach the placer false rules.
- Limits: one layer and one track per cell, the tightest case. Large boxes timed out in my general integer solver;
  a SAT solver may reach further. With cheap vias the picture may differ.

### D1's rule in my bench (`exp1_mis.py`, `exp1_final_mis.txt`)

D1: nets on no overused cell stay; of the others, a random maximal set that fits stays; the rest take new paths.
**Predicted:** equal to sequential and at least as good as my averaging at one track; the best rule at four tracks.

| Cells hold | Fill | Sequential | Averaging (mine, C2) | D1 | D1, all nets search |
|---|---|---|---|---|---|
| 1 track | 51 % | 97 % | 97 % | 81 % | 93 % |
| 1 track | 71 % | 83 % | 77 % | 56 % | 70 % |
| 4 tracks | 66 % | 100 % | 0 % (50 % retuned) | 100 % | 53 % |
| 4 tracks | 85 % | 100 % | 0 % (33 % retuned) | 97 % | 10 % |

Half right. D1 is the best parallel rule where a resource holds many tracks, with no tuning (my two rules: 100 %
and 87 %). On a tight single layer it is clearly worse than sequential and than averaging. Experiment 3 gives the
reason: nets outside the conflict must move too.

## 3. My list, revised

**Dropped**

- **B7, shrink flow.** Three independent negative tests. A's squeeze pass can stay as a post-pass.
- **B5, exact repair of the last conflicts.** My own test refuted the local form. The finisher that worked is
  "more sweeps". I no longer support A7, C4, D6 or E3 in the frozen-port form.
- **B3 in its full form** (embed first). D's fact and E's T5 remove the argument.
- Soft paths, also as C7 and E7: two negative tests (mine, D7).

**Merged**

- **B2 + C2 + D1: parallel negotiation with a stay rule chosen by regime.** Many tracks for each resource, or
  cheap layer changes: D1's rule. One track and tight topology: averaged occupancy, with all nets searching.
  Three independent tests: the most mature idea of the panel.
- **B4 into C1.** C tested it; I did not. The gap-level form (exact gradient) is also A4 and E5.
- **B3's cheap form into A1:** crossing term plus via room. E2's "vias as small parts" belongs here too.
- **B1 + A4 + C3 + D4 + E1: the gap graph.** Agreement of five people who read the same papers is not evidence.
  First step: A4's estimator test on real boards. Experiment 3 adds an argument, not a test: the missing move is
  "shift a bundle", one step on gaps and many on cells.

**Kept**

- **B6, flows for interchangeable nets.** Nobody else has it. Still narrow, still untested.

**My order now:** (1) parallel negotiation with the regime rule; (2) price-guided placement (C1) with the crossing
and via-room terms (A1); (3) gap graph, estimator first; (4) B6.

## 4. One question to each member

- **A:** Run A7 as planned on your failed toy runs, and log for each "impossible" window whether the whole board
  was routable (your T2b boards are). What share of the proofs is false for the board?
- **C:** On the 38 and the 36 board, does C1 beat the same number of router calls spent on fresh annealed
  placements with the best kept? If not on the 36 board, where does C1 help that a wider part spacing does not?
- **D:** Run D1 on your bench with no vias, or with 3 x 3 vias. Does it still match the sequential router, or does
  it fall as in my single-layer test?
- **E:** Show that "thin vias first, then grow" reaches a legal fat-via board more often than direct fat-via
  routing (14 of 24). Your thin runs use 10 to 22 vias and the fat successes 2 to 5: why is the thin answer a good
  start?
