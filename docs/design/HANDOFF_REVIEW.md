# Placement and autorouter review

12 December 2026 · Review of the v5 workflow against *PCB Placement and Autorouter Agent Handoff*, pages 1–3 and 8.

**Use the handoff to improve how Copperway checks and explains a design.** First make it clear which checks ran and what failed. For better routing, test whether the placer can detect blocked pins before it commits to a layout.

This review covers the default GPU router and the CLI. The [v5 decision](V5_DECISION.md) targets small and mid-size boards with a user-approved frame. No target board, product class, governing edition or supplier process was specified for this review. The paper summaries do not establish any of these. No board compliance conclusion follows.

## Implementation update

The findings below describe the original review. See the [CLI reference](../REFERENCE.md#strict-verification) for the new commands.

| Priority | Implemented | Remaining limits |
|---|---|---|
| P0 | `verify --strict` requires whole-board KiCad DRC and a selected fab check. JSON reports check status independently. | The original exit contract remains the default. |
| P1 | The GPU audit records rule sources, effective search settings and ignored or approximated custom constraints. Placement preserves schematic custom rules and checks for conflicting frame rules. | The router still scans conditions. It cannot reproduce the full KiCad rule evaluator. |
| P1 | Fab findings identify the worst features and suggest corrections. The router applies global clearance minima and enforces PCBWay hole limits even without a project file. | The fab report lists checks and measurement limits. |
| P1 | The optional pin probe checks local track and via access. It can compare pad UUIDs with KiCad DRC on a routed copy. | The probe does not change placement or score candidates. |
| P2 | A supplied net list can request named reference fills and allowed layers. | Centreline samples do not establish electrical continuity. Neither built-in profile supplies mask-web or trace-to-pad process tolerances. These checks remain open. |

The ECC83 control had 29 accessible pads and no unconnected items. A framed SignalGenerator placement had
98 accessible pads and two unconnected items. Both comparisons used KiCad 10.0.6. The samples show why the
probe should stay diagnostic. They do not measure a placement improvement. A broader paired benchmark is
needed before changing the score. P3 remains deferred.

## How the seven review steps apply

| Handoff step | What already works | What is missing |
|---|---|---|
| 1. Establish constraints | [Supplier profiles](../../copperway/constraints/standards.py) record sources and dates. KiCad project rules and fab minimums inform routing. | A run does not give a complete account of which source determined each effective limit. The presence of an IPC table in the code does not establish applicability. |
| 2. Audit placement | The [placer](../../copperway/place/placer.py) estimates congestion, reserves escape room and records relaxed margins. The [router](../../copperway/router/escape.py) plans exact escapes for selected tight pins. | Placement uses the Default class width plus clearance or a 0.45 mm fallback for congestion in [run.py](../../copperway/place/run.py). This estimate cannot tell whether a particular pin can reach a usable track or via site. |
| 3. Inspect routing rules | The [GPU rule reader](../../copperway/router/board.py) warns about unsupported rules. The report retains these warnings. | Some conditions are scanned for net names, some minima apply board-wide and some constraints are ignored. A warning string alone makes it hard to tell which nets need review. Final KiCad DRC can catch violations even when the search ignored a rule. |
| 4. Check critical nets | [Quality scoring](../../copperway/router/quality.py) measures pair coupling and skew, nearby plane coverage, decoupling paths and bus skew. [Practice checks](../../copperway/verify/practice.py) include component distances. | A nearby pour alone cannot establish a continuous return path. Inferred supply names do not establish current. GPU users need a separate verify run for placement advice. |
| 5. Check manufacturing | The [fab checker](../../copperway/verify/fab.py) measures written copper, drills, rings, edge distances and clearances independently of board DRC. | Counts and worst values omit the feature location. Sampled gaps and arc approximations have limits. Mask webs, assembly access, inspection and trace-to-pad tolerance under drill or etch variation need separate evidence. |
| 6. Validate on a copy | The [routing path](../../copperway/router/route.py) writes a separate board, refills pours, compares DRC with the input and reports route metrics. | The router input may already be an automatically placed board. Comparing it with the output cannot establish whether placement improved. A route-free input also gives no designer wire-length baseline. |
| 7. Report findings | The [CLI](../../copperway/cli.py) distinguishes connectivity, router errors and whole-board DRC. The [reference](../REFERENCE.md) documents the exit codes. | A successful command can coexist with unresolved findings. Reports need check coverage, actionable locations, evidence and a way to reproduce the comparison. |

## Recommended order

### P0 — Make verification safe to use in automation

**Confirmed, high confidence.** In a temporary test based on [test_practice.py](../../tests/test_practice.py), I simulated a clean KiCad DRC with the optional engine absent. The real JLCPCB profile flagged a 0.10 mm drill, 0.18 mm via diameter and 0.04 mm ring. These were three findings on one via. The verify command returned 0. This follows the documented DRC-only exit contract. The auto command includes selected fab violations in its result.

Add an opt-in `verify --strict` for automation. Require a completed, clean whole-board KiCad check and a passed selected fab check. Keep the existing exit contract for callers that omit the flag. Report passed, failed, disabled and unavailable separately. Today the CLI's `labels()` can return `fab_ok=true` when the fab report is absent. Keep cost and practice advice separate. Show any unresolved requirements alongside the result.

Test clean DRC with each of the following cases — mandatory fab failure, cost advice alone, disabled profile and missing expected result. Also test pre-existing DRC errors, missing KiCad and mismatched engine results. Check JSON, human output and exit codes together.

### P1 — Explain effective rules and locate violations

Record the backend, tool version, source rule, supplier profile revision, units, scope, requested value and effective value. Distinguish enforced, approximated, ignored and checked only after routing. Include an edition only when supplied. Mark assumptions such as default copper weight. Surface conflicts before the search starts. Preserve the current warnings for existing clients.

Start with one traceable case. Give a conditional clearance rule to the GPU router. Show its actual scope and whether KiCad checked it. For a failed fab gap, retain the worst feature pair, net names, layer, coordinates, limit, measured gap and suggested correction. Recheck the same output copy after the correction. Test two violations of one rule to ensure the summary retains the count and points to the worst one.

### P1 — Test pin access during placement

**Expected benefit uncertain.** The [historical baseline](../LIMITATIONS.md) reports 11 fully connected runs out of 56 across 14 boards. The [earlier spacing experiment](GAPS.md) showed mixed results. Neither establishes the cause of today's failures.

First log blocked pads on each candidate placement. Reuse the router's actual widths, clearances, keep-outs, through-via dimensions and usable layers. Distinguish an unsupported pad shape from a pin with no legal exit. Compare the prediction with failed connections. Only then try a scoring penalty or a local move of an unfixed neighbour. Preserve frame anchors and check decoupling distances after each move.

Run the current baseline and trial on identical boards, seeds, devices and budgets. Include a tight QFN, an easy control and a frame with fixed parts. Count fully connected, whole-board DRC-clean, fab-passing runs first. Then compare missing connections, vias, length, runtime and placement advice. Keep the change behind a switch until the paired results support it. Save both outputs and the run settings so the old result can be restored.

### P2 — Improve critical-net and supplier review

Accept explicit critical nets, reference nets and allowed layers. Flag a reference gap at a specific segment or transition and show the evidence. Report unknown when stack-up or fill data is missing. Test a continuous plane, a split plane and an unrelated adjacent pour. Keep these findings advisory unless a supplied requirement defines a pass criterion.

Extend supplier checks only where the selected process provides limits. Start with solder-mask webs and trace-to-pad junctions. Use supplier review or coupons for process acceptance and appropriate measurement or simulation for electrical performance.

### Defer until the product scope changes

Do not impose universal 3W spacing, a pitch cutoff from the HDI case study, space qualification rules or a via yield prediction. Revisit stacked microvias, controlled-impedance sign-off and reliability modelling when a specific board, supplier process and validation plan justify them.
