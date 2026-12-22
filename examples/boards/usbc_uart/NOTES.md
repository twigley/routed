## Notes on the result

- The router reports that the 0.2 mm gap of the USB pair holds on 37 % of its length. The pair has five pads on each
  net (two at J1, two at U1, one at U2), and the pads of J1 for D+ and D- are interleaved. Look at the pair between
  J1 and U1.
- KiCad's ERC reports one error that we accept: U2 pin 4 (V3) and U3 pin 5 are both power outputs. At 3.3 V the
  data sheet of the CH340C connects V3 to VCC.
