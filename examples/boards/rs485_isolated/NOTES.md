## Known hard case: the isolation rule

The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
classes `Bus` and `Logic`. KiCad's DRC accepts the unrouted board with these rules.

pcbroute at commit `7f08f70` does not finish the board with them: see "Last result" above. It prints
`rule 'isolation gap' clearance approximated (scope: nets)` and `rule 'isolation creepage' creepage ignored`. The
router gives each net of the class `Bus` a clearance of 6.0 mm against all other nets (`rule_audit` in the report), also
against the other nets of the bus side. The parts of the bus side are closer than 6 mm, so most connections have no way.

`result_no_dru.json` and `routed_no_dru/` are from a run without the `.kicad_dru` file. In that run the rule area
(no copper from x = 27 mm to x = 33 mm) and the slot are the only things that keep the two sides apart.

## What the isolation gap means

The rules ask for 6 mm between the classes `Bus` and `Logic`. The pads of U1 are 7.25 mm apart. The data sheet of the
ADM2587E gives 7.7 mm of clearance and 7.6 mm of creepage for the package, with a rating of 2500 V rms. This board
does not reach the package rating, and it states no working voltage. Do not use it as an isolation design before you
check the distances for your voltage. The data sheet asks for ferrite beads of about 2 kohm at 100 MHz (FB1, FB2). We
named no part for them, because we did not confirm one.
