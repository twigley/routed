# Do dense boards need a separate escape stage?

Status: decided on 2026-12-23: **do not build an escape stage.** The short form ran (32 runs, RTX 3070 Laptop GPU, 300 s, one
run for each variant). The score and the decision rule below were fixed before the runs.

## Result

- **Even the designer's own escapes do not finish these boards.** They are an upper limit for a stage of our own. With them
  (variant B), the router closes half of the open connections on 2 of 6 boards by the KiCad count, and on 0 of 6 by the
  router count. The rule asks for most boards.
- **The same length of copper at other places helps nearly as often.** B is clearly better than the control C on 2 of 5
  boards (KiCad count) and on 0 of 5 (router count).
- So the limit is the space in the channels, or the search. It is not the way out of the chip.
- The check board `starlighteye` connects in all four variants.
- **Limits.** One run for each variant, so the number of one board can be chance. On `zynq-som-pinguz` the kept pours join nearly all:
  1 connection stays open by the KiCad count, and 56 by the router count. We did not run the full form, because the rule
  asks for it only if the short form does not decide.

The [summary of the 32 runs](summary_short_2026-12-23.txt) has all numbers.

## Question

An escape (or fan-out) is the short track from a pad of a ball grid array (BGA) or fine-pitch part to the free area
beside the part, with the via that it needs. The router has no separate stage for it: one search routes each connection
from pad to pad. The exception is the exact stub for a pin with no legal cell (`copperway/router/escape.py`).

Do boards with large BGA and fine-pitch parts fail because this stage is missing? Of the boards with more
than 400 connections, 0 of 10 with a BGA connect, and 5 of 17 without (saved runs of 2026-12-21, commit `c9dc387`).

**Method.** We keep a part of the designer's finished copper and let the router do the rest. If the designer's escapes do
not help the router, our own escape stage, which will not be better than the designer, cannot help either.

## Step 1: which connections have no way at all

`static.py` loads each board as the router does and asks `copperway/router/why.py`, for each planned connection, if a way
exists past the fixed obstacles. It does not route. We ran it on the CPU of a laptop on the 43 boards of the check `s40l`
and the 25 held-out boards, with commit `348da22`.

- **All 68 boards are complete.** Four needed a second pass with a longer time limit (800 s).
- **The escape is not closed by fixed obstacles.** The 8 BGA boards that we use left 1142 connections open in the saved
  runs. Only 44 of their planned connections have no way.
- **`glasgow-revc3` is a set-up fault.** A keep-out closes 784 of its 798 connections.
- **Where no way exists, the rules are the first question.** On `ottercast-audio-v2`, 15 of 17 closed connections stop at a
  ball of U1, and a narrower track or a smaller clearance opens them. On `cynthion`, 6 of 14 stop at a ball of IC1, and a
  smaller via opens them. An escape stage with the same rules cannot open them.

The table has the boards with an open connection in the saved runs or with a closed one. "Open" is the router count of the
saved runs. Those runs are older (`c9dc387`), so the two columns do not come from the same code. The other 39 boards that
were checked have neither. "On hard parts" counts the connections with an end on a hard part ([step 2](#step-2-the-variants)).

| Board | Connections | On hard parts | Open, saved run | No way | Closed at (first 3) | First obstacle |
|---|---|---|---|---|---|---|
| `antmicro-m2-pcie-adapter` | 97 | 45 | 4 | 0 | - | - |
| `ukmarsbot-mainboard` | 100 | 0 | 1 | 1 | J5 1 | other |
| `piantor-left` | 139 | 0 | 5 | 5 | K20 2, K10 2, K00 1 | other |
| `stereo-hat` | 142 | 52 | 9 | 9 | REF** 9 | board edge |
| `twistedfields-rp2040-debugger` | 152 | 71 | 1 | 0 | - | - |
| `olimex-rp2350-pico2-xxl` | 260 | 113 | 44 | 3 | R13 1, C23 1, EXT2 1 | other |
| `pico-ice-rev3` | 296 | 140 | 5 | 0 | - | - |
| `pocketmage-v36-keyboard` | 345 | 128 | 69 | 9 | U9 8, U3 1 | copper graphic, mask opening |
| `rootthecause-dcdc` | 382 | 22 | 6 | 5 | U10 3, U5 2 | pad |
| `quiver-main` | 441 | 136 | 2 | 0 | - | - |
| `machdyne-sechzig-mx2` | 451 | 254 | 9 | 0 | - | - |
| `moteus-x1` | 474 | 116 | 15 | 10 | NT4 3, NT2 2, NT5 2 | pad |
| `corne-cherry-hotswap` | 490 | 190 | 34 | 6 | rU1 3, U1 3 | pad |
| `antmicro-poe-usbc-pd` | 563 | 179 | 2 | 2 | R74 2 | copper graphic |
| `ottercast-audio-v2` | 573 | 250 | 36 | 17 | U1 15, MK1 2 | pad |
| `buspirate5-rev10` | 641 | 211 | 1 | 0 | - | - |
| `machdyne-kolsch` | 672 | 340 | 6 | 1 | U1 1 | pad |
| `twistedfields-rp2040-base` | 726 | 163 | 38 | 6 | U19 4, U15 2 | pin escape, pad |
| `glasgow-revc3` | 798 | 309 | 784 | 784 | U30 86, U1 52, J5 18 | keep-out |
| `olimex-gatemate-a1-evb` | 895 | 379 | 154 | 4 | U1 3, kept copper 1 | pad, kept copper |
| `cynthion` | 945 | 495 | 17 | 14 | IC1 6, R42 2, R1 2 | pad |
| `zynq-som-pinguz` | 1058 | 790 | 89 | 3 | U1 3 | pad |
| `zynq-sdr-dongle` | 1075 | 754 | 501 | 5 | U13 3, SW2 2 | pad, board edge |
| `butterstick` | 1089 | 594 | 330 | 0 | - | - |
| `hw-pdnode-600-pro-pdnode-mini-100` | 1302 | 478 | 1 | 0 | - | - |
| `librevna` | 1369 | 577 | 6 | 0 | - | - |
| `cm4-baseboard` | 1426 | 749 | 43 | 0 | - | - |
| `classic-repair-toolbox` | 1793 | 0 | 1212 | 0 | - | - |
| `antmicro-sodimm-ddr5-tester` | 1932 | 950 | 688 | 0 | - | - |

If most open connections of a board have no way, a new stage is not the first fix. This holds for `cynthion` (14 closed,
17 open), `moteus-x1` (10 of 15) and `rootthecause-dcdc` (5 of 6), and for some boards with few open connections. It does
not hold for the other dense boards.

`zynq-sdr-dongle` has no project file. It now takes its rules from the copper, and only 5 connections have no way (467
before). Its saved count of 501 open connections says nothing about the present code.

## Step 2: the variants

`variants.py` makes four boards from each finished board.

| Variant | Copper of the designer that stays |
|---|---|
| A | None, except what the designer locked: today's case |
| B | The tracks and vias that join a pad of a hard part, up to 2 mm outside the pad field of the part |
| C | Control: the same length of copper around other parts, chosen at random, outside the area of B |
| D | Control: the hard parts again, but only the first via of each pad and the shortest way to it (up to 3 mm) |

A hard part is a BGA (16 or more balls in 4 or more rows and columns) or a part with 8 or more surface pads and a median
pitch of 0.5 mm or less. The pad field is the convex hull of the pads.

How the variants keep the comparison fair:

- **Lock, not remove.** The copper to keep is locked, and the rest stays in the file unlocked. The router keeps locked
  copper by default and replaces the rest. We do not use `--keep-tracks all`, because it needs files with less copper.
  The router takes facts from the copper of the file: the rules of a board with no project file, the stitching vias, and
  the comparison with the designer. With locked copper these are the same in all variants. `variants.py` loads all four
  files and compares the rules (`same_rules`), and `run_queue.py` stops if they differ.
- **Clean cuts.** A track or arc that crosses the border is split there. The part inside is locked.
- **No closed ends.** A cut in a tight bundle leaves an end with no legal grid cell. On `machdyne-sechzig-mx2`, 20 nets of
  B had such an end, which would make B look worse than it is. `variants.py` therefore moves the cut of such a net 0.5,
  1.5 and then 3 mm outwards. If the end is still closed, it keeps all copper of the net (up to 20 pads). Such a net is
  complete, so it is out of the comparison. D has no cut to move and keeps the net at once. `closed_nets_first`,
  `cut_moved`, `kept_whole` and `closed_nets_left` in `variants.json` give the numbers.
- **Pads with no way.** A pad that is closed with nothing kept counts as connected in all variants.
- **No loose copper.** A track in the area that does not reach a pad of the part does not stay. The cut ends stay: they
  are where the router continues.
- **Planes and power vias.** The via of a ground or power pad stays with the pad. Stitching and thermal vias stay in all
  four variants, as in a normal run.
- **Differential pairs.** Both halves of a pair start at the same part, so they are cut at the same border.
  `pairs_split` counts the pairs with one half kept.
- **Tuning patterns.** Their tracks stay as plain tracks. The pattern itself is removed in all variants that keep copper
  and in A.

## Score

The unit is an open connection: a net whose pads form *n* separate pieces has *n* - 1. `score.py` measures the written
board, not the router's report, and gives two counts:

- **Router count:** tracks, vias, and the planes of inner layers join pads.
- **KiCad count:** tracks, vias, and all filled pours join pads.

Kept copper already completes some connections (for example, a BGA ball to a capacitor under it). They must not count as a
success. So a **ruler** takes the pads that the kept copper of a variant joins as joined in every variant, A included:

- Ruler B compares B with A, ruler C compares C with A, and ruler D compares D with A. The share that a variant closes is
  1 - open(variant) / open(A), both on the ruler of the variant.
- The common ruler uses the kept copper of B, C and D together. It compares B, C and D with each other.

The count is split into connections **at the hard parts** and **the rest**. For each net, the pieces that hold a pad of a
hard part count for the hard parts, up to *n* - 1. The value of a board is the median of its 3 runs.

## Decision rule

Fixed before the runs. `summary.py` applies it to both counts. The KiCad count decides, and the router count must not
contradict it.

A board counts for a variant only if A leaves 5 or more comparable connections open. "Most" is two thirds of the boards
that count, and at least 3 boards. "Clearly better" is at most 0.7 times the open connections of the other variant on the
common ruler. "As good as" is at most 1.3 times, plus 1.

**Fair controls.** Added on 2026-12-22, after the variants were made and before any run on the graphics card. The numbers
of the variants showed two weak controls:

- C counts only on boards where its copper is at least 0.7 times as long as that of B. Some boards have too little copper
  away from the hard parts. On `zynq-som-pinguz` C has 4 % of the length of B, so B would win there against nothing.
- D counts only on boards where its copper is at most 0.4 times as long as that of B. On the other boards many nets are
  kept whole, and D is no longer "vias only".

| Form | C does not count on | D does not count on |
|---|---|---|
| Short (7 boards that fail) | `zynq-som-pinguz` | `zynq-som-pinguz`, `ottercast-audio-v2`, `butterstick` |
| Full (13 boards that fail) | The same, `zynq-sdr-dongle`, `cynthion` | The same, `zynq-sdr-dongle`, `twistedfields-rp2040-base` |

With fewer than 3 boards for a control, the result is "not decided".

| Result | Decision |
|---|---|
| B closes half or more on most boards, B is clearly better than C on most boards, and D does not close half on most | Build an escape stage |
| The same for B, but D also closes half on most boards and is as good as B on most | Do not plan whole escapes. Fix the choice of via places and layers at the pads |
| B closes half on fewer than half of the boards, or B is clearly better than C on fewer than half | Do not build it. The limit is the space in the channels, or the search |
| Anything else | Not decided. Run the full form. If it is still not decided, do not build it |

Read the split too. If B closes the connections at the hard parts but the rest grows by as much, the channels are the
limit. The rule counts this as no success, because it uses the sum.

What the experiment cannot show:

- A success of B is an upper limit. The designer chose the escapes with the whole route in view (order, side and layer of
  each exit). A stage of our own knows less.
- The designer's copper holds the designer's order of the exits. C has the same help at other places, so C shows the part
  that comes from any good copper.
- The kept copper and the designer's placement fit each other. A placement from our placer can behave differently.

## Boards

| Form | Boards that fail | Check boards | Seeds | Runs |
|---|---|---|---|---|
| Short | BGA: `machdyne-sechzig-mx2`, `ottercast-audio-v2`, `olimex-gatemate-a1-evb`, `zynq-som-pinguz`, `butterstick`. Fine pitch: `corne-cherry-hotswap`, `olimex-rp2350-pico2-xxl` | `starlighteye` | 0 | 32 |
| Full | The same, and BGA: `machdyne-kolsch`, `cynthion`, `zynq-sdr-dongle`. Fine pitch: `pocketmage-v36-keyboard`, `twistedfields-rp2040-base`, `cm4-baseboard` | `starlighteye`, `antmicro-lpddr4-testbed`, `bitaxe-ultra` | 0, 1, 2 | 192 |

The check boards connect today. If a variant with kept copper does worse than A there, the kept copper itself disturbs the
router. Look at that first.

Left out: `glasgow-revc3` (a set-up fault: a keep-out closes 784 of its 798 connections), and
`classic-repair-toolbox` and `antmicro-sodimm-ddr5-tester` (3 and 2 rounds in 300 s).

## Variant numbers

Made on the laptop with a border of 2 mm and random seed 0. In every board of the table the four variants have the same
rules. "Left to connect" is what the kept copper does not already complete.

<!-- VARIANTS -->
| Board | Connections | Variant | Tracks | Vias | Length, mm (share of the designer) | Left to connect, KiCad count | Nets with a closed end, first / still | Kept whole |
|---|---|---|---|---|---|---|---|---|
| `machdyne-sechzig-mx2` | 453 | B | 3413 | 220 | 2151 (55 %) | 206 | 20 / 0 | 10 |
| `machdyne-sechzig-mx2` | 453 | C | 1108 | 87 | 1934 (50 %) | 271 | 9 / 0 | 10 |
| `machdyne-sechzig-mx2` | 453 | D | 945 | 213 | 790 (20 %) | 292 | 16 / 0 | 17 |
| `corne-cherry-hotswap` | 486 | B | 781 | 55 | 1320 (16 %) | 361 | 37 / 3 | 8 |
| `corne-cherry-hotswap` | 486 | C | 873 | 111 | 1342 (16 %) | 383 | 2 / 0 | 2 |
| `corne-cherry-hotswap` | 486 | D | 145 | 37 | 293 (4 %) | 405 | 7 / 5 | 15 |
| `zynq-som-pinguz` | 1170 | B | 6416 | 622 | 4553 (82 %) | 376 | 7 / 6 | 5 |
| `zynq-som-pinguz` | 1170 | C | 256 | 28 | 181 (3 %) | 998 | 0 / 0 | 0 |
| `zynq-som-pinguz` | 1170 | D | 3129 | 616 | 2353 (42 %) | 597 | 111 / 9 | 133 |
| `ottercast-audio-v2` | 573 | B | 1168 | 102 | 1006 (40 %) | 299 | 11 / 1 | 2 |
| `ottercast-audio-v2` | 573 | C | 1259 | 129 | 1122 (44 %) | 295 | 6 / 2 | 12 |
| `ottercast-audio-v2` | 573 | D | 659 | 115 | 664 (26 %) | 338 | 20 / 5 | 29 |
| `olimex-rp2350-pico2-xxl` | 295 | B | 1055 | 56 | 1073 (31 %) | 171 | 7 / 1 | 4 |
| `olimex-rp2350-pico2-xxl` | 295 | C | 1172 | 62 | 1171 (34 %) | 144 | 4 / 0 | 5 |
| `olimex-rp2350-pico2-xxl` | 295 | D | 227 | 36 | 211 (6 %) | 188 | 3 / 1 | 4 |
| `olimex-gatemate-a1-evb` | 934 | B | 3627 | 315 | 5351 (29 %) | 437 | 52 / 10 | 50 |
| `olimex-gatemate-a1-evb` | 934 | C | 4009 | 605 | 5560 (30 %) | 410 | 13 / 2 | 8 |
| `olimex-gatemate-a1-evb` | 934 | D | 797 | 198 | 1509 (8 %) | 511 | 29 / 3 | 32 |
| `butterstick` | 1224 | B | 12494 | 522 | 4562 (47 %) | 778 | 10 / 3 | 6 |
| `butterstick` | 1224 | C | 5036 | 291 | 3688 (38 %) | 859 | 0 / 0 | 0 |
| `butterstick` | 1224 | D | 5334 | 536 | 3381 (35 %) | 797 | 66 / 5 | 88 |
| `starlighteye` | 340 | B | 356 | 58 | 265 (40 %) | 117 | 0 / 0 | 0 |
| `starlighteye` | 340 | C | 200 | 19 | 293 (45 %) | 148 | 0 / 0 | 0 |
| `starlighteye` | 340 | D | 37 | 45 | 28 (4 %) | 142 | 0 / 0 | 0 |
| `machdyne-kolsch` | 702 | B | 1619 | 252 | 1450 (44 %) | 295 | 14 / 2 | 2 |
| `machdyne-kolsch` | 702 | C | 857 | 147 | 1464 (44 %) | 384 | 1 / 0 | 1 |
| `machdyne-kolsch` | 702 | D | 555 | 243 | 460 (14 %) | 406 | 10 / 4 | 21 |
| `pocketmage-v36-keyboard` | 399 | B | 420 | 31 | 429 (8 %) | 229 | 1 / 1 | 1 |
| `pocketmage-v36-keyboard` | 399 | C | 225 | 21 | 447 (8 %) | 221 | 0 / 0 | 0 |
| `pocketmage-v36-keyboard` | 399 | D | 30 | 15 | 36 (1 %) | 249 | 1 / 1 | 1 |
| `zynq-sdr-dongle` | 1070 | B | 4687 | 577 | 3038 (77 %) | 251 | 13 / 5 | 4 |
| `zynq-sdr-dongle` | 1070 | C | 233 | 18 | 178 (4 %) | 720 | 0 / 0 | 0 |
| `zynq-sdr-dongle` | 1070 | D | 1928 | 524 | 1440 (37 %) | 356 | 47 / 12 | 70 |
| `twistedfields-rp2040-base` | 772 | B | 1038 | 83 | 1410 (18 %) | 585 | 40 / 2 | 12 |
| `twistedfields-rp2040-base` | 772 | C | 1254 | 115 | 1775 (23 %) | 467 | 4 / 0 | 5 |
| `twistedfields-rp2040-base` | 772 | D | 489 | 70 | 788 (10 %) | 640 | 9 / 4 | 17 |
| `cynthion` | 1005 | B | 2463 | 277 | 2146 (53 %) | 392 | 3 / 1 | 0 |
| `cynthion` | 1005 | C | 819 | 91 | 932 (23 %) | 582 | 0 / 0 | 0 |
| `cynthion` | 1005 | D | 648 | 225 | 712 (18 %) | 572 | 16 / 10 | 41 |
| `cm4-baseboard` | 1450 | B | 3645 | 415 | 3771 (35 %) | 702 | 27 / 1 | 4 |
| `cm4-baseboard` | 1450 | C | 1904 | 197 | 2790 (26 %) | 875 | 6 / 0 | 6 |
| `cm4-baseboard` | 1450 | D | 737 | 344 | 566 (5 %) | 1003 | 2 / 0 | 2 |
| `antmicro-lpddr4-testbed` | 344 | B | 1382 | 186 | 785 (82 %) | 72 | 1 / 1 | 0 |
| `antmicro-lpddr4-testbed` | 344 | C | 116 | 30 | 159 (17 %) | 286 | 0 / 0 | 0 |
| `antmicro-lpddr4-testbed` | 344 | D | 327 | 180 | 258 (27 %) | 182 | 3 / 0 | 3 |
| `bitaxe-ultra` | 333 | B | 109 | 10 | 120 (6 %) | 215 | 0 / 0 | 0 |
| `bitaxe-ultra` | 333 | C | 93 | 3 | 127 (6 %) | 218 | 0 / 0 | 0 |
| `bitaxe-ultra` | 333 | D | 12 | 10 | 15 (1 %) | 231 | 0 / 0 | 0 |
| `i3cblaster` | 41 | B | 54 | 2 | 33 (14 %) | 23 | 0 / 0 | 0 |
| `i3cblaster` | 41 | C | 38 | 1 | 38 (16 %) | 32 | 0 / 0 | 0 |
| `i3cblaster` | 41 | D | 2 | 1 | 2 (1 %) | 34 | 0 / 0 | 0 |
<!-- /VARIANTS -->

D holds more copper than its name says where many nets are kept whole (see "Fair controls" above).

**Copper that the designer locked.** All variants keep it, A too, as a normal run does. On `olimex-gatemate-a1-evb` it
reaches 28 of the 410 pads of hard parts, on `ottercast-audio-v2` 4 of 332, and on `olimex-rp2350-pico2-xxl` 11 of 110.

## Checks on the laptop

**Legal copper.** `legal.py` runs KiCad's design rule check on the designer's board and on the kept copper alone:

<!-- LEGAL -->
| Board | Designer: open, errors | New errors on kept tracks and vias (B, C, D) |
|---|---|---|
| `machdyne-sechzig-mx2` | 0, 3 | 0, 0, 0 |
| `corne-cherry-hotswap` | 0, 14 | 0, 0, 0 |
| `zynq-som-pinguz` | 0, 59 | 0, 0, 0 |
| `ottercast-audio-v2` | 0, 219 | 0, 0, 0 (`hole_clearance` cannot be compared: KiCad stopped at its limit on the designer's board) |
| `olimex-rp2350-pico2-xxl` | 0, 13 | 0, 0, 0 |
| `olimex-gatemate-a1-evb` | 0, 26 | 1, 0, 0 |
| `butterstick` | 0, 53 | 0, 0, 0 |
| `starlighteye` | 0, 12 | 0, 0, 0 |
| `machdyne-kolsch` | 0, 13 | 0, 0, 0 |
| `pocketmage-v36-keyboard` | 3, 85 | 0, 0, 0 |
| `zynq-sdr-dongle` | 0, 1602 | 0, 0, 0 (`clearance`, `drill_out_of_range`, `hole_clearance`, `track_width`, `via_diameter` cannot be compared: KiCad stopped at its limit on the designer's board) |
| `twistedfields-rp2040-base` | 0, 9 | 88, 95, 21 |
| `cynthion` | 0, 15 | 0, 0, 0 |
| `cm4-baseboard` | 0, 19 | 0, 0, 0 |
| `antmicro-lpddr4-testbed` | 0, 5 | 0, 0, 0 |
| `bitaxe-ultra` | 0, 3 | 0, 0, 0 |
<!-- /LEGAL -->

No board has a new gap that is too small. What needs an explanation:

- **KiCad's limit.** It stops at 199 errors of a type (499 for clearance). The designer's boards of `ottercast-audio-v2` and
  `zynq-sdr-dongle` reach it, so their lists are cut short and new entries prove nothing. The kept copper is a part of the
  designer's copper, so it can hold no new gap.
- **`olimex-gatemate-a1-evb`, B: 1 clearance error.** It is a gap of the designer. KiCad names one track for each via and
  layer, and now names another track at the same via (0.1115 mm in both lists).
- **`twistedfields-rp2040-base`: free ends.** Its project makes a free end of a track or via an error. The cut ends cause them.

On Windows, `kicad-cli` can stop for minutes when several calls run at once. Set `KICAD_CONFIG_HOME`, `KICAD_CACHE_HOME`
and `KICAD_DOCUMENTS_HOME` to folders of your own, with empty library tables, and run one call at a time. With a
fully empty `KICAD_CONFIG_HOME`, KiCad 10.0.6 crashed here (exit code 139) and wrote no report.

**The ruler.** Two tests compare `score.py` with KiCad on all 17 boards (KiCad stops at 499, so larger counts have no
comparison):

- **The designer's finished boards:** the same count on 15 boards (0, and 3 on `pocketmage-v36-keyboard`). On `cm4-baseboard` and
  `twistedfields-rp2040-base` the ruler finds 1 more.
- **The kept copper alone:** at most 7 % lower than KiCad and at most 3 higher. Most of the difference are the pads with no way,
  which the ruler counts as connected. On `olimex-gatemate-a1-evb` (15 of 452) and `pocketmage-v36-keyboard` (18 of 267) a part
  of it is not explained. It is the same kind of difference in B, C and D.

**The whole chain.** `i3cblaster` (41 connections) ran through all variants on the CPU, with seeds 0 and 1, a budget of 90 s
and KiCad's check. A, B and C connected fully in both runs, and so did D with seed 1. D with seed 0 stopped after 5
rounds with 4 open connections, because other work used the laptop. No run had a routing error. Seed 1 changed the number of
rounds of A from 7 to 9, so the perturbation has an effect. This board says nothing about the question.

## How to run it

The scripts change nothing in `copperway/`. All commands need `PYTHONPATH` set to the tree under test, and on the GPU test
machine also to the folder of the Rust core that was built from that tree. The boards come from the corpus.

1. Make the variants once, on any machine (about 2 to 25 minutes for each board):

   ```sh
   python -P docs/design/trials/escape/variants.py CORPUS/cynthion/cynthion.kicad_pcb VARIANTS/cynthion
   ```

2. Start the short form. It does one run at a time:

   ```sh
   nohup python -P docs/design/trials/escape/run_queue.py VARIANTS RUNS --set short > queue.log 2>&1 &
   ```

3. If it stops, give the same command again. It skips the runs that have a result. `RUNS/DONE.short` appears at the end
   and names the runs that failed.
4. Print the table and the decision:

   ```sh
   python -P docs/design/trials/escape/summary.py VARIANTS RUNS --jobs 4
   ```

5. Run the full form in the same way, with `--set full`. It uses the runs of the short form again.

**Time.** From the wall times of the saved runs with a budget of 300 s: about 2.9 hours for the short form and about 17 hours
for the full form, short form included. The present code can be faster or slower. The score of a board takes 1 to 3 minutes
on the CPU, in `summary.py`.

**Repeats.** Runs of one version repeat almost exactly, so three plain runs are one sample. `perturbed.py` adds 0 to 1 %
to the cost of a track, one random value for each square millimetre and layer. Seed 0 adds nothing: variant A with seed 0
is a normal run.

## Files

| File | Purpose |
|---|---|
| `parts.py` | Finds the hard parts |
| `static.py` | Step 1: connections with no way on the empty board |
| `copper.py`, `variants.py` | Cut and lock the designer's copper |
| `legal.py` | KiCad's check of the kept copper |
| `perturbed.py`, `run_queue.py`, `boards.json` | The runs |
| `score.py`, `summary.py` | The score, the table and the decision |
