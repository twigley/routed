# Trial: the smallest legal via from the start

Status: not added, 2026-12-26. Step 1 passed and step 2 failed ([result](#result-of-step-2)). For developers. The owner agreed to the test.

**The question.** The router uses the via of the net class, and tries a [smaller via](../small_via/README.md) only at the end, for connections that are still open. A smaller via from the start
leaves more room for all nets. Do more connections close? This is route 3 of the [blind review](../../fresh_look_2026-12/panel/review/joint.md).

**The change** is in [`small_via_first.patch`](small_via_first.patch), for commit `aabe508`. `COPPERWAY_SMALL_VIA_FIRST=1` gives each signal net the smaller via before the maps are drawn (`small_via.from_start`). The size is the one that the step at the end uses:
never below the minimum of the project, its custom rules or the fab, and with a fab only sizes without an extra price. Supply and ground nets keep the via of their class, because
it carries more current. The switch is off by default.

**First count.** The review asked for five boards or more whose own rules allow a smaller via. Of 82 boards, more than 25 do. Among those that often have open connections:

| Board | Via of the class | Smaller via |
|---|---|---|
| `ottercast-audio-v2`, `glasgow-revc3` | 0.6 mm, hole 0.3 | 0.45 mm, hole 0.2 |
| `twistedfields-rp2040-base` | 0.7 mm, hole 0.3 | 0.6 mm, hole 0.2 |
| `luxdmx` | 0.6 mm, hole 0.3 | 0.5 mm, hole 0.2 |
| `healthypi-move-main` | 0.6 mm, hole 0.3 | 0.5 mm, hole 0.3 |

`cynthion`, `zynq-som-pinguz`, `hw-pdnode-600-pro`, `fcd-0003-1s-xplorer64` and `olimex-gatemate-a1-evb` have no smaller via: the change does nothing there.

## The trial

**The arms.** "Old" is the version with the switch off. "New" is the same source with the switch on. Three orders, 300 s, a laptop with a card of 8 GB.

**Step 1.** `ottercast-audio-v2`, `glasgow-revc3` and `twistedfields-rp2040-base`: 18 runs. **Step 2,** only if step 1 passes: `luxdmx`, `healthypi-move-main`, `asac-fc`,
`twistedfields-rp2040-debugger`, `moteus-r5`, `mushak-micromouse`, `espuino-mini4l`, `otter-iron`, `controlpanelv3s`.

**The rule, written before the first run:**

1. Step 1: the open connections of the three boards together fall by 15 % or more, and by more than two standard errors of the difference (about 10 % on these boards, from earlier runs).
2. Both steps together: the open connections fall by the same rule. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections or in routing errors.
3. No board that connects in all orders with the old arm has open connections in two or more orders with the new one.
4. The routing errors do not rise by more than 1 in total, and no run has a new error about a via size, a hole or an annular ring.

**If it passes,** it needs a decision before it becomes the default: a smaller via costs nothing extra at the fab, but it is less robust, and some designers do not want it where a normal one fits.
An option for the user can be the better answer. The count of smaller vias goes into the report.

## Result of step 1

Step 1 passes. The open connections fall by 28.6 %, and two standard errors are 12 % ([rows](rows_step1.jsonl)). No run has a routing error.

| Board | Open connections, old | Open connections, new | Mean, old to new |
|---|---|---|---|
| `glasgow-revc3` | 40, 37, 38 | 27, 20, 21 | 38.3 to 22.7 |
| `ottercast-audio-v2` | 29, 36, 33 | 22, 23, 26 | 32.7 to 23.7 |
| `twistedfields-rp2040-base` | 14, 11, 24 | 18, 17, 13 | 16.3 to 16.0 |
| **All** | | | **87.3 to 62.3** |

- On `glasgow-revc3`, most of the gain is at pads where the router found no way: 25, 25 and 26 before, 12, 10 and 9 now.
- On `ottercast-audio-v2`, most of the gain is in crowded areas. The blocked connections there fall from a mean of 16 to 9.7.
- `twistedfields-rp2040-base` does not change. Its smaller via is only 0.1 mm smaller, and the other two boards gain 0.15 mm.
- These boards were chosen because a smaller via can help them. Step 2 shows what happens on others.

## Result of step 2

The rule fails, so the change is not in the router. 54 runs, all valid ([rows](rows_step2.jsonl)). No run has a routing error.

| Board | Open connections, old | Open connections, new | Mean, old to new |
|---|---|---|---|
| `asac-fc` | 1, 1, 1 | 0, 0, 0 | 1.0 to 0.0 |
| `controlpanelv3s` | 0, 0, 1 | 1, 2, 0 | 0.3 to 1.0 |
| `healthypi-move-main` | 2, 4, 2 | 2, 3, 3 | 2.7 to 2.7 |
| `luxdmx` | 21, 21, 21 | 21, 21, 21 | 21.0 to 21.0 |
| `moteus-r5` | 19, 16, 16 | 22, 21, 26 | 17.0 to 23.0 |
| `twistedfields-rp2040-debugger` | 1, 1, 1 | 1, 1, 1 | 1.0 to 1.0 |
| `espuino-mini4l`, `mushak-micromouse`, `otter-iron` | 0, 0, 0 | 0, 0, 0 | 0.0 to 0.0 |
| **All nine** | | | **43.0 to 48.7** |

| Point of the rule | Limit | Measured | Holds? |
|---|---|---|---|
| 1. Step 1 falls | 15 %, and two standard errors (12 %) | 28.6 % | yes |
| 2. Both steps together fall | 15 %, and two standard errors (9 %) | 14.8 % (130.3 to 111.0) | **no** |
| 2. No board gets worse | `moteus-r5`: 3 | 6 | **no** |
| 3. Complete boards stay complete | | the three complete boards stay complete | yes |
| 4. Routing errors | 1 | 0 | yes |

- **The gain is on two boards.** `glasgow-revc3` and `ottercast-audio-v2` gain 24.7 connections together. The other ten boards together lose 5.3.
- **We do not know why `moteus-r5` gets worse.** Only about 9 vias a run have the smaller size there, and the pads with no way stay at 7. The extra open connections are in crowded areas.
  All three new orders are worse than all three old ones, so chance alone is not a likely reason.

## A narrower idea

The two boards that gain are also the ones where the smaller via opens pads that had no way: 25 to 10 on `glasgow-revc3` and 17 to 15 on `ottercast-audio-v2`. On the
other boards the count does not change. The router can count these pads on the maps, before it routes. So it could use the smaller via from the start only on boards where that count falls.

We saw this after the runs, on the same boards. So it is an idea and not a result. It needs a trial on boards that are not in this one.

**The count, 2026-12-26: stopped.** We counted the pads with no way on the maps of 26 boards that were not in the trial and whose rules allow a smaller via. The rule in
[issue 73](https://github.com/twigley/copperway/issues/73) asked for three boards or more where the smaller via opens pads. There is none. 22 of the 26 boards have no such pad at all. The other four have 12
together, and the smaller via opens none of them. The same count finds the gain on `glasgow-revc3` (29 to 14) and `ottercast-audio-v2` (15 to 14), so the method works. The case is too rare for a rule of its own.
