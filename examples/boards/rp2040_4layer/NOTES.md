## Notes on the result

All connections are routed and KiCad's DRC finds no error. pcbroute still ends with `RULES NOT MET` and exit code 2,
because the USB pair misses the rules file. A person must look at the pair:

- The pair is coupled on 27 % (U1 side) and 33 % (J1 side) of its length. Each half of the pair is short (about 10 mm and 14 mm) and has a
  resistor in the middle, so the pads take a large part of the length.
- Most of the pair has the width for 90 ohm. Short pieces beside the pads (0.6 to 2.2 mm on each net) are 0.2 mm wide,
  which gives 102 ohm on this stack. The pads of U1 are 0.2 mm wide on a 0.4 mm pitch, so a wider track does not fit
  there. The router already used the width for 90 ohm before we set the class `USB` to 0.28 mm: the new class width
  changes the number in the net class, not the result.
- The cause is the board and the router, not the rule: the series resistors R1 and R2 split each pair into two short
  parts, and the 80 % coupling limit is a limit of the router. We did not change the board or the rules file.
- As advice, the report also names vias on the pair, and places where no ground plane is below the pair.
