## Notes on the result

- The fab check says "plated pad annular ring 0.15 mm, minimum 0.18 (12x)". These are the thermal vias inside the
  KiCad library footprint of U1 and U2 (0.5 mm pads with 0.2 mm holes). They are in the input board, not from the router.
  Choose a fab that makes them, or change the footprint.
- VM is narrower than the 2.77 mm for 5 A on 13.8 mm of its length: beside pin 5 of U1 and U2, where the next pins leave
  no room, and on the way to C2 and C3. The router gives each piece the widest track that fits. Less than 1 mm is
  0.25 mm wide, and most is 0.9 mm to 1.8 mm. Each driver takes 2.5 A, which needs 1.06 mm. Look at the narrow pieces and
  add a pour of VM where the board has room.
