# Project assessment

Status: design note, 2026-12-20, at the branch head (`integrate-2026-12-20`). We checked each claim of the first draft
against the code, the docs and the recorded results. The Windows runs below are from the same day. A benchmark of the
current commit is in [Current benchmark](#current-benchmark).

For the limits that a user must know, read the [limitations](LIMITATIONS.md). For open work, read the
[known gaps](design/GAPS.md).

## Summary

pcbroute is useful now for small and mid-size boards that the designer has already placed. Three things still limit it
most:

1. **Placement from a schematic.** 11 of 56 baseline runs came out fully connected.
2. **Completion and speed on dense and large boards.** Some boards do not finish in an hour.
3. **Boards that give no result.** On the current benchmark, 11 of 43 boards stop before a result: locked copper, memory or a stall.

This branch closed several smaller gaps: install on Windows, the licence, the open-connection list and the progress
text. It also made installation a real gap again, because nobody outside the project has tried it.

## What changed on this branch

| Area | Change |
|---|---|
| Install on Windows | `Start-pcbroute.cmd` runs on native Windows. It needs no WSL, git or administrator rights, and it checks the PC before any download ([setup review](design/SETUP_REVIEW.md)) |
| Setup | PyTorch is pinned to 2.15. An unpinned 2.16.0 failed to load on Windows |
| Licence | PolyForm Shield 1.0.0 replaces GPLv3 (see [Licence](#licence)) |
| Open connections | Each one is named in `report.json`, in `pcbroute report` and on the web page ([reference](REFERENCE.md#open-connections)). `pcbroute report` now also prints the via count of a placed-board run |
| Progress | Plain words, for example `[0:45 of 2:30] Resolving conflicts: 52 of 125 connections settled, 73 still competing for space`. A terminal gets a line at least every 10 s |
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
| Fresh install with `Start-pcbroute.cmd` into an empty folder | "pcbroute is ready" after 206 s, 2.0 GB on disk. Then `ecc83` routed BOARD CLEAN in 22 s |
| Full test suite on native Windows | 908 passed, 57 skipped, 0 failed. It was 43 failed at `7f7de94` |

These are three boards on one machine. They do not change the 11 of 56 baseline.

## Main gaps

### 1. Placement is the weaker half

- On the 14-board baseline of 2026-12-05, 11 of 56 runs from a schematic were fully connected. All 11 came from three
  boards. With the designer's own placement, 6 of the 14 boards were connected
  ([independent review](design/INDEPENDENT_REVIEW_2026-12-12.md)).
- The three placement experiments stay off by default. The pilot was too small to rank them
  ([placement trials](design/PLACEMENT_TRIALS.md)).

### 2. Dense and large boards

- In the 43-board check of 2026-12-03, 32 boards were fully connected with a 300-second budget. These are development
  boards, so this is not a general success rate ([M10 report](history/M10_REPORT.md)).
- In the earlier held-out set, 10 of 25 boards were fully routed and clean.
- More time helps, but not always. With 3600 seconds, `cm4-baseboard` went from 23 open connections to 3, and
  `pocketmage` only from 39 to 38.
- Two very large boards (10 and 12 layers) gave no result. The probable cause is memory.

### 3. Evidence

- Net class widths, via sizes and pair gaps changed on 2026-12-14 and 2026-12-15. We found no corpus run after that.
- The GitHub tests run on Ubuntu without KiCad or a GPU. Tests that need them skip there.
- macOS and native Linux have no full run. Native Windows has the runs above, on one machine.

### 4. Installation is still a gap

The owner disagreed with the first view of this item ("agree in part"): an average user would struggle. We agree.

Done ([setup review](design/SETUP_REVIEW.md)):

- `Start-pcbroute.cmd` on Windows. It needs no WSL, no git and no administrator rights.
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
| Default device | `cuda`, else `xpu`, else `cpu` ([install guide](INSTALL.md#gpu-support)) | An Intel GPU without Triton scans loses to a CPU with numba scans (`pcbroute/device.py`). Windows now picks the CPU |
| Via size | One size for the whole board ([known gaps](design/GAPS.md)) | The router follows the via size of a net class ([limitations](LIMITATIONS.md)) |

Native Windows is no longer "untested". See the runs above.

## Review of the first draft

### Agree

| Claim | Evidence |
|---|---|
| No AMD GPU support | There is a plan only. Nothing was run on AMD ([AMD ROCm plan](platforms/AMD_ROCM_PLAN.md)) |
| Native Linux is not tested | Detection was simulated on WSL2 ([native Linux](platforms/NATIVE_LINUX.md)). No full run |
| Large FPGA, SoC and BGA boards are not qualified | See gap 2 |
| Installation is complex | See gap 4. Real for an average user |
| No examples for rules and guides files | One small rules file exists in `examples/`. Both file types work with the GPU router |

### Agree in part

| Claim | Correction |
|---|---|
| Limited progress reporting | Fixed in part. The text is now plain and shows the time budget. There is no estimate of the time left |
| No debugging tools for failed routes | Open connections are now named. `rule_audit`, `timing_s`, the placement checks and the pin-access probe exist |
| Limited rule support | The router scans `.kicad_dru` conditions for names and item types. It does not evaluate them. KiCad DRC still checks the result |
| No way to change design rules | See [Design rules](#design-rules) |
| Little integration outside KiCad | The owner wants to widen it. See [Integration](#integration) |
| Results can vary between runs | Placement takes a seed. Routing has a time limit, so repeat runs differ |

### Disagree

| Claim | Why |
|---|---|
| Only basic DRC is done | KiCad DRC checks the whole board and the fab limits. `verify --strict` can add schematic parity |
| No support for multi-layer boards | The benchmark has 4-layer boards, and the [real-board example](../examples/openesc_dual_smd/README.md) has 6 layers. Size and density are the limit |
| Full automation needs Claude | pcbroute has no Claude or AI step. Placement and the GPU router use rules only |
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
  `third_party/patches/`, which was GPL-3.0. The git tag `legacy-router-final` marks the last version that has it. The
  licence itself did not change.
- Not done: check the KiCad demo boards in `tests/fixtures/` (see the licence review). This is not legal advice.

### Design rules

The owner asked whose rules these are, and whether an external file is possible
([legacy router and rules, part B](design/LEGACY_AND_RULES.md#part-b-design-rules)).

- The rules are mostly those of the KiCad project. pcbroute adds the limits of the selected fab and a few choices of
  its own, such as wider tracks for supply nets.
- An external rules file is worth having. It must write its result into the output project, so that KiCad shows the
  same rules. The smallest first step is a track width for each net.

### Legacy router

Removed on 2026-12-22. The git tag `legacy-router-final` marks the last version that has it. See
[the removal update](design/LEGACY_AND_RULES.md#update-2026-12-22-the-legacy-router-is-removed).

- The GPU router now keeps hand-routed tracks, reads a rules file and keeps via necks. It was as good or better on all
  16 comparison boards.
- The last open point was the dual_smd board. The GPU router on CUDA left 2 connections open after 701 s. The legacy
  router left 58 open after 28 min 44 s ([confirmation runs](design/CONFIRM_2026-12-21.md)).

### Integration

The owner wants to widen it ([integration options](design/INTEGRATION_OPTIONS.md)).

1. **Input first.** Wrap `kicad-cli pcb import`, which reads Altium, Eagle, PADS, Allegro, EasyEDA and gEDA boards. The
   wrapper must carry the design rules, which KiCad drops.
2. **Round trip later.** Specctra DSN in and SES out, only if users ask.
3. **Not now.** A writer for each native format, IPC-2581 or ODB++ input, a neutral board model.

Demand is not measured.

## Current benchmark

The [benchmark of 2026-12-20](design/BENCHMARK_2026-12-20.md) compares the current commit `7f7de94` with `d386716`,
the last commit before the net class changes. It used 43 development boards, a 300 s search, one run for each board and
an RTX 3070 Laptop GPU.

| Measure | `d386716` | `7f7de94` |
|---|---|---|
| Fully connected | 26 | 26 |
| Connected with no routing DRC or fab faults | 21 | 20 |
| Strict pass | 5 | 5 |
| No result (locked copper, out of memory, timeout) | 12 | 11 |
| Wall time, all 43 boards | 6397 s | 6186 s |

- **The net class changes cost no connected boards, but they change three boards.** Three repeat runs confirm each
  change. `zynq-som-pinguz` gets worse (about 89 to 125 open connections) and `buspirate5-rev10` gets worse (0 to 1).
  `antmicro-m2-pcie-adapter` gets better (about 8 to 0).
- **Most strict failures come from faults in the designers' own boards.** Thus strict pass is a weak measure of the
  router on this set.
- **The largest losses are not in the search.** 8 boards stop because their copper is locked. 2 boards run out of
  memory, and 1 board stalls after the search.
- **The data gives no basis for a placement decision.** The schematic baseline and the unseen set did not run.

## Recommended work, in order

1. **Fix the memory use and the stall after the search, and find the cause of the `zynq-som` loss.** 3 of the 43
   benchmark boards give no result because of memory or time after the search.
2. **Let the GPU router keep locked and hand-routed tracks** as fixed copper, then remove the legacy router. Done: the
   router keeps tracks (`--keep-tracks`), and the legacy router is removed (2026-12-22).
3. **Run the schematic baseline and the unseen set** with the [benchmark protocol](design/BENCHMARK_PROTOCOL.md). Then
   improve placement against that baseline. Keep an experiment off until it wins on unseen boards.
   This and the dense boards that stop improving are [research targets](design/RESEARCH_TARGETS.md).
4. **Reduce time on dense boards.**
5. **Test the install with an outside user on a clean PC.** Tag releases. Consider signing the Windows files.
6. **Start the board import** through `kicad-cli pcb import`, with the design rules carried over.
7. **Do one full run on macOS and on native Linux.**
8. **Run the AMD smoke test** when a machine is available. Do not write a separate AMD backend before that.

## Work we do not recommend now

- **AI-driven optimisation.** We removed it on 2026-12-21. Placement hints showed no clear gain in completion
  ([model review](history/MODEL_REVIEW.md)). In the legacy router, 5 of 58 Claude rounds beat the scripted result, by
  one or two connections ([known gaps](design/GAPS.md)). Do not add it again without new evidence.
- **A writer for each tool's native format.** See [Integration](#integration).
- **A signed installer or a KiCad plugin now.** Do the clean-PC test first ([setup review](design/SETUP_REVIEW.md)).
- **Tutorials for rules and guides files.** Wait until the files have more users.
