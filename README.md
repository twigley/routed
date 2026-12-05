# pcbroute

Schematic + your floorplan -> placed and routed KiCad board, for small / mid boards. You place the parts that carry
design intent (connectors, edge parts, key ICs) in a frame board; pcbroute places the rest without moving yours,
routes with its own GPU router, and checks the result with KiCad's DRC. It also routes an already placed board.

Current decision: [`docs/V5_DECISION.md`](docs/V5_DECISION.md) (supersedes parts of the v4 spec,
[`PCB_ROUTER_SPEC.md`](PCB_ROUTER_SPEC.md), which described plan search over KiCad's push-and-shove router).
Project review: [`docs/PROJECT_REVIEW.md`](docs/PROJECT_REVIEW.md). Progress reports: [`docs/`](docs/).

Known gaps being fixed (v5 work order): `--router gpu` is honoured only for schematic input; "clean" means
router-clean for the GPU router, not whole-board DRC; large FPGA / SoC boards are not qualified.

## Setup (WSL2 Ubuntu 24.04, no sudo needed)

```bash
bash scripts/setup_env.sh          # micromamba env, pinned engine build (KiCad 9.0.8 + PCBWorld patches + ours),
                                   # torch: CUDA + CuPy if an NVIDIA GPU is visible, else Intel XPU
bash scripts/prepare_data.sh       # optional: benchmark boards (D3 from PCBench, D2-A) + Freerouting jar
P=.work/mamba/envs/pcbroute/bin
$P/pcbroute check-env              # WSL2, engine route+DRC, torch device, kicad-cli, askiff round-trip
```

## Use

```bash
$P/pcbroute auto board.kicad_pcb -o out/ [--budget 30m] [--no-agent]   # the default: fully unattended
#   constraints (inferred if no -c) -> routing rounds -> optional Claude planner -> verify
#   out/best/<board>.kicad_pcb  your board + routed copper (KiCad 9 or 10, original untouched)
#   out/report.json             phases, failures, SI checks, kicad-cli verification, agent cost
$P/pcbroute auto design.kicad_sch -o out/ [--both-sides] [--frame outline.kicad_pcb] [--layers 4] [--rules-only]
#   schematic in: function-aware placement first (docs/M9_REPORT.md), then the same routing
$P/pcbroute place design.kicad_sch -o placed/           # placement only -> placed/design.kicad_pcb
$P/pcbroute plan board.kicad_pcb                         # optional: chat -> guides.yaml / constraints.yaml
$P/pcbroute infer-constraints board.kicad_pcb            # -> constraints.inferred.yaml (review it)
$P/pcbroute route board.kicad_pcb -c constraints.yaml -o out/ --budget 10m   # one portfolio, no revision
$P/pcbroute revise out/ --guides patch.yaml              # re-route only the guided nets of a previous run
$P/pcbroute verify out/best/board.kicad_pcb [--fab pcbway]   # engine DRC + kicad-cli DRC + practice / fab checks
$P/pcbroute report out/
$P/pcbroute bench --split D3-A --k 1,3,5 [--early-stop] [--planner] [--compare freerouting]
```

Standards and fab rules (`pcbroute/constraints/standards.py`, `pcbroute/verify/practice.py`):
- Fab profile: JLCPCB's standard minimums by default (`fab: {profile: pcbway}` or `none` in constraints.yaml);
  they only ever raise the board's own minimums, in the working copy. `-c none` (benchmarks) applies none.
- Voltage clearance: IPC-2221B B2 (external, uncoated) for nets with `voltage_v`, or named like `+48V` when
  constraints are inferred; your own `fab.voltage_clearance_table` wins.
- `report.json` -> `practice`: must (the fab cannot build it), cost (extra charge), should (decoupling,
  crystal, Kelvin shunt and buck-converter placement distances; limits in `practice.LIMIT`).

The Claude planner (auto escalation) runs `claude -p` with Haiku, a replaced system prompt, no user settings or
MCP servers and read-only tools; measured cost ≈ $0.003–0.005 per call. Cap it with `--agent-budget` (USD).

KiCad 10 boards are down-converted to KiCad 9 for the engine and the routed copper is spliced back
into the original file (docs/M0_REPORT.md, R1). Existing copper is kept and locked unless `--rip-existing`.

## Licensing

GPLv3 if distributed: the executor drives the PCBWorld engine (GPLv3, links KiCad); our engine patches are in
`third_party/patches/` (applied by `scripts/setup_env.sh` to a pinned engine checkout in `.work/engine`). PCBWorld's environment code (benchmark splits, SES converter) is BSD-3-Clause and
vendored with attribution. Benchmark boards come from PCBench via PCBWorld's scripts; check their licences
before redistributing results that include boards.
