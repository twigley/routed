# Documentation index

Status of this index: current, 2026-12-09. Status words: **current** (describes the code as it is), **reference**
(accurate for its date, details may have moved), **plan** (not done or partly done), **historical** (kept as a
record of what was decided or measured; do not use it to learn how to run the tool), **superseded**.
Dates are the last change in git.

Start here: [`../README.md`](../README.md) (install, quick start, report.json, troubleshooting, limitations), then
[`USER_GUIDE.md`](USER_GUIDE.md) if you are new to PCB design.

## Using pcbroute

| Document | What it is | Status |
|---|---|---|
| [`../README.md`](../README.md) | what it is, install, quick start, outputs, troubleshooting, limitations | current |
| [`USER_GUIDE.md`](USER_GUIDE.md) | step by step for a newcomer: prepare in KiCad, run, open, read warnings, finish by hand | current |
| [`INTEL_XPU.md`](INTEL_XPU.md) | running the router on an Intel GPU (PyTorch XPU), the shim for wrong XPU ops, Triton scans with `libze-dev` | current (2026-12-09) |
| [`NATIVE_LINUX.md`](NATIVE_LINUX.md) | running on native Linux (no WSL): audit of WSL/Windows assumptions, what changed, install, known gaps | current, untested on a real native machine (2026-12-09) |
| [`MACOS.md`](MACOS.md) | running on macOS (Apple Silicon first): audit of Linux assumptions, what changed, install, known gaps; CPU by default | current, untested on a real Mac (2026-12-09) |
| [`NATIVE_WINDOWS.md`](NATIVE_WINDOWS.md) | running on native Windows (no WSL): audit of POSIX/WSL assumptions, what changed, setup script, GPU/Triton facts, known gaps | current, untested on a real native machine (2026-12-09) |
| [`AMD_ROCM_PLAN.md`](AMD_ROCM_PLAN.md) | audit and plan for AMD ROCm; nothing run on AMD | plan, untested (2026-12-09) |
| [`DRU_AUDIT.md`](DRU_AUDIT.md) | which `.kicad_pro` / `.kicad_dru` settings the router honours, reads, or skips | reference (2026-12-06; line numbers drift) |
| [`POWER_WIDTHS.md`](POWER_WIDTHS.md) | measured power-net track widths, designer against pcbroute, on three boards | reference, measurement (2026-12-06) |
| [`GAPS.md`](GAPS.md) | living list of known gaps in placement, routing, standards | living; router section rewritten 2026-12-09 |
| [`../scripts/demo/README.md`](../scripts/demo/README.md) | how the demo animation is recorded and rendered | current (developer tool) |
| [`../examples/openesc_dual_smd/README.md`](../examples/openesc_dual_smd/README.md) | real-board test: a finished 6-layer board stripped and routed from scratch | reference (results of 2026-11-24) |
| `../examples/bench/m9_suite.yaml` | placement A/B suite definition (run with `python -m pcbroute.bench.suite`) | reference |

## Decisions, design and direction

| Document | What it is | Status |
|---|---|---|
| [`V5_DECISION.md`](V5_DECISION.md) | the product decision: schematic + your floorplan, own GPU router, the three result words | current decision (2026-12-05) |
| [`PROJECT_REVIEW.md`](PROJECT_REVIEW.md) | whole-project review of direction, testing and goals | historical (2026-12-05) |
| [`../PCB_ROUTER_SPEC.md`](../PCB_ROUTER_SPEC.md) | the v4 build spec: plan search over KiCad's router | superseded in part by V5_DECISION |
| [`THREAD_FOLLOWUPS_PLAN.md`](THREAD_FOLLOWUPS_PLAN.md) | what to take from the public WeaveEngine discussion; has a progress section | plan, partly done (2026-12-06) |
| [`WEAVE_COMPARISON_PLAN.md`](WEAVE_COMPARISON_PLAN.md) | plan for the head-to-head against WeaveEngine | historical, executed 2026-12-06 |

## Milestone reports (history)

| Document | Topic | Status |
|---|---|---|
| [`M0_REPORT.md`](M0_REPORT.md) | platform proof, engine build, KiCad 10 bridge (R1) | historical; R1 is still how KiCad 10 boards are handled |
| [`M1_REPORT.md`](M1_REPORT.md) | constraints (net classes, rules written for the PNS router) | historical |
| [`M2_REPORT.md`](M2_REPORT.md) | baseline executor on the benchmark | historical |
| [`M3_REPORT.md`](M3_REPORT.md) | portfolio and selection | historical |
| [`M4_REPORT.md`](M4_REPORT.md) | differentiable planner | historical |
| [`M5_REPORT.md`](M5_REPORT.md) | scripted revision and history costs | historical |
| [`M6_REPORT.md`](M6_REPORT.md) | autonomous agent loop (`pcbroute auto` on the legacy router) | historical |
| [`M7_REPORT.md`](M7_REPORT.md) | electrical constraints (differential pairs, length groups, keep-away) | historical |
| [`../pcbroute/bench/RESULTS.md`](../pcbroute/bench/RESULTS.md) | M8 GPU kernel benchmarks | historical |
| [`M9_REPORT.md`](M9_REPORT.md) | schematic in: function-aware placement, A/B results, v5 baseline | reference (2026-12-05) |
| [`M10_REPORT.md`](M10_REPORT.md) | our GPU router: design, pilot results, error analysis | reference (2026-12-03) |

## External reviews and briefs (history)

| Document | Topic | Status |
|---|---|---|
| [`M10_REVIEW.md`](M10_REVIEW.md), [`M10_REVIEW2.md`](M10_REVIEW2.md) | outside reviews of the router, and of speed / GPU use | historical |
| [`M9_REVIEW.md`](M9_REVIEW.md) | outside reviews of placement and routing direction, with our checks | historical |
| [`M9_REVIEW_BRIEF.md`](M9_REVIEW_BRIEF.md), [`M9_REVIEW5_BRIEF.md`](M9_REVIEW5_BRIEF.md), [`M9_REVIEW6_BRIEF.md`](M9_REVIEW6_BRIEF.md) | the briefs sent to reviewers | historical |

## Claude skills used by the tool

`../.claude/skills/pcbroute-place/SKILL.md` (placement intent, used by `pcbroute place` / `auto` on a schematic) and
`../.claude/skills/pcbroute-plan/SKILL.md` (routing planner, used by `pcbroute plan` and the legacy `auto` escalation).
These are prompts read by the `claude` CLI, not user documentation.
