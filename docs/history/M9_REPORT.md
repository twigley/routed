# M9 — Schematic in: function-aware placement (2026-11-27)
Status: reference (2026-12-05). Placement as built; CLI usage and options are in the [reference](../REFERENCE.md), the product decision in [V5 decision](../design/V5_DECISION.md). Numbers are for the dates given.

`pcbroute place schematic.kicad_sch` (or `pcbroute auto schematic.kicad_sch`, which then routes) builds a placed
KiCad 10 board from a schematic with no hand layout:

1. **Netlist** from KiCad's own `kicad-cli sch export netlist` (parts, footprints, fields, per-pin nets + pin types).
2. **Footprints** through the project + global fp-lib-table (KiCad 10 nested tables, `${VAR}` / `$(VAR)`).
3. **Roles** (`place/function.py`, rules): decoupling caps -> the least-served IC power pin on their rail,
   pull-ups / series parts -> their IC pin, crystals (+ load caps) -> the MCU pins, connectors -> board edge,
   mounting holes -> corners; big ground / power nets barely pull (pours / planes). Optional Claude pass
   (`place/agent.py`, skill `pcbroute-place`, Haiku, ~$0.005): functional blocks, edge corrections, keep-apart
   pairs. `--rules-only` skips it.
4. **Placement** (`place/placer.py`): smooth wirelength (LSE) + pairwise courtyard overlap + outline / edge /
   corner / keep-apart terms, Adam (CPU torch); rotations (connector mating face toward its edge, others by
   wirelength); short re-solve; greedy spiral legalisation. Auto-sized outline grows until everything fits, or
   `--frame board.kicad_pcb` gives the outline and pinned parts. `--both-sides` lets SMD parts go underneath.
5. **Board** (`place/board.py`): footprints from the libraries, pads on the schematic nets, symbol links
   (path / sheetname / sheetfile + fields) so Update PCB keeps working; a ground pour (B.Cu on 2 layers, In1 on
   4+). KiCad 10 fills the pour, re-saves the board and reports placement issues + schematic parity.

## Validation of the writer

Each demo rebuilt from its schematic at the hand layout's positions, then KiCad 10 DRC with schematic parity:
ecc83 and stickhub (57 bottom-side parts) clean; pic_programmer clean except a solder-jumper clearance that comes
from KiCad's current library version of that footprint. The rotation / flip convention, checked against the hand
layouts' wirelength: correct convention 477 mm on stickhub, the wrong ones 710-750 mm.

## Placement vs the hand layout, same router (6 min, no agent, own netclasses)

| board | hand layout | pcbroute placement |
|---|---|---|
| ecc83 (15 parts, THT) | 52 x 46 mm, wl est. 243, routed clean | 63 x 47 mm, 270, routed clean |
| pic_programmer (63) | 160 x 99 mm, 1489, 3 unrouted | 145 x 109 mm, 1775, 2 unrouted |
| stickhub (94, two-sided, 45 deg parts) | 16.5 x 40 mm, 477, 26 unrouted | two-sided 38 x 28 mm, 638, 20 unrouted; top only 49 x 37 mm, 2 unrouted |

KiCad 10 after refill: the only errors on the placed boards are silkscreen (reference text over other text / pads;
reference labels are not moved yet) and the solder-jumper library clearance above.

## Update 2026-11-27: the gaps

- **Tightening** (`Problem.refine`): after legalisation each free part moves toward its optimal spot (weighted
  median of what it connects to) when a legal spot there lowers its cost; same-size parts swap. Wirelength:
  ecc83 270 -> 259, pic_programmer 1913 -> 1351, stickhub two-sided 542 -> 471 (hand 477).
- **Restarts**: 4 seeds, shortest weighted wirelength kept (single runs vary ~20 %).
- **Routability loop** (`auto` on a schematic, auto outline): place at 65 % part coverage and route; if
  incomplete, re-place at 55 %, then 45 %; best = fully routed, fewest unrouted, fewest DRVs, smallest board.
- **Reference labels**: horizontal, beside their part, clear of courtyards / other labels / edge (library size,
  then 0.8 mm, else hidden); silkscreen values hidden (values belong on Fab); library silk text outside the
  courtyard (diode "K" marks) counted in the keep-clear box. KiCad placement checks: clean on all demos.
- **Frames**: any outline (lines / arcs / rects / polygons / circles chained into loops, cut-outs kept clear),
  older KiCad formats upgraded on a copy (`kicad-cli pcb upgrade`), ground pour added if the frame has none.
  Legalisation retries with parts that found no room placed first (a big socket boxed in by edge parts).
- Ground pour: thermal reliefs on THT pads only; SMD pads solid (routing starved some thermals on two-sided boards).
- 3D models of bottom parts: left as in the library, which is what KiCad does (the library comparison passes).

## Schematic -> routed board (`pcbroute auto <sch> -c none --budget 15m`, laptop, Claude on)

| board | hand layout (same router) | pcbroute, schematic only |
|---|---|---|
| ecc83 | 52 x 46 mm, routed clean | **55 x 41 mm, routed clean** (65 % attempt), KiCad 10: 0 errors, 0 unconnected |
| pic_programmer | 160 x 99 mm, 3 unrouted | **128 x 96 mm (22 % smaller), 1 unrouted**; the one error is the library solder-jumper gap |
| stickhub, two-sided | 16.5 x 40 mm, 26 unrouted | 36 x 28 mm, 34 unrouted (each of 3 attempts had 5 min) |

Two-sided 2-layer at stickhub's density is the open case: tighter placements leave 75+ unrouted, so more
board area or more routing time per attempt is needed there.

## Update 2026-11-28: a real design with a frame, congestion

**OpenESC dual_smd from its schematic** (129 parts, 6 layers, 31 x 21 mm, both sides). Frame = the finished
board's outline, power pours, bus keep-outs and power vias, with 30 parts pinned (6 FETs, 2 shunts, all wiring
pads); the placer places the other 99 (drivers, MCUs, amps, regulators, passives) on both sides. Same router,
30 min, bus via rule:

| | connections | unrouted | routed |
|---|---|---|---|
| hand placement (tracks stripped) | 227 | 55 | 76 % |
| placed from the schematic, first try | 257 | 154 (+ 47 DRVs) | 40 % |
| + frame copper as placement obstacles | 266 | 101 | 62 % |
| + frame nets renamed to the schematic's | 242 | 76 (KiCad 10: 0 errors) | 69 % |

Fixes this needed, all general:
- **Frame obstacles**: frame vias (both sides), outer-layer tracks and non-ground pours, and keep-outs that
  forbid footprints block placement on their side (the ground pour refills around parts and does not).
- **Frame net names follow the schematic**, mapped through the pinned parts' pads, like KiCad's Update PCB
  (the board was script-built: `M1_LS` / `M2_C` there, `Net-(U103-IN+)` / `/M2_C` in KiCad's netlist).
- Parts marked "not on board" in the schematic are left out by KiCad's netlist (the 4 off-board bulk caps).

Placement wirelength estimate 946 mm vs the hand placement's 1033 mm; routing is still behind the hand
placement (69 % vs 76 %): the designer put each driver under its FET row with matched escape space.

**Congestion-aware placement** (`Problem.inflate`): a RUDY estimate (each net's wire spread over its pin bbox
vs routing layers / track pitch) inflates parts in over-subscribed areas before legalising. It is a no-op on
boards that are not congested (ecc83, pic_programmer). stickhub two-sided, single 5-min runs: 65 % coverage
75 -> 54 unrouted, 55 % 77 -> 58, 45 % 34 -> 89, so not yet conclusive (run-to-run variance; benchmarking parked).


## Update 2026-11-29: benchmark suite, 3 seeds on two machines

`python -m pcbroute.bench.suite examples/bench/m9_suite.yaml out/` on the laptop (Core Ultra 7 258V, 8 cores,
7 workers) and the 3070 machine (i7-10875H, 8 cores / 16 threads, 15 workers). Unrouted connections of each run's best
attempt, mean +- sd over seeds 0-2:

| case | variant | laptop | the 3070 machine |
|---|---|---|---|
| ecc83 | base | 0 (3/3 clean) | 0 (3/3 clean) |
| pic_programmer | base | 1.0 +- 0 | 0.3 +- 0.6 (never clean: the library jumper's DRV) |
| stickhub_2s | base | 15.0 +- 6.1 | 38.0 +- 4.4 |
| stickhub_2s | no escape room | 19.0 +- 4.4 | 33.3 +- 14.8 |
| dual_sch (schematic + frame) | base | 74.7 +- 6.8 | 77.7 +- 5.0 |
| dual_sch | no escape room | 71.7 +- 1.5 | 79.3 +- 5.0 |
| dual_sch | no power-stage stacking | 71.3 +- 4.2 | 81.0 +- 1.0 |
| dual_hand (hand placement) | base | 54.7 +- 1.5 | 54.3 +- 1.2 |

- **Escape room and stacking do not move routing.** Pooled over both machines (6 runs each) dual_sch is 76.2
  with both, 75.5 without escape room, 76.2 without stacking. Both stay on (they encode the designer's intent:
  fan-out space, drivers under their FETs) but neither is what separates our placement from the hand one.
- **The gap to the hand placement is real**: 76 vs 54.5 unrouted, and the hand placement repeats within 53-56
  on both machines, so for a fixed placement routing varies little; placement is where the spread comes from.
- **the 3070 machine's stickhub was 2.5x worse because of hyperthreads.** Same placement, same seed: laptop 8 unrouted,
  the 3070 machine with 15 workers 26, the 3070 machine with 7 workers 14 (the 3070 machine's own placement: 35 there, 22 on the laptop). Every
  routing candidate gets a fixed time slot, so two engines sharing a core each get about half their routing
  done. The default is now physical cores - 1 (the laptop has no SMT, so its numbers stand). the 3070 machine rerun with
  7 workers: stickhub_2s 17.3 +- 7.0 (was 38.0; laptop 15.0).
- **Later routing rounds rarely help.** The first scripted round gave the best result in 58 of 84 attempts;
  Claude routing rounds (haiku, about $0.005 each) beat the scripted best in 5 of 58 rounds, by 1-2 connections.
- **The scripted rounds ignored the time budget** (up to 5 rounds of a quarter of it each): the 3070 machine's 30-minute
  runs took up to 36 min. A new round now starts only if it can finish within the budget.

### Where the hand placement won: satellites far from their pins

Comparing the dual_sch placement with the hand board part by part, the gate resistors stood out: the designer
has all 12 within 1.3 mm of their FET gate, on the FET's side; ours were 2-7 mm away, 85 mm in total (hand
15.6). Five causes, all fixed:

- a gate resistor's owner was whichever pin the rules met first (often the driver); a transistor pin now wins;
- a resistor pulled onto its gate pin could still be pushed to the other side by the FET's own courtyard; a
  satellite of a pinned transistor now stays on that transistor's side;
- the 0.2 mm courtyard gap applied to its owner too (KiCad only forbids overlap; the designer uses 0.05 mm);
- copper pours and track-only keep-outs blocked whole courtyards, where only pads must stay off (the gate
  resistors sit over the low-side pour's edge on the hand board);
- obstacle outlines were tested as open paths, so the edge back to the first point never blocked anything.

Result 85 -> 42 mm. dual_sch on the laptop, 3 seeds: **59.7 +- 0.6 unrouted (was 74.7 +- 6.8; hand 54.7)**,
and the spread collapsed. Rechecked with the pre-fix code at 7 workers on both machines: laptop 70.7 +- 3.8
(75, 68, 69; two of those runs overran to 38 min, the old code had no budget check), so the laptop gain holds;
the 3070 machine 69.7 +- 0.6 vs 71.3 +- 0.6 with the fix, no gain there. Why the machines differ is not known. Demos on the 3070 machine: stickhub_2s 11.7 +- 2.5 (was 17.3 +- 7.0), ecc83 clean, pic 1 DRV
(unchanged).

Next in the same comparison: both current-sense amps sat away from their shunts (5 and 24 mm; hand 1.8,
Kelvin sensing). A shunt rule (a resistor under 0.1 ohm pulls every IC pin on its nets) brings them to 3.5 and
3.8 mm, on the bottom like the hand board. Laptop routing, 3 seeds: 70.7 +- 4.5 (71, 66, 75), worse than 59.7
without it; the extra failures are on the logic half (long ISENSE / BEMF / VBAT runs). Not decided yet.

Knockout (laptop, seeds 0-1): the designer's positions pinned for one group at a time, the rest placed by us,
gate-fix code. Amps 90.5 (89, 92), MCUs 79.5 (89, 70), regulators 125 (138 with tests running alongside, 112).
Every one is worse than our own whole placement (59.7): the hand positions fit each other, not ours, so copying
one group of them is no shortcut.

## Update 2026-11-29: published rules and a good-practice score

Caveat: "the designer" / "hand placement" on dual_smd throughout this report is a layout Claude made in an
earlier session, not a human design, and it never fully routed. Treat it as one more placement to compare
with, not as a reference; the practice limits calibrated on it need re-deriving from human boards.

- **Fab profiles** (`constraints/standards.py`, from the JLCPCB and PCBWay capability pages): JLCPCB's standard
  minimums are the default board floors (raised only, in the working copy; `-c none` applies none). dual_smd as
  designed is buildable at JLCPCB (18 of its vias cost extra; every routed version ~100, the designer's netclass
  via is 0.15/0.35 mm) but not at PCBWay standard: 90 breaches, its via ring 0.1 mm < 0.15, pad 0.35 < 0.45.
- **IPC-2221B voltage clearance**: B2 by default for nets with a stated voltage (constraints or `+48V` names).
- **Good-practice score** (`verify/practice.py`, `practice` in report.json and the suite table): must (fab
  cannot build), cost, should (decoupling, crystal, Kelvin shunt and buck distances, limits set so the
  designer's board scores 0). On the existing dual_sch runs: gate fix 3 / 2 / 1 should (the amps 6-25 mm from
  their shunts), with the shunt rule 1 / 1 / 2 (buck inductor 4.4-5.3 mm, once the input cap 7.5 mm).
- **Shunt and buck rules on both scores** (dual_sch, 3 seeds per machine, both machines quiet, every best board
  scored by `practice`):

  | code | unrouted laptop | the 3070 machine | pooled | should / run | Kelvin breaches (6 runs) | buck breaches |
  |---|---|---|---|---|---|---|
  | before the gate fix | 70.7 | 69.7 | 70.2 | 2.5 | 7 | 3 |
  | gate fix | 59.7 | 71.3 | 65.5 | 2.7 | 12 | 3 |
  | + shunt rule | 70.7 | 74.3 | 72.5 | 1.5 | 0 | 5 |
  | + buck rule, 10 uF fix, fab floors | 76.3 | 67.7 | 72.0 | 2.0 | 1 | 7 |

  The shunt rule removes the Kelvin breaches (amps 4-25 mm from their shunts) for about 7 more unrouted
  connections (laptop 11, the 3070 machine 3). Kept: a current-sense amp centimetres from its shunt measures trace
  resistance, which routing completeness cannot fix later. The buck rule shows no effect either way; it stays
  only so the 10 uF fix does not weaken a buck's input caps, and the buck layout is still open (input cap /
  inductor 3.6-8.4 mm in most runs, designer 1.7-2.7).
- Found on the way: 10 uF caps never counted as bulk (`10 * 1e-6 < 10e-6`); fixed, so they now pull a quarter
  as hard, except a buck converter's input caps and inductor, which now get the full pull (regulator layout
  notes: input cap first, short switch node).
- Benchmark hygiene: anything else running on the same machine starves the time-boxed routing (a knockout run
  read 138 while tests ran alongside), and laptop / the 3070 machine differ systematically (gate fix: 59.7 vs 71.3, each
  sd < 1), so A/B only within one quiet machine.

## Update 2026-11-29: good-practice limits from 111 human designs

The dual_smd reference layout turned out to be Claude's own, so the practice checks were re-judged on 122
public KiCad projects (111 fully routed). Detection bugs found that way are fixed (GAPS, "Practice limits"),
and each limit is now the distance 9 in 10 human placements beat (pad centre to pad centre):

| rule | old (dual_smd) | human p50 | human p90 = new limit |
|---|---|---|---|
| decoupling cap at an IC power pin | 4.5 | 1.7 | 6.0 |
| crystal at its IC | 5.0 | 5.1 | 10.0 |
| crystal load caps | 3.0 | 1.7 | 3.0 |
| shunt at its sense IC (4 boards only) | 4.0 | 4.4 | 13.0 |
| buck input cap at VIN | 3.0 | 2.3 | 5.0 |
| buck inductor at SW | 4.0 | 3.6 | 7.5 |
| buck feedback divider at FB | 6.0 | 2.5 | 5.0 |

Human boards: 35 of 111 have at least one breach (mean 1.7, median 0). dual_sch re-scored: before the shunt
rule 0-2 per run (amps 13-25 mm from their shunts), with it and with today's full code 0 (one run 1).

## Update 2026-12-03: restarts chosen with the affinity pairs

Restarts were picked on wirelength alone, while the solve and local moves also weigh the affinity pairs
(decoupling cap at its pin, satellites, crystal). The pick now uses the same weighted sum (8efda8b).
Placement, 3 seeds, mean wirelength mm / decoupling-pair sum mm, old -> new: ecc83 276 -> 290 / 12.9 -> 12.5,
pic 1401 -> 1417 / 37.6 -> 36.3, stick 491 -> 491 / 215 -> 206, dual 944 -> 996 / 64.7 -> 68.4.
Routing (GPU router, 300 s, same pod, 3 seeds): KiCad unconnected dual_esc 24 -> 14, stickhub 13 -> 13;
router unrouted 67 -> 61 and 14 -> 13. Kept. None of the six placements routes fully in 300 s: placement
room for routing is still the gap on these two designs.

## Update 2026-12-04: placement on the 43-board corpus

Test: the designer's board minus every part except the mechanical ones (connectors, holes, switches, keys,
pots / encoders, displays, M.2 / bracket outlines, and any part whose box reaches over 0.3 mm past the outline:
a fader, a module antenna, a motor), our placement of the schematic into that frame with the designer's own
footprint copies, then the same router and budget as the hand-placement run s40l (300 s, the 3070 machine). The difference
is what our placement costs the router. Script: `place_one.py` + `p43_run.sh` (scratch), one board per job,
4 jobs with `OMP_NUM_THREADS=4` (without it each torch process starts 28 threads and the run is ~3x slower).

First run: 38 of 43 boards failed or left parts out. Causes, each fixed (a15d991 .. 185940c):

| cause | boards | fix |
|---|---|---|
| footprint library missing in the repo | 35 | the designer's copy from the board, by fpid or reference |
| newer library footprint than the designer's (ESP32-WROOM courtyard now spans the antenna keep-out, 48 x 41 mm) | sra, pocketmage | the designer's copy first, the library after |
| `\n` in board text read as `n`: a 3-line label became a 38 mm wall | logicanalyzer | unquote fix |
| KiCad 6 `fp_text reference` not read: connectors not pinned | KiCad 6 boards | read both forms |
| KiCad 6 library reference / value silk text counted as part of the part | ottercast (30 unplaced) | only user text counts |
| a module's printed pin labels widened it 21 -> 31 mm | logicanalyzer | silk text reaches 1 mm past the body at most |
| no other rotation tried when a part fits nowhere | logicanalyzer | the other quarter turns, once escape room is gone |
| a THT part blocked by bottom silk labels over its whole body | pmw3360 | other-side obstacles meet THT parts with pins only |
| across sides a THT body blocked everything under it | faderbuddy (24) | only what reaches through clashes (THT pads, fine-pitch pins); THT against THT pads only; a THT part may take the other side as a last resort |
| outline with a 0.009 mm gap between a line and an arc: shape left open | funbox | chain gaps under 0.05 mm, as KiCad does |
| panel parts placed freely (pots, keys, displays, the fader, motors) | 4mix, keyboard, buspirate, faderbuddy, ukmarsbot, cm4 | pinned in the frame (above) |
| designer labels for re-placed parts left in the frame | tanen | labels under a re-placed part's box dropped |

Speed, same layouts (checked part by part): ring batches built with numpy, the board-shape test last in
`_free`, only against cut-outs near the part, and skipped on a grid of cells no outline edge touches;
`local_cost` only over the part's own nets; refine prices a move against its nets' other pins boxed once and
walks the same batched legal-spot generator as legalising. am32 264 -> 34 s, anthracite 319 -> 92 s, quiver
over 30 min -> 5.5 min (laptop).

Left out on purpose:
- funbox-v3: the designer put 16 THT parts under the socketed Daisy Seed module. Whether parts fit under a module
  depends on its header height, which the footprint does not say; we keep the module's whole box clear.
- ukmarsbot U2: fits only with courtyards overlapping; the designer's own U1 / U2 boxes overlap by 3.5 mm (no
  courtyards in their footprints, our box is fab + pads + 0.25 mm).
- pocketmage U1: an ESP32-S3 module flush with the board edge (antenna out), on a board packed with 46 pinned
  keys. Our courtyards keep 0.5 mm from the edge; relaxing that to copper only would move every board's edge.

### Result: our placement vs the designer's, same router (300 s, the 3070 machine, 2026-12-04)

KiCad DRC unconnected after routing. "hand" is s40l (designer placement, tracks ripped); "ours" is the frame
above placed by us (all fixes to 9e38e19; quiver, hw-pdnode and classic-repair placed on the laptop with the
same code). Boards equal on both (0 / 0) are left out: anthracite, AWG, c5vrx, clearbell, ecu, faderbuddy,
parallel2usb, GateDriver, i3cblaster, my-keyboard, LogicAnalyzer, NodePilot, reCamera POE, pcb-pro, Quiver,
sra, stereo, tanen (18 boards).

| slug | board file | hand | ours | connections | note |
|---|---|---|---|---|---|
| am32-esc-development-board | vimdrones_esc_development_board | 0 | 18 | 232 | |
| antmicro-lpddr4-testbed | lpddr4-testbed | 0 | 3 | 345 | |
| antmicro-m2-pcie-adapter | m2-pcie-adapter | 0 | 20 | 97 | |
| bitaxe-ultra | bitaxeUltra | 0 | 6 | 286 | |
| bread-modular-4mix | 4mix | 1 | 1 | 319 | |
| buspirate5-rev10 | REV10a | 0 | 116 | 651 | |
| eurorack-pmod | eurorack-pmod-pcb | 0 | 5 | 444 | |
| funbox-v3 | funbox_v3 | 0 | 1 | 145 | 18 parts not placed |
| imac-g3-ivad-board-init | imac_g3_333mhz_slot_loading | 0 | 1 | 133 | |
| imu-array-sensor | IMUArray_SensorBoard | 0 | 6 | 676 | |
| machdyne-werkzeug | werkzeug | 0 | 10 | 170 | |
| mushak-micromouse | mushak_pcb | 0 | 52 | 262 | |
| pmw3360-breakout | pmw3360_pcb_jst | 0 | 5 | 39 | |
| ukmarsbot-mainboard | mainboard | 0 | 1 | 93 | U2 not placed |
| twistedfields-rp2040-debugger | RP2040_debugger | 1 | 8 | 153 | |
| pico-ice-rev3 | pico-ice | 10 | 67 | 304 | |
| ottercast-audio-v2 | OtterCastAudioV2 | 24 | 116 | 589 | |
| pocketmage-v36-keyboard | einkPDA_keyboard | 39 | 88 | 408 | |
| twistedfields-rp2040-base | RP2040_base | 25 | 160 | 728 | |
| hw-pdnode-600-pro-pdnode-mini-100 | PDNode-Mini_100 | 0 | 332 | 1455 | |
| cm4-baseboard | cm4-baseboard | 10 | 493 | 1428 | |
| butterstick | ButterStick | 194 | 499 | 1218 | big BGA, not chased |
| zynq-sdr-dongle | zynq_sdr_dongle | 331 | 499 | 1075 | big BGA, not chased |
| zynq-som-pinguz | Zynq_SoM | 49 | 331 | 1174 | big BGA, not chased |
| classic-repair-toolbox | Open128 | 435 | - | 1793 | route killed at 900 s wall clock |

42 boards with both: fully routed hand 32, ours 18; unconnected hand 684, ours 2838 (without the three big BGA
boards: hand 110, ours 1509). Every part is now placed on 41 of 43 boards, so the gap is no longer parts left
out: it is where they go. Our layouts route worse than the designers' on 24 boards and never better. Next:
the small boards the designer's placement routes fully and ours does not (am32, m2-pcie, buspirate, mushak,
werkzeug), to see what our placement does that a designer would not.

### Re-run with the pair weights at 0.3x and the next fixes (393ea83, 2026-12-04)

Fixes since the table above: KiCad 6 footprints' reference / value text rewritten (17 boards had duplicate
references in the written board; nets were right, labels wrong), a crystal pairs only over its oscillator lines
and prefixed ground names (POW_GND) count as ground (mushak's crystal was tied to every IC ground pin at weight 10),
a footprint with pads on both copper sides (card-edge fingers) holds both sides, and the affinity-pair weights at
0.3x (decoupling 3.6, satellite 1.8, crystal 3, stack 1.8; first A/B on three boards: unconnected 1x / 0.3x /
0.1x mushak 34 / 30 / 47, am32 18 / 7 / 15, buspirate 114 / 100 / 112).

Same 41 boards, our placement, KiCad unconnected, previous run -> this run (hand in brackets):
small and mid boards (38, without the four big ones) 1177 -> 737 (110); 15 better, 10 worse.
Better: cm4 493 -> 220 (10), RP2040_base 160 -> 64 (25), ottercast 116 -> 52 (24), m2-pcie 20 -> 5 (0),
werkzeug 10 -> 0, am32 18 -> 12, pico-ice 67 -> 58 (10), eurorack-pmod 5 -> 1, imu-array 6 -> 4, funbox / imac 1 -> 0.
Worse: pocketmage 88 -> 105 (39), mushak 52 -> 61, faderbuddy 0 -> 6, lpddr4 3 -> 7, bitaxe 6 -> 8, debugger 8 -> 10,
AWG / stereo / pmw3360 / ukmarsbot +1. Big boards: zynq-som 331 -> 202, butterstick 499 -> 424, zynq-sdr 499 -> 477.
Fully routed: 18 of 41 both times (hand 31).

Single runs are noisy per board: mushak's placement changed with the card-edge fix alone (19 of 113 parts in
the same spot: the pinned ones) and its unconnected count went 30 -> 61. Judge on the total.
buspirate is a panel: the real outline is broken by mouse-bite tabs and the largest closed loop is the panel
frame, so our parts spread over the rails; its numbers overstate our room. hw-pdnode: placement now takes 48 min
(was 22) and ran past the 3070 machine's 45 min limit; placed on the laptop with the same code and routed on the 3070 machine: 332 -> 14
unconnected of 1455 (hand 0). With it, small and mid boards 1509 -> 751. classic-repair's route died in KiCad DRC
("Maximum line length exceeded" loading the routed board; big board, not chased).

## Update 2026-12-04 (evening): what predicts a failed route; Tier-1 set

**A placement-only proxy.** On the 41 run-2 boards, per board: signal wirelength (HPWL of 2-8 pin nets, ground
and power left out), RUDY demand (wire mm per mm^2 in 1 mm bins, multi-pin nets x (1 + 0.3 sqrt(n - 2))) at the
95th percentile under the parts, and pad density. Spearman correlation with our extra unconnected (ours - hand):
RUDY p95 ratio ours / hand 0.47, share of over-capacity bins 0.72 (absolute), absolute RUDY p95 0.77, signal-HPWL
ratio 0.36, pad-density ratio -0.09. The failing boards have RUDY >= ~1.1x the designer's, usually with signal
wirelength at or *below* the designer's: we pack too tight, we don't wire too long. Picking seeds on minimum
wirelength favours exactly that.

**mushak.** The pinned motor / wheel footprints (J10, J12, J14, J16) have ~93 x 40 mm courtyards mostly off the
board; inside the outline they blocked the area the designer used for U6, and the legaliser moved U6 ~18 mm.
Pinned parts whose courtyard is mostly (> 50 %) outside the outline now block by their pads only. With the
macro-first legalisation (ICs and parts >= 25 mm^2 grid-searched and legalised first, then held while the rest
re-solves), passive pair pulls that move only the passive, and a bin-density term in the solve, mushak's signal
wirelength 1494 -> 1169 mm (designer 1019).

**Tier-1 set** (14 small/mid boards where we lose or that stay at 0, one run each, 300 s route; buspirate out,
panel frame): am32, m2-pcie, bitaxe, werkzeug, mushak, ottercast, pico-ice, pmw3360, stereo-hat, debugger,
pocketmage, eurorack-pmod, RP2040_base, cm4. Unconnected, hand / run 2 / 0cc838c (density + macro-first):
total 109 / 603 / 592. Better: am32 12 -> 6, pmw3360 6 -> 0, mushak 61 -> 52, pico-ice 58 -> 50; worse: bitaxe 8 -> 18,
ottercast 52 -> 70. Within single-run noise; a second seed of the same code and the congestion seed pick
(SEED_SLACK 0.1) are running.

RUDY in the placer now matches the proxy (multi-pin allowance, power nets left to pours).

**Noise and the congestion seed pick (Tier-1, 300 s, the 3070 machine).** Same code (0cc838c), placement seed 0 vs 10: total
592 vs 626 (per board up to 6 -> 11, 1 -> 7, 50 -> 63). With SEED_SLACK 0.1 (of the 4 seeds within 10 % of the
shortest weighted wirelength, keep the lowest placer-RUDY p95), seed 0: **512**. Boards fully routed 3 / 3 / 4
(hand 9). Excess over hand without cm4: 278 / 315 / 232; cm4 215 / 212 / 181. Paired with seed-0: better on 8,
tied on 4, worse on pico-ice 50 -> 71 and stereo-hat 0 -> 1. One seed and pre-dating the restart-isolation fix, so
promising, not settled; the candidate-headroom run (4 seeds routed per board) says how much a selector can win.

## Update 2026-12-05: controls and candidate headroom (the third reviewer's plan)

Code a1dceb5 + the Edge.Cuts frame fix; each seed placed alone (one attempt), routed 300 s. Four boards on a
Runpod 4090 ($0.97), four on the 3070 machine; each board's seeds on one machine.

**Controls.** Routing the same saved board twice gives the same count (mushak 52 / 52, am32 6 / 6): the router is
deterministic, so run-to-run swings are placement. The designer's layout pushed through our schematic -> board
path (pads and nets identical to the original, checked pad by pad) routes like the original on mushak (0) and
am32 (0) but not m2-pcie (4 vs 0): on that board part of our loss is reconstruction, not placement.

**Headroom** (seeds 0-3: weighted HPWL / unconnected; pick = today's min-HPWL selector):
```
bitaxe-ultra                   0:1647/7 1:1507/14 2:1471/19 3:1437/24    24  16.5     7     17
mushak-micromouse              0:1398/31 1:1427/23 2:1550/34 3:1525/52    31  32.5    23      8
ottercast-audio-v2             0:4143/79 1:4244/65 2:4004/65 3:4375/62    65  65.0    62      3
pico-ice-rev3                  0:2878/70 1:2808/69 2:2859/63 3:2968/82    69  69.5    63      6
am32-esc-development-board     0:1375/9 1:1560/10 2:1602/16 3:1617/7     9   9.5     7      2
eurorack-pmod                  0:2972/1 1:3179/2 2:3005/1 3:3946/1      1   1.0     1      0
pmw3360-breakout               0:213/0 1:247/0 2:189/0 3:247/0          0   0.0     0      0
twistedfields-rp2040-debugger  0:1329/8 1:1456/15 2:1321/9 3:1371/6     9   8.5     6      3
```
Eight boards: min-HPWL pick 208, lowest proxy RUDY p95 ~190, best of four 169, designer 35 on the original boards (43 for the designer layout through our pipeline, the fair baseline). The HPWL pick is no
better than the median and on bitaxe it is inverted (shortest wiring 24, longest 7). Selection is worth 10-20 %;
the remaining ~5x is in what we generate. So the GPU-probe selector is the smaller prize; arrangement moves
(rotation-aware macro moves first) come before it.

**Fair baseline: the designer's layout through our pipeline (all 14 Tier-1 boards, the 3070 machine, 300 s).** The frame
drops the designer's outer copper pours (drawn around the old parts; m2-pcie had +5V / +12V / +3V3 on F.Cu and a
GND patch on B.Cu), so the original board routes with copper our placements never get. Replay (designer
positions, our frame / writer / refill): total 137 vs 109 for the original (m2-pcie 0 -> 5, ottercast 24 -> 33 with
two parts the designer left unfitted, pocketmage 39 -> 52, stereo 0 -> 1, pico-ice 10 -> 9, RP2040_base 25 -> 26).
The artifact is real but small; against the fair baseline our placement is still 512 (a2) vs 137. On m2-pcie a2 (0)
now beats the replay (5). From here, "hand" in Tier-1 tables means the replay.

**Rotation-aware macro moves (MACRO_ROT: each IC with its owned parts tries quarter turns at every grid spot).**
Same 8 boards x 4 seeds, each board on one machine (four on a 4090 pod with the baselines re-routed on that same
host: a different pod host had changed ottercast 79 -> 93 and pico-ice 70 -> 58 on identical boards; four on the 3070 machine).
Sum of unconnected over seeds, baseline -> MACRO_ROT: bitaxe 64 -> 40, mushak 140 -> 149, ottercast 289 -> 326,
pico-ice 302 -> 273, am32 42 -> 47, eurorack 5 -> 6, pmw3360 0 -> 0, debugger 38 -> 30; total 880 -> 871. No effect;
left off.

**Where mushak fails** (best seed 23, worst 52; replay of the designer's layout 0): the best seed's failures are the
sensor sheets' local supplies (+3V3_s, GND_s, GND_1..4) and signals to the pinned sensor connectors (J4-J6, J17);
the worst seed's cluster on the MCU (U6: 10 of 52) and the main ground / 3.3 V.

**Unpoured local supplies weighed like signals (the poured rule, reverted).** A power / ground net with <= 8 pads that
no frame zone carries got signal weight instead of the plane weight (aimed at mushak's sensor-sheet supplies). Same
8 boards x 4 seeds, each board paired on one host (ottercast and pico-ice on one 4090 pod, the rest on the 3070 machine). Sum of
unconnected over seeds, baseline -> rule: ottercast 302 -> 279, pico-ice 300 -> 291, bitaxe 64 -> 40, debugger 38 -> 35,
mushak 133 -> 186, am32 42 -> 57, eurorack 5 -> 9, pmw3360 0 -> 0; total 884 -> 897. Four wins, three losses, and the
board it was aimed at got clearly worse; within seed noise overall. Reverted. (bitaxe 64 -> 40 again matches the
MACRO_ROT run: any perturbation seems to help bitaxe, so a bitaxe gain alone means little.)

**IC rotations vs the designer's.** Over the same 8 boards x 4 seeds (224 IC placements) our ICs sit at 0 / 90 / 180 /
270 degrees 110 / 51 / 22 / 41 times; the designers' 40 / 60 / 40 / 80 (+4 at 135). We match the designer's rotation
on 47 of 224, about chance (25 %). One suspected cause (review 6, Gemini): `choose_rotations` scores an IC's turn with
its own decoupling caps and pull-ups left where the solve put them round the unturned IC, so they vote against any
turn. Turning the IC together with the parts it owns did not change it (122 / 37 / 29 / 36; 50 of 224 match), so that
is not it; not routed, not kept. Our rotation is close to arbitrary relative to the designer's; whether that costs
routes is what the H1 ablation (designer ICs pinned) measures.

**H1 ablation: the designer's IC positions pinned, our placer does the rest.** ICs (refs U*) fixed at the designer's
x, y, rotation and side; every other part placed by us as usual (restarts 1, seeds 0-3, 300 s, all on the 3070 machine;
ottercast and pico-ice baselines re-routed in the same batch). Sum of unconnected over 4 seeds, ours -> H1 (replay of
the full designer layout per run in brackets): bitaxe 64 -> 20 (0), mushak 133 -> 103 (0), ottercast 305 -> 8 (33),
pico-ice 306 -> 0 (9), am32 42 -> 28 (0), debugger 38 -> 0; total 888 -> 159. Where the ICs go and which way they
face is most of the gap: with them fixed, our passives route better than the designer's own layout on ottercast and
pico-ice, and debugger and pico-ice route completely on every seed. Mushak is the exception (still ~26 per seed with
its MCU placed by the designer): its losses are in the sensor sheets, i.e. passive and connector-side arrangement.
So the next work is IC placement (position and rotation of the held parts), not passives or selection.

**Carry (owned parts move with a big part the legaliser shifts; 427617f).** Same 8 boards x 4 seeds, all on the 3070 machine,
paired with the the 3070 machine baselines. Sum of unconnected over seeds, baseline -> carry: pico-ice 306 -> 253, bitaxe 64 -> 32,
am32 42 -> 34, ottercast 305 -> 301, mushak 133 -> 157, eurorack 5 -> 5, pmw3360 0 -> 0, debugger 38 -> 38; total
893 -> 820 (-8 %). The board it targets (pico-ice, crystal stranded 24 mm from XIN) improves most; mushak's loss is
within its seed spread and bitaxe moves with any perturbation. Kept: it fixes a real defect and does not hurt overall.

**H1p: the designer's IC positions (and side) with our rotations.** As H1, but each pinned IC keeps the rotation our
placer gave it (carry run, same board and seed). Sum over 4 seeds, ours -> H1p -> H1 (designer rotation too): bitaxe
64 -> 28 -> 20, mushak 133 -> 103 -> 103, ottercast 305 -> 16 -> 8, pico-ice 306 -> 4 -> 0, am32 42 -> 21 -> 28,
debugger 38 -> 0 -> 0; total 888 -> 172 -> 159. Where the ICs sit is the gap; which way they face is worth ~13 of
~730. Rotation work is off the list; IC position is the target.

## Ground rules for placement tests (from 2026-12-05, owner's direction)

The product: the user places the parts that carry design intent; everything the user placed stays exactly where it
is (`--frame`: every footprint in the frame is fixed, no rule of ours overrides it); the tool places the rest and
routes. To test that on corpus boards we must stand in for the user, always the same way:

1. **Pinned at the designer's pose (x, y, rotation, side)** — what a user would place:
   - connectors and anything on / over the edge: reference prefixes J, P, CN, CON, USB, XS, XP (sockets, jacks,
     BNC, headers, USB), parts the netlist roles call connectors or mounting parts, switches, keys, pots,
     encoders, displays (SW, KEY, RV, POT, VR, ENC, LCD, DISP, OLED), batteries (BT), mounting holes (H, MH),
     parts drawn on Edge.Cuts, card / bracket outlines, and anything overhanging the outline
     (`bench/corpus.py:pinned`);
   - ICs and modules: U<n> and IC<n>.
2. **Placed by the tool:** everything else (passives, crystals, diodes, LEDs not on the edge, inductors, ...).
3. Board outline, holes, keep-outs and the designer's inner-layer planes come from the frame; outer pours drawn
   round the old parts are dropped (see "Fair baseline").
4. Each run: one clean code snapshot (separate worktree at a named commit), a manifest (commit, script hash,
   seeds, hosts, budget), 4 placement seeds, 300 s routing on the GPU machine; results compared per board, with
   fully connected and DRC-clean board counts as the headline. The designer's full layout through the same
   pipeline (replay) is the reference.
5. Boards are the independent cases, not seeds. The 14 Tier-1 small / mid boards are the working set; the 43-board
   corpus is the regression set. Big FPGA / SoC boards are out of scope.

Not yet in the rule: diodes / LEDs / test points the designer put at the edge without a connector-like prefix
(they are placed by the tool, so a front-panel LED may move). If that shows up in failures, extend the rule
rather than special-casing a board.

**Finer-grid fallback in macro_search (no legal grid spot -> 3x finer grid).** Same 8 boards x 4 seeds on the GPU
machine, paired with carry; 22 of 32 placements came out identical (their carry results reused). On the 10 that
changed (pico-ice 4, ottercast 3, eurorack 2, mushak 1): 514 -> 457; 8-board total 820 -> 763 (-7 %), 6 better,
2 tied, 2 worse. Kept as a correctness fix (an IC left on an illegal spot was dragged far by the legaliser). With
the user placing ICs (ground rules above) it now matters mainly for big non-IC parts.

**RETRACTION (2026-12-05, late): H1, H1p and H0 are invalid.** The ablation wrapper pinned ICs by marking them
fixed inside the placer; the board writer only writes fixed parts that come from the frame, so every pinned IC was
**left off the written board**. The router then had far fewer connections (ottercast s0: 337 instead of 589), and the
low counts (888 -> 159 / 172, H0 187) measured missing parts, not placement. The conclusions drawn from them ("IC
position is ~80 % of the gap", "rotation ~2 %", "our passives beat the designer round good ICs") have no support.
Weighted-HPWL comparisons in those sections were computed in the placer before writing and are unaffected, but they
are only the objective, not routability. Reviews 7 and 8 were briefed on these numbers. Fix: pin through the frame
(`corpus.make_frame(..., ics=True)`, the same path a user's placed parts take), with a check that every pinned ref is
on the written board. The runs are being redone under the ground rules above.

**Ground-rules baseline (frame pins connectors / edge parts / holes + the designer's ICs; our placer the rest).**
14 Tier-1 boards x 2 seeds, code 98567eb (eurorack at 1fc64e7, frame holes kept), 300 s on the GPU machine; every
pinned part checked present on the written board. Unconnected per seed (s0 / s1) vs the designer's full layout
through the same pipeline (replay):

| board | ours, ICs pinned | replay |
|---|---|---|
| machdyne-werkzeug | 0 / 0 | 0 |
| pmw3360-breakout | 0 / 0 | 0 |
| stereo-hat | 0 / 1 | 1 |
| antmicro-m2-pcie | 6 / 4 | 5 |
| am32-esc | 9 / 5 | 0 |
| bitaxe-ultra | 9 / 8 | 0 |
| eurorack-pmod | 6 / 7 | 0 |
| twistedfields-debugger | 7 / 7 | 1 |
| mushak-micromouse | 22 / 30 | 0 |
| pico-ice | 38 / 53 | 9 |
| ottercast-audio-v2 | 50 / 53 | 33 |
| twistedfields-rp2040-base | 49 / 57 | 26 |
| pocketmage-keyboard | 76 / 74 | 52 |
| cm4-baseboard | 122 / 143 | 10 |
| **total** | **394 / 442** | **137** |

Fully connected: 2-3 of 14 (replay 6). Against our fully automatic placement on the same set (512, single seed
pick) pinning the ICs helps somewhat, but the gap to the designer stays ~3x: with the user's floorplan given, the
placement of the remaining parts (passives round the ICs, mushak's sensor sheets) is now the measured problem.
This is the baseline for further work under the ground rules.

## v5 baseline (2026-12-06): user floorplan stand-in, 14 Tier-1 boards x 4 seeds, with replay

Frame pins connectors / edge parts / holes and the designer's ICs (U<n>, IC<n>); our placer places the rest;
every frame part checked present and unmoved (`place.run.fixed_moved`). Code and router e307e8d (router frozen on
the GPU machine as fz_t/v5), 300 s, all on the GPU machine. Replay: every part at the designer's pose through the
same frame / writer / refill. Manifest: scratchpad v5b/MANIFEST.json (commit, script hashes, seeds, hosts).

Unconnected per seed (0 / 1 / 2 / 3) and replay:

| board | ours | replay |
|---|---|---|
| machdyne-werkzeug | 0 / 0 / 0 / 0 | 0 |
| pmw3360-breakout | 0 / 0 / 0 / 0 | 0 |
| stereo-hat | 0 / 1 / 0 / 0 | 1 |
| antmicro-m2-pcie | 8 / 4 / 5 / 4 | 4 |
| eurorack-pmod | 4 / 5 / 2 / 1 | 0 |
| am32-esc | 9 / 5 / 5 / 5 | 0 |
| twistedfields-debugger | 6 / 9 / 7 / 8 | 1 |
| bitaxe-ultra | 8 / 8 / 10 / 7 | 0 |
| mushak-micromouse | 22 / 20 / 35 / 30 | 0 |
| twistedfields-rp2040-base | 40 / 57 / 43 / 53 | 29 |
| ottercast-audio-v2 | 49 / 59 / 47 / 45 | 31 |
| pico-ice | 43 / 60 / 52 / 47 | 10 |
| pocketmage-keyboard | 79 / 78 / 81 / 86 | 48 |
| cm4-baseboard | 136 / 121 / 149 / 167 | 13 |
| **total** | **404 / 427 / 436 / 453** | **137** |

Result words over runs: ours connected 11 / 56 (werkzeug and pmw3360 every seed, stereo-hat 3 of 4),
router_clean 11, board_clean 11; replay connected 6 / 14, board_clean 2 / 14 (the designers' boards carry their own
DRC errors through the pipeline: eurorack 42, mushak 39, pocketmage 56). Per board against replay: 1 better
(stereo-hat), 2 tied (werkzeug, pmw3360), 11 worse. Router-caused DRC errors appear in our placements on am32
(16-26), eurorack (1-8) and pocketmage (17-22; replay 16).

Reading: with the user's floorplan fixed, the tool matches the designer on the simplest boards only; on the rest
it leaves 1.5-10x the designer's unconnected count. The remaining gap is the placement of the parts the tool
places (passives and small parts round fixed ICs and connectors), plus router-caused errors on am32. This is the
baseline for v5 placement work; changes are judged per board against it (boards, not seeds, are the cases).

**Ground rules, revision 2 (2026-12-06, from the owner's review of four routed boards).**
- LEDs (footprint library or name `LED*`) and pad-less footprints (logos, graphics) are designer-placed: pinned.
  (pico-ice's LOGO1-4 and every board's indicator LEDs had been re-placed by us.)
- A pad-less graphic on the bottom no longer counts as "the designer used the bottom": werkzeug (designer: no parts on
  the bottom; one bottom logo) had been given both sides and got 20 of our parts underneath. Designers favour one
  side for assembly; the bottom is used only where the designer put real parts there.
- Mechanical areas the designer kept clear without a drawn keep-out get one in the test frame
  (`bench/corpus.py:KEEPOUTS`): am32's motor mount, its slots and the wire cut-out (board top to y 75, full
  width; the motor is a 1404, ~18.75 mm body). A real user would draw this rule area in KiCad.
- mushak-micromouse leaves the scored set: its IR parts sit on snap-off boards that are broken off and remounted, an
  unusual mechanical scheme we will not model. Kept as an informational board.
- Owner's observation for placement work: designers line passives up in rows in a common orientation (assembly).
