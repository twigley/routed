# Routing CLI fix plan

Status: design note, 2026-12-12. All four sections are implemented in the working tree.

## Validation record

- The KiCad 10 ECC83 board routed on Intel XPU with no missing connections or DRC errors. `auto --json` returned 0.
- The ECC83 schematic failed the first fab check. KiCad used the input project's 0.01 mm edge clearance to fill the pour.
  After the fix, the input remained at 0.01 mm and the output used the JLCPCB minimum of 0.2 mm.
  With a 150-second budget, KiCad 10.0.6 found no DRC errors or missing connections. The fab check passed and the command returned 0.
- KiCad 10.0.6 two-input test on Intel XPU: route an ECC83 copy with both companion files.
  Repeat with a fresh copy and confirm that the summary names the new input.
  Then reuse the same destination for a board without those files. The command refused the conflict.
  The previous board, rules and reports were byte-for-byte unchanged.
- The interruption tests stop publication before and after the Linux directory exchange.
  The board, rules and summary stay together in both cases.
- WSL on a Windows drive rejected directory exchange with `EINVAL`. PowerShell could not read the old report link.
  With the fallback, two KiCad 10.0.6 routes into one C: folder returned 0. PowerShell read the second input name
  and confirmed the regular report matched `best/summary.json`. A conflicting third input left all output files unchanged.
  Separate C: checks restored the prior result after an interrupted rename and a simulated locked report.
- The first isolated run missed the local KiCad 9 engine. With `COPPERWAY_ENGINE_DIR` set to the existing build,
  all 31 tests in the six engine-related modules passed, including the 15 skipped earlier.
- All 19 CUDA tests passed on an NVIDIA GeForce RTX 3070 Laptop GPU with CUDA 13.2, Triton and the Rust core.

## Original scope

Start with two risks. A script can accept a board that fails the fab checks.
KiCad can also read rules from a previous run when the output folder is reused.

The review reproduced the exit code, short budget, empty report and JSON problems with simulated routing.
It found the file reuse risk and the 60-second routing minimum by reading the code.
Write a failing test for each case before changing the code.

## 1. Make the fab result count for every auto run

In [cli.py](../../copperway/cli.py), use one success check for board and schematic runs.
Keep the routing result separate from the fab result. Use the same check for the final exit code and for stopping retries.

| Result of a completed `auto` run | Exit code |
|---|---|
| Routing passes and the selected fab checks pass or are disabled | 0 |
| Routing passes but the fab reports a violation | 2 |
| Connections are missing, routing fails DRC or no board was placed | 2 |

Keep `board_clean` separate. An existing board error can leave `router_clean` true.
Keep that error visible in the report. Preserve the existing `verify` exit codes and document how they differ from `auto`.

- Prefer a passing attempt over a smaller board that fails the fab checks.
  Keep the existing ranking among attempts with the same outcome.
- Test both routers and both input types in `tests/test_cli.py`. Include `--fab none` and a violation from the input design.
- Check that the selected board, JSON, exit code and UI headline agree. A failed fab check must show `NOT READY TO ORDER`.

## 2. Keep rules from previous runs out of the result

Check [route.py](../../copperway/router/route.py) before the first KiCad design rule check (DRC).
Also check how `_auto_schematic` copies the best attempt. Both paths can merge files into existing folders.

1. Reproduce the risk with two inputs named `board.kicad_pcb` in separate folders.
   Give only the first input a `.kicad_pro` and a `.kicad_dru`.
2. Run each attempt in a fresh folder. Copy only the current input's companion files before DRC.
3. Publish the selected files together. If the destination contains conflicting files that cannot be safely replaced,
   stop before writing and tell the user to choose a fresh folder. Never delete unrelated files.
4. Test each companion file separately and together. Inspect the files present when DRC starts and in the final `best/` folder.
   Check that both inputs and unrelated output files remain unchanged.

## 3. Handle short budgets and missing results

Fix the two budget problems together in `_auto_schematic` and `_route_gpu`.
The first skips placement with 60 seconds or less. The second raises a smaller routing allowance to 60 seconds.

1. Create the output folder before the attempt loop. Set a deadline with a monotonic clock.
2. Allow a first placement while time remains. Recalculate the remaining time after placement and before each retry.
   Pass at most the remaining allowance to the router. Keep fractional seconds.
3. If time runs out, keep the best completed attempt. If none finished, write `best: null` and a reason.
   Distinguish an expired budget from parts that did not fit. Never claim an unchecked board passed DRC.
4. In `_cmd_report`, handle a null best attempt before reading its fields.
   Show the reason when available. Support older reports without a reason and board reports without a `best` key.
   Update the [UI summary](../../copperway/ui/__main__.py) to make the same distinction.

Use a fake clock in the tests. Cover 10, 60 and 90 seconds, a new output folder,
expiry during placement, all attempts unplaced and expiry after one completed route.
Check that `auto` exits with 2 when there is no result and that `report` reads the file without a traceback.
Measure setup and final DRC separately. Document any work that can finish after the deadline.

## 4. Make JSON output usable by scripts

When `auto --json` runs, send placement messages, router progress and warnings to stderr.
Write one final JSON object to stdout. Include output from the GPU router's own `main` in the stream handling.
Keep progress visible in normal CLI and UI runs.

Test the complete stdout with `json.loads` in a subprocess. Cover board and schematic input, both routers,
a fab failure and a run without a placed board. Check the exit code and compare the result fields with `report.json`.

## Release checks

Run the focused tests after each change.

```bash
python -m pytest -q tests/test_auto_*.py tests/test_output_reuse.py tests/test_cli.py tests/test_ui_server.py
python -m pytest -q tests/ -ra
```

Repeat the two-input test with KiCad 10 on copies of the fixtures. Run one real board and one schematic through the GPU router.
Record skipped tests and any unavailable backends. Update the [reference](../REFERENCE.md) and CLI help with the tested behavior.
