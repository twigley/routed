# KiCadRoutingTools against Copperway: where it is better, and what we can take

Status: design note, 2026-12-23. **One run for each board and tool.** We stopped the [full protocol](README.md) after the first
order: we need ideas, not a proof. So a difference of a few connections on a dense board can be chance.

## Method

The boards, the seal, the inputs and the judge are those of the [protocol](README.md). KRT is KiCadRoutingTools at commit `d16e4e5`,
Copperway is commit `4b9da30`. "Project's rules" is KRT with `--board-rules --keep-placement`. "Its default" lowers the
rules and can move parts. Each cell has the open connections and the routing errors that KiCad finds with the original
rules. KiCad stops counting at 199 or 499 errors of one type, so large error counts are minimums.

Copperway had a budget of 1800 seconds. The KRT columns are its final results: **KRT had up to 3 hours**. KRT ran on the
processor, three boards at once, and Copperway alone on a graphics card (RTX 3070 Ti laptop).

| Board | Connections | Copperway | Time | KRT, project's rules | Time | KRT, its default | Time |
|---|---:|---|---:|---|---:|---|---:|
| `loadshed` | 189 | 0 + 0 | 21 s | 3 + 0 | 90 s | 0 + 230 | 36 s |
| `sparkfun-gnss-zed-x20p` | 205 | 1 + 0 | 26 s | **0** + 4 | 33 s | 1 + 14 | 36 s |
| `racer` | 222 | 0 + 0 | 21 s | 1 + 0 | 75 s | 0 + 284 | 39 s |
| `atmos-sense` | 223 | 1 + 0 | 38 s | 1 + 0 | 78 s | 1 + 72 | 150 s |
| `tinygo-keyboard-sgh60` | 227 | 0 + 0 | 32 s | 0 + 0 | 57 s | 0 + 151 | 51 s |
| `arduinonmr-arduino-nmr-5-2` | 328 | 0 + 0 | 35 s | 0 + 0 | 123 s | 0 + 31 | 78 s |
| `bitaxe-ultra` | 333 | 0 + 0 | 33 s | 0 + 0 | 153 s | 0 + 356 | 69 s |
| `starlighteye` | 340 | 0 + 0 | 36 s | 0 + 0 | 69 s | 0 + 9 | 75 s |
| `falera` | 353 | 0 + 0 | 91 s | 0 + 0 | 343 s | 0 + 193 | 138 s |
| `espuino` | 360 | 0 + 0 | 34 s | 1 + 0 | 235 s | 1 + 230 | 162 s |
| `ottercast-audio-v2` | 586 | 33 + 0 | 1543 s | **14** + 11 | 3042 s | **1** + 1289 | 1161 s |
| `cynthion` | 1018 | 14 + 0 | 437 s | **4** + 128 | 1710 s | **4** + 1089 | 1755 s |
| `zynq-som-pinguz` | 1171 | 43 + 0 | 1637 s | no result | | **14** + 998 | 7322 s |
| `cm4-baseboard` | 1450 | 18 + 0 | 1720 s | no result | | no result | |

"No result": the run ended at our memory limit of 4 GB, and we did not repeat it. It says nothing about KRT.

## Where KRT is better, and where not

- **Small and middle boards (the first ten rows): not better.** With the project's rules KRT finishes 5 of them and Copperway 8.
  KRT needs 1.3 to 7 times as long, but without a graphics card. Its only gain is one connection on
  `sparkfun-gnss-zed-x20p`.
- **`ottercast-audio-v2` and `cynthion`: it joins more connections.** It joins 23 of the 33 connections that we leave open on
  `ottercast-audio-v2`, and 12 of 14 on `cynthion`. Part of the gain breaks the rules, and part is legal copper that we miss.
- **`zynq-som-pinguz`: no proof.** Only its default finished, in 2 hours, with tracks of 0.089 mm, vias of 0.25 mm, 45 moved
  parts and at least 998 errors. At its own lowered rules KiCad still finds 202 errors.
- **Vias, length and pairs:** mixed, with no clear winner. On the two dense boards our pairs run side by side for a larger
  part of their length (0.48 against 0.24 on `cynthion`). On `falera` KRT is better (0.69 against 0.32).

## Why: rules that it breaks

- **Its default** starts at the smallest sizes of the fab and writes them into the project. All its gains over our result on
  dense boards have hundreds of errors at the original rules.
- **With the project's rules** it still lets a net that fails go below its clearance. On `cynthion` most of the 106 clearance errors are
  gaps of 0.10 to 0.12 mm where the class asks for 0.127 mm. A few are real faults, one of them a short.
- **It draws its own planes.** On `ottercast-audio-v2` it added a full GND plane on In1 and a full +3V3 plane on In2, where the
  designer has other pours. On `cynthion` it added a +3V3 plane on In4. This takes many connections out of the search, but it
  changes the design.

## Why: legal ways that we miss

We checked these at the exact connections, in both boards and in KiCad. Then we tried each idea on a throwaway copy of our router
(300 seconds, one run, judged with the original rules).

| Cause in Copperway | Connections | Trial | Before | After |
|---|---|---|---|---|
| **One via size for each net class.** The project allows a smaller via, but the router never uses it. | 6 balls on `cynthion`, many on `ottercast-audio-v2` | Class via 0.4572 / 0.2032 mm set to 0.41 / 0.16 mm on `cynthion`, 0.6 / 0.3 mm to 0.48 / 0.2 mm on `ottercast-audio-v2` | 14 and 30 | **5** and **15**, no errors |
| **A sense pad inside a shunt pad is closed.** The two pads are a net tie, and KiCad allows a track out of the small pad. Our map blocks it. | 8 on `cynthion` | A short drawn track out of each sense pad (in the run above) | 8 open | 4 open |
| **A ring pad counts as a full disk.** The microphone `MK1` has a pad inside a ring. | 2 on `ottercast-audio-v2` | Read the ring as a ring | 33 | 30, no errors |
| **A mask opening blocks the pad below it.** The reader gives the opening to a pad only if the pad's centre is inside. | 1 on `sparkfun-gnss-zed-x20p` | Test the copper of the pad, not its centre | 1 | **0**, no errors |

The runs with a smaller via use it for all nets of the class, which is more than we propose. "After" on `cynthion` is 4 sense
pads and 1 new open connection: all 6 balls connect. The `ottercast-audio-v2` run with the smaller via includes the ring fix.

**What is certain:** the router had proved "no way" at the ring, the mask opening and the balls, and the trials joined them without
an error. **What is not:** the size of the gain on `ottercast-audio-v2` (30 to 15), because it is one run on a board whose result varies.

## What we can take, in order of value

We counted how often each case occurs in the 289 boards of our two corpora, and in the 135 boards of the
weekly set.

### 1. A smaller via for a connection that fails

- **Evidence:** the table above. In 88 of the 135 weekly boards the project allows a via at least 0.05 mm smaller than its class via. 46 of
  these 88 are not connected. How many of their open connections a smaller via would join, we do not know.
- **How KRT does it:** `net_rescue.py`, `terminal_geometry_escalation` and `_size_escalation_ladder`. After the search, each open net gets
  a new try as a whole, with a narrower track and a smaller via in 2 to 3 steps. A step stays only if the net is then complete.
  A comment there says that the same step in the middle of the search helped about 2 times in 459.
- **What we have:** tracks become narrower (`Rules.neck`), vias do not. `Rules.via_min` holds the limit, the grid already takes a via size
  for each net, and `why.py` already names "smaller via" as a change that opens a pad.
- **Effort:** medium. **Care:** a hole below 0.2 mm can cost more. Stop at the project's minimum, and list the small vias in the report.
- **Cheap test:** give the smaller via only to the nets that are open at the end, and run one more legalisation. Use the daily panel of 20 boards and
  3 orders. Keep it if the open connections fall and no finished board gets worse.

### 2. Two faults of our board reader

- **Evidence:** 3 connections on 2 boards, all proved. A ring pad occurs on 6 of 289 boards. We did not count the mask openings.
- **What we have:** `board.py` says "shortcut: rings count as filled" for a pad drawn with an open circle. For a mask opening it tests the
  centre of the pad. KRT is only the hint here, there is no code to take.
- **Effort:** small, a few lines each. **Test:** one unit test each, and the two boards.

### 3. A way out of a sense pad in a net tie

- **Evidence:** 8 of the 14 open connections on `cynthion`. KRT joins 6 of them, with no error in KiCad. 41 of 289 boards have a
  net tie between pads of different nets. We did not check how many of these pads are really closed.
- **How KRT does it:** `obstacle_map.py`, `_compute_net_tie_corridors`. It opens only the cells where a track touches the large pad inside its own
  small pad.
- **A trap that KRT found, and that we confirmed:** KiCad allows the contact only if the `uuid` of the track sorts before
  that of the large pad (`check_drc.py`, `kicad_tests_tie_waiver`). Of our 8 test stubs, 2 gave a short with a random `uuid`, and none with a
  `uuid` that starts with zeros.
- **What we have:** [the note on open reasons](../../OPEN_REASONS.md) lists net ties of two nets as closed.
- **Effort:** medium. `escape.py` already plans exact stubs for chip pins, so a stub for these pads fits there.
- **Cheap test:** `cynthion`, and the weekly boards with such a net tie.

## Tried or read, and not worth it now

- **A plane of its own.** With KRT's two planes our router left 25 open instead of 30 on `ottercast-audio-v2`, and 12 instead of 15 with
  the smaller via. This is within chance, and it changes the designer's board. At most, print it as advice.
- **The grid on the middle between the balls** (`autoroute.py`, `field_frame`). On `cynthion` the slack is 0.01 to 0.02 mm, so the position of the grid decides.
  With a shifted grid and a 0.1 mm track the "no way" at the balls was gone, but the board ended with 24 open and 8 errors. The smaller via solves the
  same balls better.
- **A fan-out of the chips before the search.** KRT does this for each large chip. The [escape trial](../escape/README.md) already asks this question
  with a stronger test. This comparison gives no reason to skip it.
- **Open connections first on a retry.** We tried it (`docs/design/trials/retry_order/`). KRT makes up to three passes instead (31, 15 and 13 open on
  `ottercast-audio-v2`), which is close to what our retry does.
- **Lower rules as the default, or moved parts.** This breaks the rules that the user set.

## Limits

One run for each board, and one for each trial. The trials used a changed copy of the router in a scratch folder. No code of Copperway changed.
Another job shared the machine during the first trials on `cynthion`, before the runs of the table.
