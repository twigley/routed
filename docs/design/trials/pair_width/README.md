# Trial: a pair with a class width at its gap

Status: prepared, not measured, 2026-12-23. For developers. The change is commit `eaa7fa3`, against its parent `cc9b7a4`. It is cause 1 of the
[note on pairs](../../PAIR_COUPLING.md#causes), alone.

## The change

The two halves of a differential pair can have a net class width that is larger than the normal track. The footprint of a
routed half already holds the class width of a neighbour. The search for the other half widened it again. The router now does not
do this between the two halves, in two places: when a half follows the other one, and when the length tuning adds a bump.

The error is the added width on one side, in grid cells. A half follows its partner in a band of 2 cells. So we expect a
clear gain only with 3 or more added cells, and a small one with 1 or 2. On the empty board, on a CPU:

| Board | Added cells | Coupled of each half, old | Coupled of each half, new |
|---|---|---|---|
| `rpi-rp2350a-minimal` | 9 | 0.0 of 17.3 mm | 14.7 of 17.3 mm |
| `rp2040_4layer`, both pairs | 1 | 8.6 of 14.6 mm | 8.9 of 14.6 mm |
| `mikoto-nrf52840` | 3 | 0.2 of 17.6 mm | 0.2 of 17.6 mm |
| `clearbell-clearbell-v0-2-innen`, `SPK` | 3 | 0.0 of 5.4 mm | 0.0 of 5.4 mm |

Most of the gain of the [first trial](../../PAIR_COUPLING.md#result) on boards such as `okhi` and `antmicro-m2-pcie-adapter` came from the
other causes: their pairs have no class width.

## Boards

19 development boards have a pair with a class width. We use no held-out board.

- **Short form:** 5 boards with 3 or more added cells, and 3 with 1 or 2.
- **Full form:** all 19. It uses the runs of the short form again.
- **No pair class width:** 8 boards, for the comparison of the stages.

`boards.json` has the lists. Each version routes each board 6 times: with 3 orders of the connections and with 3 changed cost maps
([`perturbed.py`](../escape/perturbed.py), seeds 1 to 3). The orders alone are often the same run again.

## Rule, set before the measurement

Spread means: the largest value of the old version minus its smallest, over the 6 runs. We keep the change only if all four points
hold. `summary.py` applies them.

1. **Coupling.** The coupled share of the pairs with a class width, as a mean over the boards with 3 or more added cells, rises. On no
   board does the mean fall by more than the spread.
2. **Open connections.** On no board does the mean of KiCad's count rise by more than the spread. The same holds for the sum over
   the boards.
3. **Routing errors.** The same two conditions, and no new kind of error.
4. **Boards without a pair class width.** Both versions go through the same stages.

If a point fails, the change is not kept: revert `eaa7fa3`, and add the table here. Do not add runs after you see the table.

## How to run it

Warning: use a machine with an Nvidia card and nothing else on it. The script stops if a run used no graphics card.

1. Get this branch with its history on the machine. Both commits must be there.
2. Unpack the wheel of the Rust core of this source in a folder. `rust/` is the same in both versions:

   ```sh
   python -m zipfile -e rust/pcbroute-core/target/wheels/pcbroute_core-*.whl ~/core
   ```

3. Look at the list of the runs:

   ```sh
   DRY=1 bash docs/design/trials/pair_width/run.sh ~/routed/.work/corpus ~/core ~/pair_width short
   ```

4. Start the measurement, with the Python of the pcbroute environment:

   ```sh
   PYTHON=~/routed/.work/mamba/envs/pcbroute/bin/python nohup bash docs/design/trials/pair_width/run.sh \
       ~/routed/.work/corpus ~/core ~/pair_width short > ~/pair_width.log 2>&1 &
   ```

5. If it stops, give the same command again. It skips the runs that have a result.
6. Read `~/pair_width/summary.short.md`. The file `DONE.short` says that the queue came to its end, and names the failed runs.

**Time.** Each run searches for at most 300 s, and KiCad's check comes after it. The short form has 96 runs, at most about 10.4 hours. The full
form has 228 runs, at most about 24.7 hours. Boards that connect early take less. `bm-badge-purplewizard-art-spells` was very slow in
the pair pass on a CPU. We do not know its time on a graphics card.

**Tested.** The chain ran on a CPU with one board, a search of 20 s and 4 runs (`run.py --set smoke`). It did not run on a graphics card yet.
