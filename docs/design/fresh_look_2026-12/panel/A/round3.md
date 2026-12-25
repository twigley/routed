# Panel member A, round 3

## 1. Answers

- **To B** (what share of window proofs is false for the board?). I did not run windows: that dispute went to B and
  D. Their two runs answer it. B: 14 of 17 windows of 9×9 are "impossible" on boards that are routable by
  construction. D: false proofs on 8 routable boards. So most such proofs are false. **I was wrong** to propose that
  window proofs go to the placer. I withdraw that half of my idea 7.
- **To C** (will I replace "crossings are scarce" by "via room is scarce and can be priced"?). Yes. Prices alone
  matched my crossing term in round 2 (30 of 40 each). This round, on a harder board, prices still work and the
  crossing term does not. **I was wrong** in round 1.
- **To D** (is idea 1 "via room", with crossings as a detail?). Yes. The term adds 10 boards at spacing 3 and 2 at
  spacing 6. It stands in for room when room is short. This round shows that it does not survive fixed
  connectors and a wide rail.
- **To E** (crossings or room? Give both arms a restart.). I ran it on the T1b bench (40 netlists, empty board):

  | Arm | Routed, first run | After one restart | Parts box |
  |---|---|---|---|
  | Wirelength, spacing 3 | 20 | 27 | 1574 |
  | Crossing term, spacing 3 | 30 | 31 | 1763 |
  | Wirelength, spacing 4 | 27 | 32 | 1940 |

  With one restart the lead of the crossing term falls from +10 (p = 0.01) to +4 (p = 0.29), and plain spacing 4
  does as well with 10 % more area. **E was right**: most of the T1b gain was speed and room. E's rule (give the
  baseline a restart) changed my own headline result.

## 2. The dispute I was given: C1 and my crossing term on a board closer to a real one

**Bench** (`real_toy.py`, `exp_r3.py`). Finite outline, parts cover 16 % of it. Three connectors fixed at three
edges. 22 other parts. About 49 nets of 2 to 4 pins. One supply rail of 8 pins as a wide track (3 cells), left out
of the crossing count. One more wide 2-pin net. Pads on top only, vias of 3×3 cells, spacing 3. Ground is assumed
to be a plane. 30 netlists not used for tuning. Every failed run gets one restart with another net order. Every
routed board passed an independent check, also for track width.

**Prediction, written before the code** (`prediction_r3.txt`), routed of 30, first run / after restart: wirelength
9 / 13; crossing term 12 / 16; price moves 13 / 17; both 15 / 19; spacing 4 only 11 / 15. One change after tuning
and before the final run: at 22 % cover the baseline routed 0 of 6 tuning boards, so I made the board larger.

| Placement | Routed | After restart | Conflicts left | Vias |
|---|---|---|---|---|
| A: wirelength | 11 | 11 | 3.03 | 58.7 |
| B: A + crossing term (my idea 1) | 9 | 12 | 2.37 | 57.4 |
| A + price moves (C1) | 14 | 18 | 1.13 | 49.9 |
| B + price moves | 13 | 15 | 1.10 | 48.7 |
| A at spacing 4 (white space only) | 8 | 10 | 2.53 | 59.3 |

- **C1 holds.** Conflicts left fall by 63 % (p = 0.003), vias by 15 %. Boards: +3 on the first run (not
  significant), +7 after one restart (8 gained, 1 lost, p = 0.04). My prediction was right here.
- **My crossing term fails.** No gain in boards (9 against 11), 22 % fewer conflicts (p = 0.23). It adds nothing on
  top of price moves. I predicted +3 and was wrong.
- **Uniform white space fails** on a finite board (8 against 11). Room must be put in the right place. Prices do that.
- **10 of 30 netlists were routed by no arm**, also after restarts. No placement idea of the panel touches them.

**Side check: what makes this bench hard?** (`exp_r3w.py`; placement A, routed three ways.)

| Same placement, routed | Routed of 30 | Conflicts left |
|---|---|---|
| As above | 11 | 3.03 |
| All tracks at normal width | 15 | 1.27 |
| Supply rail removed (as if it were a plane) | 22 | 0.77 |

One wide net with 8 pins costs half of the boards. That is more than any placement idea gains here. Every toy of
the panel that has only 2-pin nets of one width leaves out the main cause of failure on this bench.

**Strict reading for real boards.** Tested here: fixed parts, a many-pin wide net, top-side pads, fat vias. Not
tested: real pad shapes, fine pitch, pours, keep-outs, more than one rail, a full board. I expect the price-move
effect on conflicts to hold where parts have free spots, and to shrink on full boards (C saw this). I expect the
crossing term to give nothing that a restart does not give.

## 3. The shared list

### Ideas that all five can accept

**S1. Router prices move the parts (C1).**
*Claim:* after a few negotiation rounds, a move of each part to the legal spot with the lowest priced distance to
its nets cuts the conflicts that the router leaves.
*Evidence:* four tests in two benches: C round 1 (66 to 91 %), C's test F with fat vias (3.50 to 1.38 nets in
conflict), my R1 (20 to 30 of 40), this round (3.03 to 1.13). Controls: prices off, random moves, uniform space.
*Killer:* a full board with no free spot; C's missing control (the same time spent on more annealing).
*Real test:* 5 real 2-layer boards that the router leaves open. Unlock the parts that are not connectors. Run 12
price rounds. Count open nets against the placer alone at equal time.

**S2. Restart first, as a batch.**
*Claim:* a second run with another net order finishes a large share of failed runs. Every finisher must beat it.
*Evidence:* E 17 of 25; B 11 of 17; mine 20 to 27 of 40 (T1b) and 14 to 18 of 30 (this round).
*Killer:* boards that fail for a reason of structure (my 10 of 30).
*Real test:* 10 failing real boards, 4 net orders in one GPU batch. *Real boards:* I expect it to hold; it does
not depend on the board model.

**S3. Damped all-at-once negotiation (B2, C2, D1).**
*Claim:* all nets can search in the same sweep if only some may act.
*Evidence:* B, C and D, and their cross-tests. No rule is robust across the toys: averaged footprints came
closest where a cell holds one track, D1's rule where it holds many.
*Killer:* fat vias, wide and many-pin nets make each net touch many others. Nobody has tested that.
*Real test:* replace the net loop in the real router on 3 boards; report completion, sweeps and vias. It is a speed
idea. Nobody claims more boards.

**S4. Via room is a placement variable (E2's placement half, my spacing result).**
*Claim:* with vias of real size, completion depends on free room near the parts, not on board area.
*Evidence:* E's T3, my T1 against T1b, C's test F.
*Killer:* uniform room does not help on a finite board (this round), so only priced room counts. It then merges
into S1.
*Real test:* on 10 routed real boards, count the free via sites within 2 mm of each part with many pins against the
vias used there.

**S5. Rules for every test.** Via size as an axis. Boards with a known answer. One restart for the baseline. No
round cap below the work budget. Report conflicts left, not only "fully routed". Add one wide net with many pins.
*Evidence:* E's correction, C's price cap fault, my table in section 1, my side check.

**S6. Supply nets first (B6, widened).**
*Claim:* take supply nets out of the negotiation: a plane or pour, with each pad joined to "any via" by one flow.
*Evidence:* my side check only (11 to 22 of 30). One bench, one rail: weak.
*Killer:* 2-layer boards with no room for a pour.
*Real test:* on 5 real boards, route with the rails as given and with the rails on a pour; count open nets.

**S7. Kept as tests, not as plans.** The gap graph: map one finished real board to gap lists and check that no gap
is over capacity. Exact windows: only for knots of at most 4 nets (D: 11 of 22), never as a source of placer
rules, and only if they beat a restart.

### Throw away

- All nets at once with no rule (three benches, 0 to 45 %).
- Soft, Gibbs, mean-field and message-passing routing (B, D; my idea 8).
- "Easy world first, then tighten" as a flow: shrink and deflate, zero width first, thin vias first (A, B, E).
- Repair by re-planning, and picking from stored routes (E, C, B, my T3).
- Layers from straight-line crossings, frustrated crossings, pair memory, the single sheet (E, C). With them go my
  idea 3 and D2.
- Window proofs as placer rules (B, D). Capacity cuts as the reason for a failure when vias are large (my R2).
- Placement forces with small steps (C, D). Only whole-board moves worked.
- The planar map as a placer (D's own data). My idea 5 goes.
- **My crossing term as a main objective.** It stays only as a free tie-breaker in the annealer.
- My idea 6 (contract 2-pin parts): untested, and C and D gave good objections. I stop arguing for it.

## 4. My top 5 now

Confidence = it helps a real router on real boards.

1. **Price moves (S1), with via room in the price.** 55 %. Four toy tests, none on a real board, weak on full boards.
2. **Restart as a GPU batch (S2).** 65 %. Cheap, and three benches agree.
3. **Supply nets first (S6).** 50 %. The largest effect that I measured, but in one bench, and it is common practice.
4. **Damped parallel negotiation (S3).** 50 % that it keeps completion at no more than 3 times the sweeps. For speed.
5. **The test rules (S5).** 80 % that they prevent a wrong decision. They changed two of my own results.

Below the line: gap graph as estimator 30 %; exact windows for small knots 30 %; crossing term 20 %.

## 5. One more round after round 4?

**No.** The toys have paid out. The open points need real boards and the real router, which the panel rules
forbid: S1 on boards with pours and full outlines, S3 with real pads, the gap-graph map, S6 on real rails. One more
toy round would only add toy numbers.

Files (in `panel/A/`): `prediction_r3.txt`, `real_toy.py`, `exp_r3.py`, `r3.jsonl`, `exp_r3e.py`, `r3e.jsonl`,
`exp_r3w.py`, `r3w.jsonl`.
