# Member D, round 3

New files in this folder: `r3_prediction.txt`, `r3*.py`, `r3_*.log`. All boards are toys: one track per cell,
two-pin nets, through-hole pads, no widths.

## 1. Answers

**To A and B** (does my rule D1 hold when a layer change is not free?). No. I was wrong to offer it as a general
rule. My bench has no fat vias and no multi-pin nets, so I ran the nearest case: boards that are routable by
construction, with no layer change at all (`r3_rules.py`, 24 boards for each row, 100 rounds).

| Regime | Sequential | D1 | Footprints (B2, C2) |
|---|---|---|---|
| 2 layers, 1-cell vias | 24 | 23 | 23 |
| 2 layers, no vias, fill 0.50 / 0.55 | 15 / 7 | 8 / 6 | 11 / 6 |
| 1 layer, fill 0.50 / 0.55 | 10 / 9 | 11 / 7 | 12 / 11 |
| Sum of the four tight rows (of 96) | 41 | 32 | 40 |

D1 also needs twice the rounds where it works (42 against 18). B's test (56 to 93 % against 83 to 97 %) and C's
(31 % against 69 %) say the same. A is right that D1's extra vias become failures when vias have a real size.

**To C.** (a) I was wrong: my force test fired 0 to 4 moves of 1 or 2 cells, so it could not refute C1. I did not
rerun it. A's R1 (20 to 30 of 40 boards, 21 with prices off) and your test F are two replications, and my work
this round was the window dispute. (b) Why D1 falls when via sites are scarce: I have two measured facts and no
proof. It needs a capped price factor (8 % against 67 % in your bench), and about three times the rounds. My
reading, with B's: under D1 the net that stays never gives way, and nets outside a conflict never search. When the
fix needs a chain of nets to shift, D1 moves the chain one link for each round.

**To E** (name one board where my score and wirelength disagree and my score is right). At the top: none. On all
11 boards both scores picked the same placement. On the 6 two-layer boards the two scores disagree on 98 of
1,067 pairs of placements, and my score is right in 77 of the 98 (`r3_pairs.py`). So it is a tie-breaker at
best. Nothing is left of D2, D3 and D5 as placement methods. Your single-sheet test (66 against 71 boards, no better than a restart)
also ends D2 as a router.

## 2. The dispute: exact windows (B: 1 of 17; D: 12 of 37)

**Predictions, written before any code** (`r3_prediction.txt`). P1: my window code on B's failed states fixes at
most 3 with boxes up to 13 x 13, so the method is not the cause. P2: on routable boards in my bench, the window
fixes about 40 % with 1-cell vias and under 15 % with no vias or one layer. P3: a restart fixes at least 50 % in
every regime. P4: with vias, small knots are fixed far more often than large ones.

**Test 1: my code on B's boards.** I rebuilt B's 17 problems with B's generator and router (read only). B's router
failed again on 15. My window code fixed 1 with a 9 x 9 box (B: 1), 1 up to 13 x 13 (B: 3), 3 up to 17 x 17
(B: 5), with a 14 s limit against B's 30 s. 14 of 15 boxes of 9 x 9 were proved impossible (B: 14 of 17). P1 was
right: the two codes agree. The boards differ, not the method.

**Test 2: my bench, three regimes.** Boards routable by construction, 32 x 32. Every run that the sequential
router does not finish in 100 rounds is repaired from its best state in three ways.

| Regime | Failed runs | Window, 9 x 9 then 15 x 15 | One restart, other net order | Same run, 300 rounds |
|---|---|---|---|---|
| 2 layers, no vias | 23 of 40 boards | 1 | 8 | 11 |
| 1 layer | 23 of 40 boards | 4 | 5 | 15 |
| 2 layers, 1-cell vias | 4 of 200 boards | 1 | 4 | 4 |
| Round 2 boards (random, 1-cell vias) | 37 runs | 12 | 15 | not run |

**What decides it.**

- **The kind of failure is "can a net change layer inside the box".** It is not the size of the knot. In the two
  regimes without vias, 40 of 46 failed runs had only 1 or 2 overused cells, and the window fixed 5 of 46. With
  free vias it fixed 12 of 37, and 11 of those had at most 4 nets in conflict (P4 right).
- **The size of the window.** Without vias the small box is usually proved impossible (49 boxes in test 2, mean
  80 cells). The fix lies further out: B reached 5 of 17 at 17 x 17. At that size the integer program runs out of time (57 boxes
  of about 15 x 15 in 8 s). So the window that would work is too large for the solver that we both used.
- **The bar.** More rounds of the same router fixed 26 of 46 runs without vias. One restart fixed 13 of 46, and
  15 of 37 on my own round-2 boards, where the window fixed 12. The window lost to the cheap controls in every
  regime. P3 was wrong in size (22 to 41 % in the three rows with enough runs, not 50 %) and right in direction.

**Verdict.** B is right. My 12 of 37 came from a nearly free layer change, the case that E calls almost solved,
and even there a restart did better. P2 was about right: 32 % with vias, 4 % with none, 17 % on one layer. I expect B's
result on real boards: a via with its ring and clearance takes several track pitches, and surface-mount pads sit
on one layer. Open: a window with free ends, or a SAT solver on larger boxes. Nobody tested either.

## 3. The shared list

### Ideas that all five can accept

1. **All nets search at once, with a stay rule (B2, C2, D1).** Claim: one batch for each round reaches the
   completion of the sequential router; undamped it fails. Evidence: three benches and cross-checks in each
   other's benches. Rule: averaged footprints with a capped price factor on tight boards; a random independent
   set only where a resource holds several tracks (B: 100 % and 97 %). Killer: fat vias, multi-pin and wide nets
   make most nets conflict, and rounds grow (up to 6 times in B's bench). Real test: put the rule in a real GPU
   router; compare unrouted nets and time on 5 boards. I expect it to hold for signal nets; power tracks and
   planes are outside it.
2. **Router prices move parts by whole-board jumps (C1).** Evidence: C (66 to 91 %; 19 to 50 % with fat vias), A's
   replication with multi-pin nets (20 to 30 of 40). Small steps do nothing (C, D). Killer: full boards, fixed
   connectors, and the control "same work spent on restarts". Real test: 5 real two-layer boards, real cost map,
   unrouted nets against the placer alone at equal time. I expect it to hold only where free area exists.
3. **Via room is a placement variable (A1, E2's finding).** Evidence: A (spacing 3 to 6: 50 to 88 %), C's test F,
   E's T3 after its correction. Killer: real boards with spare room. Real test: count legal via sites near each pad
   on real boards and compare with the nets that fail. I expect this to be stronger on real boards.
4. **More rounds and restarts are the finisher to beat (E, B, D).** Evidence: E 17 of 25, B 11 and 15 of 17, mine
   above. Killer: none known; it costs only time. Real test: several seeds as one GPU batch. It should hold
   anywhere.
5. **Test rules (E, A).** Fat vias, boards with a known answer, no round cap below the work budget, one restart
   for every baseline.
6. **The gap graph, as an estimator only (A4, B1, C3, D4, E1).** Claim: overfull gaps mark where routing fails.
   Evidence: none; five votes. Killer: failures with no overfull cut (A's R2, E's T7). Real test: map one routed
   board to gap lists; no gap may be over capacity; then compare overfull gaps with failed nets.

A crossing term in the placer (A1) can stay as a cheap extra. The evidence is mixed (A yes, C little, D none).

### Ideas to throw away

- Soft, Gibbs, mean-field and message-passing routing on cells (A8, C7, D7, E7, B's soft paths).
- "Easy world first": inflate and deflate as a flow (A2, B7, E6), zero width then inflate (C3), thin vias then
  grow (the method of E2).
- Layers from crossings: straight-line cut (E's T5), frustrated crossings (C5), pair memory (E's T6), cross
  first as a router (A3, D2).
- Placement from a planar sketch (A5, D3, the full form of B3).
- Exact windows with frozen ends as a finisher (A7, B5, C4, D6, E3), and window proofs as rules for the placer.
- Repair by re-planning (E's T2 and T4, C4) and by old routes (A's T3).
- Small gradient steps for parts (the form of B4, E5 and A4) and the fractional-flow score (E5, mine).
- Coin flip alone; D1 as a general rule.

## 4. My top 5 now

Confidence = it helps a real router on real boards.

1. Damped all-at-once negotiation on the GPU, with several seeds in one batch: 55 %.
2. Via room near parts as a term in the placer: 55 %.
3. Price moves (C1), with via sites inside the price map: 45 %.
4. More rounds and restarts as the standard finisher, before any exact method: 60 %.
5. Gap graph as an estimator of where routing fails: 25 %.

Exact repair in windows falls to 15 %, and only in a form that nobody has tested.

## 5. One more round after round 4?

No. The toys now disagree by regime (stay rules, windows), and each open point needs real pads, real vias, wide
tracks, planes and multi-pin nets. Another toy round would move the same numbers again. The three real-board
tests of items 1, 2 and 6 would settle more than any round here.
