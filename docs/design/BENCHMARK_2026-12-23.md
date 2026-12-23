# Benchmark on 135 boards, 2026-12-23

Status: design note, 2026-12-23. One run of one commit on the weekly set of 135 boards, three more connection orders on
the daily panel of 20 boards, and the old boards that are not in the weekly set.

## Question

The earlier numbers come from 68 boards that we used for months. How does the router do on a wider set? The
[corpus coverage note](CORPUS_COVERAGE.md) describes how we selected the boards.

## Method

- **Commit:** `0fb14b1`. Later work on the working branch (chip clearance rules, a time limit on the last checks, Stop)
  is not in these numbers.
- **Machine:** RAZER, RTX 3070 Laptop GPU with 8 GB, in WSL2.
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

## Limits

- One run for each board outside the panel, on one GPU.
- KiCad stops its list at 499 open connections. `glasgow-revc3` reaches this limit (the router counts 784).
- The boards were placed by their designers. This says nothing about placement from a schematic.
