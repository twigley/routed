# How much the result of a dense board varies

Status: design note, 2026-12-22. It explains why `zynq-som-pinguz` became worse on the main branch, what we changed, and how to compare
two versions of the router. The steps for a comparison are in the
[benchmark protocol](BENCHMARK_PROTOCOL.md#before-a-push-that-changes-routes).

All runs here used a laptop RTX 3070 with CUDA, a budget of 300 seconds, and nothing else on the machine. "Open" is the
number of connections that the router left open, without KiCad's check, unless the text says KiCad.

## One run is not evidence

A run of one version repeats closely: three runs of commit `14adb9c` on `zynq-som-pinguz` gave 82 open in KiCad each time. This looks
certain, but it only shows that the search is nearly deterministic. We gave the same version other orders of the
connections, which should not matter. The result then moved from 90 to 115 open.

So the exact result of one run is partly chance. A comparison needs several orders of the connections (seeds) for
each version. The script `scripts/compare_versions.py` does this.

## What made `zynq-som-pinguz` worse

`stages` in the script found the first difference before the first search. With both of the changes below switched off,
the main branch gave exactly the maps, pairs and first two rounds of `14adb9c`. So there is no third cause up to that
point. The merges are not a cause.

| Version | Voltage rule | Room for pairs | Open for each seed | Mean |
|---|---|---|---|---|
| `14adb9c` | no | no | 115, 104, 90 | 103.0 |
| `789a8ee` with `-c none` | no | yes | 111, 105, 119 | 111.7 |
| `789a8ee`, room off | yes | no | 119, 123, 127 | 123.0 |
| `789a8ee` | yes | yes | 128, 126, 123, 147 | 131.0 |

- **Voltage rule.** With the rule the mean is 127.6, without it 107.3. Chance alone gives such a difference in 0.1 % of cases.
- **Room for pairs.** 122.7 with it and 113.0 without it. Chance gives this in 24 % of cases, so the effect is not proven here.

### The voltage rule counted too much

Without `-c`, the router reads a voltage from a net name and raises the clearance to IPC-2221B table B2. The nets
`+1V0`, `+1V35`, `+1V8` and `+3V3` went from the designer's 0.09 mm to 0.1 mm. B2 is for bare outer copper. Up to 30 V,
IPC-2221B asks 0.05 mm for inner layers and for outer copper under solder mask, which is less than a fab can make. So up to 30 V
the guess can only overrule a designer who chose a finer clearance for a dense board.

The guess now counts only above 30 V, where the coated and inner columns also ask for more. A voltage that the user gives
in a rules file still counts at any value. The exposed pads of the parts are not affected: the router does not move them.

### Room for pairs costs time on boards with many pairs

A pair that runs less than 0.9 side by side tries again with room for both nets. On `zynq-som-pinguz` this helps one USB pair
(0.59 to 0.77). On `cm4-baseboard` it takes 18 of the 300 seconds, and the mean coupling of the pairs stays at 0.32.
We tried to stop the step after 2 % of the budget. All versions in this table have the other two changes:

| `cm4-baseboard` | Open for each seed | Mean |
|---|---|---|
| The step as it is | 38, 40, 32 | 36.7 |
| Stopped after 2 % of the budget | 47, 23, 38 | 36.0 |
| Step off | 43, 20, 20 | 27.7 |

The spread is larger than the differences, so there is no proof of a gain. We left the step as it is. More seeds can decide it.

## Legalisation ran out of time

After the negotiation, legalisation makes the routes legal one by one. In every version it started with about 200 to 250
connections in its queue and 55 to 60 seconds left. A profile showed 29 of 58 seconds in `_blockers`, which finds the
connections to rip. It built the cells of about 260 other connections again for each rip. The router now keeps the cells of
a path until the path changes. The result of each step is the same, but there are more steps: about 1300 searches with hard
obstacles instead of 1000. On `zynq-som-pinguz` the queue is now empty before the time is over.

| Board | Before (`789a8ee`) | Voltage rule and kept cells |
|---|---|---|
| `zynq-som-pinguz` | 128, 126, 123, 147 (mean 131.0) | 84, 53, 70, 67 (mean 68.5) |
| `cm4-baseboard` | 52, 46, 34 (mean 44.0) | 38, 40, 32 (mean 36.7) |

On `cm4-baseboard` only the kept cells act, and both versions start legalisation from the same state. Each seed improved.

With KiCad's check, one run with the normal order of the connections:

| Board | Before: open in KiCad | After: open in KiCad |
|---|---|---|
| `zynq-som-pinguz` | 104 and 112 | 75 |
| `cm4-baseboard` | 55 | 42 |
| `pocketmage-v36-keyboard` | 24 | 24 |

KiCad's count of routing errors did not change on `zynq-som-pinguz` (201) and `pocketmage-v36-keyboard` (18).

We also tried a rule that rips nothing when the time left is too short for the queue. On the one seed that we ran, the queue was empty
before the rule could act, and the result was the same. We did not keep it.
