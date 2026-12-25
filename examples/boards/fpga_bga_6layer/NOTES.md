## Known hard case: the BGA on a CPU

Copperway does not finish this board in 20 minutes on a laptop CPU. The folder has no routed copy for that reason. Try a
longer budget or a GPU. The number of open connections depends on what else the laptop does: the runs of 2026-12-23 ended with 9, 23 and 20 (the last on the corrected board, with four threads), and the run of 2026-12-22 with 40.

On the corrected board (2.5 V for bank 3, a filter on each PLL supply, CLK12 on another bank) the router ends as follows:
221 connections, 20 open (all 20 with the reason "not finished in the time limit"), 6 KiCad skew errors, 1295 s. The
board before the change had 209 connections, 23 open (3 congestion, 4 ripped, 16 time) and 7 skew errors. The new
connections are the second PLL filter, the 2.5 V supply and its capacitor. No new kind of fault appeared.

The five LVDS pairs in this partial result:

- **The two halves of four pairs have the same length** within 0.5 mm. The pair LVDS2 does not: its halves differ by
  5.34 mm in the run on the corrected board (the earlier run of the old board had no pair above 0.5 mm). On 2026-12-22 they
  differed by up to 11.6 mm: the length tuning came after the time limit and was skipped. We think that the time limit
  is the cause here too; we did not test it with a longer budget.
- **The group of ten nets is not equal in length:** 12.34 mm on the corrected board (6.69 mm on the old board). The check of the rules file and KiCad count the length of each via too
  (1.6 mm here). The router's length tuning counts tracks only, and the nets have different numbers of vias. This is a
  known gap.
- **The pairs are coupled on 59 % to 72 % of their length** (12 % to 59 % on the old board). The router routes them first and side by side. When other
  connections find no way, it takes such a pair apart to connect more nets. The pairs need work by hand even when the board
  is complete.
