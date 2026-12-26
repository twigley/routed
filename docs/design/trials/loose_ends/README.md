# Trial: no loose track ends

Status: passed and kept, 2026-12-26. The result is [at the end](#result). For developers.

**The question.** Some boards have a short piece of track that ends on nothing. KiCad reports it as `track_dangling`. The cause: a connection ended on the track of another
connection of its net, and that track then moved ([how it was found](../share_net_copper/README.md)). The correction keeps such tracks together, and cuts off what still hangs loose.
It changes routes on boards without the fault too. Does it make a board worse?

**The arms.** "Old" is `c91535f`. "New" is `0b5deb0`, with shared net copper off. Three orders, 300 s, a laptop with a card of 8 GB, both arms of a board on the same computer.

**The boards.** `zynq-som-pinguz`, `ottercast-audio-v2` and `pocketmage-v36-keyboard` (from the [benchmark protocol](../../BENCHMARK_PROTOCOL.md#before-a-push-that-changes-routes)),
`twistedfields-rp2040-base` (it had the fault), `machdyne-kolsch`, and `controlpanelv3s` (almost always complete).

**The rule, written before the first run.** Keep the correction if all of these hold:

1. No run of the new arm has `track_dangling` on a track of ours.
2. The open connections of all boards together do not rise by more than 2 (mean over the orders).
3. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections or in routing errors.
4. `controlpanelv3s` does not have open connections in more orders than with the old arm.

## Result

All four points of the rule hold. The correction stays. 36 runs, all valid ([rows](rows.jsonl)).

| Board | Open connections, old | Open connections, new | Mean, old to new |
|---|---|---|---|
| `controlpanelv3s` | 0, 0, 1 | 0, 0, 0 | 0.3 to 0.0 |
| `machdyne-kolsch` | 3, 5, 5 | 3, 4, 4 | 4.3 to 3.7 |
| `ottercast-audio-v2` | 29, 36, 33 | 29, 38, 38 | 32.7 to 35.0 |
| `pocketmage-v36-keyboard` | 11, 11, 11 | 11, 11, 11 | 11.0 to 11.0 |
| `twistedfields-rp2040-base` | 17, 11, 20 | 16, 14, 17 | 16.0 to 15.7 |
| `zynq-som-pinguz` | 63, 53, 63 | 63, 54, 63 | 59.7 to 60.0 |
| **All** | | | **124.0 to 125.3** |

1. No run of the new arm has `track_dangling`. The old arm has it in one run of 18 (`twistedfields-rp2040-base`, order 3), together with a `via_dangling`.
2. The total rises by 1.3 connections. The limit is 2. A change of this size is noise.
3. No board gets worse by more than its limit. `ottercast-audio-v2` rises by 2.3, and the spread of its old arm is 7. It also has one `starved_thermal` in
   one order, a mean of 0.33 against the limit of 0.5.
4. `controlpanelv3s` is complete in all three orders. The old arm has one open connection in one order.

**What this does not show.** The fault is rare: one run of 18. So this trial shows that the correction does no harm, and not how often it helps. The proof of the cause is
in the [test on random boards](../share_net_copper/README.md).

To make the table again:

```bash
python docs/design/trials/grid_cells/trial.py table docs/design/trials/loose_ends/rows.jsonl
```
