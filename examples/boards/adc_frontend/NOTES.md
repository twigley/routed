## Notes on the result

- The keep-away holds between SCK and the three analogue nets only: tracks, vias and pads. KiCad's DRC checks it with
  the rules in the output project (`routed/adc_frontend.kicad_dru`).
- Until 2026-12-23 the router counted the 1.0 mm against all nets. The pads of U2 are 1.27 mm apart, so SCK stayed
  open.
