# Documentation index

Status: current, 2026-12-11. Each document has one of three status words:

- **current**: describes the code as it is. Use it to run or change the tool.
- **design note**: a decision, audit, plan, measurement or living list, accurate for its date. Details can have moved.
  A note can say "plan" (not done) or "reference" (a snapshot).
- **history**: a record of what we decided or measured. Do not use it to learn how to run the tool.

## Use Copperway

| Document | Content | Status |
|---|---|---|
| [README](../README.md) | What Copperway is, install, quick start, main options | current |
| [User guide](USER_GUIDE.md) | Step by step for a new PCB designer: prepare in KiCad, run, read the result, finish by hand, check before you order | current |
| [Install](INSTALL.md) | Requirements, install, GPU support, other platforms | current |
| [Reference](REFERENCE.md) | Commands, options, output files, `report.json`, fab minimums, troubleshooting | current |
| [Limitations](LIMITATIONS.md) | What the tool does not do well | current |

## Release material (`release/`)

| Document | Content | Status |
|---|---|---|
| [Release notes](release/RELEASE_NOTES.md) | Version proposal, what works, what does not | draft |
| [Quick start](release/QUICK_START.md) | First board in 15 minutes, with a sample board | draft |
| [Feedback form](release/FEEDBACK.md) | Questions for testers, and what to send and not to send | draft |
| [Clean-PC test](release/CLEAN_PC_TEST.md) | Checklist of 15 to 20 minutes on a PC that never had Copperway | draft |
| [Package check](release/PACKAGE_CHECK.md) | What must not ship: paths, names, keys, large files, boards without a licence | draft |
| [Sample circuit check](release/SAMPLE_CIRCUIT_CHECK.md) | The nine example boards read against the data sheets of their parts, with findings by level | draft |

## Platforms and hardware (`platforms/`)

| Document | Content | Status |
|---|---|---|
| [Intel XPU](platforms/INTEL_XPU.md) | The router on an Intel GPU (PyTorch XPU): the shim for wrong XPU operations, Triton scans with `libze-dev` | current |
| [Native Linux](platforms/NATIVE_LINUX.md) | Audit of WSL and Windows assumptions, install, known gaps | current; not tested on a real machine |
| [macOS](platforms/MACOS.md) | Apple Silicon first; CPU by default | current; tried on one Mac, no full end-to-end run |
| [Native Windows](platforms/NATIVE_WINDOWS.md) | Setup script, GPU and Triton facts, known gaps | current; not tested on a real machine |
| [Apple GPU (MPS)](platforms/APPLE_MPS.md) | Research and one smoke run on a Mac | design note (reference) |
| [CPU scans with numba](platforms/CPU_SCAN.md) | Fast CPU scans: design and measurements | current (with measurements) |
| [Test Copperway on your AMD card](platforms/AMD_TEST.md) | Steps for a person who lends an AMD card for one test on Linux | guide |
| [AMD ROCm plan](platforms/AMD_ROCM_PLAN.md) | State, the first run on an AMD card, risks, and the steps to test on a rented GPU | design note |

## Design and decisions (`design/`)

| Document | Content | Status |
|---|---|---|
| [Routing CLI fix plan](design/CLI_FIX_PLAN.md) | Exit codes, output files, time limits, reports and JSON | design note (implemented and tested) |
| [V5 decision](design/V5_DECISION.md) | The product decision: schematic plus your floorplan, own GPU router, the three result words | design note: current decision (2026-12-05) |
| [DRU audit](design/DRU_AUDIT.md) | Which `.kicad_pro` and `.kicad_dru` settings the router honors, reads or skips | design note (reference); line numbers drift |
| [Power widths](design/POWER_WIDTHS.md) | Measured power-net track widths: designer against Copperway, three boards | design note (reference) |
| [Known gaps](design/GAPS.md) | Living list of gaps in placement, routing and standards | design note (living list) |
| [Supplier and electrical checks](design/SUPPLIER_ELECTRICAL.md) | Process limits, advisory checks and critical-net examples | current |
| [Impedance sources](design/IMPEDANCE_SOURCES.md) | How `impedance.py` calculates impedance: derivation, sources, accuracy, limits and provenance | design note (2026-12-20) |
| [Benchmark protocol](design/BENCHMARK_PROTOCOL.md) | Reproduce paired placement and routing trials | current |
| [Corpus coverage and standard sets](design/CORPUS_COVERAGE.md) | Profile of the 282 corpus boards, coverage by size, layers and density, the new development, held-out, daily and weekly sets, and what a larger corpus can tell | design note (2026-12-22) |
| [How much the result of a dense board varies](design/ROUTER_VARIATION.md) | Why one run is not evidence, and what made `zynq-som-pinguz` worse | design note |
| [Research of December 2026](design/research_2026-12/README.md) | Four studies of the weak areas of the router, five searches of outside sources (papers, open source and commercial tools, neighbouring fields, articles), and the order of work | design note (living list) |
| [Comparison with KiCadRoutingTools](design/trials/krt/README.md) | Protocol of a sealed test on 14 boards, stopped after one run each. [Results](design/trials/krt/RESULTS.md): where it is better, why, and what we can take | design note |
| [Benchmark of 2026-12-20](design/BENCHMARK_2026-12-20.md) | Net class changes against the commit before them, 43 boards | current |
| [Benchmark of 2026-12-23](design/BENCHMARK_2026-12-23.md) | The set of 135 boards: two runs on one day, by size, with the spread over connection orders | current |
| [Benchmark of 2026-12-21](design/BENCHMARK_2026-12-21.md) | Kept copper, memory and pitch fixes on 43 boards, the held-out set and a baseline subset | current |
| [Memory after the search and the zynq-som loss](design/POST_SEARCH_MEMORY_AND_ZYNQ_SOM.md) | The fab check memory fix and the grid pitch fix, with the runs behind them | design note (2026-12-21) |
| [Research targets](design/RESEARCH_TARGETS.md) | Placement from a schematic and dense boards that stop improving: open research for the strongest model | plan |
| [Differential pairs side by side](design/PAIR_COUPLING.md) | Why short pairs are not coupled, what USB 2.0, chip makers and KiCad ask for, and a trial that is not in the code | design note (2026-12-23) |
| [Search time on dense boards](design/DENSE_BOARD_SPEED.md) | Where the search time goes on dense boards, and the skip of connections that have no way | design note (2026-12-21) |
| [Where the hole clearance errors come from](design/HOLE_CLEARANCE_ERRORS.md) | Which tracks and vias stood too near to a hole on five boards, and what closed each cause | design note (2026-12-23) |
| [Why small and mid-size boards fail](design/SMALL_BOARD_FAILURES.md) | The cause of each open connection and routing error on 28 boards, what this fixed, and what remains | design note (2026-12-23) |
| [Why a connection stays open](design/OPEN_REASONS.md) | The reason that the router records for each open connection, how it proves it, and the time limit inside a round | design note (2026-12-22) |
| [Confirmation runs of 2026-12-21](design/CONFIRM_2026-12-21.md) | GPU runs of the fixes: dual_smd, held-out boards, pairs, placement, baseline seeds 2 and 3, rules from the copper | design note (2026-12-21) |
| [Escape stage trial](design/trials/escape/README.md) | Do dense boards need a separate step that leads the tracks out of the chips? 32 runs, answer: no | design note (2026-12-23) |
| [Retry order trial](design/trials/retry_order/README.md) | Do connections that failed go first on a retry? Tested on 8 boards, rule not met, not added | design note (2026-12-23) |
| [Pad margin trial](design/trials/pad_margin/README.md) | Less margin beside pads, a finer cell near pads, and round room for wide tracks: the pads open, but the boards get worse, not added | design note (2026-12-25) |
| [Late pad margin trial](design/trials/late_pad_margin/README.md) | The smaller pad margin only at the end, for connections that are still open: too small a gain, not added | design note (2026-12-25) |
| [Late margin with moves trial](design/trials/late_margin_move/README.md) | Why the late margin step gained so little, and a version that may move other connections: too small a gain, not added | design note (2026-12-25) |
| [Three fresh looks](design/fresh_look_2026-12/README.md) | Three AI models answer the core question without our code or results: where they agree, what is worth a test, and what failed | design note (2026-12-25) |
| [Panel and blind review](design/fresh_look_2026-12/panel/README.md) | Five agents argue about the core question in four rounds, and three others review the result blind: the routes that are left, and what was thrown away | design note (2026-12-25) |
| [Smallest via from the start](design/trials/small_via_first/README.md) | Signal nets get the smallest legal via before routing: two boards gain much, one gets worse, not added | design note (2026-12-26) |
| [Reading pads right](design/trials/read_pads/README.md) | Three faults that closed pads for no reason: the corrections and their trial, 25 to 0 open connections on one board, kept | design note (2026-12-26) |
| [Two counts on saved boards](design/trials/saved_board_counts/README.md) | How many open connections are on nets with three or more pads, and how often a via of another net takes the last via place of a pad | design note (2026-12-25) |
| [The designer's copper](design/trials/designer_copper/README.md) | How the designers connected the pads where our router finds no way: 26 % are bugs of our model, 46 % our choices, 29 % rules that the designer broke | design note (2026-12-25) |
| [Loose track ends](design/trials/loose_ends/README.md) | Tracks that end on nothing: the correction, and a trial against the version before: no harm, kept | design note (2026-12-26) |
| [Shared net copper trial](design/trials/share_net_copper/README.md) | Connections prefer the tracks of their own net in the negotiation: off by default, 63.0 to 52.3 open on three boards, loose track ends found and fixed, next trial runs | design note (2026-12-25) |
| [Placement trials](design/PLACEMENT_TRIALS.md) | Experimental capacity, alignment and power-anchor results | design note |
| [Placement and routability](design/PLACEMENT_ROUTABILITY.md) | What the failed schematic runs have in common, measures of a placement, and two experiments that use the router's result | design note (2026-12-21) |
| [Independent review](design/INDEPENDENT_REVIEW_2026-12-12.md) | Measurements and priority findings at commit `2c2592c` | design note |
| [Legacy router and rules file](design/LEGACY_AND_RULES.md) | The removal of the legacy router (done 2026-12-22): what was ported and what was dropped. Where each design rule comes from, and the external rules file | design note (done) |
| [Integration options](design/INTEGRATION_OPTIONS.md) | Input and output for other PCB tools: what works, what is lost, what to build first | design note (plan) |
| [Setup review](design/SETUP_REVIEW.md) | The path of a new user from KiCad to the first routed board, and further options | design note |
| [Licence review](design/LICENCE_REVIEW.md) | What the GPL meant for Copperway, the options, and the decision | design note |
| [Project assessment](ASSESSMENT.md) | Main gaps, a check of each claim in the first draft, and recommended work, with the Windows runs and the licence change of 2026-12-20 | design note |

## Developer reference

| Document | Content | Status |
|---|---|---|
| [UI API](UI_API.md) | The HTTP API of `copperway ui` | current |

## Project rules

| Document | Content |
|---|---|
| [Writing style](WRITING_STYLE.md) | The rule for all text: Simplified Technical English to about 80 %, project terms, examples |

## History (`history/`)

All documents in this table have the status **history**. They are records of decisions, measurements and reviews. Do not rewrite them. We fix only links and obvious errors.

| Document | Topic |
|---|---|
| [PCB router spec (v4)](history/PCB_ROUTER_SPEC.md) | The first build spec: plan search over KiCad's router. Superseded in part by the V5 decision |
| [Project review](history/PROJECT_REVIEW.md) | Whole-project review of direction, testing and goals (2026-12-05) |
| [M0](history/M0_REPORT.md) | Platform proof, engine build, KiCad 10 bridge (R1). R1 is still how KiCad 10 boards reach the engine |
| [M1](history/M1_REPORT.md), [M2](history/M2_REPORT.md), [M3](history/M3_REPORT.md) | Constraints; baseline executor; portfolio and selection |
| [M4](history/M4_REPORT.md), [M5](history/M5_REPORT.md), [M6](history/M6_REPORT.md), [M7](history/M7_REPORT.md) | Differentiable planner; scripted revision; autonomous agent loop; electrical constraints |
| M8 benchmarks | GPU kernel benchmarks of the legacy planner. The file and the code are removed: see commit `938b28b` |
| [M9](history/M9_REPORT.md) | Schematic in: function-aware placement, A/B results, v5 baseline |
| [M10](history/M10_REPORT.md) | Our GPU router: design, pilot results, error analysis |
| [M9 review](history/M9_REVIEW.md) and the briefs [1](history/M9_REVIEW_BRIEF.md), [5](history/M9_REVIEW5_BRIEF.md), [6](history/M9_REVIEW6_BRIEF.md) | Outside reviews of placement and routing direction, with our checks |
| [M10 review](history/M10_REVIEW.md), [M10 review 2](history/M10_REVIEW2.md) | Outside reviews of the router, and of speed and GPU use |
| [M11 review](history/M11_REVIEW.md), [M11 review 2](history/M11_REVIEW2.md), [brief](history/M11_REVIEW_BRIEF.md) | Outside review of routing quality, rules and measurement |
| [Model review](history/MODEL_REVIEW.md) | Should we train our own model? Model use in Copperway, and the placement-hint benchmark |
| [Usability plan](history/USABILITY_PLAN.md) | From a heavy CLI to something a newcomer can use |
| [Thread follow-ups plan](history/THREAD_FOLLOWUPS_PLAN.md), [Weave comparison plan](history/WEAVE_COMPARISON_PLAN.md) | What to take from the public WeaveEngine discussion, and the head-to-head plan (executed 2026-12-06) |

## Other places

- [Demo recording](../scripts/demo/README.md): how the demo animation is recorded and rendered (developer tool).
- [Real-board example](../examples/openesc_dual_smd/README.md): a finished 6-layer board, stripped and routed from scratch (design note: commands current, results from 2026-11-24).
- `examples/bench/m9_suite.yaml`: the placement A/B suite (run it with `python -m copperway.bench.suite`).
