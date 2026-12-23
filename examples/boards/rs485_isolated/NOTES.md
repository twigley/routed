## Notes on the result

- The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
  classes `Bus` and `Logic`. pcbroute keeps the clearance between these two groups only, so the parts of one side can
  be close together. It does not use the creepage rule and says so. KiCad's DRC checks both rules on the routed board.
- We checked that the rule is active in that check: with 6.6 mm in the rule file, KiCad reports errors on the
  same tracks.
- Until 2026-12-23 the router counted the 6 mm against all nets, and 41 of 50 connections stayed open.
