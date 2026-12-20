# Project assessment

Status: design note, 2026-12-20, at commit `223a23a`. We checked each claim of the first draft against the code, the
current docs and the recorded results. We ran no new routing trials.

For the limits that a user must know, read the [limitations](LIMITATIONS.md). For open work, read the
[known gaps](design/GAPS.md).

## Summary

pcbroute is useful now for small and mid-size boards that the designer has already placed. Three things limit it most:

1. **Placement from a schematic.** 11 of 56 baseline runs came out fully connected.
2. **Completion and speed on dense boards.** Some boards do not finish in an hour.
3. **Evidence.** The recorded success rates are from before the latest router changes.

The first draft put most weight on platforms, error messages and missing features. Some of those points are correct,
but they are not the main risk. The draft did not mention placement quality.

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

### 3. Current evidence

- Net class widths, via sizes and pair gaps changed on 2026-12-14 and 2026-12-15. We found no corpus run after that.
- The GitHub tests run on Ubuntu without KiCad, the engine or a GPU. Tests that need them skip there.

### 4. The report does not name the open connections

- A run with the default GPU router reports how many connections are open, but not which ones. `pcbroute report` can
  list them only for the legacy router.
- The [reference](REFERENCE.md#output-files) says that `out/best/` contains `drc_detail.json`. No code writes this file.
- The user must run KiCad's design rule check (DRC) to find the open connections.

### 5. Documents that disagree

| Topic | What some pages say | What the evidence shows |
|---|---|---|
| Native Windows | Not tested on a real machine | Two local runs of `pic_programmer` on 2026-12-09 used native Windows paths. The CPU run was clean in 72.5 s. The Intel GPU run stopped at its 600 s budget with 34 open connections. Both started from a placed board |
| macOS | Not tested on a real machine | Tried on one Apple Silicon Mac, with no full end-to-end run ([macOS](platforms/MACOS.md)) |
| Default device | `cuda`, else `xpu`, else `cpu` ([install guide](INSTALL.md#gpu-support)) | An Intel GPU without Triton scans loses to a CPU with numba scans (`pcbroute/device.py`) |
| Via size | One size for the whole board ([known gaps](design/GAPS.md)) | The router follows the via size of a net class ([limitations](LIMITATIONS.md)) |

## Review of the first draft

### Agree

| Claim | Evidence |
|---|---|
| No AMD GPU support | There is a plan only. Nothing was run on AMD ([AMD ROCm plan](platforms/AMD_ROCM_PLAN.md)) |
| Native Linux is not tested | Detection was simulated on WSL2 ([native Linux](platforms/NATIVE_LINUX.md)). The GitHub tests on Ubuntu do not cover a real install with KiCad |
| Large FPGA, SoC and BGA boards are not qualified | See gap 2 |
| No examples for rules and guides files | There is one small rules file in `examples/` and no guides example. Both files apply only to the legacy router, so the priority is low |

### Agree in part

| Claim | Correction |
|---|---|
| Limited progress reporting | The router prints each negotiation round, with routed, conflicting and failed counts. The web page shows the phase, the elapsed time and a live log. There is no estimate of the time left |
| No debugging tools for failed routes | `rule_audit`, `timing_s`, the placement checks and the pin-access probe exist. Gap 4 is the real problem |
| Limited rule support | The router only scans the conditions in `.kicad_dru` for names and item types. It does not evaluate them. KiCad DRC still checks the result |
| Results can vary between runs | The cause is not random plan generation. Placement takes a seed. Routing has a time limit, and repeat runs on the same placement differ |
| Installation is complex | The default install needs no engine build. The one-hour engine build is optional ([install guide](INSTALL.md)) |
| Little integration outside KiCad | Correct, but this is the scope of the product and not a defect |

### Disagree

| Claim | Why |
|---|---|
| Only basic DRC is done | KiCad DRC checks the whole board. Fab limits are checked too. `verify --strict` can add schematic parity |
| No support for multi-layer boards | The benchmark boards include 4-layer boards, and the [real-board example](../examples/openesc_dual_smd/README.md) has 6 layers. Size and density are the limit |
| No way to change design rules | The router reads net classes, board minimums and some custom rules from the KiCad project. `--fab` selects the fab limits |
| Full automation needs Claude | Claude is off by default. Placement and the GPU router work without it |
| The behavior without Claude is unclear | pcbroute skips the Claude step, records the reason and uses rules ([reference](REFERENCE.md#troubleshooting)) |
| KiCad 9 engine against KiCad 10 boards is an open risk | The default router does not use the engine. The legacy router converts the board and puts the tracks back into the original file |
| Worker start-up cost is a problem | Only the legacy router starts engine workers |
| The build uses `setup.py` | There is no `setup.py`. The project uses `pyproject.toml` |
| GPLv3 is an insufficiency | It is the chosen licence. It sets conditions on redistribution, not on use |
| Error messages give no next step | The troubleshooting table, the fab findings and the `doctor` command give a fix. Report specific bad messages as bugs |

## Recommended work, in order

1. **Name the open connections.** Put the net, pads and position of each one in `report.json` and in
   `pcbroute report`. Correct the `drc_detail.json` entry in the reference. This change is small and helps each
   incomplete run.
2. **Correct the documents in gap 5.**
3. **Measure the current commit.** Run a fixed set of boards with the [benchmark protocol](design/BENCHMARK_PROTOCOL.md).
   Keep an unseen set apart. Report strict passes, not only connected boards.
4. **Improve placement against that baseline.** Keep an experiment off until it wins on unseen boards.
5. **Reduce time and memory on dense boards.**
6. **Do one full run on each untested platform.** Start from a schematic with a frame, and record the result.
7. **Run the AMD smoke test** when a machine is available. Do not write a separate AMD backend before that.

## Work we do not recommend now

- **More AI-driven optimisation.** Placement hints showed no clear gain in completion
  ([model review](history/MODEL_REVIEW.md)). In the legacy router, 5 of 58 Claude rounds beat the scripted result, by
  one or two connections ([known gaps](design/GAPS.md)).
- **An extension API, or support for other PCB tools.** Neither improves completion on the boards that pcbroute is for.
- **Tutorials for rules and guides files.** The default router does not accept these files.
