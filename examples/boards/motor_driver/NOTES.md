## Notes on the result

- The fab check says "plated pad annular ring 0.15 mm, minimum 0.18 (12x)". These are the thermal vias inside the
  KiCad library footprint of U1 and U2 (0.5 mm pads with 0.2 mm holes). They are in the input board, not from the router.
  Choose a fab that makes them, or change the footprint.
- The router made VM narrower than its net class for 13.8 mm. Look at the VM track from C1 to pin 5 of U1 and U2
  and make it wider by hand where the board has room.
