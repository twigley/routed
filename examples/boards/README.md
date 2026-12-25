# Example boards

Status: current, 2026-12-23. Nine boards that we made for Copperway. Each board is a complete KiCad 10 project with a
schematic and a placed board that has no tracks. Eight have a routed copy from Copperway.

**Warning:** These boards are examples, not proven designs. Nobody built or tested them. We checked the circuits
against the data sheets by reading only: see the [sample circuit check](../../docs/release/SAMPLE_CIRCUIT_CHECK.md) for
the findings, what we fixed, and what we did not check. Do not order one of these boards for real use before you
check it yourself.

## What the boards are for

- A new user can open a board, route it, and compare the result with the routed copy.
- Each board shows one or two routing problems that are common in practice.
- We know the purpose of each board and what a good result looks like. The file `expected.yaml` in each folder says it.

## The set

| Board | Purpose | Layers | Size (mm) | Parts | Shows |
|---|---|---|---|---|---|
| [`sensor_node`](sensor_node/) | ATtiny1614 with a BME280 climate sensor, 3.3 V regulator | 2 | 45 x 30 | 22 | A small board that routes in one minute. A wider net class for the supply. A ground pour |
| [`usbc_uart`](usbc_uart/) | USB-C to UART adapter with a CH340C | 2 | 54 x 26 | 22 | A USB 2.0 pair (a differential pair: two tracks that run side by side) through an ESD part. A USB-C connector |
| [`buck_5v`](buck_5v/) | Step-down converter, 7 V to 30 V in, 5 V and 2 A out | 2 | 50 x 34 | 21 | Wide tracks from a current. A hot loop (the small loop that carries the switched current). Pours on both layers |
| [`rs485_isolated`](rs485_isolated/) | Isolated RS-485 interface with an ADM2587E | 2 | 60 x 36 | 25 | A 6 mm isolation gap from custom rules. A slot in the board. Two ground pours |
| [`motor_driver`](motor_driver/) | Two DRV8871 drivers for brushed DC motors, 2 A each | 2 | 60 x 46 | 17 | A 4 A supply. Wide tracks that neck down at small pads. Thermal pads with vias |
| [`adc_frontend`](adc_frontend/) | Two analogue inputs, buffers, a 12-bit SPI converter | 2 | 56 x 40 | 25 | Analogue and digital signals on one board. A keep-away. An outline with a cut corner |
| [`macropad_4x4`](macropad_4x4/) | 16 keys in a diode matrix, an encoder, a Raspberry Pi Pico | 2 | 86 x 113 | 39 | A repeated matrix. Parts on both sides. Large holes. Round corners |
| [`rp2040_4layer`](rp2040_4layer/) | RP2040 with flash, crystal, USB-C and two GPIO headers | 4 | 66 x 56 | 44 | A QFN with 0.4 mm pitch. Ground and power planes. A 90 ohm USB pair. Capacitors on both sides |
| [`fpga_bga_6layer`](fpga_bga_6layer/) | iCE40HX4K in a 121-ball BGA, flash, 64 I/O, 5 LVDS inputs | 6 | 80 x 60 | 64 | A BGA escape at 0.8 mm pitch. Planes. Five pairs with an impedance and a length rule |

The stackups are in the board files (*File > Board Setup > Physical Stackup*). They use typical values of common pooled
fab stacks: 1.6 mm with 35 µm outer copper, 0.21 mm prepreg on the 4-layer board and 0.1 mm prepreg on the 6-layer
board. Check the values against the current data of your fab before you rely on an impedance.

## Start here: `sensor_node`

`sensor_node` is the best first board. It is small, it has a clear purpose, and Copperway routes it completely in about
one minute on a laptop without a graphics card.

![The routed sensor_node board from above: a microcontroller in the middle, the regulator on the left, the sensor on the right, two pin headers](sensor_node/sensor_node_routed.png)

Look at the supply tracks from J1 through D1 and U2: they are wider than the signal tracks, because the project has a
net class `Power`. Then look at the small dots: each dot is a via that joins a ground pad to the ground pour on the
bottom layer.

Route it yourself (see the [user guide](../../docs/USER_GUIDE.md) for the installation):

```bash
copperway auto examples/boards/sensor_node/sensor_node.kicad_pcb -o out/sensor_node --budget 3m
```

Give the rules file with `-c` for a board that has one:

```bash
copperway auto examples/boards/usbc_uart/usbc_uart.kicad_pcb -c examples/boards/usbc_uart/rules.yaml -o out/usbc_uart
```

## What is in each folder

| File | Content |
|---|---|
| `<name>.kicad_sch` | The schematic, on one sheet. The parts are in titled blocks. Net labels and power symbols connect the pins |
| `<name>.kicad_pcb` | The board: outline, stackup, placed parts, pours, no tracks |
| `<name>.kicad_pro` | The project: net classes and design rules |
| `<name>.kicad_dru` | Custom rules (only `rs485_isolated`) |
| `rules.yaml` | Rules that KiCad does not hold: currents, impedances, pairs, equal lengths, keep-aways. Give it with `-c` |
| `expected.yaml` | The purpose, the problems that the board shows, the checks that matter and the time budget. For people and test scripts. Copperway does not read it |
| `result.json` | What Copperway did with the board on the date of the file |
| `routed/` | The routed board from that run, with its project file |
| `README.md`, `NOTES.md` | A short page for the board. `tools/board_readme.py` writes `README.md` from the other files |
| `*.png` | Pictures from `kicad-cli pcb render` |
| `make_board.py` | The script that wrote the project. It is the source of the board: change it, then run it again |

## Results

Copperway at the router code of commit `da2d1db` (the working branch merged; the later commits change only example files), 2026-12-23, on the CPU of one laptop (4 threads, no graphics card used). `usbc_uart` and `rp2040_4layer` were changed and routed again later that day at `f466a19` and `30234f2`, with 3 threads. The boards were corrected after the check against the data sheets: see the [sample circuit check](../../docs/release/SAMPLE_CIRCUIT_CHECK.md). "Connections" is the
number that Copperway counts after it reads the pours.

| Board | Connections | Budget | Time | Open | KiCad DRC errors | Result |
|---|---|---|---|---|---|---|
| `sensor_node` | 50 | 3 min | 36 s | 0 | 0 | Clean |
| `usbc_uart` | 55 | 5 min | 77 s | 0 | 0 | Routed, but `RULES NOT MET`: the USB pair is coupled on 31 % of its length (80 % is needed) |
| `buck_5v` | 29 | 5 min | 19 s | 0 | 0 | Clean, with a keep-away between FB and SW |
| `motor_driver` | 44 | 5 min | 71 s | 0 | 0 | Routed. The fab check rejects the thermal vias of the library footprint. VM is narrower than its rule (2.03 mm for 4 A) on 6.45 mm beside pads |
| `macropad_4x4` | 65 | 5 min | 46 s | 0 | 0 | Clean |
| `rp2040_4layer` | 133 | 15 min | 126 s | 0 | 0 | Routed, but `RULES NOT MET`: the USB pair between J1 and the resistors is coupled on 59 % (80 % is needed) and its lengths differ by 0.96 mm. All four USB nets have 102 ohm on up to 1.7 mm beside the pads |
| `adc_frontend` | 47 | 5 min | 20 s | 0 | 0 | Clean, with the keep-away of SCK |
| `rs485_isolated` | 52 | 5 min | 65 s | 0 | 0 | Clean, with the 6 mm isolation rule. KiCad's DRC checks the clearance and the creepage |
| `fpga_bga_6layer` | 221 | 20 min | 1295 s | 20 | 6 | Known hard case: not finished in the time. The errors are skew errors of the LVDS nets |

On a GPU (2026-12-23, WSL2 on a second laptop with an RTX 3070 Ti and 8 GB, plain path (the laptop has no C compiler, so Triton did not start; inferred from the machine, not logged), three connection orders with `--seed 1`, `2` and `3`, the budget of the table): `rs485_isolated` was clean in all three orders (138 s, 145 s and 138 s). `fpga_bga_6layer` left 76, 77 and 78 of 221 connections open and KiCad found 8 errors in each order (1270 s each). This run had no Rust core and no Triton, so it does not measure the GPU with the core.

With the core, on the same laptop (2026-12-24, commit `00abb90`, the same three orders and budget), `fpga_bga_6layer` left 2, 3 and 1
of 221 connections open. KiCad found 8, 8 and 4 errors (about 1035 s each). So the board is still not finished, but the search core
makes it a near miss. The CPU run in the table left 20 open. It is one order only, on another machine and with older code.

The details of each run are in `result.json` and in the `README.md` of each board. Each run ends with KiCad's DRC on
the routed board.

## Checks we ran, and checks for a person

We ran these checks with `tools/check.py` on each unrouted project (KiCad 10.0.6):

- KiCad's electrical rule check (ERC) on the schematic. No board has an ERC error, with one exception: see below.
- KiCad's DRC on the board, with the schematic parity test. No board has a DRC error or a parity difference. The open
  connections are the only items, because the boards have no tracks.
- The net of each pad on the board against the netlist that KiCad exports from the schematic. They agree on all boards.

The one accepted ERC error is in `usbc_uart`: "Pins of type Power output and Power output are connected" at U2 pin 4
(V3) and U3 pin 5. The CH340C runs from 3.3 V here, and its data sheet then connects V3 to VCC. The KiCad symbol
calls V3 a power output, so ERC reports it.

ERC gives warnings on two boards where a strap pin connects to ground or to a supply (`sensor_node`,
`fpga_bga_6layer`). DRC gives warnings about silkscreen text that overlaps. We did not tidy the silkscreen.

A person must still check these things by eye. No tool here checks them:

- **The circuits.** Compare each pin, each value and each footprint with the data sheet of the part. Look first at
  the feedback divider and the inductor of `buck_5v`, the current limit resistors of `motor_driver`, the PLL supply
  and the configuration pins of `fpga_bga_6layer`, and the crystal load capacitors of `rp2040_4layer`.
- **The connector directions.** We looked at one picture of each board. Check that each connector opens to the board
  edge and that the mating part fits.
- **The schematic drawing.** A script places the symbols and the labels. Some labels and power symbols overlap.
  The drawing is correct (ERC, netlist) but it is not as clear as a schematic that a person drew with wires.
- **The checks in `expected.yaml`** on the routed boards: pair coupling, the hot loop, the plane cuts, the
  track width at high current. Copperway reports some of them in `result.json`. The others need a look in KiCad.
- **The stackup values**, against your fab.

## Faults that the boards showed in Copperway

The first runs used Copperway at commit `7f08f70`. They showed five faults, which are fixed since 2026-12-23:

1. **A clearance between two groups of nets counted against all nets.** This was so for a keep-away of the rules file and for
   a KiCad rule such as `A.NetClass == 'Bus' && B.NetClass == 'Logic'`. `rs485_isolated` had 41 open connections,
   `buck_5v` 2 and `adc_frontend` 1. The clearance now holds between the two groups only, and the three boards route clean.
2. **"BOARD CLEAN" with failed rule checks.** The result now says `RULES NOT MET`, names each rule and by how much, and
   the exit code is 2. `rp2040_4layer` and `usbc_uart` end like this.
3. **Long thin necks on a wide net.** `motor_driver` had 13.8 mm of its 5 A supply at 0.25 mm. A neck is now as wide as its
   neighbours allow.
4. **The run passed its time budget.** `rs485_isolated` took 697 s for a budget of 300 s. The cause was the router: with a
   6 mm clearance, one step took most of a minute. KiCad's check of this board takes about 5 s. The step is now fast, and KiCad's
   part has a limit that follows the budget.
5. **Pairs of unequal length on `fpga_bga_6layer`.** The length tuning came after the time limit and was skipped. It now
   runs in any case.

These limits stay:

- **The creepage constraint is ignored**, with a message. The clearance rule covers `rs485_isolated`, and KiCad's DRC checks both.
- **Short pairs with many pads are not coupled** on enough of their length (`usbc_uart`, `rp2040_4layer`). The
  [note on pairs](../../docs/design/PAIR_COUPLING.md) gives the causes. The pairs do not cross any more on both boards.
  On `rp2040_4layer` the pair from the resistors to the chip now meets the rule.
- **A power track to a small load takes the full width.** `buck_5v`: the branch of +5V to the LED D2 is as wide as
  the 2 A output. This is correct by the rule and odd to look at. A person would not draw it.

Three more things that we saw on the way, not faults of the router:

- In the first run of `sensor_node`, the final KiCad check did not finish in 8 minutes, and we stopped it. That run
  had the schematic next to the board and used the owner's full KiCad library tables. We did not find which of the
  two was the cause. The runs here have no schematic in the folder and use a KiCad settings folder with empty
  library tables. `sensor_node` then takes 51 s.
- The fab check of `motor_driver` reports the thermal vias of the KiCad library footprint (annular ring 0.15 mm,
  JLCPCB minimum 0.18 mm). The message is right, and it names "the input design".
- `macropad_4x4` prints "a keepout forbids pads; the router does not enforce that". The rule area comes from the
  library footprint of the Raspberry Pi Pico.

## Which board can replace which KiCad demo board in the tests

The four KiCad demo boards in `tests/fixtures` are under CC BY-SA 4.0 (see [`THIRD_PARTY.md`](../../THIRD_PARTY.md)). This table says which example can take the
place of each. We did not change the tests.

| Demo fixture | What the tests and scripts use it for | Replacement |
|---|---|---|
| `ecc83` (KiCad 9 file, routed) | `tests/test_m0_io.py` and `tests/test_m1_constraints.py` read a KiCad 9 file and compare it with the KiCad 10 copy. `tests/test_compare_versions.py` holds hashes of its routing stages. `scripts/cpu_scan_bench.py` and the platform notes use it as the small benchmark board | `sensor_node/routed` for the small routed board and the benchmark. No example is in KiCad 9 format: save one copy of `sensor_node/routed` with KiCad 9, or let the test use `tests/fixtures/si`, which is in KiCad 9 format. The hashes in `test_compare_versions.py` must be made again |
| `ecc83_k10` (the same board, saved by KiCad 10) | `tests/test_m0_io.py` (format version 20260206, a DRC run, a copy with its project), `tests/test_keep_tracks.py` (locks each n-th track of a routed board), `copperway/check_env.py` (first board of the environment check) | `sensor_node/routed/sensor_node.kicad_pcb`: KiCad 10 format, routed, small, with a project file. `test_keep_tracks.py` needs a board with tracks: this one has them |
| `pic_programmer` (KiCad 10 demo, 2 layers, larger, routed) | `tests/test_core.py`, `tests/test_rules_file.py` (`board_copper`: existing tracks and vias), `tests/test_rules_skipped.py`, `tests/test_m1_constraints.py` (net classes of the project), `copperway/check_env.py`, `scripts/amd_session.py` (routes it, also with a wide class) | `usbc_uart/routed` or `macropad_4x4/routed` for a routed 2-layer board with net classes. `buck_5v` or `motor_driver` where the test needs a class with a required width, a larger clearance and larger vias |
| `multichannel` (unrouted, medium size, repeated channels) | `scripts/amd_session.py` (medium benchmark) and the design notes | `rp2040_4layer` (133 connections, 4 layers) as the medium board. `macropad_4x4` for the repeated structure. `fpga_bga_6layer` (221 connections) as the larger one |

The tests assert numbers of the demo boards (pads, nets, layer counts, rule values). The agent that replaces the
fixtures must take the new numbers from `result.json` and from the board files.

## Make the boards again

The scripts need the Python of KiCad 10, because they use its `pcbnew` module and read its libraries:

```bash
"C:/Program Files/KiCad/10.0/bin/python.exe" examples/boards/sensor_node/make_board.py
"C:/Program Files/KiCad/10.0/bin/python.exe" examples/boards/tools/check.py examples/boards/sensor_node --png
python examples/boards/tools/route.py sensor_node
```

- `tools/kgen.py` is the generator. It copies each symbol and footprint from the KiCad installation into the files,
  so the projects need no library.
- `tools/check.py` runs ERC, DRC with parity and the net comparison. `--png` also writes a picture.
- `tools/route.py` routes a board with Copperway in a temporary folder, copies the result to `routed/` and writes
  `result.json`. Run it with the Python of the Copperway environment.
- `tools/show.py` prints the pins of a symbol and the pads of a footprint.
- Set `KICAD_SHARE` if KiCad is not in `C:/Program Files/KiCad/10.0/share/kicad`.

## Licence

The example designs (circuits, placements, scripts) are our own work. They are under the licence of this repository,
the [PolyForm Shield License 1.0.0](../../LICENSE).

The symbols and footprints inside the files come from the KiCad standard libraries. Those are under CC-BY-SA 4.0
with an exception: the KiCad project waives the share-alike article for designs that use the libraries. So the
library parts do not change the licence of these designs. See [`THIRD_PARTY.md`](../../THIRD_PARTY.md).

**Note for the owner:** A freer licence for this folder would help. Users will copy parts of an example into their
own board, and the Shield licence makes them ask whether they may. A licence such as CC0 or MIT-0 for
`examples/boards/` only (not for Copperway) removes the question, costs nothing, and lets other projects use the
boards as public test cases. If you agree, add a `LICENSE` file in this folder and one row in `THIRD_PARTY.md`.
