## Notes on the result

All connections are routed and KiCad's DRC finds no error. Copperway still ends with `RULES NOT MET` and exit code 2,
because the USB pair misses rules of the rules file. A person must look at the pair:

- The pair from R1 and R2 to U1 meets its pair rule: coupled on 80 % of its length, lengths 0.04 mm apart.
- The pair from J1 to R1 and R2 misses it: coupled on 59 % (80 % is needed), lengths 0.96 mm apart (0.5 mm is allowed). The
  loops between the doubled pads of J1 take a part of the length. The length tuning counts these loops and adds a bump
  that makes the difference between J1 and the resistors larger. This was a fault of the router. It is corrected since
  this run, but the board is not routed again yet. See the [note on pairs](../../../docs/design/PAIR_COUPLING.md).
- Most of the pair has the width for 90 ohm. Short pieces beside the pads (0.7 to 1.7 mm on each net) are 0.2 mm wide,
  which gives 102 ohm on this stack. The pads of U1 are 0.2 mm wide on a 0.4 mm pitch, so a wider track does not fit there.
- D+ and D- do not have to cross since 2026-12-23. R1 (D+) is left of R2 (D-), as the pads of U1 and J1 are, and pad 1 of each
  resistor points to J1. Before, the pair ran on 27 % and 33 % of its length side by side and used a via pair.
- As advice, the report also names vias on the pair, and places where no ground plane is below the pair.
