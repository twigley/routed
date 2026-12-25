# Member E, round 2

## 0. First, a correction to my own round 1

My PathFinder runs had a cap of 400 rounds that I did not report. In the no-via tests the cap stopped the runs, not
the work budget. With only the work budget (6 million opened cells), on the same 72 boards:

| Via model | Round 1 (capped) at 50 / 55 / 60 % fill | Corrected |
|---|---|---|
| No vias | 22, 13, 6 of 24 | 24, 19, 14 |
| Thin vias (1 cell) | 24, 24, 24 | 24, 24, 24 |
| Fat vias (3 x 3 cells) | 24, 14, 14 | 24, 24, 19 |

The direction holds: thin vias need 10 to 50 times less work, and only the tight models fail. The size of the effect
was overstated. One more try with another net order solves 17 of the 25 failures at 55 and 60 % (section 2). So
"negotiation fails when topology binds" must read "negotiation gets 10 to 50 times slower and loses about 1 board in 12
after one restart". My T5 and T6 used the same cap for both arms; their direction should hold, their sizes may not.

**This applies to all of us.** A stops at 150 rounds, B at 100 sweeps (soft paths), C at 60, D at 100. Every "fully
routed" share on this panel is "routed within N rounds". It mixes speed with feasibility.

## 1. The other four

### A

- **Strongest idea: A1 with the via-room finding.** T1b is the best placement test on the panel (120 boards, unseen
  netlists, sign test). A's note that part spacing moves completion from 50 % to 88 %, while board size does not, agrees
  with my via test from a different toy.
- **Strongest objection.** A1 may be a spacing term in disguise. The crossing term raises wirelength by 6 to 14 %, so
  it also spreads parts. Spacing alone gave +38 points; the crossing term gave +13 to +15. There is no control with
  wirelength only at equal spread. C5 and my T5 both found that straight-line crossings carry little topology.
- **Claim that the evidence does not carry.** "Area is not scarce, crossings are." A's own data says via room is
  scarce, which is area near parts. T1 (thin vias) shows no completion gain at all.
- **Agreement.** A's T2 and my T8 are the same seam method and give the same verdict: a good squeeze pass, a dead
  flow. A's T3 (no legal set hidden in the route history) is a useful negative for every window idea.

### B

- **Strongest idea: B2.** 100 unseen problems per row, a clear failure of plain all-at-once, a cheap repair. C2 and D1
  confirm it on other toys. This is the best-supported result on the panel.
- **Strongest objection, to B1 (60 %).** Its evidence is that negotiation with 4 tracks per cell is easy. B warns that
  this hides crossings, and that warning is the whole problem. "Then sort the nets inside each gap" works only if the
  orders at the two ends of every corridor agree. If they do not, capacity is satisfied and the board is illegal.
  B's own experiment 2 says that on one layer "area is not the limit: topology is".
- **Claim that does not hold.** B4: "a failed route always has an overfull cut as witness." All my planted boards are
  routable, so no cut is overfull, and negotiation still fails on some. A witness exists for a board that is truly
  unroutable with a fixed topology, not for a failed search. In my T7, 5 of 10 failures had no violated cut.
- **Agreement.** B's soft-path test and D7 are two independent negatives. B's shrink test agrees with A and me.

### C

- **Strongest idea: C1.** The largest measured gain in completion (66 % to 91 %), with real controls: prices off,
  random moves at equal router calls, an ablation.
- **Strongest objection.** The gain is "within 60 rounds", and the rounds fell from 41.5 to 29.1. It may be a speed
  gain, not a routability gain; see section 0. It nearly vanished on the tighter board (22 % to 28 %), which is where
  help is needed. Small moves gave nothing (D5 found the same), so the active part is "jump a part to a free spot",
  and a full board has none. The control that C names as missing (congestion spreading) is the one that matters.
- **Claim that the evidence does not carry.** "The first-order effect of a move on routability, not a stand-in." Six
  rounds of a heuristic router do not give dual prices.
- **Agreement.** C5 (frustrated crossings predict worse) and my T5 agree. C4's negative half (repair with no reasons:
  4.4 nets left against 0.7) agrees with my T2 and T4.
- **Conflict.** A coin flip gives 5 % on C's bench, 64 to 97 % on B's and 80 % on D's.

### D

- **Strongest idea: D1**, for the same reason as B2, and D reports the cost in vias honestly (+16 to 38 %). D's
  negatives (D7, the noise of a router as a judge) save the panel work.
- **Strongest objection, to D2 and D3.** The Pach and Wenger fact is true for wires of zero width. "Positions decide
  only the wire length and whether the gaps are wide enough" hides the problem in the word "only". My planted boards
  all have a legal topology at their positions; what changes between 50 % and 60 % fill is room. And D's own test says
  that the shortest placement was also the best to route on all 11 boards. That is evidence against the need for D2,
  D3 and D5 in placement, not for it.
- **Claim that the evidence does not carry.** D6 cites MAPF-LNS2 as proof that repair scales. C and I tested that kind
  of repair; it is worse than PathFinder. Exact windows are a different claim and nobody has tested them.

## 2. Open disputes, and the one I ran

1. **Cross first, choose layers later (A3, D2, step 1 of C3) against direct negotiation.** Run below.
2. **Coin flip: C against B and D.** C can run B's rule on B's toy in an hour.
3. **A1: crossings or spacing?** One control run by A.
4. **C1 against congestion spreading, at equal work, with a restart for the baseline.**
5. **Exact windows** (A7, B5, C4, D6, my idea 3). Five members, no test. New bar: beat a restart (below).
6. **Do real failures have a cut?** (B4, C4, my idea 4.) Needs real boards.

### The run: cross first, on my no-via boards

Why this one: three members rest ideas on it, and my T5 and T6 pointed the other way with weaker forms.
All nets go on one sheet. Two nets may share a cell at a price; three may not. Each round, the graph "these two nets
share a cell" is split into two layers by max-cut. Pairs that share a cell and have the same layer get a higher pair
price. With no vias, each net is one piece, so this is the pure form of the idea. Every solution passed a legality
check on the two real layers. Settings were chosen on other seeds. Code: `sheet.js`, `r2_portfolio.js`.

**Prediction before the run:** 45 % that it beats PathFinder by 5 boards or more of 24 at 60 % fill.

**Result.**

- Literal form (the sheet router does not know the layers): 11 of 72 boards, against 41 of 72 for PathFinder, which
  had the tighter round cap in that run. Far worse.
- Stronger form (the sheet router sees the current layers; the max-cut is weighted by the pair prices): on 96 boards
  at 55 and 60 % fill, limited by work only, **66 solved against 71 for PathFinder**. Where it succeeds it needs 2 to
  7 times less work (median of solved boards). Without the pair prices, or with an unweighted cut, it solved 0 of 24 on the tuning boards.
- As a second try after PathFinder fails (25 boards): the sheet method solves 16. **PathFinder with a shuffled net
  order solves 17.** PathFinder plus one restart: 88 of 96.

My prediction leaned to "no clear gain", and that is what happened. The idea is not better than a restart. Limits: no vias, so the "pieces
between crossings" of the full form were not tested; one toy; my own tuning.

A by-product that matters more than the result: **a restart is a strong and nearly free repair.** Any window or
repair method must beat it at equal work. On a GPU, several seeds can run as one batch.

## 3. My list, revised

**Dropped.**

- Idea 6 (inflate, route, deflate) as a flow. Three independent negatives (A T2, B experiment 2, my T8). I adopt A's
  two uses: squeeze pass, and maker of boards with a known answer.
- Idea 7 (soft routing). B and D tested it; both negative; it costs about 100 times more.
- "Cross first" and my pair memory (T6): tested above, no gain.
- Idea 5 (fractional prices) as a separate idea. It becomes the "proven prices" option inside C1.

**Merged.**

- Idea 1 (sketch space) with A4, B1, C3 and D4. It is one idea, proposed five times and tested by nobody. My
  evidence for it shrank with the correction above. The joint next step is A's and C's estimator test on real routed
  boards (cut slack against real failures). Confidence: 45 % as an estimator and placement force, 20 % as a router.
- Idea 2 (vias are the scarce resource) with A1's spacing finding. Two toys agree that via room decides completion.
  The merged idea: **via room near each part is a placement variable**, and the router grows via size in steps.
  Confidence 50 %.
- Idea 3 (exact windows) with A7, B5, D6, and C4 for the stored reasons. Confidence down from 50 % to 35 %, because
  a restart already solves 17 of 25.
- Idea 4 (cut proofs) into C1 and C4, as the fast check that rejects a placement before routing (my T1: 20 of 22
  failures, no false alarm). It is a filter, not a force.

**Kept and new.**

- From B2, C2 and D1: damped all-at-once negotiation. I rank it first on evidence.
- From C1: price moves, as the only tested feedback loop from router to placer. It must first pass dispute 4.
- New, tested: restarts with shuffled order or seed as the baseline repair, and as a cheap use of a GPU batch.
- New rule for all tests: no round cap below the work budget; give the baseline one restart; report planted boards.

**My order now:** damped parallel negotiation (B2, C2, D1); via room as a placement variable (A1 with my idea 2);
price moves (C1) with the cut filter; restarts; gap-graph estimator (five members); exact windows.

## 4. One question to each member

- **A.** Is the T1b gain from fewer crossings or from more room? Run wirelength only, at a spacing that gives the
  same wirelength increase (6 to 14 %), and give both arms 3 times the rounds or one restart.
- **B.** In B1, two nets enter a corridor in one order and must leave in the other. Capacity is satisfied. What
  detects this, and what repairs it? On your one-layer toy, what share of gap-graph solutions is free of crossings
  before any repair?
- **C.** Does C1 still win when the baseline gets the same total router work as extra rounds or restarts, and against
  congestion spreading? And why does a coin flip give 5 % on your bench?
- **D.** On all 11 of your boards the shortest placement was the best to route. Name one board where your new score
  and wirelength disagree and the new score is right. If there is none, what is left of D2, D3 and D5 for placement?
