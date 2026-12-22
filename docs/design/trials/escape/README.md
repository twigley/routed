# Do dense boards need a separate escape stage?

Status: experiment prepared on 2026-12-22, not yet run on the graphics card. This note fixes the score and the decision
rule before the runs. Do not change them after the first run.

An escape (or fan-out) is the short track from a pad of a ball grid array (BGA) or fine-pitch part to the free area
beside the part, with the via that it needs. The router has no separate stage for it: one search routes each connection
from pad to pad. The exception is the exact stub for a pin with no legal cell (`pcbroute/router/escape.py`).

**Question.** Do boards with large BGA and fine-pitch parts fail because this stage is missing? Of the boards with more
than 400 connections, 0 of 10 with a BGA connect, and 5 of 17 without (saved runs of 2026-12-21, commit `c9dc387`).

**Method.** We keep a part of the designer's finished copper and let the router do the rest. If the designer's escapes do
not help the router, our own escape stage, which will not be better than the designer, cannot help either.

## Step 1: which connections have no way at all

`static.py` loads each board as the router does and asks `pcbroute/router/why.py`, for each planned connection, if a way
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
| `ottercast-audio-v2` | 573 | B | 1168 | 102 | 1006 (40 %) | 299 | 11 / 1 | 2 |
| `ottercast-audio-v2` | 573 | C | 1259 | 129 | 1122 (44 %) | 295 | 6 / 2 | 12 |
| `ottercast-audio-v2` | 573 | D | 659 | 115 | 664 (26 %) | 338 | 20 / 5 | 29 |
| `olimex-rp2350-pico2-xxl` | 295 | B | 1055 | 56 | 1073 (31 %) | 171 | 7 / 1 | 4 |
| `olimex-rp2350-pico2-xxl` | 295 | C | 1172 | 62 | 1171 (34 %) | 144 | 4 / 0 | 5 |
| `olimex-rp2350-pico2-xxl` | 295 | D | 227 | 36 | 211 (6 %) | 188 | 3 / 1 | 4 |
| `olimex-gatemate-a1-evb` | 453 | B | 3627 | 315 | 5351 (29 %) | 206 | 52 / 10 | 50 |
| `olimex-gatemate-a1-evb` | 453 | C | 4009 | 605 | 5560 (30 %) | 271 | 13 / 2 | 8 |
| `olimex-gatemate-a1-evb` | 453 | D | 797 | 198 | 1509 (8 %) | 292 | 29 / 3 | 32 |
| `starlighteye` | 340 | B | 356 | 58 | 265 (40 %) | 117 | 0 / 0 | 0 |
| `starlighteye` | 340 | C | 200 | 19 | 293 (45 %) | 148 | 0 / 0 | 0 |
| `starlighteye` | 340 | D | 37 | 45 | 28 (4 %) | 142 | 0 / 0 | 0 |
| `i3cblaster` | - | B | 54 | 2 | 33 (14 %) | - | 0 / 0 | 0 |
| `i3cblaster` | - | C | 38 | 1 | 38 (16 %) | - | 0 / 0 | 0 |
| `i3cblaster` | - | D | 2 | 1 | 2 (1 %) | - | 0 / 0 | 0 |
<!-- /VARIANTS -->

D holds more copper than its name says where many nets are kept whole. If D does well on such a board, look at
`kept_whole` before you decide for the choice of vias.

**Copper that the designer locked.** All variants keep it, A too, as a normal run does. On `olimex-gatemate-a1-evb` it
reaches 28 of the 410 pads of hard parts, on `ottercast-audio-v2` 4 of 332, and on `olimex-rp2350-pico2-xxl` 11 of 110.

**Still to make** (2026-12-22): `zynq-som-pinguz` and `butterstick` for the short form, and the other boards of the full
form. `run_queue.py` names the boards that are missing and does not start without them.

## Checks on the laptop

**Legal copper.** `legal.py` runs KiCad's design rule check on the designer's board and on the kept copper alone:

<!-- LEGAL -->
| Board | Designer: open, errors | New errors on kept tracks and vias (B, C, D) |
|---|---|---|
| `machdyne-sechzig-mx2` | 0, 3 | 0, 0, 0 |
| `corne-cherry-hotswap` | 0, 14 | 0, 0, 0 |
| `ottercast-audio-v2` | 0, 219 | 38, 20, 35 |
| `olimex-rp2350-pico2-xxl` | 0, 13 | 0, 0, 0 |
| `starlighteye` | 0, 12 | 0, 0, 0 |
<!-- /LEGAL -->

On `ottercast-audio-v2`, KiCad finds 38 (B) and 20 (C) hole clearance errors that its list for the designer's board does not
have. That list has 219 errors, near KiCad's limit of 199 for each type, so it is probably cut short. This is not
proved. Run `legal.py` again on this board: it now separates such errors. The kept copper is a part of the
designer's copper, so it can hold no new gap. `olimex-gatemate-a1-evb` has no result yet.

On Windows, `kicad-cli` can stop for minutes when several calls run at once. Set `KICAD_CONFIG_HOME`, `KICAD_CACHE_HOME`
and `KICAD_DOCUMENTS_HOME` to folders of your own, with empty library tables, and run one call at a time. With a
fully empty `KICAD_CONFIG_HOME`, KiCad 10.0.6 crashed here (exit code 139) and wrote no report.

**The ruler.** Two tests show that `score.py` counts as KiCad does:

- On the finished boards of the designer, both find 0 open connections. The exception is `antmicro-lpddr4-testbed`, where
  the ruler finds 4 that KiCad does not.
- On the kept copper alone, the two counts differ by at most 3 of 117 to 409, apart from the pads with no way (at most 12).

**The whole chain.** `i3cblaster` (41 connections) ran through all variants on the CPU, with seeds 0 and 1, a budget of 90 s
and KiCad's check. A, B and C connected fully in both runs, and so did D with seed 1. D with seed 0 stopped after 5
rounds with 4 open connections, because other work used the laptop. No run had a routing error. Seed 1 changed the number of
rounds of A from 7 to 9, so the perturbation has an effect. This board says nothing about the question.

## How to run it

The scripts change nothing in `pcbroute/`. All commands need `PYTHONPATH` set to the tree under test, and on the GPU test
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
