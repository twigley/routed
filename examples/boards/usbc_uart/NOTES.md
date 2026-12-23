## Notes on the result

- The board misses one rule: the USB pair runs at its 0.2 mm gap on 31 % of its length, and 80 % is needed. The lengths agree
  (0.05 mm apart, 0.5 mm is allowed). The 80 % is a limit of the router, not of the CH340C data sheet. The rules file
  of this board gives only the gap.
- D+ and D- do not have to cross since 2026-12-23: D+ uses channel 1 of the ESD part U1 (pins 1 and 6), D- uses channel 2
  (pins 3 and 4). The channels are equal, see T1 in the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md).
- The pair cannot be coupled at U1, because its pads are about 2 mm apart. D+ still changes the layer between U1 and U2,
  although the circuit does not need it: the track of +5V to pin 5 of U1 stands in its way. This is the choice of the
  router. A person would lead +5V away with a via.
- KiCad's ERC reports one error that we accept: U2 pin 4 (V3) and U3 pin 5 are both power outputs. At 3.3 V the
  data sheet of the CH340C connects V3 to VCC.
