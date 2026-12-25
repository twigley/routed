# Panel member C: round 3

New files in `panel/C/`: `expR3.py`, `poolR3.py`, `logR3_*.txt`, `predictions_round3.txt` (written before the runs).

## 1. Answers

**To A** (do price moves and the crossing term add with 3 x 3 vias?). No. Your result survives. Mine (78 % to 93 %)
was a thin-via result. With 3 x 3 vias on 8 netlists (round 2, test F), nets left in conflict: 3.50 (length), 3.19
(+ crossing term), 1.38 (+ prices), 1.44 (both). I ran 12 netlists, not 15.

**To B** (fresh annealed placements at equal router calls). I was wrong to leave this control out. Section 2: on
the 38 board, 13 fresh placements with the best kept beat C1 clearly, at 4 times C1's time. At equal time C1 beats
the best of 4 and ties with one annealing run 4 times as long. With 3 x 3 vias more annealing gains nothing and C1
does. I did not rerun the 36 board; C1 does not help there. Where it helps and spacing does not: on boards with free
spots, where spacing without prices did nothing.

**To D** (same white space; coin flip with a cap). Blind spreading made more white space than C1 and gained
nothing, with thin and with fat vias (section 2). So white space is not the cause. But the 25 points do not remain,
for another reason: the judge. Coin flip with the price factor capped at 1000: 12 % of 16 runs within 100 rounds,
sequential 69 %. Your probe shows that your rule recovers by 250 rounds. So "5 %" meant "too slow for my round
cap", not "dead".

**To E** (the same router work for the baseline; congestion spreading; why 5 %). With 3 tries of 100 rounds for
every arm, the baseline solves 93 % and C1 93 %. You were right: my round 1 gap was speed. Congestion spreading
equals C1 with thin vias and is worse with fat ones. Why the coin flip is slow in my bench: not tested. My guess:
pads on one layer and few via sites, so several nets fight for one site. D got the same number with D's own code,
so it is not a bug.

## 2. The dispute I settled: is C1 more than white space, and more than extra annealing?

**Predicted:** with a generous judge the baseline reaches 88 % and C1 97 %; blind spreading gets a third of C1's
gain, congestion spreading half, 13 fresh placements half (40 % that they tie or win).

**Setup.** Round 1 bench (38 x 38, thin vias), 15 netlists. All arms start from A (annealing on length, 100,000
moves). One judge for all: capped prices, up to 3 tries of 100 rounds. "Work" = routing rounds until the first
legal result (300 if none).

| Arm | Extra time | Legal in the first 60 rounds | Legal within 3 tries | Work, mean (median) |
|---|---|---|---|---|
| A | none | 40 % | 93 % | 119 (68) |
| Blind spreading: C1's loop, no prices, more white space than C1 | as C1 | 47 % | 87 % | 120 (62) |
| Best of 4 fresh annealings | as C1 | 47 % | 93 % | 101 (71) |
| One annealing, 4 times as long | as C1 | 60 % | 87 % | 83 (40) |
| **C1**, price moves | 7 s | 53 % | 93 % | 72 (57) |
| Congestion spreading: straight length + price under the pads | as C1 | 80 % | 93 % | 60 (39) |
| Long annealing + C1 | 2 x | 80 % | 100 % | 42 (23) |
| Best of 13 fresh annealings (8 netlists) | 4 x | 88 % | 100 % | 37 (24) |

Paired, on work: C1 below A on 10 netlists, above on 2. C1 against long annealing: 9 to 6. Long annealing + C1
against long annealing alone: 11 to 3. C1 against the best of 4: 12 to 3. Blind spreading against A: better on 4,
worse on 9.

**Fat vias** (60 x 60, 3 x 3 vias; judge: 2 tries of 80 rounds):

| Arm | Netlists | Legal within 2 tries | Nets left in conflict |
|---|---|---|---|
| A | 8 | 12 % | 12.5 |
| One annealing, 4 times as long | 8 | 0 % | 11.0 |
| One annealing, 12 times as long (C1's time here) | 5 | 20 % | 11.4 |
| Uniform spacing 2 | 3 | 0 % | 11.7 (A on these: 7.3) |
| Blind spreading | 3 | 0 % | 7.3 (A on these: 7.3) |
| Congestion spreading | 5 | 40 % | 9.0 (C1 on these: 3.0) |
| **C1** | 8 | 62 % | 2.1 |
| Long annealing + C1 | 8 | 50 % | 2.3 |

Paired, on nets left: C1 below A on 7 of 8 and never above; below the long annealing on 8 of 8; below the 12-times
annealing on 4 of 5 and never above.

**Verdict.**

1. **It is not white space.** Spreading with no prices gains nothing in either bench.
2. **Thin vias: it does not beat more annealing at equal time. It ties, and it adds on top** (11 of 15).
   **Fat vias: it beats more annealing** (8 of 8, and 4 of 5 at 12 times the annealing), which alone gains nothing.
3. **On the thin bench the gain is speed, not feasibility.** With restarts every arm reaches about 90 %. For fat
   vias I could not afford a generous judge, so a part of that gap may be speed too.
4. **The priced distance maps are not needed with thin vias.** Prices under the pads do as well. My round 1
   ablation (8 netlists, old judge) said the opposite; I withdraw it. With fat vias the maps do help (3.0 nets left
   against 9.0, 5 netlists).
5. **My baseline was under-annealed in rounds 1 and 2.** 100,000 moves leave 6 to 10 % of length unused. Part of
   each thin-via gain that I reported is a repair of that. A's R1 has no equal-time annealing arm either.

Against my predictions: the completion gap on the thin bench is zero, not 9 points; blind spreading gets nothing,
not a third; congestion spreading gets all, not half. For fat vias I predicted that C1 beats the long annealing
(right) and that uniform spacing comes close (wrong).

## 3. The shared list

### Keep

**K1. Test with vias of real size; via room near parts is a placement variable** (A1's spacing result, E2's frame).
*Claim:* on 2-layer boards with surface-mount parts, room for layer changes near pads limits completion.
*Evidence:* A's T1b (50 % to 88 % by spacing); E's T3 (19 of 24 against 24, corrected); my test F (one placement
goes from routed to 17 nets left). *Killer:* a real via is 1.5 to 2 track pitches wide, not 3; via-in-pad or four
layers remove the limit. *Real test:* route 5 real 2-layer boards with the via at 70, 100 and 130 % of its size;
count open nets. *Toy to real:* likely on dense 2-layer boards; weaker with planes.

**K2. Router prices tell the placer where room is needed** (C1 with A1 as its start; B4, D5, E5 merged).
*Claim:* after the placer has converged on length and crossings, 12 rounds of "route a little, move parts off
expensive cells" cut router work, and with fat vias they cut open nets. *Evidence:* section 2; A's R1 (conflicts
2.40 to 0.55; no board gained with prices off). *Killer:* a converged real placer and a router that restarts;
fixed connectors and large parts cannot jump; supply nets with many pins flood the prices. *Real test:* 5 real
boards, placer alone against placer + price rounds at equal total time, baseline with restarts; count router
rounds and open nets. *Toy to real:* a speed gain is likely; more boards routed is unproven outside fat-via toys.

**K3. Damped parallel negotiation** (B2 = C2, with D1). *Claim:* all nets can search in one batch if each sees an
averaged footprint of the others and the price factor is capped. *Evidence:* undamped fails in three benches;
averaging works in all three at one track per cell, with a weight that must be tuned (0.5 or 0.7); D1 wins where a
resource holds many tracks. *Killer:* fat vias and nets with many pins (E's test); the weight changes per board.
*Real test:* replace the net loop of a real router; compare rounds, open nets and vias on 3 boards. *Toy to real:*
unknown. All tests used 2-pin nets; a net with 30 pins or a wide track touches far more nets.

**K4. Restart before repair** (E; B's experiment 3; my test W). *Claim:* a second run with another seed fixes more
failures than any repair that we tested; a GPU can run seeds as one batch. *Evidence:* E 17 of 25; B 11 of 17
against 0 to 5 for exact boxes; mine 50 %. *Killer:* a restart on a real board costs a full route. *Real test:* 3
seeds on each real board that fails. *Toy to real:* likely to hold.

**K5. Rules of evidence.** Boards with a known answer (A, B, E); three via models; no round cap below the work
budget; restarts for the baseline; an equal-time arm for every method that adds work (section 2); predictions first.

**K6. Gap graph: one estimator test before any code** (A4, B1, C3, D4, E1). Five votes, no test. *Real test:* map
one routed board to gap lists; no gap may be over capacity; on failed boards the fullest gaps must be where nets
fail. *Toy to real:* it fits real pads better than a grid does; pours and wide tracks are open.

### Throw away

- All nets at once with no damping (B, C, D).
- Soft, Gibbs, mean-field and message-passing routing (A8, C7, D7, E7; B and D tested).
- "Easy world first" flows: inflate and deflate (A2, B7, E6), zero width then inflate (C3), and thin vias first
  (E2, step a) unless E's test saves it.
- Repair that brings no new routes: re-planning in groups (C, E), recombining old routes (A's T3), pair memory (E).
- Topology from straight lines: layers fixed by max-cut (E's T5), frustrated crossings (C5), cross-first (E: no
  better than a restart), embedding as a placer (A5, B3, D3).
- Capacity cuts as the reason for a failure (E4, C4, C6; A's R2: worst ratio 0.19 to 0.35). Keep the cut only as a
  filter for boards that are too full.
- Small-step forces from prices (B4, E5, D5, A4's "exact force"): small moves did nothing (C, D).
- Proofs from windows as rules for the placer (B, D: false on routable boards).
- My claim that priced distance maps always matter more than prices under the pads.

## 4. My top 5 now

Chance that each helps a real router on real boards:

1. Restart portfolio and the rules of evidence (K4, K5): 65 %.
2. Vias of real size, and via room as a placement variable (K1): 55 %.
3. Price moves after a converged placer (K2): 45 % (a speed-up is more likely than more boards routed).
4. Damped parallel negotiation (K3): 45 %.
5. Gap-graph estimator (K6): 30 %. Next: exact windows for small knots, 25 %.

## 5. One more round after round 4?

No. The toys have told us what they can. Every open point needs what the toys lack: real pads, fixed parts, wide
supply tracks, planes, nets with many pins. Round 4 should fix the shared list and the real-board tests. One more
toy round would settle only B against D on windows, and both already say that a restart wins.
