# M1 — Constraints (2026-11-22)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

`pytest`: 29 passed (19 for M1: formulas, derivation, inference, writeback, and 4 tests that route through PNS
or check with KiCad 10 DRC).

**Acceptance:** PNS honours the written rules. On `tests/fixtures/clearance` a keep-away written to `.kicad_dru`
holds the exact 1.5 mm gap. In a 1.4 mm channel, a written 1.0 mm keep-away makes PNS refuse the route
(`fix_route(reject_if_stuck)` → False, no copper), while stock 0.2 mm rules route it. A current-derived width
reaches the router (`get_route_sizes`). KiCad 10 DRC reads the same `.kicad_dru` and flags a violating route.

## What PNS enforces while routing (§5 "verify")
| Source | Routing (PNS) | DRC only |
|---|---|---|
| Netclass clearance / track width / via size (`.kicad_pro`) | yes (needed engine patch 0001 for clearance > ~0.2 mm) | |
| `.kicad_dru` clearance rules | yes, after engine patch 0001 (upstream engine never loaded the file) | |
| `.kicad_dru` skew / length | | yes (PNS does not tune length; §6.7 / M7) |
| Diff-pair width/gap (netclass) | written; used once the diff-pair router is wired (M7) | |
Not verified: `.kicad_dru` `track_width` constraints during routing (we write widths as netclasses instead).

## Design
- `constraints/engine.py`: board facts (nets from K9 net table or K10 by-name refs; stackup → copper thickness,
  first dielectric h/εr) + `constraints.yaml` → `RouteSpec` per net + rules + report rows with source/confidence/flags.
- Width = max(explicit, IPC-2221 current, netclass) unless a Z0 target fixes it (current then only warns).
- Impedance: IPC-2141 synthesis, cross-checked against a port of KiCad PCB Calculator's Hammerstad-Jensen
  microstrip / stripline. Deviation > 10 % or outside w/h range → flagged. Found: IPC-2141 is 11 % off at
  t/h = 0.35 even inside its nominal w/h range.
- Voltage clearance only from a user `fab.voltage_clearance_table`; never hard-coded. (Superseded 2026-11-29: IPC-2221B B2 is the default table, constraints/standards.py.)
- `infer-constraints`: power/aggressor/sensitive by name, `_P/_N` and `+/-` pairs, USB_D* = 90 Ω, 3W keep-aways.
  Power nets get the spec's "wider default width" (2× Default) at confidence 0.3; current is never invented.
- Writeback: `prt_*` netclasses with only derived fields + exact-name patterns, priority just above the user's
  classes (KiCad composites them: e.g. VCC = our width + user POWER clearance); `.kicad_dru` = user's rules + ours.

Skipped (not needed yet): connector current ratings from footprint metadata; IPC-2152 data hook beyond the
`width_mm`/`current_a` override; stripline/diff impedance on inner layers (stackup parser reads the outer layer only).
