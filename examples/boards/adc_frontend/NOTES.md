## Known hard case: the keep-away

With `rules.yaml`, pcbroute at commit `7f08f70` leaves SCK open between U2 pin 11 and J1 pin 3 (reason: "no way past
the fixed obstacles"). The keep-away gives SCK a clearance of 1.0 mm against all nets, not only against the three
analogue nets. The pads of U2 are 1.27 mm apart, so no track can leave pin 11.

`result_no_rules.json` and `routed_no_rules/` are from a run without the rules file.
