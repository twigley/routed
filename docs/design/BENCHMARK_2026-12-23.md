# Benchmark on 135 boards, 2026-12-23

Status: design note, 2026-12-23. One run of one commit on the weekly set of 135 boards, three more connection orders on
the daily panel of 20 boards, and the old boards that are not in the weekly set. A second run of the weekly set, on the
commit at the end of the same day, is in [Second run](#second-run-commit-8f2f467). Its numbers are the current ones.

## Question

The earlier numbers come from 68 boards that we used for months. How does the router do on a wider set? The
[corpus coverage note](CORPUS_COVERAGE.md) describes how we selected the boards.

## Method

- **Commit:** `0fb14b1`. Later work on the working branch (chip clearance rules, a time limit on the last checks, Stop)
  is not in these numbers.
- **Machine:** The test laptop, RTX 3070 Laptop GPU with 8 GB, in WSL2.
- **Task:** route each board again with a search budget of 300 s, one run at a time. A run that took more than 1500 s
  was ended.
- **Count:** the open connections and the routing errors that KiCad's design rule check (DRC) finds. "Connected" means
  0 open connections. "Clean" means connected and no routing error.
- **Data:** the [rows of all 229 runs](trials/bench_2026-12-23/rows.jsonl) and the
  [script](trials/bench_2026-12-23/night.py).

## Result

| Set | Boards | Connected | Clean | Median time |
|---|---:|---:|---:|---:|
| **Weekly set** | **135** | **64** | **50** | **96 s** |
| Its development part | 85 | 34 | 25 | 184 s |
| Its held-out part | 50 | 30 | 25 | 53 s |
| Old development boards | 43 | 27 (27 on 2026-12-21) | 22 (22) | 61 s |
| Old held-out boards | 25 | 12 (10 on 2026-12-21) | 11 (7) | 130 s |

The two old sets overlap with the weekly set, so do not add the rows.

### By size

| Boards of the weekly set | Boards | Connected | Clean |
|---|---:|---:|---:|
| Up to 100 connections | 13 | 10 | 9 |
| 101 to 250 | 39 | 23 | 21 |
| 251 to 500 | 47 | 23 | 14 |
| 501 to 1000 | 24 | 7 | 5 |
| More than 1000 | 12 | 1 | 1 |

**Small and mid-size boards** (2 or 4 copper layers, up to 400 connections): 47 of 78 are connected and 37 are clean,
with a median of 50 s. On the 40 old boards of this kind the result is the same as before: 32 of 40. On the 63 boards
that are new, it is 36. So the old number was too good for a general statement. The new number replaces it.

### Near misses

Of the 71 boards that are not connected, 19 have 1 to 3 open connections, 34 have 4 to 20, and 18 have more than 20.

### Spread over connection orders

The panel of 20 boards ran with four orders. Connected: 9, 10, 9 and 11. Clean: 6, 7, 7 and 8. So a difference of one or
two boards in one run is not evidence.

## Routing errors

40 of the 135 boards have at least one routing error, 689 in total. Three boards give 413 of them:
`zynq-som-pinguz` (201, nearly all hole clearance), `ducktop2-12-keyboard-daughterboard` (142, nearly all tracks in an
area that forbids them) and `ubo-pcb-nvme-bm-to-e` (70, solder mask bridges).

## Boards that are clean but fail the fab check

On 27 of the 50 clean boards the result is `NOT READY TO ORDER`. We read the reason of each. In all 27, the input design
itself is below a minimum of the fab profile `jlcpcb`: for example a pad ring of 0.15 mm where the minimum is 0.18 mm, or
a pour that touches the board edge. The router did not cause these.

## Time

- 27 of the 168 single runs took more than 360 s, although the search budget is 300 s. The longest was
  `open-can-keypad` with 1183 s, of which 883 s went to the checks and repairs after the search. A later commit limits
  this stage. The next run measures it.
- `antmicro-sodimm-ddr5-tester` (12 layers) gave no result in 1500 s. On 2026-12-21 it needed 1591 s, with a longer limit.
  We count it as not connected.

## Second run, commit `8f2f467`

The same 135 boards, machine, budget and connection order. The data are the [rows of the 135
runs](trials/bench_2026-12-23/rows_8f2f467.jsonl).

| | First run (`0fb14b1`) | Second run (`8f2f467`) |
|---|---:|---:|
| **Connected** | 64 | **77** |
| **Clean** | 50 | **72** |
| Full verdict passes | 23 | 34 |
| Open connections in total | 2285 | 1623 |
| Routing errors in total | 689 | 291 |
| Small and mid-size boards: connected, clean (of 78) | 47, 37 | 54, 51 |
| More than 500 connections: connected, clean (of 36) | 8, 6 | 11, 10 |
| Development part: connected, clean (of 85) | 34, 25 | 44, 40 |
| Held-out part: connected, clean (of 50) | 30, 25 | 33, 32 |
| Median time | 96 s | 107 s |
| Runs of more than 360 s | 23 | 33 |

- **What compares and what does not.** The count of open connections did not change, except that the first run counts
  `glasgow-revc3` as 499 (the limit of KiCad's list). The count of routing errors did change: an error that the designer's
  own board has is not ours any more ([hole clearance note](HOLE_CLEARANCE_ERRORS.md)). So a part of the gain in clean
  boards comes from the count.
- **Size of the gain.** 14 boards became connected and one lost its result. The spread over connection orders is one or two
  boards on the panel of 20. This is one order, so the exact gain is not certain.
- **Boards that lost ground.** 12 boards have more open connections than before. The largest changes are
  `olimex-gatemate-a1-evb` (238 to 329) and `espion` (30 to 78). [Later fixes](#later-fixes) says what we found.
- **`key-ripper` gave no result.** KiCad's first check took about 200 s. The router then removed vias that joined nothing,
  and the second check got only the 100 s that were left. The router lost the first result too. A later commit gives
  the second check enough time, and keeps the first result if the second check fails. We count the board as not connected.
- **Where the errors are.** 23 boards have a routing error. `ducktop2-12-keyboard-daughterboard` (124) and
  `ubo-pcb-nvme-bm-to-e` (57) give 181 of the 291.
- **Still slow.** `open-can-keypad` needs 1128 s, most of it after the search. The time limit on the checks did not solve
  this.

### Later fixes

We repeated boards that lost ground, with other connection orders, on both versions (2026-12-24).

- **`espion` was a real loss.** The clearances between groups of nets took nearly all of the time: the router searched for
  17 of 307 s. The same work now takes a fraction of the time, and the maps are the same as before.
- **`luxdmx`** had the same fault, and gains too.
- **`key-ripper`** gives a result again: 1 open connection and no routing error. KiCad needs several minutes for each of
  its three checks, so the run takes about 16 minutes.
- **`olimex-gatemate-a1-evb`** has 335 open connections with the first version and 331 with the second, in the same order.
  So the change was chance.
- **`openrpncalc`** was chance. It left 12 open in the second run, against 7 in the first. In a repeat with four orders the old
  version left 7, 3, 9 and 8 open, and the new one 11, 4, 9 and 6 (means 6.8 and 7.5). Both versions start with the same maps and
  the same first rounds.

| Open connections (KiCad) | First run | Second run | After the fixes |
|---|---:|---:|---:|
| `espion` | 30, 29 | 78, 71 | 31, 28, 31 |
| `luxdmx` | 48, 48, 48, 48 | 36, 41, 33 (commit `4142a4b`) | 21, 21, 21 |

The tables above do not contain these fixes.

## Limits

- One run for each board outside the panel, on one GPU.
- KiCad stops its list at 499 open connections. `glasgow-revc3` reaches this limit (the router counts 784).
- The boards were placed by their designers. This says nothing about placement from a schematic.
