## Notes on the result

All connections are routed and KiCad's DRC finds no error. pcbroute still ends with `RULES NOT MET` and exit code 2,
because the USB pair misses the rules file. A person must look at the pair:

- The pair is coupled on about a quarter of its length. Each half of the pair is short (about 10 mm and 14 mm) and has a
  resistor in the middle, so the pads take a large part of the length.
- Most of the pair has the width for 90 ohm. Short pieces beside the pads (0.3 to 2.1 mm on each net) are 0.2 mm wide,
  which gives 102 ohm on this stack.
- As advice, the report also names vias on the pair, and places where no ground plane is below the pair.
