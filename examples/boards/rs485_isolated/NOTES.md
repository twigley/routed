## Notes on the result

- The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
  classes `Bus` and `Logic`. Copperway keeps the clearance between these two groups only, so the parts of one side can
  be close together. It does not use the creepage rule and says so. KiCad's DRC checks both rules on the routed board.
- We checked that the rule is active in that check: with 6.6 mm in the rule file, KiCad reports errors on the
  same tracks.
- Until 2026-12-23 the router counted the 6 mm against all nets, and 41 of 50 connections stayed open.

## What the isolation gap means

The rules ask for 6 mm between the classes `Bus` and `Logic`. The pads of U1 are 7.25 mm apart. The data sheet of the
ADM2587E gives 7.7 mm of clearance and 7.6 mm of creepage for the package, with a rating of 2500 V rms. This board
does not reach the package rating, and it states no working voltage. Do not use it as an isolation design before you
check the distances for your voltage. The data sheet asks for ferrite beads of about 2 kohm at 100 MHz (FB1, FB2). We
named no part for them, because we did not confirm one.
