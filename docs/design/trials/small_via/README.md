# A smaller via for connections that are still open after the search

Status: passed, and in the router (2026-12-25). For developers.

**The idea.** At the end of a run, after all other tries, an open connection may try again with a smaller via, within the limits of the project and of the fab
([Smaller vias](../../../REFERENCE.md#smaller-vias)). It came from the
comparison with KiCadRoutingTools. A test with a smaller via for all nets took `ottercast-audio-v2` from 30 to 15 open connections.

**The versions.** "Old" is commit `4670eb1`. "New" is commit `e819685`, the same version with the step, so nothing else differs.

**The runs.** A budget of 300 seconds on rented GPUs (NVIDIA A10), with [`scripts/modal_trial.py`](../../../../scripts/modal_trial.py). Both
versions of a board and order run on the same machine, one after the other. There are 90 runs in 45 jobs.

- **11 boards decide**, with three connection orders each. These are the boards of the [daily panel](../../corpus_sets/daily_panel.txt)
  that have a smaller via for at least one net: `esp32-c3-iot-sensor-board` (2 nets), `espuino-mini4l`, `gekkio-gb-bench-g1` (4 nets),
  `glasgow-revc3`, `healthypi-move-main`, `luxdmx`, `mushak-micromouse`, `open-can-keypad` (13 nets), `otter-iron`,
  `twistedfields-rp2040-base` and `twistedfields-rp2040-debugger`.
- **The other 9 boards of the panel** run with one order. The step has no smaller via there, so the stages of the router must be the same
  in both versions. Their open connections do not count: a run that the time limit ends can differ by chance.
- `ottercast-audio-v2` runs with three orders, as extra evidence only.

`cynthion` is not in the trial. Its via of 0.4572 mm is already near the 0.45 mm that costs nothing extra, so the step does nothing. The
0.41 mm via that joined its closed balls in the comparison has an extra price.

**The rule.** Keep the step only if all of these hold:

1. The total of open connections on the 11 boards falls (KiCad's count, all orders together. Where KiCad stops counting at 499, the
   count of the router).
2. No board gets worse in open connections or routing errors. A board is worse if its mean over the orders rises by more than the
   larger of two values: the spread of the old version (largest minus smallest result) and 0.5. So one more in one of three
   orders does not fail a board whose old results are all equal. If this happens on two or more boards, it does count.
3. No finished board becomes unfinished. A board is finished if it has no open connection and no routing error in all three orders. It
   becomes unfinished if it has one or the other in two or more orders. If two or more finished boards each lose one order, that
   counts too.
4. The stages are the same on the 9 other boards.

We changed points 2, 3 and 4 and the choice of runs on 2026-12-23, before the first run. On 2026-12-24 we changed the two
versions and the machine, also before the first run. The rule and the list of boards stayed the same.

## Run it on rented GPUs

OLD and NEW are the folders of the two versions, with the compiled core in `site`. Without `--go`, the first command only prints the runs and the
highest cost.

```bash
modal run scripts/modal_trial.py --old OLD --new NEW --corpus CORPUS --out OUT --orders 3 \
  --boards esp32-c3-iot-sensor-board,espuino-mini4l,gekkio-gb-bench-g1,glasgow-revc3,healthypi-move-main,luxdmx,mushak-micromouse,open-can-keypad,otter-iron,twistedfields-rp2040-base,twistedfields-rp2040-debugger,ottercast-audio-v2,anyshake-explorer:1,bm-badge-purplewizard-art-spells:1,c5vrx:1,hardware:1,hw-pdnode-600-pro:1,machdyne-blaustahl:1,pocketmage-v36-keyboard:1,sra-dev-board:1,tzarc-ghoul:1
python docs/design/trials/small_via/trial.py table OUT
```

## Run it on one machine

```bash
python docs/design/trials/small_via/trial.py run OLD NEW CORPUS OUT
python docs/design/trials/small_via/trial.py table OUT
```

## The runs of another tool

Use this only for a tool that does not write the rows of `modal_trial.py`.

1. Print the runs, one JSON object on each line, with `board`, `version` (`old` or `new`) and `order`:

   ```bash
   python docs/design/trials/small_via/trial.py list
   ```

2. Start each run with this command, where `SOURCE` is the folder of the version and `ORDER` the order. Put `SOURCE`
   on `PYTHONPATH`, and before it the folder with the compiled core:

   ```bash
   python -P SOURCE/scripts/compare_versions.py --child ORDER 0 BOARD.kicad_pcb RESULT --budget 300 --plain
   ```

3. Write one JSON object on one line for each run, into one file. It needs all of these fields:

   | Field | Content |
   |---|---|
   | `board`, `version`, `order` | As in the list |
   | `gpu` | The type of the GPU, as text. The table refuses a board with two types |
   | `code` | The exit code of the run, or a text such as `"timeout"` |
   | `report` | The content of `RESULT/report.json` as an object, or `null` if there is none. The table reads `unrouted`, `seconds`, `kicad_drc`, `joined_by_smaller_vias`, `small_vias` and `step_failures` |
   | `log` | The output of the run as text. At least the lines that start with `STAGE` |

   `wall`, the seconds of the whole run, is optional.

4. Read the file and print the table:

   ```bash
   python docs/design/trials/small_via/trial.py read RUNS.jsonl OUT
   python docs/design/trials/small_via/trial.py table OUT
   ```

`read` stops at a run that is not in the list, or that has a result already, and then adds nothing. You can repeat a run only if it gave no result.

## Result: passed

90 runs on NVIDIA A10 cards. The open connections of the 11 boards that decide fell from 225 to 207 (all orders together). No board got worse, no
finished board became unfinished, and the 9 other boards had the same stages. So the rule says: keep the step.

| Board | Open, old | Open, new | Connections joined by the step | Smaller vias |
|---|---|---|---|---|
| `glasgow-revc3` | 35, 37, 35 | 34, 37, 33 | 1, 2, 1 | 1, 4, 1 |
| `twistedfields-rp2040-base` | 18, 7, 20 | 12, 9, 9 | 2, 1, 11 | 1, 0, 4 |
| `ottercast-audio-v2` (extra) | 41, 33, 33 | 31, 30, 30 | 6, 6, 3 | 13, 10, 8 |

**Read the total with care.** The gain comes from few boards. 15 of the 18 connections are on `twistedfields-rp2040-base`, where the old results
go from 7 to 20, so part of that is chance. The other 9 boards that decide did not change.

- The smaller vias were 0.6 mm or 0.45 mm with a hole of 0.2 mm. The report found no extra price for them at the default fab.
- One run of `twistedfields-rp2040-base` has a new routing error: a track with a loose end.
