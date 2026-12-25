# Member E, round 3

New files in `panel/E/`: `prediction_r3.txt` (written before the runs), `r3.js`, `r3_e2.js`, `runs_R3_*.txt`.
All results are from my toy: 40 x 40 cells, 2 layers, 2-pin nets, through-hole pins, boards with a known answer.

## 1. Answers

**To B, C and D (the same question): is the thin-via answer a good start for fat-via routing?** No. I was wrong;
I drop the method of my idea 2. I ran it on the 48 boards at 55 and 60 % fill (`r3_e2.js`).

| | 55 % fill | 60 % fill |
|---|---|---|
| Direct fat-via routing | 24 of 24 | 19 of 24 |
| Thin vias first, then the fat rule, prices kept | 24 | 18 |
| The same, prices cleared | 24 | 20 |
| Vias in the thin answer (median) | 15 | 22 |
| Vias at the end of the warm start | 4 | 5 |
| Of those, on the site of a thin via | 0 | 0 |
| Fat vias of the direct runs within 3 cells of a thin via (C's measure) | 48 % | 58 % |
| Share of the board within 3 cells of a thin via (chance) | 33 % | 42 % |

No gain, no thin via survives, and C's measure is near chance. The finding stays (via size decides how hard the
board is); the cure does not. I expect this to hold on real boards.

**To A: the worst rectangle cut on my fat-via failures.** 0.50 on all 5 (it cannot pass 1: the boards are routable).
So cuts give the placer no reason. With B's and D's window results (proofs that are false for the board), I drop
idea 4 as a source of placer rules. The cut stays only as a quick check for a board that is over capacity.

## 2. The dispute I was given: which parallel rule, and when

In one round every net in conflict searches against one snapshot. The rules differ in who takes its new path.
`seq`: one net after another (reference). `coin`: each moves with chance 0.5 (B's JR). `avg`: all move, nets see
averaged footprints, weight 0.5 or 0.7 on the new path (B's JD, C2). `mis`: a random set of nets that fits stays, the
rest move (D1). `gain`: a net moves only if its gain times a random number beats every net it conflicts with.

**Predictions** (file above): thin vias, all solve, `mis` and `gain` fastest; tight boards, `avg` best and `mis`
worst; fat vias, parallel rules lose more boards than `seq`; four tracks per cell, `mis` equals `seq` and `avg`
fails; a steep price schedule breaks `mis` and `coin`.

**Result.** Boards solved, with the median count of rounds in brackets.

| Condition (boards, round limit) | seq | coin | avg 0.5 | avg 0.7 | mis | gain |
|---|---|---|---|---|---|---|
| Thin vias, 50 % fill (16, 300) | 16 (8) | 16 (14) | 16 (16) | 16 (20) | 16 (11) | 16 (12) |
| Thin vias, 60 % (16, 300) | 16 (20) | 15 (67) | 16 (26) | 15 (72) | 16 (38) | 16 (46) |
| Vias used at 60 % (median) | 23 | 87 | 83 | 114 | 51 | 73 |
| Thin, 60 %, steep prices (16, 300) | 16 (16) | 16 (53) | 15 (25) | 15 (86) | 16 (39) | 16 (22) |
| No vias, 40 % (12, 1000) | 12 (29) | 10 (235) | 12 (71) | 9 (58) | 12 (142) | 10 (137) |
| No vias, 50 % (12, 1000) | 9 (180) | 8 (728) | 8 (387) | 5 (132) | 6 (528) | 7 (446) |
| Fat vias, 50 % (12, 600) | 12 (149) | 9 (231) | 9 (170) | 9 (283) | 9 (183) | 10 (244) |
| Fat vias, 60 % (12, 600) | 2 (417) | 0 | 1 | 0 | 1 | 0 |
| Four tracks per cell, 300 nets (12, 300) | 11 (5) | 12 (40) | 6 (173) | 0 | 12 (9) | 12 (27) |

With no rule (every net moves): 1 of 32. I stopped a run with 380 nets at four tracks at my time limit; it is not
reported.

**Conditions.**

- **Many tracks per resource:** `mis` wins (9 rounds against 5 for `seq`). Averaging fails (6 and 0 of 12). This is
  B's result in a third bench.
- **One track, cheap layer change:** every damped rule works. `mis` adds the fewest vias (51 against 23 for `seq`);
  averaging adds the most (83 to 114). With real vias those extra vias are lost room, as A and D warned.
- **One track, tight topology (no vias or fat vias):** every parallel rule needs more rounds than `seq` (1.1 to 5
  times; `coin` up to 8) and solves fewer boards inside any limit. Averaging with weight 0.5 is the most reliable. Weight 0.7 is worse in
  every row (D found the same). `mis` is slow here, as B said: nets outside the conflict never move.
- **`gain` times a random number:** never the best; close to `coin`.
- **Price schedule:** no effect in my bench. So C's 5 % for the coin flip, and D1's fall in C's bench, come from the
  fault that C reported (prices above the "blocked" level drop nets), not from the rules.

**My predictions:** right in the main on thin vias, fat vias and four tracks. Wrong on "`mis` is worst on tight
boards" (it is slow, not worst) and wrong on the price schedule.

**On real boards.** I expect "undamped fails" and "the rule depends on tracks per resource" to hold, and no ranking
between the damped rules to hold. A real board mixes both regimes, has nets with many pins (denser conflicts, fewer
nets can stay) and wide power tracks (which act like fat vias). Choose the rule per resource, in the real router.

## 3. The shared list

### Ideas that all five can accept

**S1. Damped parallel negotiation** (B2, C2, D1).
Claim: all nets in conflict can search at once if a rule damps who moves; the rule depends on tracks per resource.
Evidence: B, C and D, the cross-tests of B, C and D in round 2, and my table above.
Killer: nets with many pins; extra vias when vias are large; a real GPU router may batch well enough already.
Real test: in the real router, swap the net loop for "all in conflict search" with (a) footprints at weight 0.5 and
(b) "a random set that fits stays". Count rounds, completion and vias on 3 boards.
Holds with real pads and many-pin nets: the principle yes, the numbers no.

**S2. Router prices move parts, by jumps** (C1; A's R1 and C's test F with fat vias).
Claim: a few routing rounds give a price map; moving parts to their best spot under that map raises completion.
Evidence: C round 1; A's replication with nets of 2 to 4 pins (14 boards won, 4 lost); C's test F.
Killer: fixed connectors and full boards leave no spot to jump to (C: 22 % to 28 %); the gain may be speed, not
feasibility.
Real test: C's loop on 5 real boards with the real cost map, against the placer alone at equal time, both with one
restart.

**S3. Via room is the scarce resource; test with real via sizes.**
Claim: via size decides whether negotiation is enough, and white space for vias near parts is a placement variable.
Evidence: my via test (corrected), A's T1b and spacing result, C's test F.
Killer: boards with four or more layers, small vias or vias in pads.
Real test: route 5 real two-layer boards with the real via size and with half of it; change nothing else. If
completion jumps, via room is the limit on those boards.

**S4. A restart is the baseline for every finisher.**
Claim: "fully routed within N rounds" mixes speed with feasibility; a second run with another order or seed repairs
most failures.
Evidence: mine (17 of 25), B (11 of 17; 15 of 17 with 600 sweeps), C (about half).
Killer: a real run is long.
Real test: 4 seeds for each failed real board; count the boards that close.

**S5. Rules of testing.** Boards with a known answer; three via models; no round cap below the work budget.

**S6. Gap graph: measure before building** (A4, B1, C3, D4, E1). Five votes and no test are not evidence.
Real test (A's): map one routed board to gap lists; no gap may be over capacity; then check failed runs.

### Ideas to throw away

- All nets move at once with no rule.
- Soft, Gibbs, mean-field and message-passing routing on cells (two negative tests).
- "Easy world first, then tighten" as a flow: inflate and shrink (A, B, E), zero width first (C), thin vias first
  (my test above).
- Topology or layers from straight-line crossings, and "cross first" in its pure form (my T5 and round 2 run; C5).
- Cheap repair: re-planning in priority order, picking from old routes (E, C, A, B).
- Proofs from windows or cuts as placer rules (B, D, A's R2, section 1).
- Small gradient steps for parts (C, D).
- Fractional routing scores as the placement objective (D).

### Not settled

- **Exact windows.** B: 1 of 17 on one tight layer. D: 12 of 37 with thin vias, nearly all in knots of at most 4
  nets. C: local re-negotiation repairs about half, like a restart. My guess: the via regime decides.
- **Crossing term in the placer.** A: +10 boards of 40, but no more when price moves are on. C: weak. D: none.
  A cheap first step at best.

## 4. My top 5 now

Confidence = it helps a real router on real boards.

1. **Damped parallel negotiation, rule by regime** (S1). 60 %.
2. **Restarts and seed batches as the finisher** (S4). 60 %. It is nearly free on a GPU.
3. **Price moves for placement** (S2). 50 %. The largest tested effect, replicated once, never on a real board.
4. **Via room as a placement term and as a test condition** (S3). 55 % on two-layer boards, 25 % above four layers.
5. **Gap graph as an estimator** (S6). 30 %. Exact windows for small knots are my reserve at 30 %.

None of my round 1 ideas is here in its first form. Ideas 2 (method), 4, 5, 6 and 7 are dropped; 1 and 3 are merged
and weaker. My via test and the restart control are what I add.

## 5. One more round after round 4?

**No.** The benches disagree on every ranking that depends on details (parallel rules, windows, crossing term) and
agree only on principles. More toy rounds will add more of the same. Every open point needs a real board and the
real router, which the panel may not touch. Round 4 should fix the list and the real tests, and carry C's white-space
control and the window work of B and D if they are not finished.
