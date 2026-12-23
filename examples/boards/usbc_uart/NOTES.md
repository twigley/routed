## Notes on the result

- The router reports that the 0.2 mm gap of the USB pair holds on 21 % of its length, and that the pair misses the
  rules: the tracks run at the gap on 16 % (80 % is needed), and the two lengths differ by 0.88 mm (0.5 mm is allowed).
  The cause is the board: the pair has five pads on each
  net (two at J1, two at U1, one at U2), and the pads of J1 for D+ and D- are interleaved. Look at the pair between
  J1 and U1. The 80 % and the 0.5 mm are limits of the router, not of the CH340C data sheet, and the rules file of
  this board gives only the gap. We did not change the board or the rule. The earlier run of the same circuit gave 24 %
  and 0.59 mm: the result moves with the order of the parts in the board file.
- KiCad's ERC reports one error that we accept: U2 pin 4 (V3) and U3 pin 5 are both power outputs. At 3.3 V the
  data sheet of the CH340C connects V3 to VCC.
