# Panel member B: round 3

New files: `exp5_dbench.py`, `exp5_fill.py`, `exp5_prediction.txt`, `exp5_*.jsonl` (windows on D's boards; D's
code is copied unchanged to `dcopy/`), `exp3_fill60.jsonl`, `exp6_corridor.py`, `exp6_prediction.txt`,
`exp6_results_64_8_6.jsonl`.

## 1. Answers

A, C, D and E asked the same thing about B1: does a plan on gaps become legal one-track copper? I ran it
(experiment 6, below). **I was wrong on B1's 60 % and on B4's "witness" claim.**

- **C** (can the 30 four-track answers become one-track layouts?): those problems were not built from a
  one-layer layout, so the question has no fair answer on them. I built the fair form. Result: 0 of 30 plans
  became legal copper inside their blocks. 28 of 30 plans held a crossing that is certain.
- **E** (two nets enter in one order and leave in the other): nothing in a capacity model detects it. With a
  price on certain crossings all 30 plans were free of them, and still 0 of 30 became legal. Detection needs the
  order of the nets in every gap as state. I have no test of a router that keeps it.
- **A** (which test without real boards?): this one. The answer is no. With wide corridors the plan cut
  completion from 24 to 15 of 30, as E's T5 did.
- **D** (what share of failed boards has an overfull gap?): none. All my boards are routable, so no gap is
  overfull for the right topology. A failed search has no cut as witness; only an unroutable board has. A placer
  can learn where nets fought (C1's prices). It cannot get a proof from a gap price.

### Experiment 6: plan on gaps, then copper (toy)

Fine board 64 x 64, one layer, about 63 nets, 40 % fill, built from a legal layout. Blocks of 8 x 8 cells; the
plan allows 6 tracks across a block border that is 8 wide. Every net must stay inside the blocks of its plan
("hard"), or inside those and their neighbours ("wide"). Every run gets one restart. Predictions are in
`exp6_prediction.txt`.

| Arm | Legal, of 30 | Cells left over |
|---|---|---|
| No plan (plain negotiation) | 24 | 0.4 |
| Control: blocks of the planted legal routes, hard | 15 | 0.8 |
| Plan, capacity only: hard / wide | 0 / 15 | 17.2 / 0.9 |
| Plan, capacity + price on certain crossings: hard / wide | 0 / 14 | 15.4 / 0.9 |

Three of my four predictions held; I had expected 20 to 40 % for the priced plan and got 0. Two readings:

- "Capacity, then sort the nets inside each gap" is not a method. The plan picks a topology that has no legal
  copper, and the certain crossings are only a small part of the reason.
- Even corridors that are known to hold a legal layout were harder for the negotiated router than no corridors
  (15 against 24). A plan needs an exact realisation step, not negotiation inside corridors.

Toy limit: pads sit inside my blocks; in a true gap graph they are the corners. Some of the failure is the
model's. I expect the direction to hold on real boards, and to be worse with wide tracks.

## 2. The dispute I was given: windows fixed 1 of 17 (B) and 12 of 37 (D)

I ran D's window code on D's boards, and added one rule and one counter.

**Predicted** (`exp5_prediction.txt`): the cause is the via. D's windows can add a layer change; mine cannot.
So (1) a rule "no more layer changes than before" cuts D's rate to a third; (2) 70 % of solved windows add
vias; (3) on D's generator with one layer, windows fix under 15 %. After those failed I predicted (4): fill is
the cause, and at 60 % fill my bench reaches 35 %.

| Bench | Cells with copper | Failed runs fixed (windows 9 x 9 to 15 x 15) |
|---|---|---|
| D's boards, two layers, D's code | 39 % | 4 of 12 (D's log: 5 of 12) |
| The same, no new vias | 39 % | 3 of 12 |
| D's generator, one layer, 16 nets | 27 % | 3 of 10 (3 of 5 on boards known to be routable) |
| Mine, one layer | 71 % | 1 of 17; 3 of 17 up to 13 x 13 |
| Mine, one layer | 60 % | 0 of 14; 1 of 14 up to 13 x 13 |

Of 8 windows that D's code solved, 4 added vias, 2 kept the count and 2 used fewer.

**Result: predictions 1 to 4 all failed.** (Only the reproduction of D's rate held.) It is not the via, not the number of layers, and not the window
size: D's method gives D's result in my hands, also on one layer. The method is the same in both tests. The
boards differ. D's are random short nets on boards that are 27 to 46 % copper. Mine are planted from winding
routes at 60 to 71 %. In a full window, frozen ports leave no other answer. "At most 4 nets in conflict" (D) is
needed but not enough: all my failures have 2 to 4. I cannot say where between 46 % and 60 % it breaks, because
my router does not fail on sparse boards. Samples are small (5 to 17 runs for each row).

**For real boards:** unrouted nets sit in dense places (fine-pitch escape, connector rows). Those look like my
bench. Open areas look like D's. I expect windows to fix easy leftovers and miss the hard ones. Wide power
tracks and many-pin nets make a window fuller, so worse.

## 3. The shared list

### Ideas that all five can accept

**S1. All nets search in one sweep, with a rule that limits who acts.**
- Evidence: three benches (0 to 45 % without a rule, near the sequential router with one), plus cross-checks by
  C, D and me. No rule won in every bench.
- Killer: 3 x 3 vias, many-pin nets and wide tracks make the conflict graph dense. The rule may need tuning for
  each board.
- Real test: change only the move rule in a batched negotiated router. Five boards. Count completion, sweeps, vias.
- Toy to real: "plain all-at-once fails" should hold. Which rule wins will not transfer.

**S2. Router prices move parts across the board (C1), after wirelength and a crossing term, with room for vias.**
- Evidence: C (66 % to 91 %), A's replication with fat vias and nets of 2 to 4 pins (20 to 30 of 40; with prices
  off 21), C's test F.
- Killer: a tight board has no free spot (22 % to 28 %). Fixed connectors. Part of the gain may be speed (E).
- Real test: placer alone against placer plus price moves at equal time, on five boards. Count unrouted nets.
- Toy to real: partly. Planes remove the supply nets, so the price map must leave them out.

**S3. Via size sets the regime. Test rules: real via size, boards with a known answer, one restart for the
baseline, no round cap below the work budget.**
- Evidence: E's T3, A's T1b, C's rerun. This is a rule for tests, so it has no killer.

**S4. Restart, a longer run or a batch of seeds is the first finisher.**
- Evidence: E (17 of 25), C (about half), mine (restart 11 of 17, four times the sweeps 15 of 17).
- Killer: on a real board the leftover nets may be impossible for that placement. Then only S2 helps.
- Real test: run the real router with four seeds on boards that it fails. Count boards finished.

**S5. Exact windows: only for small knots in sparse areas. Never give their proofs to the placer.**
- Evidence: D (12 of 37; 11 of 22 for small knots), section 2, false proofs in both benches.
- Real test: measure the copper share in a box around each unrouted net of a real board. If most boxes are over
  half full, drop S5.

**S6. Gap graph: an estimator at most, until a real board is mapped.**
- Evidence: none for a router. Experiment 6 is evidence against the capacity form.
- Real test: A4's. Map finished boards to gap lists; check slack against real failures.

### Throw away

- Shrink or inflate-and-deflate as a flow (three benches). Keep A's squeeze pass and benchmark maker.
- Soft, Gibbs, mean-field and message-passing routing (B, D; C and E agree).
- Recombining stored routes (A's T3). Repair by plain re-planning (E, C).
- Window proofs as placement rules (D, B).
- Layers chosen from straight-line crossings, and "cross first" (E's two tests).
- A planar sketch as the placer (A5, D3, my B3). D's count stays as a half-day diagnostic.
- Capacity cuts as the reason of a failure (A's R2: no failure had one with fat vias). Keep E's cut as a filter.
- New: a capacity plan on gaps followed by sorting (my B1 in that form). Placement by small gradient steps (my
  B4, D5, E5): C and D showed that only jumps work.

## 4. My top 5 now

Confidence = it helps a real router on real boards.

1. **S1 with a seed batch** (B2, C2, D1). 50 %.
2. **S2, price moves with via room** (C1, A1, placement half of E2). 45 %.
3. **S4, restarts and longer runs as the finisher.** 60 %. Windows in sparse areas (S5) on top: 25 %.
4. **S3, the test rules.** 80 % that they change what we build.
5. **S6, gap graph as an estimator.** 30 %. As a router that keeps net order: 15 %, down from 60 %.

Sixth, outside the shared list: B6, exact flows for interchangeable nets. 35 %. Nobody tested or attacked it.

## 5. One more round after round 4?

No. In rounds 2 and 3 a toy result failed to survive a move to another toy three times (D1's rule, the coin
flip, windows). Every open point now depends on real pads, real via sizes, planes, wide tracks and nets with many
pins. Three one-day tests on real boards (S1, S2, S4) would settle more than another panel round.
