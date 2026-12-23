## Notes on the result

All connections are routed and KiCad's DRC is clean. The checks of the rules file failed, and a person must look at
the USB pair:

- The pair is coupled on about one third of its length (`diff_pairs` in `result.json`). Each half of the pair is
  short (about 10 mm and 14 mm) and has a resistor in the middle, so the pads take a large part of the length.
- In the old files the tracks were 0.2 mm wide, which gives 102 ohm on this stack. The class `USB` is now 0.28 mm wide for about 90 ohm. The rules file asks for 90 ohm. The router kept the
  width of the net class `USB` and reported the difference.
- The reference check and the via stub check also failed. See `rules_file.checks` in the report of a run.
