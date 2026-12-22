# Paired placement and routing benchmarks

Design note, 13 December 2026. Use the same KiCad installation, device, fabricator profile and time limits for both arms. Work from a frozen source tree. Use one writer per results directory.

## Stage the inputs

The [paired generator](../../pcbroute/bench/paired.py) reconstructs the 14 development cases in the [M9 report](../history/M9_REPORT.md) from the local corpus manifest. It copies the projects into a new directory and writes `frames.json` and `paired.yaml`. It does not require sending boards to an agent. The original historical run manifest was unavailable. These are new trials with an explicit JLCPCB profile.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m pcbroute.bench.paired .work/corpus .work/stage-v5 --budget 300s --timeout 600
python -m pcbroute.bench.suite .work/stage-v5/paired.yaml .work/trial-v5 --dry-run
python -m pcbroute.bench.suite .work/stage-v5/paired.yaml .work/trial-v5 \
    --cases machdyne-werkzeug --variants replay fixed capacity align power --seeds 0
```

Omit the filters on the last command to run the full suite. Four seeds (see [Seeds](#seeds)) on six placement arms plus one designer replay give 25 runs per board. For a short pilot add `--boards machdyne-werkzeug` to the generator. For a blind comparison, select new slugs before tuning and pass them with `--holdout`. The generator rejects overlap with the current development cases and historical holdout list. The operator must also exclude boards used in other tuning. Summaries compare holdout and development results separately.

| Arm | Placement |
|---|---|
| replay | Keep every original part. Remove the old routes and use the same writer and zone policy as the other frames. Seed 0 only. |
| fixed | Keep mechanical anchors and U/IC parts. Replace the rest using the normal placer. |
| hint | Let the placer rearrange the replay frame with `--hint`. No outline growth requested. |
| capacity | Fixed frame with `PCBROUTE_PLACE_CAPACITY=1` |
| align | Fixed frame with `PCBROUTE_PLACE_ALIGN=1` |
| power | Fixed frame with `PCBROUTE_PLACE_POWER_ANCHORS=1` |
| noregions | Fixed frame with `PCBROUTE_PLACE_REGIONS=0`: the placer ignores that cut-outs divide the board (see the [routability note](PLACEMENT_ROUTABILITY.md#on-by-default-2026-12-22)) |

Each trial sets the other experiment switches to zero. The board regions are not an experiment any more: `fixed` and all other arms set `PCBROUTE_PLACE_REGIONS=1`, and only `noregions` sets 0. In a stage folder made before this change, `fixed` has the value 0 and the arm `regions` has 1. Do not pool the two. Check that the tested revision implements the selected switches. The board used for footprint lookup comes from the staged project. Inspect the pinned references and keep-outs before interpreting a failure. The pinning rule approximates the user's mechanical intent.

## Standard sets (2026-12-22)

The [corpus coverage note](CORPUS_COVERAGE.md) proposes new standard sets. The lists are in [`corpus_sets/`](corpus_sets/). Use them as follows.

- **Old lists.** `old_development_43.txt` and `old_heldout_25.txt` are the lists of the benchmarks of 2026-12-20 and 2026-12-21. Keep them for comparison with old results. The old held-out boards have been scored twice and are no longer unseen.
- **New development part** (`new_development.txt`, 85 boards). Tune and compare on these boards.
- **New held-out part** (`new_heldout.txt`, 50 boards). No one has tuned on these boards: nothing in `docs/`, `tests/`, the code, the notes or the git log names them. Score them once for each milestone. Do not read their results before you fix a change. If a board is used to tune, move it to the development part and write down the date.
- **Daily panel** (`daily_panel.txt`, 20 boards from the development part). About 0.8 hours on the RTX 3070 laptop with a 300 s search, one run each. Run it on each change.
- **Weekly set** (`weekly_set.txt`, both parts, 135 boards). About 6.3 hours expected and up to 15 hours. Run it each week and before a release.

`corpus_table.csv` shows the corpus of each board. Boards of `corpus` are in `.work/corpus`. Boards of `corpus2` are in `~/corpus2/boards` in WSL, outside the repository, with the same layout and a `manifest.json` of the same format. Stage each corpus on its own:

```bash
python -m pcbroute.bench.corpus .work/corpus .work/stage-a SLUG [SLUG ...] --budget 5m
python -m pcbroute.bench.corpus ~/corpus2/boards .work/stage-b SLUG [SLUG ...] --budget 5m
```

Report the result of each part and each cell apart. Count boards and owners, not runs: boards of one owner are not independent. The draw is by cell and by seed 20261222; it never used a routing result. Regenerate the lists with `scripts/corpus_sets.py` only when the corpus changes, and keep the old lists.

## Before a push that changes routes

One run of each version is not evidence. A run repeats closely, so three equal repeats look certain. But any small change
of the router moves the result of a dense board, by chance, up or down. [How much the result of a dense board
varies](ROUTER_VARIATION.md) has the numbers.

1. Run the tests. `tests/test_compare_versions.py` has stored stages of two small boards. If it fails, the routes changed.
   If it passes, the change can still act on boards with other rules, so do step 2 for each change of the router.
2. Unpack both versions, with the compiled core in `site`, and compare the stages. It takes about one minute for each
   run. Use these boards: `zynq-som-pinguz` (fine clearance, voltages in the net names, pairs),
   `cm4-baseboard` (many pairs, required widths), `pocketmage-v36-keyboard` (drawn copper) and `ottercast-audio-v2` (ball grid
   array).

   ```bash
   mkdir old new
   git archive main | tar x -C old
   git archive HEAD | tar x -C new
   cp -r CORE_FOLDER old/site
   cp -r CORE_FOLDER new/site
   python scripts/compare_versions.py stages --out runs/stages old new zynq-som-pinguz/Zynq_SoM.kicad_pcb
   ```

   `CORE_FOLDER` is the folder that holds `pcbroute_core`. The output names the first stage that differs, and the nets whose
   clearance or width changed. A change that must not act on a board gives "the same stages".
3. Where a stage differs, compare the spreads: five orders of the connections for each version, on a machine with no
   other work. It takes about one hour for each board.

   ```bash
   python scripts/compare_versions.py spread --out runs/spread old new zynq-som-pinguz/Zynq_SoM.kicad_pcb --budget 300 --seeds 5
   ```

4. Report the mean, the spread and the chance value for each board. Do not report the best run. "No proof of a difference" does
   not mean that the versions are equal: a small difference needs more seeds.

To find the cause of a difference, give one version router options, or a third folder with one part switched off, and compare the
stages again.

## Before a push that changes routes

One run of each version is not evidence. A run repeats closely, so three equal repeats look certain. But any small change
of the router moves the result of a dense board, by chance, up or down. [How much the result of a dense board
varies](ROUTER_VARIATION.md) has the numbers.

1. Run the tests. `tests/test_compare_versions.py` has stored stages of two small boards. If it fails, the routes changed.
   If it passes, the change can still act on boards with other rules, so do step 2 for each change of the router.
2. Unpack both versions, with the compiled core in `site`, and compare the stages. It takes about one minute for each
   run. Use these boards: `zynq-som-pinguz` (fine clearance, voltages in the net names, pairs),
   `cm4-baseboard` (many pairs, required widths), `pocketmage-v36-keyboard` (drawn copper) and `ottercast-audio-v2` (ball grid
   array).

   ```bash
   mkdir old new
   git archive main | tar x -C old
   git archive HEAD | tar x -C new
   cp -r CORE_FOLDER old/site
   cp -r CORE_FOLDER new/site
   python scripts/compare_versions.py stages --out runs/stages old new zynq-som-pinguz/Zynq_SoM.kicad_pcb
   ```

   `CORE_FOLDER` is the folder that holds `pcbroute_core`. The output names the first stage that differs, and the nets whose
   clearance or width changed. A change that must not act on a board gives "the same stages".
3. Where a stage differs, compare the spreads: five orders of the connections for each version, on a machine with no
   other work. It takes about one hour for each board.

   ```bash
   python scripts/compare_versions.py spread --out runs/spread old new zynq-som-pinguz/Zynq_SoM.kicad_pcb --budget 300 --seeds 5
   ```

4. Report the mean, the spread and the chance value for each board. Do not report the best run. "No proof of a difference" does
   not mean that the versions are equal: a small difference needs more seeds.

To find the cause of a difference, give one version router options, or a third folder with one part switched off, and compare the
stages again.

## Seeds

The default seeds are 0, 4, 8 and 12. The placer tries seeds s, s+1, s+2 and s+3 and keeps the best result. Two benchmark seeds that differ by less than 4 share candidates, so they are not independent samples. With seeds 0 and 1, the candidates 1, 2 and 3 are the same. The wide spacing gives four disjoint sets of candidates.

Results that used the old seeds 0 to 3 are not independent samples. Seed 1 shares three of four candidates with seed 0, and so on. Such a set has fewer independent samples than its seed count shows. Its paired differences and pass counts are less certain than they look. Do not pool old and new results as if they had the same sample size. The old benchmark notes are not rewritten.

The retry loop of `pcbroute auto` also adds the attempt number to the seed. A run with more than one attempt can therefore reach into the candidates of a neighbouring seed. Check the attempt count in the report before you treat two seeds as separate.

## Score and resume

- `results.jsonl` retains every completed run, including missing reports, process failures and timeouts. `summary.md` shows the current selection only. A dry run does not create results. Run the same selection to resume. Use a new directory to repeat a failure.
- Each fresh attempt uses a separate output directory. Its `manifest.json` captures the selected case and seed, effective arguments, source revision and source hash, input and companion file hashes, machine, KiCad version and a hash of relevant environment flags. The key includes the auto budget and timeout. Declare additional dependencies under the case's `files` list. External library installations, device drivers and other binaries are not fully fingerprinted. Freeze those separately.
- `clean` counts successful routing with no reported fab failure. The historical field can be true without full check coverage. Use `strict` as the primary endpoint. The runner checks the selected output with `verify --strict` and the same fab. Use top-level `parity: true` to include schematic parity for schematic inputs. With `strict: false` the independent check is skipped.
- Inspect `first` and the selected result separately. First counts represent the first internal attempt, including failed placement. Strict verification applies to the selected board. Failed or missing outputs remain in pass-rate denominators. Missing counts do not become zero in the unrouted mean. `seconds` includes auto startup and all retries. The independent verification time is separate. The auto budget is approximate. The external timeout kills the CLI process if exceeded.
- Pair against fixed by split, case and seed. A positive length or via change means the trial used more. Compare only mutually strict-passing routes for these metrics. Report seed pairs and distinct board counts separately. Inspect setup failures, inherited board defects and changes in device before drawing conclusions. Do not select the best seed without accounting for all runs.

## Smoke evidence

On the development machine, the PCBench case `0003_kitspace_grove_adaptor` routed from the unrouted KiCad board with pcbroute XPU and from the matching DSN with the existing FreeRouting runner (`pcbroute/bench/freerouting_runner.py`, removed on 2026-12-22, see commit `938b28b`) using FreeRouting 2.1.0 and ten passes. Both had a 60-second router allowance and passed KiCad, optional engine and JLCPCB checks. The same engine measured 15.974 mm and 16.828 mm respectively, with zero vias each. This single case checks interoperability. The timed portions differ, so the results do not establish a speed advantage.

A 90-second designer replay pilot on `machdyne-werkzeug` left seven unconnected items on both internal attempts. KiCad reported zero error-severity violations. The JLCPCB check flagged nine plated pad rings, worst 0.15 mm against 0.18 mm. The CLI took 118.49 seconds plus 26.11 seconds for independent verification during concurrent work. Treat this as evidence of failure handling. The historical run used different conditions.

## Bounded local routing trial

```bash
python -m pcbroute.bench.trial_move placed/board.kicad_pcb --ref R1 --dx 0.25 --dy 0 --budget 10
```

Use an unrouted placement without tracks or vias. Supply the original `--frame FILE` for a frame-based placement.
Nominate only a designer-approved movable part. The probe supports standard two-pad SMD resistors and
capacitors. Explicit approval still matters because a board file alone cannot reveal every mechanical
restriction or electrical role. In particular, a shorter route may move a capacitor away from its supply pin.

The trial translates one part by at most 1 mm. It rejects frame pins, locks, groups, recorded edge or corner
roles, and failed courtyard, edge and keep-out checks. It conservatively includes the opposite side in the
spacing test. Both temporary projects must pass preflight KiCad DRC with no errors. Open connections are
expected before routing. Each copy receives the same search allowance, from 1 to 60 seconds, with
separate verification time. Compare the returned JSON for unconnected items, errors, fab status, strict
result, vias and length. Do not rank incomplete routes by length. No change is applied or published.

The TS4231 breakout pilot used the replay placement without existing copper. C1 moved 0.25 mm along
positive X. Both XPU runs used a 10-second search allowance, connected all nets, had zero KiCad errors
and used two vias. The baseline used 40.6 mm of track and the trial used 41.2 mm. Both failed the JLCPCB
check, so neither passed strict verification. The trial gives no reason to adopt the move.
