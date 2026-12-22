## Known hard case: the keep-away

`rules_with_keepaway.yaml` adds `keepaway: [{a: /FB, b: /SW, min_mm: 1.0}]`. With it, pcbroute at commit `7f08f70`
leaves two connections open: EN from R3 to U1 pin 2, and FB at U1 pin 1 (reason: "no way past the fixed obstacles").
The router gives FB a clearance of 1.0 mm against all nets, not only against SW. The pads of U1 are 0.95 mm apart, so
no track can leave pin 1 or pin 2. The result of that run is in `known_hard/result_with_keepaway.json`.
`rules.yaml` has no keep-away, so that the board routes. Check by eye that FB stays away from SW and L1.
