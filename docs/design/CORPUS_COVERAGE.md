# Test corpus coverage and standard sets

Design note, 22 December 2026. The project has no outside users yet. A wider and better balanced set of test boards stands in for part of what users would show. This note measures the corpus we have, proposes new standard sets, and says what a larger corpus can and cannot tell.

The data and the scripts are in [`corpus_sets/`](corpus_sets/) and [`scripts/`](../../scripts/). The full tables are in [`corpus_sets/coverage.md`](corpus_sets/coverage.md). The one row for each board is in [`corpus_sets/corpus_table.csv`](corpus_sets/corpus_table.csv). It holds facts only, no design files.

## Summary

- The corpus in WSL (`~/routed/.work/corpus`) has 282 boards, not the 122 of its README. 160 were added on 2026-12-01 from the GitHub search with weaker checks.
- We use 68 of them: 43 development boards and 25 held-out boards. They are not a fair sample of the 282. They are larger, they have more layers and they are denser (see [the 68 used boards](#the-68-used-boards)).
- 142 of the 282 boards have fewer than 200 connections. Only 40 have 700 or more. The cells that matter most to a likely user have few boards at the large end. For a 2-layer board with 700 or more connections, we have 2 independent boards.
- A search for new boards filled almost nothing. We added 5 boards that open in `kicad-cli` in the time allowed (see [what we could not fill](#new-public-boards-corpus2)). The loss was mostly time: the shared machine was slow and the work stopped for about 75 minutes.
- The new standard sets have 85 development boards, 50 held-out boards and a daily panel of 20. The held-out part has only boards that nothing in docs, tests, notes or the git log names.

## How the profile counts

`scripts/corpus_profile.py` reads each board file. It does not use the manifest for any number except the category and the licence.

- **Connections.** The count follows the router. A net with `n` pads gives `n - 1` connections. A net with an inner plane gives one connection for each pad that does not reach the plane by itself. Tracks and vias in the file are ignored, as when the router rips them. This is a static count.
- **BGA.** A part counts as a ball grid array (BGA) when at least 48 pads have grid names (such as `A1`), the pitch is 1.27 mm or less, and the part uses at least 40 nets. A small regular grid on an image sensor or a module (for example the 118-pad grids at 1.5 mm pitch with 32 to 48 nets) is not a BGA.
- **Fine pitch.** The finest pitch is the middle nearest-neighbour distance of the small pads of a part with at least 6 pads. A board counts as dense when it has a BGA or a finest pitch of 0.4 mm or less. A pitch of 0.5 mm is too common to separate boards: 195 of 282 have one.
- **Independent.** Boards of one owner on GitHub are not independent. The counts of independent boards are counts of owners. The sets also allow at most 2 boards for each repository.
- **Duplicates.** `copperbench` is an exact copy of `antmicro-jetson-orin-baseboard`. 5 more pairs are near duplicates (same repository, almost the same parts, layers and connections). One of the two is in the 68 (`awg-dho8-900-awg`).
- **Not counted as test boards.** 8 boards come from work that uses AI tools or says so (the benchmark `copperbench`, `kicad-engine`, a multi-agent design project and 3 boards of one designer that the first corpus had skipped for AI help). The sets exclude them.

## Coverage before

The cells show boards, independent owners and used boards. Only eligible boards count: they have a project file and a schematic, they are routed, they have 20 or more connections, they are not a duplicate and they are not marked above.

| connections | 2 layers | 4 layers | 6 or more layers |
|---|---|---|---|
| under 200 | 95 / 76 / 16 | 38 / 31 / 8 | 0 / 0 / 0 |
| 200 to 399 | 19 / 18 / 4 | 39 / 30 / 10 | 6 / 4 / 1 |
| 400 to 699 | 7 / 7 / 4 | 17 / 14 / 5 | 9 / 8 / 6 |
| 700 to 1000 | 2 / 2 / 0 | 8 / 7 / 3 | 3 / 3 / 1 |
| over 1000 | 0 / 0 / 0 | 6 / 6 / 1 | 11 / 11 / 5 |

The third split (BGA or fine pitch against plain) is in [`coverage.md`](corpus_sets/coverage.md). Dense boards are 90 of 282. They gather at 4 layers and at 6 or more layers with over 1000 connections.

The function table has the 14 categories of the manifest. Every category has at least 6 independent owners. The category `other` holds 62 boards, which is 22 %. Its label is a guess for the 160 boards from the search, so the function split is weak.

### Cells that matter and cells with fewer than 5 independent boards

The likely user is a hobby or small-company designer with a placed board of 2 or 4 layers. We assume 50 to 1000 connections. Thin cells with 2 or 4 layers:

| Cell | Independent boards before | After |
|---|---|---|
| 2 layers, 400 to 699, dense | 1 | 1 |
| 2 layers, 700 to 1000, plain | 1 | 1 |
| 2 layers, 700 to 1000, dense | 1 | 1 |
| 2 layers, over 1000, any | 0 | 0 |
| 4 layers, 700 to 1000, plain | 2 | 2 |
| 4 layers, over 1000, plain | 2 | 2 |
| 4 layers, over 1000, dense | 4 | 4 |
| 2 layers, 200 to 399, dense | 4 | 7 (not thin now) |

Cells of 6 or more layers are thin for most sizes. We list them in `coverage.md` but they matter less for the likely user. There is no board with 6 or more layers and under 200 connections.

## The 68 used boards

The 43 development boards are the list `s40l` of the [benchmark of 2026-12-21](BENCHMARK_2026-12-21.md). The 25 held-out boards are [`heldout.txt`](../../copperway/bench/heldout.txt). The copies are `corpus_sets/old_development_43.txt` and `old_heldout_25.txt`. We did not change them.

- **They are not representative.** 6 or more layers: 23 % of the development boards and 20 % of the held-out boards, against 13.5 % of the corpus. Over 1000 connections: 14 % and 12 %, against 9.6 %. Under 200 connections: 42 % and 28 %, against 50 %. The held-out part has 40 % of its boards at 400 to 1000 connections, against 17 % of the corpus.
- **The held-out part is not unseen.** It was scored twice, and 4 of its boards were in the net class comparison (see [the assessment](../ASSESSMENT.md)). The new held-out part does not use it.
- **Four used boards are not eligible for the new sets**: `antmicro-sodimm-ddr5-tester`, `classic-repair-toolbox` (47 MB board files, killed for memory in the past), `tanen` (under 20 connections) and `zynq-sdr-dongle` (no project file).
- **One design family** gives several boards: Antmicro 3 in the development part and 2 in the held-out part, Machdyne 3 in the held-out part.

## New public boards (corpus2)

`scripts/corpus2_collect.py` collects boards the way the first corpus was collected: public repositories, a clear open licence file, a pinned commit, the licence file kept, and fetched files only (board, project, schematics, library tables, rules file, licence files). It uses the `gh` command for the GitHub search and `curl` for the raw files. It sends only generic search terms and the names of public repositories. Nothing from the downloaded files runs: a script parses them. The files are in `~/corpus2` in WSL, outside the repository.

Method of the run:

1. `search` listed 6127 candidate repositories from topics (`kicad`, `pcb`, `open-hardware`, ...) crossed with 15 licence filters, without forks, without descriptions that name AI tools, and without repositories already in the first corpus.
2. `trees` read the file list of 551 of them, largest first. The rest were not read.
3. `batch` fetched one board at a time (project and schematic present, board file of 1 to 30 MB), read its README for AI tools, profiled it, and kept it only when it filled a cell with fewer than 6 independent owners.
4. `corpus2_check.py` opened each kept board with `kicad-cli pcb export pos`.

What we got: 9 boards fetched and kept, 2 removed (a board made by a Python script, and a simulation project with an unclear origin), 7 left. They have MIT licences. We looked at about 75 boards. Most of the others were rejected because their cell was already full. 5 of the 7 opened in `kicad-cli`. Two large boards (`huaqiu-electronics-ecad-viewer-video` and `monstercameron-omarkeyboard-omar-mainboard`) did not finish in 300 s under load. They stay in `~/corpus2` but the sets leave them out until a check passes. The result is in [`corpus2_check.json`](corpus_sets/corpus2_check.json). The 5 boards are in the sets: 3 with 2 layers and 200 to 399 connections, 1 with 4 layers and 987 connections, and 1 with 6 layers and 215 connections.

What we could not fill:

- **Time.** The work ran for 2 hours. A shared machine and a stop of about 75 minutes of WSL left about 40 minutes of useful fetching. 551 of 6127 candidate repositories were read.
- **The KiCad design rule check (DRC) did not finish.** `kicad-cli pcb drc` ran for over 3 minutes without output, even on a board with 12 connections. We did not find the cause. Load from other work and a library table that points to a missing library are two possible causes. We used `kicad-cli pcb export pos` on the board file alone to show that each board opens (about 1 minute for each board on this machine). The DRC is optional in the script (`--drc`). So we know that each board opens and has tracks (the profile counts them), but not how many items are unconnected.
- **Cells still thin**: 2 layers with 700 or more connections, 4 layers with 700 to 1000 plain, and the 6-layer cells under 400 connections. Boards in these cells are rare in public repositories. A 2-layer board with over 1000 connections may not exist in the hobby space.

To continue, run `trees` on the rest of the candidates, then run `batch` again. It skips boards it has seen. The commands are in the script header.

## New standard sets

The script `scripts/corpus_sets.py` draws the sets with seed 20261222. It never looks at routing results. The rules:

- **Pool.** An eligible board (see above) with a board file of 40 MB or less. The held-out part also needs a board that nothing names: not the 68, and not a slug in `docs/`, `tests/`, `copperway/`, `scripts/`, `examples/`, the git log of both repositories, the project notes or the names of the result folders in `.work`. 119 of the 282 boards are named somewhere. 149 eligible boards are clean.
- **Draw.** Round by round over the cells (connections by layers by dense or plain). Cells of 2 and 4 layers with up to 1000 connections get two picks in each round. A cell with no boards left is skipped.
- **Limits.** At most 2 boards for each repository. An owner is in one part only. When a board is picked, the other boards of its near-duplicate group are not eligible. So no near duplicate crosses the two parts.
- **Held-out.** Taken first from clean boards, to about 37 % of all picks.

| Set | Boards | Owners | List |
|---|---|---|---|
| Development part | 85 | 71 | [`new_development.txt`](corpus_sets/new_development.txt) |
| Held-out part | 50 | 42 | [`new_heldout.txt`](corpus_sets/new_heldout.txt) |
| Daily panel (from the development part) | 20 | 19 | [`daily_panel.txt`](corpus_sets/daily_panel.txt) |
| Weekly set (both parts) | 135 | 113 | [`weekly_set.txt`](corpus_sets/weekly_set.txt) |

The old lists stay as they are, for comparison with old results. The table `corpus_table.csv` marks each board with `used_set` (old list) and `new_set`.

The held-out part has few large boards: 3 boards at 400 to 699 connections with 2 or 6 or more layers, 4 boards at 700 to 1000, and 3 over 1000. Do not read a pass rate for those cells from it. Use the weekly set for the large cells.

### Time estimates

The time of one board comes from the 43 boards of the [benchmark of 2026-12-21](BENCHMARK_2026-12-21.md) (300 s search, one run each, RTX 3070 laptop). The mean wall time and the slowest time seen in each band:

| Connections | Mean (s) | Slowest seen (s) | Boards in the data |
|---|---|---|---|
| under 200 | 48 | 262 | 18 |
| 200 to 399 | 105 | 351 | 10 |
| 400 to 699 | 198 | 542 | 8 |
| 700 to 1000 | 331 | 331 | 1 |
| over 1000 | 526 | 797 | 6 |

| Set | Expected | If every board is as slow as the slowest seen |
|---|---|---|
| Daily panel, 20 boards | about 0.8 h | about 2.0 h |
| Development part | about 4.3 h | about 9.8 h |
| Held-out part | about 2.0 h | about 5.2 h |
| Weekly set | about 6.3 h | about 15 h |

The daily panel has no board over 1000 connections. We chose its boards so that the mean times, each multiplied by 1.6, add up to under 2 hours. The 700 to 1000 band has one measured board, so its time is a rough value. The times do not include a second run or four seeds. The RAZER machine may be faster or slower than this laptop; no run was made there.

## What a larger corpus can and cannot tell

A larger corpus can:

- Show where the router and the placer fail, by cell and by function. 50 boards give a pass rate within about 14 points at 50 %. 135 boards give about 8 points.
- Catch a change that helps some boards and hurts others. Paired runs on the same boards show a change of about 10 points.
- Show over-fitting. The held-out part is a check that no one tuned on.
- Find the faults of input handling: odd file versions, library paths, rules files, cut-outs and unusual parts.

It cannot:

- Replace a user. All the boards are finished designs that a person routed. A user brings a board that is not finished, with a placement that may be poor and rules that may be incomplete.
- Show what users want, how they use the tool or where the messages and the setup confuse them.
- Cover the population of users. The boards come from public GitHub repositories of open hardware. They favour hobby makers, keyboards, dev boards and a few groups (Antmicro, SparkFun, Machdyne). Industrial boards and boards with trade-secret parts are missing.
- Give independent samples for large boards. The cells over 700 connections have only a few owners.
- Show the effect of a change smaller than the noise of the single run and the single seed.

Treat the sets as a regression and variety check. Do not treat a pass rate as the rate that users will see.

## Reproduce

```bash
python -I scripts/corpus_profile.py ~/routed/.work/corpus profile.csv --workers 2
python3 scripts/corpus_mentions.py slugs.txt mentions.json --tree docs --tree tests --git .
python scripts/corpus_sets.py --profile profile.csv --manifest ~/routed/.work/corpus/manifest.json \
    --corpus-names corpus --mentions mentions.json --out docs/design/corpus_sets
```

Run `corpus_profile.py` with a Python that has numpy, matplotlib and torch (the `copperway` environment). It sets `-I`, so it ignores the current folder. See the headers of the scripts for the options.
