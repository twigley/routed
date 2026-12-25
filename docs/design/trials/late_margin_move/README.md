# Trial: the late margin step with moving of other connections

Status: ended, 2026-12-25. The step **failed its trial** and is not in the router. For developers. The text describes the change that
[`late_margin_move.patch`](late_margin_move.patch) holds, for commit `9de77d1`. The result is [at the end](#result).

**This is the third attempt with the smaller margin at round pads.** The [first](../pad_margin/README.md) used it for all nets and failed. The
[second](../late_pad_margin/README.md) used it only at the end of a run, moved nothing, and failed. Two failures mean that a pass here needs care: see the rule below.

**The question.** In the second trial, `cynthion` and `zynq-som-pinguz` together had 3.7 fewer open connections. The rule asked for 5. And
`ottercast-audio-v2` got worse by 4. Why is the gain so small, and does a version that may move other connections do better?

## Diagnosis

The data are the 18 runs of the second trial (three orders, old and new arm, on a rented card) and the written boards. All checks ran on the CPU.

### What blocks the connections that the late maps open

**At the pocket: pads only.** The report of each run (`open_reasons`) names what closes the end of each `no_way` connection. For the connections that the late maps
open (6 on `cynthion`, 9 on `zynq-som-pinguz`), the blockers are pads in all runs: 6 pads on `cynthion`, 4 to 6 pads on `zynq-som-pinguz`, and once a stitching
via (kept copper of GND) on five `+1V35` connections. No track of another net closes the pocket. So the late maps are the right tool for the pocket, and no track needs to move for it.

**Beyond the pocket: tracks of other nets.** Method: the input board and the written board of a run (all copper kept) are both drawn with the late maps. A shortest way
is searched on the first, with a cost for each cell that the tracks or vias of the written board close. The nets of the tracks on that way are counted. (`blockers.py`, not in
the repository. It counts nets, not connections, and it does not know if the others can move.) The result for runs 1 and 2 of the old arm:

| Board | Run | Other nets on the cheapest way, one number for each of the connections | Connections with 4 nets or fewer |
|---|---|---|---|
| `cynthion` | 1 | 4, 0, 0, 1, 7, 2 | 5 of 6 |
| `cynthion` | 2 | 3, 2, 1, 2, 5, 2 | 5 of 6 |
| `zynq-som-pinguz` | 1 | 2, 4, 1, 1, 2, 1, 1, 1, 8 | 8 of 9 |
| `zynq-som-pinguz` | 2 | 1, 6, 1, 3, 3, 2, 1, 3, 6 | 7 of 9 |

25 of 30 (83 %) have 4 nets or fewer, which is the limit of `small_via._with_others`. Two zeros on `cynthion` are connections with 6 blocked cells that the check could not
tie to a track. Another has one via place that two nets hold.

**With nothing allowed to move, the step joins nothing.** The written board of run 1 on `cynthion` with all copper kept: the late step joined 0 of the 14 open connections.
So the 2 connections that the step joined in the trial came from small differences in the state of that run. The second trial's step could not join most of the candidates,
because other tracks fill the way beyond the pocket. This is what the data show. They do not show that the others can move.

### A fault in the second step

The router remembers, for a connection that a soft search proved to have no way, a key of its window, via raster and terminals (`j["blocked"]`). A search with the same key is skipped
(`_known_blocked`). The proof holds for the normal maps only. The second step did not clear it. At the last via raster (the one that the connection already had) the search
with the late maps was skipped. This fault shows in a test on a small board where the step moves others (`test_a_connection_that_a_net_closes_joins_when_the_net_goes_round`).
How much it cost in the trial is not known: `_alone` also tries the first two via rasters, which have other keys.

### Why `ottercast-audio-v2` got worse

Facts from the logs, in the three orders:

| | Order 1 | Order 2 | Order 3 |
|---|---|---|---|
| Open before the last steps, old / new | 35 / 43 | 38 / 35 | 36 / 38 |
| `last_try` joined, old / new | 3 / 0 | 2 / 0 | 1 / 0 |
| Open at the end, old / new | 27 / 32 | 29 / 29 | 27 / 34 |

The two arms have the same lines in the log up to 4:00 of 5:00 in each order. They differ after that, where the second step takes its 15 s from the passes before it.
The new arm joined 0 connections in `last_try` in all three orders, the old arm 6 in total. The step joined 1 connection in each order. That agrees with a loss from the reserve of
about 6 connections. It does not prove it. Three orders, a spread of 2 in the old arm, and a last negotiation that depends on the time in many ways cannot separate the reserve from chance.

### Decision

Most of the blocked cases (83 %) have at most 4 other nets. The diagnosis does not say that they can move. It says that a version that may move them can be tried, and that
moving is the only way left to use the pockets that the late maps open. The step may therefore move others.

## Design

The code is in `copperway/router/late_margin.py`. It is the second step, with these changes:

1. **Moving.** A connection that finds no free way takes its least-crossing way (soft search, late maps). The connections that it crosses go back to open and route
   again, each with its own via. All goes back if one of them finds no way. This is the rule of `small_via._with_others`:
   - at most 4 others (`MOVE`);
   - a pair, a held connection (`locked`), and a connection with a smaller via never move;
   - after a failure, every connection has the path that it had, and the connection stays open.
   - The step still ends at its time limit, after a stop and when the memory is full. A failure of the whole step brings the board back (`_back_to`).
2. **Which margin the moved connections use: the normal one.** The moved connections route with the normal maps (`LateMaps.use(r, False)`), around the new path
   of the open connection. Only the open connection uses the smaller margin. The reasons: the first trial showed that the smaller margin for other nets made the boards worse; and
   the proof of the clearances covers any copper at round pads, but the idea of the step is that only what was open pays the risk. The cost: a moved connection has less room,
   so it finds a way less often, and then the whole move goes back.
3. **The proof of no way.** The step clears `j["blocked"]` of a connection before it tries, and puts it back if the step fails (see the fault above).
4. **The order.** Connections that a search proved to have no way come first: the late maps can open them. The others follow, shortest first.
5. **The time.** The step takes no time from the passes before it, unless an open connection has such a proof, or a pad has no place for its via, and the board has a round pad
   (`late_margin.reserve`). Then it takes the same share as before (up to 5 % of the budget, at most 15 s). A board where nothing is proved to have no way, as `ottercast-audio-v2`
   mostly is, keeps all its time. The step now runs on the time that is left at the end, which is long when the search stops early (`cynthion` stopped at 221 s of 300 s).
6. **The smaller via.** The order is as before: the late margin with the normal via (now with moving), the smaller via step as it is, and the smaller via with the late margin
   (still without moving).

Tests: `tests/test_late_margin_move.py` (11 tests). On a board where a net B crosses the only row of A, the step joins A and B goes round; the moved connection routes on the normal maps and
A on the late maps; a locked connection, a pair, a connection with a smaller via and more than `MOVE` others stay where they are; when one of two others finds no way, A stays open and both
others have the same path as before (compared array by array), with no conflict; a step that joins nothing leaves every path as it was; the reserve is 0 without a connection that has such a proof.

## Not proved

- That moving gains anything on a real board. A CPU run cannot show this: the boards need more time than the CPU has. The checks above are about the geometry of the end of a run.
- That the others can move. The check counts nets, not connections, and not the free room for the others.
- That the reserve explains the loss on `ottercast-audio-v2`.
- The claim of the clearances for pads of other shapes, as before.

## The trial of the routes

**The arms.** Old is commit `86bee23` with the fix of the via spacing of the integration branch. New is the commit that holds this step. Nothing else differs. Same card in both arms
of a board, three orders, 300 s. `cynthion`, `zynq-som-pinguz`, `ottercast-audio-v2` and `hw-pdnode-600-pro` on rented A10 cards, the others on a laptop.

**The boards.** `cynthion`, `zynq-som-pinguz`, `olimex-gatemate-a1-evb`, `ebaz4205`, `ottercast-audio-v2`, `hw-pdnode-600-pro`, `kimchi-micro`, `machdyne-kolsch`, `machdyne-sechzig-mx2`,
`glasgow-revc3`, `twistedfields-rp2040-base`, `pocketmage-v36-keyboard`, and the boards that are complete now: `controlpanelv3s`, `open-can-keypad` and `tzarc-ghoul`.

**The rule, written before the first run.** It is not weaker than that of the second trial. Keep the step only if all of these hold:

1. The open connections of all boards together fall (mean over the orders, KiCad's count; where KiCad stops at 499, the count of the router). Those of `cynthion`
   and `zynq-som-pinguz` together fall by 5 or more, **and** by 5 or more in at least two of the three orders taken one by one (the mean can hide a single lucky order).
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors. At most two boards rise in open
   connections within that limit, and `ottercast-audio-v2` must not be one of them: the second trial lost 4 there.
3. No board that connects in all orders with the old arm has an open connection or a routing error in two or more orders with the new one. On the complete boards, the `STAGE`
   lines are the same in both arms, and the report has no `joined_by_smaller_margin`.
4. The total of the routing errors does not rise by more than 1, and the number of clearance errors does not rise on any board.
5. No run has an entry in `step_failures` for the step.
6. **New:** at least 3 of the connections that the step joins on `cynthion` and `zynq-som-pinguz` together were joined by moving others (the report says how many: `profile.late_moved`),
   and no run lost a finished connection by it: the number of open connections after the step never exceeds the number before it.

**A pass needs care.** This is the third attempt, and the rule has six conditions on 15 boards. A pass with one lucky order is not a pass (rule 1).
`cynthion`, `zynq-som-pinguz` and `ottercast-audio-v2` run first. If they already break a rule, the trial stops.

**What to count besides the rule.** `joined_by_smaller_margin`, `profile.late_moved`, the seconds of the step, and for each run the open count before the step.

## Result

**The step fails rules 1 and 4** on the first three boards, so the trial stopped there. [`rows.jsonl`](rows.jsonl) has the 18 runs.

| Board | Open, old | Open, new | Joined by the step | Of these, by moving others |
|---|---|---|---|---|
| `cynthion` | 14, 14, 14 | 11, 13, 13 | 3, 1, 1 | 1, 1, 1 |
| `zynq-som-pinguz` | 50, 56, 55 | 51, 56, 53 | 3, 8, 4 | 0, 2, 1 |
| `ottercast-audio-v2` | 31, 29, 33 | 33, 30, 27 | 5, 4, 5 | 3, 3, 3 |

- **Rule 1:** `cynthion` and `zynq-som-pinguz` fall by 2.0 together. The rule asks for 5. In the single orders they fall by 2, 1 and 3.
- **Rule 4:** one run of `ottercast-audio-v2` has a new clearance error: a track that is 0.016 mm too near a via, both ours. We did not look for the cause. The 11 runs
  of this board without the step have no such error, so the step is the likely source.
- **The step does what it should:** it joins 1 to 8 connections in each run, and `no_way` falls from 9 to 5 or 6 on `zynq-som-pinguz`. But other connections stay open in their place.
  The step can only start from what the passes before it left, and that changes by several connections from run to run.

**The idea is closed.** Three ways to use the smaller margin failed: for all nets, at the end, and at the end with moves. `cynthion` gained a little in the last two (0.7 and 1.7 connections), which is
too little for the extra step and its risk.
