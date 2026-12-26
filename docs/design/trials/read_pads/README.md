# Trial: three corrections in how the router reads pads

Status: passed and kept, 2026-12-26. The result is [at the end](#result). For developers.

**The question.** The [study of the designers' copper](../designer_copper/README.md) found six faults that close pads for no reason. This change corrects three of them:

1. A clearance rule with `A.isPlated()` counted for all pads. Now it counts for plated pads only, or for the others with `!A.isPlated()`. Where the test does not have to hold (inside an `||` or
   other brackets), the rule still counts for all pads.
2. The solder mask opening of a pad that is no rectangle belonged to nobody. Now it belongs to its pad.
3. A shape with no fill in a custom pad was read as filled. Now only its line is copper.

**On the maps, without routing,** the connections with no way:

| Board | Before | After |
|---|---|---|
| `hw-pdnode-600-pro` | 25 of 903 | **0** |
| `pocketmage-v36-keyboard` | 9 of 345 | **5** |
| `ottercast-audio-v2` | 17 of 573 | **15** |
| `zynq-som-pinguz` (none of the faults) | 9 of 1,058 | 9 |

These are the numbers that the study named before the change.

## The trial

**The arms.** "Old" is the version before the change. "New" is the version with it. Three orders, 300 s, a laptop with a card of 8 GB. The three boards that change.

**The rule, written before the first run:**

1. The open connections of `hw-pdnode-600-pro` fall by 10 or more (mean over the orders).
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections or in routing errors.
3. No run has a new clearance error or mask bridge at a pad that this change opens. KiCad checks the board with the designer's own rules.

An opened pad can also add congestion, as in the [pad margin trial](../pad_margin/README.md). But these are faults, not a choice: if rule 1 or 2 fails, we look for the reason and do not simply drop the change.

## Result

All three points of the rule hold. The corrections stay. 18 runs, all valid ([rows](rows.jsonl)).

| Board | Open connections, old | Open connections, new | Mean, old to new |
|---|---|---|---|
| `hw-pdnode-600-pro` | 25, 25, 26 | 0, 1, 0 | 25.3 to 0.3 |
| `ottercast-audio-v2` | 34, 36, 38 | 35, 35, 30 | 36.0 to 33.3 |
| `pocketmage-v36-keyboard` | 11, 11, 11 | 8, 9, 8 | 11.0 to 8.3 |
| **All** | | | **72.3 to 42.0** |

1. `hw-pdnode-600-pro` falls by 25. The limit was 10. KiCad finds it complete in two orders of three. The gain on `ottercast-audio-v2` is within its noise.
2. No board gets worse. The routing errors stay at 18.3 in total.
3. `hw-pdnode-600-pro` and `ottercast-audio-v2` have no clearance error and no mask bridge in the new arm. On `pocketmage-v36-keyboard` we compared each error of the six boards.
   Two clearance errors are in a new run only. Both are between two pads of one part of the designer (`J3`, `U10`), and no copper of ours is in them.

**What this does not show.** The gain is on boards that have the faults. The large fall is one board with one rule. A board without `isPlated()`, L-shaped pads or rings does not change.

`pocketmage-v36-keyboard` keeps 18 routing errors in both arms. Most are tracks of `row2` on the arcs with no net in the switches `SW2` and `SW8`, where the pads touch these arcs in the design.
