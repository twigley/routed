# Trial: vias in pads during the negotiation

Status: failed and dropped (2026-12-24). For developers.

**The finding.** The negotiation lets a connection put a via near a pad (`via_level` 1), but not in a pad (level 2). Only the legalisation at
the end allows level 2. On `ebaz4205`, about 240 of 1,324 connections have no path in any round of the negotiation, but only 42 of
them are `no_way` at the end. So about 200 connections take no part in the negotiation. The legalisation then routes them one by one
through a full board.

**The change.** A connection that finds no way with level 1 gets level 2 in the negotiation too (`_loosen(j, 2)`). `_tighten` still tries to
move such vias out of the pads at the end.

**The arms.** "Old" is commit `558d84f`. "New" is the same commit with this change. Three orders, 300 s, each board on one computer with
both arms.

**The boards.** `ebaz4205`, `kimchi-micro` and `olimex-gatemate-a1-evb` first. If they pass, `ottercast-audio-v2`, `cynthion`, `zynq-som-pinguz`,
`glasgow-revc3`, `hw-pdnode-600-pro` and three boards that route completely.

**The rule, written before the first run.**

1. The open connections of the first three boards together fall by 10 % or more (mean over the orders).
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors.
3. No board that connects in all orders with the old version has open connections in two or more orders with the new one.
4. The number of vias in pads is reported for both arms. A via in a pad needs a filled hole or a careful assembly, so a
   large rise is a cost that we must name, also when points 1 to 3 pass.

## Result: point 1 failed

| Board | Open, old | Open, new | Vias, old | Vias, new |
|---|---|---|---|---|
| `ebaz4205` | 143, 145, 148 | 143, 137, 141 | 848, 874, 852 | 855, 899, 876 |
| `kimchi-micro` | 94, 126, 99 | 95, 101, 91 | 819, 808, 838 | 835, 845, 816 |
| `olimex-gatemate-a1-evb` | 119, 111, 114 | 119, 102, 114 | 580, 575, 585 | 595, 599, 617 |

The open connections fell from 366.3 to 347.7 in total (mean over the orders). That is 5 %, and the rule asks for 10 %. No board got worse, and
the routing errors did not change. We did not run the other boards, and the change is not in the router. We did not count the vias in pads.
