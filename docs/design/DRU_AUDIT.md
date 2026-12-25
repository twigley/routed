# Copperway: audit of custom rules and board settings

Status: reference, audit of 2026-12-06. The file and line references are from that date and have moved. One finding is
out of date: the GPU router now reports skipped rules at run time (see "Run-time reporting of skipped rules" below).
We did not check the other findings again on 2026-12-09. The lines on net class clearance, class priority, via size and
pad clearance are from 2026-12-24 (see [Clearances as in KiCad](#clearances-as-in-kicad)).

This audit is read-only. It lists which settings of `.kicad_pro` and `.kicad_dru` the router honors, reads or skips.

Paths are relative to the `copperway/` package. Two routers exist:

- **GPU router** (`router/board.py` and `router/route.py`). It reads `.kicad_pro` and `.kicad_dru` itself. It is the
  default of `copperway auto` (`--router gpu`). Everything below is about this router, unless marked PNS.
  *Correction: the first version of this audit said that `copperway auto` defaults to `--router portfolio`. That was
  wrong at the time of this edit. The default is `gpu`. A rules file (`-c`), `--guides` or a board with tracks (without
  `--rip-existing`) switch the run to `portfolio`, with a note.*
- **Portfolio** (`executor/worker.py` and a patched KiCad PNS engine). The patch
  `third_party/patches/pcbworld-engine-0001-router-rules.patch` makes PNS load `<project>.kicad_dru`. So PNS evaluates
  rules with the DRC engine of KiCad, with the full condition language. PNS itself asks only for the constraint types
  clearance, hole, width, via and diff-pair. It is unclear how it handles the others. We did not audit this router line
  by line. `constraints/writeback.py:93-119` adds `prt_*` netclasses and keep-away and skew rules, and copies the
  `.kicad_dru` of the user. `drop_rules` (`writeback.py:49-66`) removes, **without a message**, rules that contain
  `?.` layers, for the 9.0.8 engine.

## Table (GPU router)

Status codes: H = honored, R = read but not (fully) used, N = not read. In the table, "net width" means the track width of a
net, and "PNS" means the push-and-shove router of KiCad.

| Item | Status | Where / what happens |
|---|---|---|
| Default netclass clearance | H | board.py:_rules 390 -> Rules.clearance; used grid.py/route.py kernels |
| Other netclass clearance (per net) | H | `_net_clearances` -> `Rules.net_clr`, `Rules.clr`. Since 2026-12-24 also where it is less than Default's, down to the board minimum. Between two nets the larger value counts |
| Netclass membership via patterns / assignments / class net list | H | board.py:269-283; wildcard+regex constraints/derive_rules.py:29-40. Since 2026-12-24 a net in several classes takes each value from the class with priority, as in KiCad (`ranked_classes`, `class_value`). Before, it took the largest value |
| Default netclass track width | R, capped | board.py:386-389: min(default width, 0.25) then raised to min_track_width. A 0.5 mm Default width is silently routed at 0.25 |
| Non-Default netclass track width | H (partial) | board.py:486 net_width -> route.py:146 self.width; only if > board track. Narrower class widths are not applied (board uses 0.25 / neck); widths are "wherever it fits" (route.py:255, necking) so a net may be narrower than its class where it necks |
| Power width heuristic | invented | route.py:146 nets named like supplies get 2x track (0.5-1.0 mm) with no rule behind it |
| min_track_width (board setup) | H | board.py:389-392 (track, neck; neck floor 0.127 mm) |
| Default via diameter/drill | R, overridden | board.py:393-401: Default via >0.6 is replaced by 0.6 / 0.5 mm if fits within board minimums. ONE via for the whole board |
| Per-netclass via_diameter/via_drill | H | `Rules.net_via` (this line said N until 2026-12-24: out of date since the net class changes of December 2026) |
| min_via_diameter, min_through_hole_diameter, min_via_annular_width | H | board.py:395-403 |
| min_clearance | H | board.py:390 |
| min_copper_edge_clearance | H | board.py:407-409 (0 -> 0.3 EDGE_FLOOR); used grid.py:376 |
| min_hole_clearance / min_hole_to_hole | H | board.py:410-411; grid.py:228-238, route.py:135-156 |
| min_microvia*, blind/buried, min_through_hole for pads, min_text, min_silk_clearance, min_resolved_spokes, copper_edge to silk etc | N | not read |
| Netclass diff_pair_width / diff_pair_gap | N (GPU) | not read in board.py; GPU router pairs are guessed from net NAMES (_P/_N, +/-, DP/DM: router/quality.py:33) and routed side by side with no gap taken from rules (route.py:864+). PNS: plan["diff_pairs"] gap (executor/worker.py:121-124) and prt_ netclass diff_pair_gap (writeback.py:41-43) |
| Netclass uvia, pcb_color, wire/bus width, line_style | N | cosmetic or unsupported |
| Tuning profiles (KiCad 10) per-layer max width | H | board.py:490-502 -> net_layer_max -> route.py:1228,1244 |
| .kicad_dru `clearance` + NetClass/NetName/Net == 'x' | H (approx) | board.py:_dru 320-338. Conditions are regex-SCANNED, not evaluated (docstring 299-301). Only `==` forms; `!=`, `||`/`&&` structure, `in`, parentheses ignored (all `==` hits are unioned). Since 2026-12-23, names on both sides give a clearance between the two groups only (`Rules.apart`, `router/apart.py`), and their `==`, `!=`, `!`, `&&`, `||` and brackets are evaluated. KiCad 10 never finds `A.Net == 'x'` true (use `A.NetName`): the router keeps the rule and warns |
| `clearance` + A.Type / B.Type == track/via/pad (pad_Type) | H (approx) | board.py:340-352 -> pair_clr. `A.Type != 'pad'` special-cased 331-335 |
| `clearance` min only | R | only `(min ...)` read (board.py:307); `opt`/`max` ignored. Relaxation rules (min lower than board) ignored => stricter than KiCad (may leave routing impossible, not DRC-fail) |
| `hole_clearance`, `hole_to_hole`, `edge_clearance` rules | H but GLOBAL | board.py:311-318: any such rule, whatever its condition, raises the whole board's value (e.g. an edge rule scoped to one connector area raises edge for all) |
| `clearance` with A.insideArea / intersectsArea / A.Layer / A.Reference / A.Name / A.Pad_Type (only as above) / component-class | N | rules with no net names and no Type fall through: `hit` empty and no types -> `ty["A"]`/`ty["B"]` empty => `a_,b_` empty => nothing. If cond has no Type either, silently dropped. A.Layer / insideArea conditions are not evaluated at all (a layer-scoped or area-scoped clearance is either applied board-wide via net names or dropped) |
| `track_width` rule (min/max) | N | not read; board width per net is netclass-derived only. A rule requiring a min width on a netclass is not honoured |
| `via_diameter`, `hole_size`, `annular_width` rules | N | via is fixed board-wide, rule ignored (hole_size / via_diameter rules can make the one via illegal) |
| `diff_pair_gap`, `diff_pair_uncoupled`, `length`, `skew`, `via_count`, `bridged_mask`, `silk_clearance`, `courtyard_clearance`, `physical_*` (since 2026-12-23 `physical_hole_clearance` between a via and an SMD pad is read), `text_*`, `zone_connection`, `thermal_relief_gap`, `thermal_spoke_width`, `min_resolved_spokes`, `assertion`, `disallow` | N | _dru only branches on hole_clearance, hole_to_hole, edge_clearance, clearance (board.py:311-326); every other constraint type is skipped with `continue`/no branch, no log. (PNS path: skew written by writeback.py:dru_rules ~75-80 and length tuning via plan["length_groups"], executor/worker.py:349,572) |
| `disallow track/via/pad/zone/footprint` rules | N | not read (disallow is a constraint; skipped). Only physical `(keepout)` zones are used |
| Rule priority / ordering (later rule wins) | N | all rules max-merged (max()), never overridden |
| Rule `(layer ...)` clause | Partly | a clearance rule for inner layers only does not raise the clearance to SMD pads. Else the clause is ignored: the rule applies on every layer |
| Units in constraints | H | mm / mil / um / in, board.py:304,334 (no `in` shorthand issues; `"` not handled) |
| Comments, (version) | H | comment lines stripped board.py:303; sexpr parse errors -> exception (unclear: would abort load) |
| Keepout zone: no tracks | H | board.py:~437-445, applied grid.py:252-258 |
| Keepout: no vias | H | same |
| Keepout: no copperpour | H | board.py:446-447 -> no_pour, grid.py:162 (plane fill model) |
| Keepout: no pads / no footprints | N | `no.get("pads")`, `"footprints"` never read (board.py:~441-446). A footprint/pad keepout does not bound the router (GPU router does not move parts anyway; KiCad DRC would flag) |
| Keepout layer set | H | _layers(z.child layer(s)) |
| Rule area with no keepout (placement-only / "no constraints") | H (ignored correctly) | board.py:~425 only polygon zones with nets are zones |
| Zone connection / thermal / clearance / min_thickness per zone | R | only min_thickness used: rules.zone_min board.py:~519, route.py:1146 |
| Zone priority | H | board.py zones prio; planes() cuts |
| Pad-level and footprint-level clearance override (pad (clearance ..)) | H since 2026-12-24 | `Rules.own`, used in grid.py, escape.py and why.py. Before, this line said H, but it was wrong: the router took the largest of the pad's value and the net class values, so a smaller value on the pad had no effect |
| Footprint/pad solder-mask margin, mask min width | H | board.py:mask_exp/mask_web, grid.py:273 |
| Board edge clearance from Edge.Cuts only | H | grid.py:376 |

## Clearances as in KiCad

We asked KiCad 10.0.6 on 2026-12-24: small boards with two items too close, and the clearance that its DRC names in the
error. The tests in `tests/test_clearance_like_kicad.py` repeat this where `kicad-cli` is installed.

| Case | What KiCad takes |
|---|---|
| One item is a pad with a clearance of its own | This value. It replaces the net class values and the `clearance` rules of the `.kicad_dru`, also where it is smaller |
| Both items have one | The larger of the two |
| The value is below the board minimum (`min_clearance`) | The board minimum |
| The pad and its footprint both have one | The pad's. The footprint's counts only for pads without one |
| 0 on the pad | No clearance of its own. In boards of KiCad 9 and later, it also hides the footprint's value. In older boards it does not |
| Copper drawn in a footprint with a clearance of its own | The net class value: the footprint's clearance is for its pads only |
| Hole clearance beside such a pad | The larger of the pad's value and the board minimum for holes |
| Net class with less than Default | Its value, down to the board minimum. Between two nets, the larger of the two classes. An item with no net counts as Default |
| Net in several classes | For each value (clearance, track width, via diameter, drill, pair gap): the class with the lowest `priority` number that sets it, then the first by name. A class without a number goes first. In a project of KiCad 8 or older, the order of the file counts |
| Custom rule below the board minimum | The rule's value. The router ignores such a rule (it is stricter) |

The router differs from KiCad on purpose in these points:

- A clearance from a rules file (`-c`), or from a voltage in a net name, holds beside a pad with a smaller value too. In
  KiCad the pad's value wins, so its DRC does not report such a place.
- The fab minimum and 0.05 mm are a floor for every value.
- The grid pitch still follows the clearance of Default. A class with less does not make the grid finer.
- A `hole_clearance` rule holds beside a pad with a clearance of its own. In KiCad the pad's value replaces the rule.

Not read: a tuning profile takes the smallest width of all classes of the net, not the one with priority.

## One via size for the whole board: confirmed

*Out of date: since December 2026 a net class sets the via size of its nets (`Rules.net_via`).*

`Rules.via_d` and `via_drill` (`board.py:~52-53`) are set once from the Default netclass and the board minimums
(`board.py:393-403`). Rules has no via size for a single net. It has only `net_clr`, `net_width`, `net_pad_clr`,
`pair_clr` and `net_layer_max`. Every via that the router writes is `(size via_d)(drill via_drill)` (`route.py:1344`).

- The router does not read the per-netclass `via_diameter` and `via_drill` of the `.kicad_pro` classes. It also does not
  read the `via_diameter` and `hole_size` rules of a `.kicad_dru`.
- The router shrinks a Default via larger than 0.6 mm to 0.6/0.5 (`board.py:396-400`). So a board with a Default via of
  0.8/0.4 gets 0.6/0.3 vias.
- If a netclass or a rule asks for bigger vias on power nets (for example a min `via_diameter` in a DRU rule), the
  result fails DRC.

## Run-time reporting of skipped rules

**Update 2026-12-09: fixed for the GPU router.** `Rules.skipped` (`router/board.py`) collects one sentence for each rule
or setting that the router does not honor. The list covers:

- unused constraint types
- conditions applied board-wide
- a Default track width that was capped
- a Default via that was shrunk
- netclass via sizes
- differential pair settings
- keepouts that the router cannot enforce

The router prints each sentence as `warning: ...` at the start of a run. It writes the list to `report.json` as
`skipped_rules` (`out/best/report.json` for `copperway auto`). This list does not cover the PNS (portfolio) path. The
text after this paragraph is the original finding, kept as a record.

Original finding (2026-12-06): the GPU router had no log or warning in `router/board.py` (a search for warn, log and
print found nothing). `_dru` skipped unknown constraint types, conditions it did not evaluate, and relaxations without
a message. Only a comment in the code (`board.py:299-301`) documented this. Only the DRC of `kicad-cli` after the
run (`route.py:1432-1440`, `report.json` `kicad_drc.routing_by_type`) showed the consequences, and only for rules that
KiCad enforces.

The one explicit refusal: `auto --router gpu` rejects `-c`/`--constraints`, `--guides` and existing tracks without
`--rip-existing` (`cli.py:223-234`). On the PNS path, `drop_rules` (`writeback.py:49-66`, called near line 112)
removes user rules with `?.` layer names (silkscreen and text rules) without a message.

## Top gaps in the GPU router

These gaps can give a board that fails DRC or is wrong.

1. One via for the whole board. The router ignores per-netclass via sizes and the `via_diameter` and `hole_size` rules.
   It shrinks a Default via larger than 0.6 mm (`board.py:393-403`, `route.py:1344`).
2. Netclass track widths. The router caps the Default width at 0.25 mm (`board.py:386-389`). A non-Default width applies
   only when it is wider than the board track, and only "wherever it fits" (it necks down to the minimum width). So a
   net can be thinner than its class, or thinner than the minimum of a `track_width` DRU rule. This gives DRC
   `track_width` errors. The router does not read `track_width` rules.
3. The router scans conditions with regular expressions. It does not evaluate `insideArea`, layer, reference, `!=`,
   `||`, `&&` or priorities. A scoped rule becomes board-wide or disappears. The router ignores any override by a later
   rule (it takes the maximum of all rules). Unscoped hole and edge rules apply to the whole board.
4. The router does not read `diff_pair_gap`, `diff_pair_uncoupled`, `length`, `skew`, `via_count`, `disallow`,
   `zone_connection`, thermal, silk and courtyard rules. It finds differential pairs by guessing from net names. The
   gap does not come from a rule (`route.py:864`, `quality.py:33`).
5. The router does not read the keepouts "no pads" and "no footprints". It ignored the netclass
   priority until 2026-12-24.
6. There was no warning for any of these gaps. This is fixed for the GPU router: see `skipped_rules` above.
