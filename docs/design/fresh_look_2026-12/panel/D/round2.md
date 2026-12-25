# Member D, round 2

New files in this folder: `r2a.py`, `r2a_cbench.py`, `r2a_probe.py` (test a), `r2b.py`, `r2b_46.log`,
`r2b_52.log` (test b). All tests are toys; see the limits in my round 1.

## 1. The other members

### A

**Strongest.** Test T1b, and the fact inside it: with 3 x 3 vias a wirelength placer leaves no room for vias. The
by-product of A2 (boards with a known answer) is the best ruler that the panel has.

**Strongest objection.** By A's own numbers, white space does more than crossings. Part spacing moved completion
from 50 % to 88 %. The crossing term moved it from 82 to 97-100 of 120 (12 to 15 points). The term is also
published (Cypress). So A1 is really "via room is a placement variable", with crossings second.

**Not carried by the evidence.** The opening claim that a cell price cannot do the job, so crossings must be the
shared currency. A did not test a router that prices crossings. E's T6 (remember which pairs collide) gave no
gain. C1 got more from cell prices (+25 points) than from the crossing term (+12).

**Other points.** A3 is my D2; neither of us tested it. A6 (merge 2-pin parts into their nets): most 2-pin parts
hang on supply nets, which A leaves out; count the share of series parts on real boards before any other work.
A's T3 (the pool of old routes holds no legal set, 0 of 75) agrees with my test b: the last conflicts need new
routes. My round-1 score test used through-hole pads, where a crossing is cheap, so it does not contradict T1b.

### B

**Strongest.** B4 as a statement of the joint problem (gap capacity is a function of part positions, so prices
have an exact slope), and the tables of experiment 1, which are the most complete data on all-at-once negotiation.

**Strongest objection.** B1 and B4 rest on one run with four tracks per cell. B says that this run hides
crossings. It also hides the hard step of B1: the order of nets inside a gap, and what to do when two nets must
cross. B's own experiment 2 says that on one layer topology is the limit, not area. A capacity price is blind
to that. The 60 % for B1 is not carried.

**Second objection to B4.** It moves parts down a gradient. C's ablation (moves of 2 cells: 66 % to 71 %) and my
round-1 test (moves of 1 to 2 cells: nothing) agree that small steps do nothing. Only jumps across the board
helped. B4, E5 and A4 all assume the gradient form.

**Agreement.** B2: my test a confirms that averaging is the most robust rule, and that no single rule wins
everywhere. B7 is dead; A's T2 and E's T8 say the same.

### C

**Strongest.** C1 is the best evidence on the panel for a joint method: 66 % to 91 %, with controls for "prices
off" and for equal router calls, and an ablation. It also explains my round-1 failure. I tried only small moves;
C shows that small moves fail. I withdraw my sentence "the force cannot say spread out".

**Objections.** (1) The gain sits in 5 of 15 netlists (sign test p about 0.06). In `logB_38b.txt` (seeds 8 to
14) it is 5 points. (2) No control for white space. A's T1b shows that spacing alone is worth 38 points, and C's
gain vanishes on the tight board, as a white-space effect would. (3) Thin vias only.

**Not carried.** "Coin flip 5 %" in C2. C's price factor grows by 1.4 each round up to 10^9. In C's bench my
rule solved 8 % with that schedule and 67 % with the factor capped at 1000. The 5 % is partly the schedule.

**Other points.** C3 (zero width, then inflate) is the "easy world first" pattern. Three tests of that pattern
failed (A's T2, B's experiment 2, E's T8), each because the topology from the easy world was wrong for the tight
one. C must say why zero width escapes this. C7 should go: B's soft paths and my mean-field test are two
independent negatives, and the smear that C names as the kill is what I measured.

### E

**Strongest.** T3: the via model decides whether negotiation works (thin 24/24, fat 14/24, none 6/24 at 60 %
fill). B, C and I tested all-at-once rules with thin vias or one layer. None of those results is safe until it
is repeated with fat vias. T1 (a rectangle cut explains 20 of 22 failures in milliseconds) is the cheapest
useful tool on the panel.

**Strongest objection (E2).** Thin-via runs used 10 to 22 vias; fat-via runs that worked used 2 to 5. So the
thin answer has about four times too many vias, in places chosen without their cost. That is "easy world first"
again. 45 % is too high.

**Not carried.** "Do not expect robot path-finding methods to beat negotiated congestion." E tested its own
simplified repair (re-plan in priority order), not an exact search. In my test b an exact search fixed 12 of 37
runs that negotiation left open.

**Other points.** E4 (keep proofs as placer rules): see test b; proofs from windows with frozen ends were false
alarms. E5 and E7: my round-1 test is their "cheapest test". The fractional score ranked placements no better
than wirelength in one set (0.84 against 0.85) and a little better in another (0.93 against 0.88).

## 2. Open disputes, and two tests

1. Which rule makes all-at-once negotiation work: averaging (B2, C2) or my independent set (D1)? Test a.
2. Does an exact solve in a window finish a board, and can its proofs be used (A7, B5, C4, E3, D6)? Test b.
3. Is the gain of C1 more than white space? A and C are running this; I did not repeat it.
4. Does "cross first" (A3, D2) survive E's T5 and C's idea 5? E is running a single-sheet test.
5. Do the all-at-once rules survive fat vias? Nobody has run this.

Dispute 2 matters most: five members end their flow with it and nobody had tested it. Dispute 1 could hurt my
own idea most. I ran both.

### Test a: the rules, each in the other member's bench

**Prediction before the run.** My rule and C's footprints are about equal in both benches.

| Rule | My bench, 46 nets | My bench, 52 nets | C's bench, 20 runs |
|---|---|---|---|
| One net after another | 36/40 | 23/40 | 65 % |
| Coin flip | 32/40 | 18/40 | 5 % |
| D1, random independent set | 34/40 | 23/40 | 10 % |
| C2, footprints, weight 0.7 (C's tuning) | 28/40 | 15/40 | 60 % |
| C2, footprints, weight 0.5 | 34/40 | 24/40 | not run |
| D1 and C2 together | 38/40 | 20/40 | 10 % |

Probe in C's bench (12 runs, limit 250 rounds): D1 solved 8 % with C's price schedule and 67 % with the factor
capped at 1000, but needed 167 rounds on average. Sequential solved 58 %.

**Result.** The prediction was wrong. My rule depends on the price schedule and is slow on C's harder boards.
Footprints work in both benches, but their weight must be tuned for each (0.7 loses 6 to 8 boards in my bench).
No rule can be chosen from toy tests.

### Test b: exact repair in a window

**Method.** Grid 32 x 32 x 2, 46 and 52 nets. I took every run that still had conflicts after 100 rounds, from
three routers (sequential, D1, footprints). Window: 9 x 9 cells or more around the conflict, then one larger try.
All track pieces inside are freed. The points where tracks cross the window edge are frozen. The window is solved
exactly as an integer program (`scipy.optimize.milp`, 10 to 12 s limit). The 52-net run stopped at its time
guard after 16 boards.

**Prediction before the run.** About half of the failed runs are fixed. Most windows that fail are proved
impossible, few run out of time.

**Result.** 12 of 37 failed runs fixed (32 %).

- Runs with at most 4 nets in conflict: 11 of 22 fixed. Runs with more: 1 of 15.
- Five boards that no router had solved were fixed, so they are routable.
- By the router that left the conflict: footprints 6 of 12, sequential 3 of 11, D1 3 of 14.
- At 46 nets, footprints plus windows solved 38 of 40 boards; footprints alone 34, sequential 36.
- Windows: 32 solved (mean 85 cells, in seconds), 76 proved impossible, 57 out of time.
- On 8 boards that are routable, a window was "proved impossible". Each proof was about the frozen ends, not
  about the board.

So the prediction held for small knots only. The repair is real, but it is not a finisher for a run that is
far from legal. A proof from a window with frozen ends must not go to the placer: it would teach a false rule.
This hits A7, C4, E3, E4 and my D6.

## 3. My list, revised

**Dropped.**
- D1 as a claim of its own. It lost in C's bench.
- D5 in its gradient form, and the fractional score. C1 does the job better, and small moves fail in two benches.
- D7 (mean-field routing), as in round 1. C7, E7 and A8 are the same bet and should go with it.
- The half of D6 that sends window proofs to the placer.

**Merged.**
- D1 into B2 and C2: "all nets search at once, with damping". Default: footprints with a tuned weight and a
  capped price factor. The independent set is an optional filter (it helped at one density in my bench and
  failed in C's).
- D5 into C1. My part is two supporting facts: router noise of 5 to 10 % makes reruns useless as a judge, and
  small moves do nothing.
- D2 into A3, D3 into A5 (with A6 to shrink the graph), D4 into the gap-graph group (A4, B1, C3, E1). I own none
  of these. For the gap group I back E1's one-layer test as the first proof, because B's coarse run does not count.

**Kept.**
- Exact windows as a repair step for small knots (at most 4 nets), after footprint negotiation. Down from 55 %
  to 45 %. Next step: free ends on the window edge, or B's variant (remove the nearest nets completely).
- The planar-subset count on real boards, as a half-day diagnostic only.

**Adopted from others.** E's three via models as a required axis of every router test, mine included. A's
boards with a known answer as the common ruler.

**My order now.** C1 with a white-space control; all-at-once negotiation with fat vias; window repair with free
ends; E1's one-layer test for the gap graph.

## 4. One question for each member

- **A.** Your round-2 note gives 35/40 and 37/40 at part spacing 6. If the crossing term adds 2 boards where
  there is room, is your idea 1 not "via room", with crossings as a detail?
- **B.** B1 and B4 rest on the four-track run, which hides the order of nets in a gap. On your one-layer bench,
  what share of the boards that fail have any overfull gap? If most have none, what will a gap price tell the
  placer?
- **C.** Give placement A the same white space that the price moves create (or use spacing 2 on a board where it
  fits). How many of the 25 points remain? And is "coin flip 5 %" still true with a capped price factor?
- **E.** Thin-via runs use 10 to 22 vias and fat-via successes use 2 to 5. Why is the thin answer a good start
  for E2? Run the 150-line test and report how many thin vias survive to the end.
