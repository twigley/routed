# Where the hole clearance errors come from

Status: design note, 2026-12-23. In the [benchmark of 2026-12-23](BENCHMARK_2026-12-23.md), 322 of the 689 routing
errors are `hole_clearance`. This note covers the five development boards with 291 of them. We did not look at the
held-out boards.

## Question

The router should not make one hole clearance error. Which items are too near, which value did the router assume, and
what closes each cause?

## Method

We ran the design rule check (DRC) of KiCad 10 on the saved boards of the benchmark (commit `0fb14b1`) and on the
input boards. For each error we found who placed each item: our track or via, a via of the designer in a pad, a
free-standing stitching via of the designer (moved or not), or locked copper. "Kept via" means a via of the designer.

Then we asked the maps of the current code whether each reported track could still be there. This needs no search.

## Result

| Board | Errors in the benchmark | Items | Asked / found | Cause | State |
|---|---:|---|---|---|---|
| `zynq-som-pinguz` | 199 (KiCad's list ends there) | our track, kept via in a pad | 0.2 / 0.152 to 0.199 mm, board setup | 1 | fixed by `f922b54`, after the benchmark |
| `dev-g2-nano` | 30 (24 in our check) | our track, kept via in a pad | 0.2 / 0.165 to 0.199 mm, board setup | 1 | fixed by `f922b54` |
| `controlpanelv3s` | 50 | 29: our via, pad. 6: moved via, pad. 15: kept via, pad | 0.1 / 0 to 0.052 mm, custom rule | 2 and 3 | fixed here |
| `ottercast-audio-v2` | 11 | 1: our track, kept via. 10: locked via, pad | 0.25 / 0.235 to 0.247 mm, board setup | 1 and 3 | fixed by `f922b54` and here |
| `moteus-r5` | 1 | kept via, drawn copper of a net tie | 0.203 / 0.168 mm, board setup | 3 | fixed here |

So the current branch had already closed about 230 of the 291. Of the rest, 35 were ours, and 26 were in the input
board.

### 1. The hole of a via in a pad

The router kept only the copper clearance from the vias that the designer put in pads. A small via has a narrow ring,
so the clearance to its hole reaches farther. Example `dev-g2-nano`: via 0.25 / 0.15 mm, copper clearance 0.1 mm, hole
clearance 0.2 mm. The hole asks for 0.025 mm more. Vias of our own and locked vias had the right value all the time.

Commit `f922b54` corrected the maps. The current maps refuse each of the reported tracks: 199 of 199 on
`zynq-som-pinguz`, 24 of 24 on `dev-g2-nano`, and 3 of 3 on `ottercast-audio-v2`. It is a wrong value, not rounding on
the grid.

Two exact checks beside the maps had the same gap. We found no board with an error from them, but a test shows each
one:

- The planned escape of a fine-pitch pin knew no kept via in a pad, and no hole at all.
- A repair spoke knew only the copper of a via.

### 2. A rule about vias in pads

`controlpanelv3s` has the custom rule `physical_hole_clearance (min 0.1mm)` with the condition `A.Type == 'Via' &&
B.Pad_Type == 'SMD'`: no hole of a via in or beside an SMD pad, its own net's included. The router ignored this type
of rule. It put vias into exposed pads and moved stitching vias to the edge of a pad.

The router now reads this rule if the condition names a via and an SMD pad (or any pad) and nothing else. It then
keeps all its vias, and the stitching vias that it moves, off these pads. Other `physical_*` rules are still ignored,
with a warning.

### 3. Errors of the designer that we counted as ours

- **Unmoved vias.** An error that the input has too counted as ours if a track or via was part of it, except for
  locked copper. But the router also leaves most stitching vias of the designer in place. These errors are not ours
  now: 15 on `controlpanelv3s`, 2 `hole_to_hole` on `zynq-som-pinguz`, and 1 on `moteus-r5`.
- **KiCad's limit.** KiCad stops after 199 errors of a type. The input of `ottercast-audio-v2` reaches this limit. So
  an error of the designer that was not in the list looked new. This explains the 10 errors here. It is also the
  likely cause of the 72, 43 and 70 errors when part of the designer's copper was locked: with more locked vias, more
  old errors return. We did not have those boards.

If the list of the input is full, an error between two pads or vias that stand where the input has them is now old. A
track of ours, a moved via and a pour never fall under this. The limit also hides errors: if the list of *our* board
is full, the result is not clean any more, and the message says why (`capped_types`).

## Other errors on moteus-r5

- **16 of its clearance errors** (22 in the benchmark, 16 in our check) are tracks at kept vias in pads too. The net
  of the via has a net class with 0.23 or 0.16 mm, and the router took the smaller clearance of the track's own class.
  The old maps allow all 16 tracks. The new maps refuse all 16.
- **The `hole_to_hole` error** is two vias of ours of the net `+3V`, 0.105 mm apart. The clean-up that makes one via
  of two refused, because the 0.5 mm tracks are wider than the 0.458 mm vias. It now joins them with a stub that stays
  inside both rings.

## Effect

**`dev-g2-nano`**, one run on the CPU of a laptop with 700 seconds: no routing error. One connection stayed open at
the time limit. The benchmark on a graphics card connected all, with 30 errors.

**Cost.** The new values are stricter, so we compared three connection orders on the CPU, 240 seconds each. This is
too short to finish these boards.

| Board | Open in KiCad before | After | Routing errors before | After |
|---|---|---|---|---|
| `moteus-r5` | 34, 23, 28 | 24, 31, 32 | 13, 16, 12 | 0, 0, 0 |
| `controlpanelv3s` | 167, 181, 188 | 184, 173, 165 | 54, 56, 53 | 0, 0, 0 |

The differences in open connections are within chance. `controlpanelv3s` got through only 3 or 4 rounds, so its count
says little. But no connection of the two boards loses its only way: the count of connections with no way past the
fixed obstacles stays at 0 of 797 and 3 of 456.

**Controls.** On the eight control boards of the [note on small boards](SMALL_BOARD_FAILURES.md#controls), the rules,
the maps, the connections and the first two rounds are the same as before.

## Limits

- We did not route `zynq-som-pinguz` and `ottercast-audio-v2` again. They need a graphics card.
- The other 31 hole clearance errors of the benchmark are on boards that we did not have.
- The benchmark and our check differ in a few counts (30 and 24, 22 and 16), because KiCad filled the pours again. All
  errors that our check shows are explained.
- The test for the limit needs the uuid of each via. Boards without uuids keep the old count.
