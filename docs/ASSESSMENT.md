# Project assessment

Status: design note, 2026-12-22, at the branch head (`integrate-2026-12-21`, commit `bfb30bb`). We checked each claim
of the first draft against the code, the docs and the recorded results. The Windows runs are from 2026-12-20. The GPU
benchmarks are from 2026-12-20 to 2026-12-22. The current numbers are in [Current benchmark](#current-benchmark).

For the limits that a user must know, read the [limitations](LIMITATIONS.md). For open work, read the
[known gaps](design/GAPS.md).

## Summary

Copperway is useful now for small and mid-size boards, placed by the designer or placed by Copperway. It has one router,
the GPU router. Three things still limit it most:

1. **Placement from a schematic.** From a schematic with a frame, 8 of 28 runs (seeds 0 and 1) and 7 of 28 runs
   (seeds 2 and 3) ended fully connected. The baseline of 2026-12-06 had 11 of 56.
2. **Completion on dense and large boards.** On the wider set of 135 boards, 77 are fully connected and 72 are
   routing-clean. On its small and mid-size boards, 54 of 78 are fully connected. More search time does not help the
   densest boards.
3. **Proof outside the developer's machines.** Nobody outside the project has tried the normal install. macOS has no run.
   Native Linux and AMD have one short test on one card. Most results are single runs.

Boards that gave no result were the third limit on 2026-12-20. The fixes of 2026-12-21 closed it: all 43 development
boards now give a result. This branch also closed the gaps in install on Windows, the licence, the open-connection list,
the progress text, kept copper, board import, the rules file and the legacy router.

## What changed on this branch

| Area | Change |
|---|---|
| Install on Windows | `Start-copperway.cmd` runs on native Windows. It needs no WSL, git or administrator rights, and it checks the PC before any download ([setup review](design/SETUP_REVIEW.md)) |
| Setup | PyTorch is pinned to 2.15. An unpinned 2.16.0 failed to load on Windows |
| Licence | PolyForm Shield 1.0.0 replaces GPLv3 (see [Licence](#licence)) |
| Open connections | Each one is named in `report.json`, in `copperway report` and on the web page ([reference](REFERENCE.md#open-connections)). `copperway report` now also prints the via count of a placed-board run |
| Progress | Plain words, for example `[0:45 of 2:30] Resolving conflicts: 52 of 125 connections settled, 73 still competing for space`. A terminal gets a line at least every 10 s |
| Kept copper | The GPU router keeps locked tracks and vias as fixed copper (`--keep-tracks`). All 8 boards that the router refused on 2026-12-20 now run, with no kept item changed ([benchmark of 2026-12-21](design/BENCHMARK_2026-12-21.md)) |
| Memory and stall | The pour to board edge check works in blocks, so `quiver-main` and `zynq-sdr-dongle` no longer run out of memory. The stages after the search take 694 s on the 32 common boards, against 1376 s ([memory note](design/POST_SEARCH_MEMORY_AND_ZYNQ_SOM.md)) |
| Grid pitch | The pitch stays at the Default width. The loss on `zynq-som-pinguz` is gone: 79 open connections, against 125 |
| Dense boards | The router does not search again a connection that has no way. The negotiation reaches the same state in about half the time. The open count after 300 s hardly changes ([search time](design/DENSE_BOARD_SPEED.md)) |
| Rules and guides | The GPU router reads the rules file and the guides file, couples pairs and keeps `via_necks`. On `dual_smd` it left 2 connections open after 701 s. The legacy router left 58 open after 28 min 44 s ([confirmation runs](design/CONFIRM_2026-12-21.md)) |
| Rules from copper | A board with no project rules gets its rules from its own copper (`--rules-from-copper auto`). The router writes them into the output `.kicad_pro`. On `zynq-sdr-dongle`: 412 to 228 unrouted, and routing errors 302 to 50 |
| Board import | `copperway import` and `auto` take boards of Altium, Eagle, PADS, Allegro, EasyEDA and gEDA through `kicad-cli pcb import` ([reference](REFERENCE.md)) |
| Placement | Frame parts of symbols with no footprint are kept (`eurorack-pmod` now places). Text on copper or mask is guarded. Legalisation is much faster, and refine, tidy and legalisation stop at the placement deadline. The placement share of a 300 s budget is 40 % of the time left |
| Reports | A KiCad count of 499 open connections reads "at least 499". The router count is the exact one |
| Held-out fixes | User-named copper layers, kept vias below the board minimums and dangling kept vias no longer cause the crash and the errors of `stm32-quadcopter`, `sparkfun-hstx-dvi`, `opentendo-motherboard` and `twistedfields-driver-module`. All four ran clean on the GPU |
| Removals (2026-12-22) | The legacy router and its set-up are gone, with the KiCad-derived patch. The Claude and AI integration is gone ([legacy router and rules](design/LEGACY_AND_RULES.md#update-2026-12-22-the-legacy-router-is-removed)) |
| Tests | A guard in `tests/conftest.py` stops tests from opening the browser or writing a Desktop icon. `.gitattributes` keeps LF line ends in `.sh` files on Windows |

### Verified on 2026-12-20

One Windows 11 laptop, KiCad 10.0.6, native Windows ([native Windows](platforms/NATIVE_WINDOWS.md)). The CPU with
numba was chosen automatically.

| Run | Result |
|---|---|
| `pic_programmer`, placed board | BOARD CLEAN, 125 of 125 connections, 145 s |
| `pic_programmer`, from the schematic, 41 parts to place | BOARD CLEAN, 125 of 125, about 6.5 min under load |
| `ecc83`, from the schematic | BOARD CLEAN, 20 of 20, 82 s |
| `report` and `verify --strict` | Passed on all three |
| Fresh install with `Start-copperway.cmd` into an empty folder | "copperway is ready" after 206 s, 2.0 GB on disk. Then `ecc83` routed BOARD CLEAN in 22 s |
| Full test suite on native Windows | 908 passed, 57 skipped, 0 failed. It was 43 failed at `7f7de94` |

These are three boards on one machine. They do not change the 11 of 56 baseline.

## Main gaps

### 1. Placement is the weaker half

- On the 14-board baseline, 11 of 56 runs from a schematic were fully connected on 2026-12-06. All 11 came from three
  boards. With the designer's own placement, 6 of the 14 boards were connected
  ([independent review](design/INDEPENDENT_REVIEW_2026-12-12.md)).
- On 2026-12-21 and 2026-12-22, 8 of 28 runs (seeds 0 and 1) and 7 of 28 runs (seeds 2 and 3) were fully connected.
  The budget rule and the placement fixes made the large boards give a result. Only 2 of 28 runs gave no result
  in seeds 2 and 3, both `bitaxe-ultra`. A placer crash caused them. The code fix is in, and no GPU run has
  confirmed it ([confirmation runs](design/CONFIRM_2026-12-21.md#anomalies)).
- The large boards stay far from complete: `cm4-baseboard` settled 767 of 1428 connections in seed 2. The seeds differ
  by 0 to 8 open connections.
- The three placement experiments stay off by default. The pilot was too small to rank them
  ([placement trials](design/PLACEMENT_TRIALS.md)). Two more, the feedback from the open connections and one route
  after a slow placement, were tried on the GPU test machine on 2026-12-22. They showed no value, and the code is
  removed ([trial](design/PLACEMENT_ROUTABILITY.md#trial-on-the-gpu-test-machine-2026-12-22)).
- This is a [research target](design/RESEARCH_TARGETS.md#1-placement-from-a-schematic).

### 2. Dense and large boards

- On the set of 135 boards (300 s search, one run, 2026-12-23), 77 are fully connected and 72 are routing-clean. 15 of
  the others miss only 1 to 3 connections ([benchmark on 135 boards](design/BENCHMARK_2026-12-23.md)).
- On the 43 development boards (300 s search, one run), 27 are fully connected and 22 are routing-clean. These are
  development boards, so this is not a general success rate ([benchmark](design/BENCHMARK_2026-12-21.md)).
- On the old held-out set, 12 of 25 boards are fully connected and 11 are routing-clean (10 and 7 on 2026-12-21). 2026-11-30 gave 10 clean. The checks
  have changed since. Four of the 25 boards are no longer unseen.
- More time helps some boards. `ottercast-audio-v2` went from 35 to 32 open connections with 900 s. With 3600 s,
  `cm4-baseboard` went from 23 open connections to 3, and `pocketmage` only from 39 to 38.
- A faster search does not complete these boards. The open count of `zynq-sdr-dongle` stays at 377 to 382, because 467
  connections have no way with the default rules ([search time](design/DENSE_BOARD_SPEED.md)).
- Rules from the copper help here: 228 open connections instead of 412. They cost 1.6 times the GPU memory, and
  one board shows the effect ([confirmation runs](design/CONFIRM_2026-12-21.md#rules-from-the-existing-copper)).
- The 12-layer `antmicro-sodimm-ddr5-tester` now gives a result: 499 or more open connections (none on 2026-11-30).
- This is a [research target](design/RESEARCH_TARGETS.md#2-dense-boards-that-stop-improving).

### 3. Evidence

- The corpus has run since the net class changes: 2026-12-20 and 2026-12-21. Most values are single runs. Repeats on
  `antmicro-m2-pcie-adapter` give 4, 7, 4 and 4 open connections, so one run has a spread.
- The held-out set has been scored twice, and 4 of its 25 boards were used in the net class comparison. Treat it as less unseen than before.
- The GitHub tests run on Ubuntu without KiCad or a GPU. Tests that need them skip there.
- macOS and native Linux have no full run. Native Windows has the runs above, on one machine.

### 4. Installation is still a gap

The owner disagreed with the first view of this item ("agree in part"): an average user would struggle. We agree.

Done ([setup review](design/SETUP_REVIEW.md)):

- `Start-copperway.cmd` on Windows. It needs no WSL, no git and no administrator rights.
- Checks before any download: 64-bit Windows, KiCad 10, disk space, path length and OneDrive.
- A repair step for a half-made environment and for a PyTorch that does not start.
- One clean install into an empty folder, on the developer laptop (206 s, 2.0 GB).

Not done:

- No clean-PC test by a person outside the project.
- Windows SmartScreen and antivirus warnings. The files are not signed.
- The releases are not tagged, so a user gets the newest commit of `main`.
- No full run on macOS or on native Linux.

### 5. Documents that disagree

| Topic | What some pages say | What the evidence shows |
|---|---|---|
| macOS | Not tested on a real machine | Tried on one Apple Silicon Mac, with no full end-to-end run ([macOS](platforms/MACOS.md)) |
| Default device | `cuda`, else `xpu`, else `cpu` ([install guide](INSTALL.md#gpu-support)) | An Intel GPU without Triton scans loses to a CPU with numba scans (`copperway/device.py`). Windows now picks the CPU |
| `dual_smd` example | The README said that the GPU router refuses a constraints file | Both routers read the file. The README is corrected (2026-12-21) |
| Via size | One size for the whole board (the [known gaps](design/GAPS.md) said so until 2026-12-22) | The router follows the via size of a net class ([limitations](LIMITATIONS.md)) |

Native Windows is no longer "untested". See the runs above.

## Review of the first draft

### Agree

| Claim | Evidence |
|---|---|
| No AMD GPU support | Works on Linux on one card, a Radeon RX 6700 XT, in a short test of small boards on 2026-12-22 ([AMD ROCm plan](platforms/AMD_ROCM_PLAN.md)) |
| Native Linux is not tested | Detection was simulated on WSL2 ([native Linux](platforms/NATIVE_LINUX.md)). No full run |
| Large FPGA, SoC and BGA boards are not qualified | See gap 2 |
| Installation is complex | See gap 4. Real for an average user |
| No examples for rules and guides files | One small rules file exists in `examples/`. Both file types work with the GPU router |

### Agree in part

| Claim | Correction |
|---|---|
| Limited progress reporting | Fixed in part. The text is now plain and shows the time budget. There is no estimate of the time left |
| No debugging tools for failed routes | Open connections are now named. `rule_audit`, `timing_s`, the placement checks and the pin-access probe exist |
| Limited rule support | The GPU router reads a rules file, a guides file and the rules of the existing copper. It scans `.kicad_dru` conditions for names and item types. It does not evaluate them. KiCad DRC still checks the result |
| No way to change design rules | See [Design rules](#design-rules) |
| Little integration outside KiCad | Board import is done. Round trip is not. See [Integration](#integration) |
| Results can vary between runs | Placement takes a seed. Routing has a time limit, so repeat runs differ |

### Disagree

| Claim | Why |
|---|---|
| Only basic DRC is done | KiCad DRC checks the whole board and the fab limits. `verify --strict` can add schematic parity |
| No support for multi-layer boards | The benchmark has 4-layer boards, and the [real-board example](../examples/openesc_dual_smd/README.md) has 6 layers. Size and density are the limit |
| Full automation needs Claude | Copperway has no Claude or AI step. We removed the optional one on 2026-12-21. Placement and the GPU router use rules only |
| KiCad 9 engine against KiCad 10 boards is an open risk | The engine is removed with the legacy router |
| Worker start-up cost is a problem | Only the legacy router started engine workers. It is removed |
| The build uses `setup.py` | There is no `setup.py`. The project uses `pyproject.toml` |
| Error messages give no next step | The troubleshooting table, the fab findings and `doctor` give a fix. Report specific bad messages as bugs |

### Licence

The first draft called GPLv3 an insufficiency, and we disagreed. The owner then chose a different aim: free use for
one's own boards, but no competing product or hosted service. GPLv3 cannot do that. See the
[licence review](design/LICENCE_REVIEW.md).

- PolyForm Shield 1.0.0 replaces GPLv3 on this branch ([README](../README.md#licence)). Versions published before
  stay under GPL.
- The KiCad-derived impedance code was replaced by a first-principles field solution
  ([impedance sources](design/IMPEDANCE_SOURCES.md)).
- KiCad's official plugin list is not available under this licence. The owner accepted that.
- The KiCad-derived code is removed as of 2026-12-22. It was the patch of the PCBWorld engine in
  `third_party/patches/`, which was GPL-3.0. Commit `938b28b` is the last version that has it. The
  licence itself did not change.
- The KiCad demo boards in `tests/fixtures/` are CC BY-SA 4.0. The notice is in [THIRD_PARTY](../THIRD_PARTY.md). This is not legal advice.

### Design rules

The owner asked whose rules these are, and whether an external file is possible
([legacy router and rules, part B](design/LEGACY_AND_RULES.md#part-b-design-rules)).

- The rules are mostly those of the KiCad project. Copperway adds the limits of the selected fab and a few choices of
  its own, such as wider tracks for supply nets.
- An external rules file exists now. The GPU router reads it (widths, currents, voltages, impedances, pairs, length
  groups, keep-away and `via_necks`). The output project carries the same rules, so KiCad shows them.
- A board with no project rules gets rules from its own copper. The router writes them into the output `.kicad_pro`,
  so the KiCad check agrees with the router.
- Open: `examples/` holds one small rules file, and the effect of `--rules-from-copper` is measured on one board.

### Legacy router

Removed on 2026-12-22. Commit `938b28b` is the last version that has it. See
[the removal update](design/LEGACY_AND_RULES.md#update-2026-12-22-the-legacy-router-is-removed).

- The GPU router now keeps hand-routed tracks, reads a rules file and keeps via necks. It was as good or better on all
  16 comparison boards.
- The last open point was the dual_smd board. The GPU router on CUDA left 2 connections open after 701 s. The legacy
  router left 58 open after 28 min 44 s ([confirmation runs](design/CONFIRM_2026-12-21.md)).

### Integration

The owner wants to widen it ([integration options](design/INTEGRATION_OPTIONS.md)).

1. **Input first.** Done. `copperway import` and `auto` wrap `kicad-cli pcb import`, which reads Altium, Eagle, PADS,
   Allegro, EasyEDA and gEDA boards. The wrapper copies the rules that KiCad writes and warns about missing rules. We
   have no run on a real board of each format.
2. **Round trip later.** Specctra DSN in and SES out, only if users ask.
3. **Not now.** A writer for each native format, IPC-2581 or ODB++ input, a neutral board model.

Demand is not measured.

## Current benchmark

The [benchmark of 2026-12-21](design/BENCHMARK_2026-12-21.md) measures commit `c9dc387` on the 43 development boards, on
the 25 held-out boards and on a subset of the baseline. It used a 300 s search, one run for each board and an RTX 3070
Laptop GPU. The [confirmation runs](design/CONFIRM_2026-12-21.md) of 2026-12-21 and 2026-12-22 check the later fixes on
the GPU. The earlier [benchmark of 2026-12-20](design/BENCHMARK_2026-12-20.md) compared `7f7de94` with `d386716`, the
last commit before the net class changes.

| Measure, 43 development boards | `7f7de94` (2026-12-20) | `c9dc387` (2026-12-21) |
|---|---|---|
| Fully connected | 26 | 27 |
| Connected with no routing DRC or fab faults | 20 | 22 |
| Strict pass | 5 | 5 |
| No result (locked copper, out of memory, timeout) | 11 | 0 |
| Wall time, all 43 boards | 6186 s | 6981 s |
| Time after the search, 32 common boards | 1376 s | 694 s |

| Measure, other sets | Result |
|---|---|
| Held-out, 25 boards | 24 gave a result and 1 crashed. 10 fully connected, 7 routing-clean (10 clean on 2026-11-30). The crash and the routing errors of 3 boards are fixed. The four fixed boards ran with 0 routing errors on the GPU |
| Baseline subset, seeds 0 and 1 | 8 of 28 fully connected (5 of 28 on 2026-12-06 for the same seeds). 7 of 28 gave no result |
| Baseline subset, seeds 2 and 3 | 7 of 28 fully connected. 2 of 28 gave no result. 2 of 28 passed the strict check |

- **The wall time grows because the 11 boards that gave no result now run to the end.** On the 32 common boards, the
  wall time falls from 4037 s to 3584 s.
- **Locked copper is kept.** `kept_copper.changed` is empty on all 8 formerly locked boards.
- **Most strict failures come from faults in the designers' own boards.** Thus strict pass is a weak measure of the
  router on this set.
- **The open connections of the biggest boards stay high.** `zynq-sdr-dongle` has 381 (about 228 with rules from the
  copper), `butterstick` 298 and `classic-repair-toolbox` 499 or more. The cause of the last one is the cap of KiCad's
  count, so use the router count.
- **One board got worse.** `antmicro-m2-pcie-adapter` went from 0 to 4 open connections. Three repeats give 7, 4 and 4,
  so 4 is its usual value on the current grid pitch.
- **Placement is not decided by this data.** The baseline ran for 2 seeds, then 2 more. The large boards now give a
  result, but their budget rule changed, so the numbers do not compare with 2026-12-06.

## Recommended work, in order

Done since the 2026-12-20 list (see [What changed](#what-changed-on-this-branch)): the memory use and the stall after
the search, the loss on `zynq-som-pinguz`, locked and hand-routed tracks in the GPU router, the removal of the legacy
router, the schematic baseline and the held-out run, the search time on dense boards, the board import, and the removal
of the Claude integration.

Open work that an agent can do:

1. **Placement from a schematic.** Rank the three placement experiments on enough boards, and test a routability
   estimate in the placer. The feedback and one-route experiments are removed: they showed no value in the trial of
   2026-12-22. This is [research target 1](design/RESEARCH_TARGETS.md#1-placement-from-a-schematic). Keep an
   experiment off until it wins on the held-out boards. Run the baseline again with the current budget rule. Run
   `bitaxe-ultra` again on the GPU, to confirm the placer fix.
2. **Dense boards that stop improving.** Find, from the failure data, why connections have no way (467 on
   `zynq-sdr-dongle`, 50 on `pocketmage-v36-keyboard`). This is
   [research target 2](design/RESEARCH_TARGETS.md#2-dense-boards-that-stop-improving).
3. **Separate the budget effect on `ottercast-audio-v2`.** It gave 35 open connections, then 38 with the faster search,
   then 32 with 900 s. Run 300 s and 900 s on the same commit.
4. **Run the current head on the full sets.** The 43 boards, the 25 held-out boards and the baseline have not run on
   the head, which includes the skip of no-way searches, the pair code and the rules from copper. Add repeats on the
   boards that move by a few connections.
5. **Measure `--rules-from-copper auto` on more boards.** Only `zynq-sdr-dongle` changes. Find why six boards
   do not change, and repeat the full route on `zynq-sdr-dongle` with the written project.
6. **Check the deadline inside a search of the Rust core.** `classic-repair-toolbox` overran its 300 s budget by about
   290 s in one round.
7. **Record why a connection fails** (`tried`, `last_reason`, `category` in `failures.json`). The GPU router does not
   keep them.
8. **Clean up the code that the removals left: done.** `Roles.apart`, `Roles.escape` and `Roles.notes` are gone from
   the placer (commit `4602d1d`, 2026-12-22). The module `constraints/engine.py` is now `constraints/derive_rules.py` (renamed 2026-12-22). The
   [known gaps](design/GAPS.md) are up to date as of 2026-12-22.
9. **Test the board import** on one real board of each format that `kicad-cli pcb import` reads.
10. **Check the licence terms of the pod image** that contains KiCad. The KiCad demo boards are settled (CC BY-SA 4.0). The
    owner decides what to do. This is not legal advice.

Work that needs the user or hardware. An agent cannot do these:

- **Test the install with an outside user on a clean PC.** Needs a person.
- **Tag releases.** The owner decides. The last version with the legacy router is commit `938b28b`.
- **Sign the Windows files.** Needs a code-signing certificate.
- **Do one full run on macOS and on native Linux.** Needs the machines.
- **Test AMD on large boards** if the cloud credit arrives, and on Windows. The short test on Linux is done (2026-12-22).

## Work we do not recommend now

- **AI-driven optimisation.** We removed it on 2026-12-21. Placement hints showed no clear gain in completion
  ([model review](history/MODEL_REVIEW.md)). In the legacy router, 5 of 58 Claude rounds beat the scripted result, by
  one or two connections ([known gaps](design/GAPS.md)). Do not add it again without new evidence.
- **A candidate portfolio, scripted revision rounds or a differentiable planner.** They went with the legacy router.
  Negotiated congestion does this search inside one run ([legacy router and rules](design/LEGACY_AND_RULES.md)).
- **A writer for each tool's native format.** See [Integration](#integration).
- **A signed installer or a KiCad plugin now.** Do the clean-PC test first ([setup review](design/SETUP_REVIEW.md)).
- **Tutorials for rules and guides files.** Wait until the files have more users.
