# Panel member A, round 2

## 1. The other four

### B

- **Strongest idea:** B2 (all nets search at once, with damping). With C2 and D1, three separate benches agree:
  undamped fails (0 to 45 %), damped reaches the sequential router.
- **Strongest objection:** B's own table. No rule wins in both cases (averaging falls to 33 to 50 % with four
  tracks, random subsets to 64 % with one track), and sweeps grow up to 6 times. One layer, 2-pin nets, no vias.
  D1's rule matched sequential in D's bench; B must show that averaging beats it.
- **Claim that the evidence does not carry:** B1 cites "negotiation on coarse resources is easy (100 % in 7
  sweeps)". A four-track cell hides crossings, as B says. The test is silent on whether a gap-graph answer becomes
  legal copper. E's T5 shows that a plan fixed from coarse information can do harm (8 of 24 against 24 of 24).
- **B4** ("move parts down the gradient") conflicts with C's ablation: moves of 2 cells gave almost nothing.
- **Agreement:** B7 (1 win, 1 tie, 7 losses), my T2 (0 of 12) and E's T8 on dense boards. B's "area is not the
  limit, topology is" matches my "board size did not matter".

### C

- **Strongest idea:** C1 (price moves): the largest tested effect in the panel, with two good controls.
- **Strongest objection:** the gain is on 5 of 15 netlists (10 equal; sign test p = 0.06; the 45 runs are 3 router
  seeds on 15 netlists). It nearly goes away on the tighter board. Thin vias, 2-pin nets. The theory ("first-order
  effect of a move") does not fit the ablation: first-order reasoning supports small moves, and those did nothing.
  My test R1 (section 2) answers the statistics: C1 replicates.
- **Claims that the evidence does not carry:** C2's coin flip (5 %, sequential 65 %) conflicts with D (32 of 40,
  sequential 36) and B (64 to 97 %, sequential 83 to 97 %). The averaging weight was tuned on 4 of the 10 test
  netlists. C7 (Gibbs routing) is contradicted by D7 and by B's soft paths.
- **C3** (topology at zero width, then inflate) is "decide in an easy world, then tighten". Three benches tested
  that family (my T2, B7, E's T8). It failed on dense boards each time.
- **Crossings as a predictor:** C: length 0.75, crossings 0.73. Mine: crossings 0.40 to 0.46, length 0.20. D: length
  picked the winner on all 11 boards. My placements were all annealed (short); C's and D's were mixed. So crossings
  separate among short placements, and length separates across all. The crossing term is a second step, not a
  replacement.

### D

- **Strongest idea:** D1 (a random independent set of nets stays, the rest move). 40 boards at two densities: same
  boards solved and same rounds as sequential. The best-supported parallel rule.
- **Strongest objection:** it adds 16 to 38 % vias. D calls this quality. With vias of real size it is completion
  (E's T3, my T1b). With 3×3 vias and nets of 3 to 4 pins, more nets touch each other, fewer can stay, and the rule
  moves toward one net at a time.
- **Claims that the evidence does not carry:** D2's 0.95 correlation is about a placement score, not about the
  two-stage router. D5's "naive force failed" tested only small moves, and 3 of its 6 boards were already fully
  routed; it does not contradict C1. D3 leans on Pach and Wenger, but three benches show that a topology chosen
  without geometry is poor when room is short.
- **Agreement:** D7 (soft routing fails) and B's soft paths end my idea 8.

### E

- **Strongest idea:** the frame plus T3: via size alone moves PathFinder from 24 of 24 to 14 of 24 on boards that
  need no via. My toy shows the same: with 1-cell vias every board routed, with 3×3 vias 50 to 88 %. Two separate
  toys, one result. E2 (place vias like small parts) follows.
- **Strongest objection to E2:** step (a) routes with thin vias. E's numbers: thin-via answers used 10 to 22 vias,
  fat-via answers 2 to 5. That is another topology, and again "easy world first". The evidence shows the problem,
  not the cure.
- **Claim that the evidence does not carry:** E4 rests on T1 (a rectangle cut explains 20 of 22 failures). T1 has
  thin vias, the case that E calls nearly solved. My test R2: with fat vias no failure has a cut.
- **Agreement:** E's T2 and T4, C4's negative half and my T3: cheap repair and recombination are dead. E's T8 does
  not conflict with my T2: E compares with a planted sparse board, I compare with a flow that tries to be small.

## 2. Open disputes, and the two tests that I ran

| Dispute | Ideas | Cheapest test |
|---|---|---|
| Is C1 more than white space? Does it hold with fat vias and multi-pin nets? Does it add to the crossing term? | C1, A1, B4, D5, E5 | **R1, done.** |
| Do capacity cuts explain failures when vias are large? | E4, E5, B4, C4 | **R2, done.** |
| Which parallel rule? Does any hold with fat vias and multi-pin nets? Why 5 % (C) against 32 of 40 (D)? | B2, C2, D1 | All three rules in one bench with 3×3 vias. |
| Do exact windows fix the last conflicts? Five proposers, no test. | A7, B5, C4, D6, E3 | E's test: 12×12 windows on failed fat-via boards. |
| Can a gap-graph plan become legal copper? Five proposers, no test. | A4, B1, C3, D4, E1 | Map one finished board to gap lists; no gap may be over capacity. |

### R1: C's price moves in my toy

I chose it because C1 is the largest effect in the panel and the direct rival of my idea 1.
Setup: my T1b bench (22 parts, nets of 2 to 4 pins, pads on top, 3×3 vias, part spacing 3, large empty board, 40
netlists not used for tuning). I followed C's `expB.py` (6 routing rounds, priced distance fields, whole-board
moves, freeze, 12 rounds, keep the best), with one field for each (net, part) because my nets have several pins.

**Prediction, written before I coded it** (`prediction_r2.txt`): wirelength + price moves 28 of 40; crossing term +
price moves 34 of 40; prices off 22 of 40; parts spread to the area of spacing 4 to 5.

| Placement | Routed | Conflicts left | Rounds | Vias | Parts box |
|---|---|---|---|---|---|
| A: wirelength | 20/40 | 2.40 | 118 | 45.9 | 1574 |
| B: A + crossing term (my idea 1) | 30/40 | 1.82 | 95 | 43.4 | 1763 |
| A + price moves (C1) | 30/40 | 0.55 | 86 | 44.3 | 1796 |
| B + price moves | 30/40 | 0.47 | 90 | 35.3 | 1744 |
| A + moves, prices off | 21/40 | 1.68 | 113 | 51.3 | 1566 |
| White space only: spacing 4 | 27/40 | | | | 1940 |
| White space only: spacing 6 | 35/40 | | | | 2755 |

- **C1 replicates** under harder conditions: 14 boards gained, 4 lost (sign test p = 0.03). With prices off the
  moves give nothing, as C found. I was right on both.
- **I was wrong on the sum.** The two ideas do not add in completion: 30, 30 and 30. C reported that they add (78
  to 93 %). Together they do cut vias by about 20 %.
- **It is more than white space.** Price moves used 14 % more area and gained 10 boards. Uniform spacing 4 used
  23 % more and gained 7. By a linear estimate, uniform space buys under half of the gain.
- **C1 leaves 4 times fewer conflicts** than wirelength placement (0.55 against 2.40). The crossing term removes a
  quarter.
- **The failures are a noisy tail.** Each arm fails on a different 10 boards; with price moves 1 to 5 cells are
  left. Only 2 of 40 netlists fail in all three good arms. "Fully routed" in one run is a weak measure. From here a
  finisher is worth more than a better placer.

Limits: one router run for each placement; 6 pricing rounds are a smaller share of my 150 rounds than of C's 60.

### R2: E's rectangle cut on boards with large vias

**Prediction, written before:** worst ratio 0.2 to 0.5 on every failed board; no separation of failed from routed.
**Result** (120 boards of T1b, 38 failed): worst ratio 0.19 to 0.35 on all boards, 0.19 to 0.30 on failed ones. No
board is near 1, so no failure has a capacity cut. I was wrong on separation: the ratio is a weak signal (median
0.22 against 0.19, area under the curve 0.72). Capacity cuts can rank boards. They cannot give the reason.

## 3. My list, revised

**Changed mind.** In round 1 I wrote that a cell price cannot tell two nets to swap sides. That holds for the
router. For the placer I under-rated prices: R1 shows that cell prices move parts as well as my crossing term does,
and leave fewer conflicts.

1. **Router-aware placement in three steps** (my 1 + B3 + C1). Wirelength, then the crossing term (cheap, no
   router), then C's price moves. White space for vias becomes an explicit variable (the placement half of E2).
   Supported in my bench and in C's. Confidence 70 %.
2. **Exact finisher in windows** (my 7 + B5 + C4 + D6 + E3). Now second, because of the noisy tail in R1. Cheap
   variants are dead. It must search new routes and may change layers. Untested by all five. 50 %.
3. **Parallel negotiation: adopt D1**, with B2 and C2 as variants. I have no test of my own. It needs the fat-via
   test first.
4. **Gap graph** (my 4 + B1 + C3 + D4 + E1). Estimator only, until one real board is mapped. I drop my "exact
   force" wording: the placer needs whole-board moves, not gradient steps. As a router 25 %, unchanged.
5. **Boards with a known answer** (from my 2; B and E built the same). The panel's ruler.
6. **Contract 2-pin parts** (my 6). Nobody proposed it, nobody attacked it. Untested, 50 %.
7. **One main layer plus hops** (my 3 + D2). Down from 40 to 30 %: E's T5, and via room is the limit (E's T3), which
   this model sees last. Via sites must enter stage 1 (E2).
8. **Planar map** (my 5 + D3). Only D's half-day count on real boards, as a diagnostic. 20 %.

**Dropped.** Idea 2 as a flow (three benches against it). Idea 8, message passing (D7, B's soft paths, C's
citation of failure on meshes).

## 4. One question to each member

- **B:** B1's support is a four-track test that hides crossings. Which test without real boards would show that a
  gap plan (capacity plus crossing cost) becomes legal one-track copper more often than plain negotiation, given
  that E's fixed coarse plan cut completion from 24 to 8 of 24?
- **C:** In my bench C1 and the crossing term do not add in completion (30, 30, 30 of 40). In yours they do (78 to
  93 %). Run your 15 netlists with 3×3 vias and report all four rows with conflicts left. Which result survives?
- **D:** With 3×3 vias and nets of 3 to 4 pins, does the independent-set rule still match the sequential router in
  boards solved? Your extra vias (+16 to 38 %) are then failures, not a quality cost.
- **E:** On your T3 failures with fat vias, what is the worst rectangle cut ratio? On my 38 failures it is 0.19 to
  0.30. If yours is also far below 1, what reason do E4 and E5 give to the placer?

Files (in `panel/A/`): `prediction_r2.txt`, `price_moves.py`, `exp_r2.py`, `r2.jsonl`, `cut_check.py`, `cut.jsonl`.
