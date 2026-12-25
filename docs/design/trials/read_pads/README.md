# Trial: three corrections in how the router reads pads

Status: the trial is planned, 2026-12-25. For developers.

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

## The via that the designer put in a pad

A fourth fault of the same study: a via of the design in a pad stays on the board, but the maps did not know that it joins the layers for its net. Now they do. It is a change of its own, because it
acts on many boards: 541 pads on 27 of 104 boards. On `zynq-som-pinguz`, the connections with no way fall from 9 to 2.

**The arms.** "Old" has the three corrections above. "New" has this one too. Three orders, 300 s, the same laptop.

**The boards.** `zynq-som-pinguz`, `butterstick`, `moteus-r5`, `zynq-sdr-dongle`, `corne-cherry-hotswap` and `hardware-gatedriver`: the pattern is common on each of them.

**The rule, written before the first run:**

1. The open connections of all boards together do not rise, and those of `zynq-som-pinguz` fall.
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections or in routing errors.
3. No run has a `via_dangling` error, or a connection that the router calls joined and KiCad calls open, at such a via.
