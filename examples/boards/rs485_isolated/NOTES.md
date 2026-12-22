## Known hard case: the isolation rule

The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
classes `Bus` and `Logic`. KiCad's DRC accepts the unrouted board with these rules.

pcbroute at commit `7f08f70` does not finish the board with them: see "Last result" above. It prints
`rule 'isolation gap' clearance approximated (scope: nets)` and `rule 'isolation creepage' creepage ignored`. The
router gives each net of the class `Bus` a clearance of 6.0 mm against all other nets (`rule_audit` in the report), also
against the other nets of the bus side. The parts of the bus side are closer than 6 mm, so most connections have no way.

`result_no_dru.json` and `routed_no_dru/` are from a run without the `.kicad_dru` file. In that run the rule area
(no copper from x = 27 mm to x = 33 mm) and the slot are the only things that keep the two sides apart.
