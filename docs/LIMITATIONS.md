# Limitations

Status: current, 2026-12-21. We found these limits by routing open-source KiCad boards and checking each result with
KiCad's own DRC. We compared the result with the designer's own routing of the same placement.

**Warning:** Always run KiCad's DRC and look at the board before you order it.

- **Use.** The tool suits small and mid-size boards with slow digital logic and microcontrollers. Review USB
  layout against your interface and device requirements separately. It does not
  suit RF, fast memory, high-speed serial buses or high-current switching. Route those boards by hand.
- **Placement from a schematic is the weaker half.** On the 14-board baseline of 2026-12-05, 11 of 56 runs placed
  from a schematic came out fully connected. One board did better than the designer's own placement
  ([V5 decision](design/V5_DECISION.md)). The more parts you place yourself, the better the result. Expect to finish
  a few connections by hand ([user guide](USER_GUIDE.md#5-finish-a-missing-connection-by-hand)).
- **Differential pairs.** A pair gets the differential pair width and gap of a net class that you define, when
  they differ from the `Default` values. The router does not hold a gap that is smaller than the clearance. Beside
  pads, the two nets can be closer or farther than the gap. `report.json` gives the share of each pair at its gap
  (`quality.pair_gap`) and warns when the gap does not hold. KiCad DRC does not check the class gap.
- **Signal integrity.** The router finds differential pairs by name (`_P`/`_N` and similar). It routes them side by
  side and matches their length. It checks impedance on outer layers only. It does not control crosstalk. Return
  paths are handled in a rough way: a cost on an outer layer with a ground pour, and repair of plane islands after
  routing.
- **Power.** The router does not know currents. It finds supply nets by name (`3V3`, `+5V`, `VBUS`, `PWR3V3` and
  similar). It gives them 2x the track width (0.5 to 1 mm), or the width of their net class. A net class
  width can narrow only within 1 mm of one of the net's pads (or one track width, if that is more), where a track
  enters the pad. There it takes the widest track that fits between the neighbours, not the normal width. The router
  warns about each net that does, with the length and the narrowest width. It does not know how much current each
  branch of a net carries. Give high-current nets a wide net class.
- **Design rules.** The router reads clearance, hole and edge rules from `.kicad_dru`. Later global rules
  override earlier rules of the same type. It handles identical scopes and ignored rules, but only scans
  conditions for names and item types. Partially overlapping scopes can give different results in KiCad.
  A clearance between two groups of nets (`A.NetClass == 'Bus' && B.NetClass == 'Logic'`, an isolation gap) holds
  between these groups only. The router evaluates the names in such a condition with `&&`, `||`, `!`, `!=` and brackets.
  Other tests, such as a courtyard or an area, count as true, so the router can keep the clearance in more places than
  KiCad. This can close the pads of an isolation part. If the condition names nets on one side only, the clearance holds
  against all nets. KiCad 10 never finds `A.Net == 'name'` true: use `A.NetName`. The router keeps such a rule and gives a warning. It does not use creepage rules: KiCad's DRC checks them. Of the `physical_hole_clearance` rules it reads one form: the hole of a via against an SMD pad.
  A pad or a footprint with a clearance of its own keeps that clearance, as in KiCad: it replaces the net classes and the
  custom rules, also where it is smaller. Only the board minimum, the hole clearances and a rules file (`-c`) still hold there.
  A net class can ask for less clearance than `Default`. A net in several classes takes each value from the class with priority.
  Check `rule_audit.custom_rules` for severity, order and approximation. Where a net class sets a track width or
  via size that differs from `Default`, the router uses it for the nets of that class. Only a connection that is still open
  after the search can get a [smaller via](REFERENCE.md#smaller-vias). `Default` is more flexible:
  the router can make a large `Default` via smaller on tight boards. A class value that equals `Default`'s is
  treated the same way, because KiCad copies it into each new class. The router prints each skipped rule at the start of a run and lists it in `report.json` (`skipped_rules`). Details:
  [DRU audit](design/DRU_AUDIT.md).
- **Kept copper.** The GPU router keeps existing tracks, arcs and vias as fixed copper (`--keep-tracks`). It never
  moves them, so a kept track that blocks a connection leaves that connection open. A new track joins kept copper at
  a pad, or at a free end of a kept track, not in the middle of a track. Pours count as no connection: two pads that
  only a pour joins still get a track. The free half of a pair follows a kept half, at the pair gap, as far as the kept tracks go. We tested
  kept copper on two small boards only (ecc83 and pic_programmer), not on the benchmark set.
- **Teardrops.** The router makes no teardrops itself. KiCad makes the ones that the board's settings ask for when it checks the
  output. Without that check, add them in KiCad with **Edit** > **Edit Teardrops...**. We did not test boards that KiCad 7 wrote.
- **Chosen nets.** `--only-nets` and `--skip-nets` choose nets, not an area of the board. A new track can cut the pour of a net
  that you left out. The router does not repair that pour. It reports the connections that opened. The router also does not keep room
  for the nets that you route later: route the difficult nets first. We tested the options on small boards only.
- **Drawn copper.** A track may cross a copper shape that is drawn on the board, or run beside it, only if the track and
  the shape have the same net. The router keeps all tracks away from the drawn copper of a footprint, because KiCad gives it no net
  and reports a clearance error. A pad that such copper covers can stay open. Vias keep clear of all drawn copper. Details:
  [reasons for open connections](design/OPEN_REASONS.md#which-drawn-copper-a-track-may-touch).
- **Vias.** Through vias only. A kept blind or buried via is an obstacle on its own layers, and no new via comes
  near its hole. The router uses more vias than a designer: 63 against 41 on machdyne-werkzeug, with the
  via clean-up pass.
- **Rules files.** The GPU router reads a rules file (`-c`) and guides (`--guides`), with these limits:
  - A keep-away holds for tracks, vias and pads of the two sides. If two pads of the parts are nearer than the
    distance, KiCad reports them: the router cannot move pads.
  - Length groups get bumps after routing, at most 32 for each net, each at most 1 mm out from the track. A group that
    needs more length, or that has no straight run with room, stays out of its skew. KiCad DRC then reports it.
    The bumps come after the search, also when the search used all the time (at most 30 seconds more). A group with an
    open connection gets none.
  - One width serves all layers. A current on a board with inner layers is sized for an inner layer, so outer tracks
    are wider than they need to be.
  - `lock_on_success` holds a net like a differential pair: the router releases it when another connection has no
    legal way. Guides are soft costs, not hard limits.
  - `mode_pref`, `anchors` and `weights` (guides) are refused.
  - `via_necks` treats each via as a through via, and measures on the input board's pour fills. Two vias that break
    the rule together are found only after routing: one connection then routes again, and stays open if it still
    breaks the rule.
  - We tested the rules file on the SI test board and the guides on one net of it, on CPU only.
- **Big boards.** Dense boards take longer (`--budget` is the limit). Large FPGA, SoC and BGA boards are not
  qualified.
- **Platforms.** Linux and WSL2 are tested. Native Windows has done full runs on one Windows 11 laptop. Native Linux and
  macOS have no full run yet.
  The schematic and the frame must be KiCad 10. Copperway upgrades older frames to KiCad 10 on a copy.

Known gaps and open work: [GAPS](design/GAPS.md).
