# On a retry, do connections that failed go first?

Status: experiment, 2026-12-23, on commit `87c9bbe`. **Not added: the rule is not met.** The total fell from 111 to 98 open
connections, but one board became worse by more than its own spread. The rule and the variants were fixed before the runs.

## What a retry does today

- **In one run** (`Router._run`). When the negotiation ends before half of the time budget and connections are open, the
  router starts a new negotiation from the legal result. Round 0 searches only the open connections. All others keep
  their paths, and the cost history of the grid stays. From round 1 on, an open connection has no priority. Each batch
  sorts by the size of the search window, and the legalisation sorts by the number of pad cells. The better result of the
  two stays. Three retries in a row without a gain end the search.
- **`copperway revise`** removes the unlocked tracks of the nets in the guides file and keeps all other copper. A net that
  failed gets no priority, unless the user names it under `first` in the guides.
- **The same board again.** With all tracks kept (the default), the router searches only the open connections, and the
  kept copper cannot move. With `--keep-tracks locked` the run starts from zero and knows nothing of the first one.

## The variants

- `base`: the router as it is.
- `first`: during a retry, the connections that were open at its start go first in each batch and in the legalisation.
- `alone`: also, the retry removes every path that is not held, routes the open connections on the empty board one by one,
  and then negotiates all others. We ran it on one board only (`machdyne-werkzeug`, 10 rounds): both variants and `base`
  ended with 0 open, but `alone` took 250 s for the retry and `base` 74 s. We dropped it for its cost.

## The rule

Keep a variant only if the total number of open connections falls, and no board gets worse by more than its own spread
between orders. "Worse" compares the means of a board over 3 connection orders. "Spread" is the largest minus the smallest
result of `base` on that board. A board counts if a retry starts for at least 2 of its 3 orders. At least 8 boards must
count.

## The method, and why it does not use a time limit

First we scanned 11 boards on the CPU with budgets of 60 to 100 seconds, some of them with at most 10 rounds for each
negotiation. **Not one of them started a retry.** One negotiation used more than half of the budget, or the board was
complete. So on these boards, with a short budget on the CPU, no order of the retry can help.

To measure the idea anyway, `trial.py` counts rounds and not seconds: 5 rounds for each negotiation, then at most 3
retries. The run up to the first retry is the same for each variant, so it runs once for each board and order, and each
variant goes on from that same state. The result does not depend on the load of the machine. Few rounds leave more
connections open for the retry than usual, which gives the idea more chances than a normal run does.

We changed this method after we fixed the rule, and before we saw a difference between the variants. The rule stayed the
same. "Open" is the count of the router, without KiCad's check. We took small boards, most of them in the order of their
search area, so that the runs fit in one night, and ended after 8 boards that count. Boards with no open connection at the
first retry of order 1 do not count. Three boards were cut for their time: `fcd-0003-1s-xplorer64` (over 900 s),
`rpi-rp2350a-minimal` (not finished, not in the table), and `hair-electrolysis-machine-hardware` (16 minutes for order 1, 9
open in both variants, so orders 2 and 3 did not run).

```bash
python docs/design/trials/retry_order/trial.py board.kicad_pcb 1     # connection order 1
```

## The result

Each cell has the results for connection orders 1, 2 and 3. All runs are in [the result table](results.csv).

| Board | Connections | Open at the retry | `base` | `first` | Change of the mean | Spread of `base` |
|---|---|---|---|---|---|---|
| `faderbuddy` | 76 | 3, 3, 2 | 1, 3, 2 | 1, 2, 0 | -1.0 | 2 |
| `okhi` | 103 | 4, 4, 3 | 1, 1, 1 | 1, 1, 1 | 0 | 0 |
| `py32-bq25798-solarcap-charger-charge-core` | 117 | 2, 2, 2 | 1, 1, 1 | 1, 1, 1 | 0 | 0 |
| `open-espilot` | 261 | 10, 11, 11 | 8, 8, 6 | 10, 7, 8 | +1.0 | 2 |
| `rtlplayground-modchip` | 55 | 1, 1, 1 | 0, 0, 0 | 0, 0, 0 | 0 | 0 |
| `esp32-drone` | 158 | 4, 7, 7 | 0, 0, 0 | 0, 0, 1 | **+0.3** | **0** |
| `mm32-clion-project` | 163 | 28, 23, 31 | 25, 21, 22 | 23, 19, 17 | -3.0 | 4 |
| `easyduino-rp2040` | 153 | 7, 5, 6 | 5, 1, 3 | 2, 1, 1 | -1.7 | 4 |
| **Total** | | | **111** | **98** | | |

- **First part of the rule: met.** The total falls by 13 connections. Of the 24 pairs of runs, 8 are better, 3 are worse and
  13 are equal. Chance alone gives such a total in 13 % of cases (exact sign-flip test), so this is not proof of a gain.
- **Second part: not met.** `esp32-drone` connects completely with `base` in all 3 orders, and `first` leaves 1 connection
  open in one order. Its spread is 0, so this counts as worse.
- **No gain is larger than the spread of its board.** 9 of the 13 connections come from one board, `mm32-clion-project`.

## The decision

We do not add it. The effect is not proven, it can open a connection on a board that was complete, and on the CPU with a
short budget a retry does not start.

The idea is not disproved. If a dense board on a graphics card is seen to spend its time on retries, repeat the test there:
more orders, the normal limits, and `scripts/compare_versions.py spread`. The change is small: two sort keys (`patched` in
`trial.py`). Fix a new rule first. Do not relax this one after the fact.
