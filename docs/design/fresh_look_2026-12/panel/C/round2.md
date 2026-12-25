# Panel member C: round 2

Ideas are cited as A1, B2 and so on; mine are C1 to C7. New tests: `expF.py`, `expW.py`, `crossA.py` and their
logs in `panel/C/`. I wrote my predictions to `predictions_round2.txt` before each run.

## 1. The other members

### A

**Strongest idea: A1** (crossing term and via room in the placer). It has the best placement evidence on the panel:
netlists not used for tuning, sign tests, 82 to 97 or 100 of 120 boards with 3 x 3 vias.

**Strongest objection.** The crossing count is a rough stand-in, and other tests say so. E's T5: straight-line
crossings left 20 to 49 same-layer crossings on boards that need none. My round 1: crossings alone predict router
effort no better than length (0.73 against 0.75). D: crossings alone picked placements 4 to 10 % worse. A's own T1:
no gain in completion with 1-cell vias. In my test F below, with A's via model and recipe, the term cut crossings
by 41 % and nets left in conflict by 9 % or less.

**Claim that the evidence does not carry.** "A cell price cannot say: you two nets must swap sides", used to set
price methods aside. A's own surprise is that via *room* decides (50 % routed at spacing 3, 88 % at spacing 6). Via
room is area. A price can carry it, and in test F it does.

**Other points.** T3 is a valuable negative: no legal set hides in the routes of past rounds. It kills the "SAT
over stored routes" half of my C4. A6 is new and cheap, but tracks pass between the pads of a 2-pad part, and
contraction deletes that gap. A3 equals D2; neither is tested.

### B

**Strongest idea: B2**, with the best statistics on the panel (100 unseen problems for each row). B's JD is the same
rule as my C2. I checked `exp1_soft.py`: each net keeps an averaged footprint and sees the sum of the others. Two
independent tests agree at one track per cell.

**Strongest objection to B1 and B4.** B's only support for B1 is that negotiation on four-track cells is easy, and
B's own warning says that such a cell hides crossings. So the test is silent on the step that matters: sorting the
nets inside each gap into corridors that do not cross. E's T3 says that this step is the hard one. 60 % is not
carried. B4 is my C1 on a gap graph; it has no test of its own.

**Objection to B2.** No single rule won both of B's regimes. My cross-check adds a third, where random subsets fail.

### D

**Strongest idea: D1.** 40 boards for each density; the same completion and rounds as the sequential router.

**Strongest objection.** It does not transfer. In my bench (pads on one layer, few via sites) D's rule solved 31 %
against 69 % sequential (cross-check below). Also +16 to 38 % vias.

**Claim that the evidence does not carry: D5,** "a naive force failed; it cannot say spread out". I read `expJ.py`
and `results.txt`. The test used 6 boards (3 already routed fully), 8 candidate moves of 1 or 2 cells, no rotation;
0 to 4 moves fired. My round 1 has the same negative twice: moves of at most 2 cells (66 % to 71 %) and prices
switched off (no gain). With whole-board moves, and prices from a negotiation stopped after 6 rounds, the same field
fires 1 to 13 moves a round (logs of test F) and lifts completion. D's conclusion is too wide. D's warning about
router noise is right.

**D3.** "Topology before positions" holds at zero width only. D's own score test (the shortest placement was also
the best on all 11 boards) argues against it.

### E

**Strongest idea: E2, because of T3.** T3 is the most useful test on the panel: boards that need no via, 24 of 24
with thin vias, 14 of 24 with fat ones. My bench agrees: a round 1 placement that routed fully leaves 17 nets in
conflict with 3 x 3 vias on the same board. My round 1 bench was too kind.

**Strongest objection to E2's method.** "Thin vias first, then grow them" is "start easy, then tighten". That
pattern failed three times here (A's T2, B's experiment 2, E's own T8). E's numbers show the trap: thin-via answers
use 10 to 22 vias, fat-via answers 2 to 5. The easy world teaches the wrong topology.

**Claim that the evidence does not carry: E4.** "A rectangle cut explains 20 of 22 failures" is true for random
netlists with no locality. Those fail on capacity. On E's own dense blocks (T7) no cut proves anything. In my
round 1, the worst straight cut was the weakest of five predictors (0.65).

**Agreement.** Repair in the style of MAPF-LNS2 does not beat PathFinder (E's T2 and T4, my round 1). T5 agrees with
my dead C5.

### The panel as a whole

Five of us propose the same gap or sketch state (A4, B1, D4, E1, C3). Nobody tested it. We all read the same papers
from 1985 to 1997. This is the largest bet and the best candidate for group-think.

## 2. Disputes that a small test can settle

1. Do price signals for placement survive fat vias, against a crossing term? (A's frame against C1, B4, E5.)
   **Run: test F.**
2. Is the repair of the last conflicts local? (A7, B5, D6, E3, C4 need this.) **Run: test W.**
3. Which rule for parallel negotiation? (B2, D1, C2.) **Run: cross-check.**
4. Does gap overflow mark where routes fail? (A4, B1, D4, E1, C3.) Not run: it needs real routes.
5. Does a thin-via answer point at the right via sites? (E2.) Not run: see my question to E.

### Test F: price moves against a crossing term, with 3 x 3 vias (the one that could hurt C1)

Board 60 x 60, the 41 parts and 84 nets of round 1, A's via model (a via takes 3 x 3 cells on both layers and may
not touch a foreign pad). Arms: A = shortest length; A2 = the same with spacing 2; B = A's recipe (length first, then
low-temperature annealing with length + 8 x crossings); "+P" = my round 1 price moves, settings unchanged.

**Predicted:** the crossing term cuts nets left in conflict by 30 % or more; price moves by 20 to 40 %; a 30 %
chance that price moves do nothing or hurt, because the score has no term for via room.

**Result,** 8 netlists, 2 router seeds, my round 1 judge:

| Arm | Nets left in conflict | Fully routed |
|---|---|---|
| A | 3.50 | 19 % |
| A2 | 2.44 | 12 % |
| B (crossings fall 41 %) | 3.19 | 25 % |
| A + P | 1.38 | 50 % |
| B + P | 1.44 | 50 % |

Price moves beat their start on 7 of 8 netlists from A (worse on none) and on 6 of 8 from B (worse on 1). The
crossing term beat A on 4 and lost on 2. Four more netlists, judged with D's capped prices (this judge keeps
overlaps, so counts are higher): A 15.0, A2 9.8, B 15.3, A + P 7.6, B + P 4.4.

I was wrong twice. The crossing term did less than I predicted (9 %, then nothing) and the price moves did more
(55 to 61 %, then 49 to 71 %). Uniform spacing helps a little. Room in the right place helps more, and the prices find
the place. Caution: 12 netlists, one toy, and the crossing arm is my copy of A's recipe, not A's code.

### Test W: is the repair local?

**Predicted:** freeing the nets within 4 cells of the trouble repairs fewer than half of the failed runs; a plain
restart repairs about 60 %.

**Result** (38 x 38, thin vias, 7 failed runs, 2 tries each). Free every net within r cells of a conflict, freeze
the rest as walls, negotiate again: r = 1 frees 14 % of the nets and repairs 36 %; r = 2: 20 %, 36 %; r = 4: 35 %,
57 %; a full restart: 50 %. Larger r did worse (14 to 29 %). So about half of the failures have a fix within 4
cells, with no exact solver. I was too pessimistic. This is weak support for A7, B5, D6 and E3 (14 trials). A plain
restart is a control that every window test must beat.

### Cross-check: D's rule and D's price schedule in my bench

**Predicted:** with D's capped prices, random-half comes within 15 points of sequential, and I lose the claim that
soft footprints beat random subsets.

**Result** (8 hard netlists, 2 seeds, cap 100 rounds, D's schedule): sequential 69 % solved; soft footprints
(C2 = B's JD) 62 %; D's independent set 31 %; random half 12 %. Wrong again, this time in my favour. The lesson is
not "my rule wins": averaging fails at four tracks per cell (B), D's rule fails with scarce via sites, and mine is
untested in their benches. No parallel rule is robust across the three toys.

**A fault in my round 1 router.** Its present-use price grew without a cap. After about 50 rounds a used cell cost
more than my "blocked" level, so a net with no free path was dropped. With a cap the same router fails 19 % of the
runs on 12 round 1 netlists, against 31 %. All arms had the same judge, so the comparisons stand. The absolute
numbers were too low.

## 3. My list, revised

**Keep, and merge: C1 + B4 + E5, started from A1.** "Router prices move the parts." It is the only tested member of
that family, and it holds with fat vias. From A I take via room (the price field must cover via sites) and, with E,
the fat via as the standard test condition.

**Merge: C2 = B's JD, with D1 and B's JR as alternatives.** B found the same rule; it is not my invention. Call
it "damped parallel negotiation". The open point is robustness, not the idea.

**Shrink: C3.** I drop "start at zero width and inflate". A, B and E each tested "easy world first" and it failed;
zero width is one more easy world. What is left is the shared gap state (A4, B1, D4, E1). I support one test before
any building: dispute 4.

**Shrink and merge: C4 with A7, B5, D6, E3, E4.** I drop the SAT over stored routes (A's T3). I keep "store the
reason", but test W says to try cheap local re-negotiation first, and E's T7 says that simple cuts are often
missing.

**Drop: C5** (E's T5 agrees). **Drop: C7** (B's JS and D7 are two independent negatives, at about 100 times the
cost). **Drop: C6** (no evidence from anyone; A's boards with a known answer are a better ruler).

**Changed mind.** Via size decides the regime (E, A), so thin-via results, mine included, understate the
difficulty. The crossing term is weaker, and repairs are more local, than I assumed.

## 4. One question to each member

**A.** In your T1b bench at spacing 3, add whole-board price moves (my `priced_refine`, or your own) with and
without your crossing term. If prices alone match the term, as in my test F, will you replace "crossings are
scarce" by "via room is scarce and can be priced"?

**B.** Take your 30 solved four-track problems. Can each become a legal one-track layout with every net kept
inside its coarse cells? What share fails on crossings? This decides whether B1's "easy" result means anything.

**D.** Rerun `expJ.py` with three changes: placements that fail to route, fields from a routing stopped after 6
rounds, and all legal spots and rotations as candidate moves. Does the force still fire zero moves? Also: why does
your independent-set rule drop to 31 % when via sites are scarce?

**E.** For the fat-via boards that PathFinder solved in T3, how many of their 2 to 5 vias lie within 3 cells of a
via in the thin-via answer of the same board? If fewer than half, E2's first step points at the wrong places and
E2 should be dropped.
