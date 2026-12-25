# Trial: two changes for differential pairs

Status: measured on 2026-12-24, both changes are kept. For developers. One measurement for two commits together, against `7a67774`.

## Result

The rule holds. All 48 runs ended, on a laptop with an RTX 3070 Ti. The three boards that cannot change went through the same stages.

| Board | Share of the pairs at the gap, old | New | Lengths apart, old (mm) | New | Open, old | Open, new |
|---|---:|---:|---:|---:|---|---|
| `rpi-rp2350a-minimal` | 0.02 | **0.85** | 0.02 | 0.05 | 0, 0, 0 | 0, 0, 0 |
| `kicad-keyboard-tutorial` | 0.00 | 0.00 | 0.05 | 0.01 | 0, 0, 0 | 0, 0, 0 |
| `sparkfun-iot-redboard-rp2350` | 0.02 | 0.01 | 0.03 | 0.02 | 0, 2, 0 | 0, 2, 0 |
| `rp2040_4layer` | 0.67 | 0.70 | 0.50 | **0.00** | 0, 0, 0 | 0, 0, 0 |
| `twistedfields-rp2040-debugger` | 0.54 | 0.46 | 0.28 | **0.04** | 1, 1, 1 | 1, 1, 1 |
| `machdyne-werkzeug` | 0.34 | 0.32 | 1.72 | 1.60 | 0, 0, 0 | 0, 0, 0 |
| `composermidicv` | 0.26 | 0.21 | 0.35 | **0.03** | 6, 3, 2 | 4, 3, 4 |
| `pico-ice-rev3` | 0.56 | 0.56 | 0.02 | 0.02 | 4, 7, 5 | 4, 7, 5 |
| Mean | 0.30 | 0.39 | 0.37 | 0.22 | | |

No run had a routing error. The better share comes from one board only, `rpi-rp2350a-minimal`. On three boards the length difference is
clearly smaller, and on two of these the share is a little lower.

## The changes

1. **A class width at the gap** (`eaa7fa3`, cause 1 of the [note on pairs](../../PAIR_COUPLING.md#causes)). The footprint of a routed half
   already holds the net class width of its neighbour, and the search for the other half widened it again. Now it does not, when a
   half follows the other one and when the length tuning adds a bump. A half follows its partner in a band of 2 grid cells, so we
   expect a clear gain only where the class width adds 3 or more cells on a side.
2. **One measure of the length** (`6cb2d99`). The tuning counted the loops between doubled connector pads of a pair that ends on
   series resistors, and the check does not. So a bump could make the difference larger.

Short tests on a CPU, with one run for each version:

| Board | Change | Old | New |
|---|---|---|---|
| `rpi-rp2350a-minimal`, pairs alone | 1 | 0.0 of 17.3 mm coupled | 14.7 of 17.3 mm coupled |
| `rp2040_4layer`, `USB_CON_D`, whole board | 2 | lengths 0.96 mm apart | 0.00 mm apart |

## Boards

| Board | Why the changes can affect it |
|---|---|
| `rpi-rp2350a-minimal` | The class width adds 9 cells. Series resistors |
| `kicad-keyboard-tutorial` | The class width adds 4 cells. Series resistors |
| `sparkfun-iot-redboard-rp2350` | The class width of both pairs adds 2 cells. Series resistors |
| `rp2040_4layer` | Our sample board. 1 cell, series resistors with a doubled connector |
| `twistedfields-rp2040-debugger`, `machdyne-werkzeug`, `composermidicv`, `pico-ice-rev3` | Series resistors with a doubled connector |

`mikoto-nrf52840` and `clearbell-clearbell-v0-2-innen` have 3 added cells, but on the empty board their pairs did not change. We left
them out. `bm-badge-purplewizard-art-spells` is left out because it is very slow. We use no held-out board.

Three boards cannot change, because they have no wide pair and no series resistors on a pair: `otter-iron`, `e-paper-climate-logger`
and `luxdmx`. Both versions must go through the same stages there (one order, first two rounds of the search).

## Rule, set before the measurement

Each version routes each board with 3 orders of the connections and 300 s of search. `summary.py` applies the rule. The changes
are kept if all of this holds:

- As a mean over the boards, the coupled share of the pairs **or** their length difference gets better.
- No board has a new kind of routing error.
- No board has a mean of open connections or routing errors (KiCad's count) that rises by more than the larger of 0.5 and the spread
  of the old version on this board. The spread is its largest value minus its smallest.
- At most one board has a mean that rises within that limit.
- The three boards that cannot change go through the same stages.

If the rule fails, revert both commits, and add the table here. Do not add runs after you see the table. The orders are often nearly
the same run again, so a difference of one connection on one board is weak evidence.

## How to run it

Warning: use a machine with an Nvidia card and nothing else on it. The script stops if a run used no graphics card.

1. Get this branch with its history on the machine. The two commits in `run.sh` must be there.
2. Unpack the wheel of the Rust core in a folder. `rust/` is the same in both versions:

   ```sh
   python -m zipfile -e rust/pcbroute-core/target/wheels/pcbroute_core-*.whl ~/core
   ```

3. Look at the list of the runs:

   ```sh
   DRY=1 bash docs/design/trials/pair_width/run.sh ~/routed/.work/corpus ~/core ~/pair_trial
   ```

4. Start the measurement, with the Python of the Copperway environment:

   ```sh
   PYTHON=~/routed/.work/mamba/envs/pcbroute/bin/python nohup bash docs/design/trials/pair_width/run.sh \
       ~/routed/.work/corpus ~/core ~/pair_trial > ~/pair_trial.log 2>&1 &
   ```

5. If it stops, give the same command again. It skips the runs that have a result.
6. Read `~/pair_trial/summary.md`. The file `DONE` says that the queue came to its end, and names the failed runs.

**Time.** 48 runs of at most 300 s of search, with KiCad's check after each: at most about 4.8 hours. Boards that connect early take less.
The stages take some minutes more.

**Tested.** The chain ran on a CPU with one board and one order (`run.py --smoke`). It did not run on a graphics card.
