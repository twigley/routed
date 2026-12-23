## Known hard case: the BGA on a CPU

pcbroute does not finish this board in 20 minutes on a laptop CPU. The folder has no routed copy for that reason. Try a
longer budget or a GPU. The number of open connections depends on what else the laptop does: two runs of
2026-12-23 ended with 9 and 23, and the run of 2026-12-22 with 40.

The five LVDS pairs in this partial result:

- **The two halves of each pair have the same length** within 0.2 mm, from connector to FPGA. On 2026-12-22 they differed
  by up to 11.6 mm: the length tuning came after the time limit and was skipped.
- **The group of ten nets is not equal in length.** The check of the rules file and KiCad count the length of each via too
  (1.6 mm here). The router's length tuning counts tracks only, and the nets have different numbers of vias. This is a
  known gap.
- **The pairs are coupled on 12 % to 59 % of their length.** The router routes them first and side by side. When other
  connections find no way, it takes such a pair apart to connect more nets. The pairs need work by hand even when the board
  is complete.
