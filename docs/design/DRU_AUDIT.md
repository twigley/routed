# pcbroute: custom rules / board settings audit (read-only)

Status: reference, audit of 2026-12-06. File:line references are from that date and have drifted. One finding is
out of date: the GPU router now reports skipped rules at run time (see "Run-time reporting of skipped rules" below).
Everything else was not re-checked on 2026-12-09.

Paths relative to the repository's `pcbroute/` package. Two routers exist; `pcbroute auto` defaults to --router portfolio (cli.py:504).
- GPU router (router/board.py + router/route.py): reads .kicad_pro / .kicad_dru itself. Everything below is about this one unless marked PNS.
- Portfolio (executor/worker.py + patched KiCad PNS engine): the patch (third_party/patches/pcbworld-engine-0001-router-rules.patch) makes PNS load <project>.kicad_dru, so PNS evaluates rules with KiCad's own DRC engine (full condition language, as far as PNS consults each constraint: PNS itself only consults clearance/hole/width/via/diff-pair type constraints; unclear for the rest). Not audited line by line. constraints/writeback.py:93-119 adds prt_* netclasses + keep-away/skew rules and copies user .kicad_dru (drop_rules removes rules containing "?." layers, writeback.py:49-66, SILENTLY, for the 9.0.8 engine).

## Table (GPU router)
Status: H = honoured, R = read but not (fully) used, N = not read.

| Item | Status | Where / what happens |
|---|---|---|
| Default netclass clearance | H | board.py:_rules 390 -> Rules.clearance; used grid.py/route.py kernels |
| Other netclass clearance (per net) | H | board.py:286-291 _net_clearances, set at board.py:484 (net_clr); Rules.clr board.py:68; max of classes if net in several |
| Netclass membership via patterns / assignments / class net list | H | board.py:269-283; wildcard+regex constraints/engine.py:29-40. Netclass `priority` ignored: net in several classes takes the LARGEST clearance/width, not KiCad's lowest-priority-number class |
| Default netclass track width | R, capped | board.py:386-389: min(default width, 0.25) then raised to min_track_width. A 0.5 mm Default width is silently routed at 0.25 |
| Non-Default netclass track width | H (partial) | board.py:486 net_width -> route.py:146 self.width; only if > board track. Narrower class widths are not applied (board uses 0.25 / neck); widths are "wherever it fits" (route.py:255, necking) so a net may be narrower than its class where it necks |
| Power width heuristic | invented | route.py:146 nets named like supplies get 2x track (0.5-1.0 mm) with no rule behind it |
| min_track_width (board setup) | H | board.py:389-392 (track, neck; neck floor 0.127 mm) |
| Default via diameter/drill | R, overridden | board.py:393-401: Default via >0.6 is replaced by 0.6 / 0.5 mm if fits within board minimums. ONE via for the whole board |
| Per-netclass via_diameter/via_drill | N | Not read anywhere in router/ or board.py (grep via_diameter only hits board.py:393-394 for Default). All vias are Rules.via_d/via_drill, written at route.py:1344 |
| min_via_diameter, min_through_hole_diameter, min_via_annular_width | H | board.py:395-403 |
| min_clearance | H | board.py:390 |
| min_copper_edge_clearance | H | board.py:407-409 (0 -> 0.3 EDGE_FLOOR); used grid.py:376 |
| min_hole_clearance / min_hole_to_hole | H | board.py:410-411; grid.py:228-238, route.py:135-156 |
| min_microvia*, blind/buried, min_through_hole for pads, min_text, min_silk_clearance, min_resolved_spokes, copper_edge to silk etc | N | not read |
| Netclass diff_pair_width / diff_pair_gap | N (GPU) | not read in board.py; GPU router pairs are guessed from net NAMES (_P/_N, +/-, DP/DM: router/quality.py:33) and routed side by side with no gap taken from rules (route.py:864+). PNS: plan["diff_pairs"] gap (executor/worker.py:121-124) and prt_ netclass diff_pair_gap (writeback.py:41-43) |
| Netclass uvia, pcb_color, wire/bus width, line_style | N | cosmetic or unsupported |
| Tuning profiles (KiCad 10) per-layer max width | H | board.py:490-502 -> net_layer_max -> route.py:1228,1244 |
| .kicad_dru `clearance` + NetClass/NetName/Net == 'x' | H (approx) | board.py:_dru 320-338. Conditions are regex-SCANNED, not evaluated (docstring 299-301). Only `==` forms; `!=`, `||`/`&&` structure, `in`, parentheses ignored (all `==` hits are unioned) |
| `clearance` + A.Type / B.Type == track/via/pad (pad_Type) | H (approx) | board.py:340-352 -> pair_clr. `A.Type != 'pad'` special-cased 331-335 |
| `clearance` min only | R | only `(min ...)` read (board.py:307); `opt`/`max` ignored. Relaxation rules (min lower than board) ignored => stricter than KiCad (may leave routing impossible, not DRC-fail) |
| `hole_clearance`, `hole_to_hole`, `edge_clearance` rules | H but GLOBAL | board.py:311-318: any such rule, whatever its condition, raises the whole board's value (e.g. an edge rule scoped to one connector area raises edge for all) |
| `clearance` with A.insideArea / intersectsArea / A.Layer / A.Reference / A.Name / A.Pad_Type (only as above) / component-class | N | rules with no net names and no Type fall through: `hit` empty and no types -> `ty["A"]`/`ty["B"]` empty => `a_,b_` empty => nothing. If cond has no Type either, silently dropped. A.Layer / insideArea conditions are not evaluated at all (a layer-scoped or area-scoped clearance is either applied board-wide via net names or dropped) |
| `track_width` rule (min/max) | N | not read; board width per net is netclass-derived only. A rule requiring a min width on a netclass is not honoured |
| `via_diameter`, `hole_size`, `annular_width` rules | N | via is fixed board-wide, rule ignored (hole_size / via_diameter rules can make the one via illegal) |
| `diff_pair_gap`, `diff_pair_uncoupled`, `length`, `skew`, `via_count`, `bridged_mask`, `silk_clearance`, `courtyard_clearance`, `physical_*`, `text_*`, `zone_connection`, `thermal_relief_gap`, `thermal_spoke_width`, `min_resolved_spokes`, `assertion`, `disallow` | N | _dru only branches on hole_clearance, hole_to_hole, edge_clearance, clearance (board.py:311-326); every other constraint type is skipped with `continue`/no branch, no log. (PNS path: skew written by writeback.py:dru_rules ~75-80 and length tuning via plan["length_groups"], executor/worker.py:349,572) |
| `disallow track/via/pad/zone/footprint` rules | N | not read (disallow is a constraint; skipped). Only physical `(keepout)` zones are used |
| Rule priority / ordering (later rule wins) | N | all rules max-merged (max()), never overridden |
| Rule `(layer ...)` clause | N | ignored |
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
| Pad-level clearance override (pad (clearance ..)) | H | Pad.clearance used grid.py:237, escape.py:80,104 |
| Footprint/pad solder-mask margin, mask min width | H | board.py:mask_exp/mask_web, grid.py:273 |
| Board edge clearance from Edge.Cuts only | H | grid.py:376 |

## Single via size?  CONFIRMED
Rules.via_d / via_drill (board.py:~52-53) are set once from the Default netclass and board minimums (board.py:393-403). No per-net via size exists anywhere in Rules (net_clr, net_width, net_pad_clr, pair_clr, net_layer_max only). Every via written is `(size via_d)(drill via_drill)` (route.py:1344). Per-netclass via_diameter/via_drill (the .kicad_pro classes) and `via_diameter`/`hole_size` DRU rules are not read. A Default via larger than 0.6 mm is actively shrunk to 0.6/0.5 (board.py:396-400) -- so a board whose Default via is 0.8/0.4 gets 0.6/0.3 vias. If a netclass or rule demands bigger vias for power (min via_diameter in a DRU rule) the result fails DRC.

## Run-time reporting of skipped rules
**Update 2026-12-09: fixed for the GPU router.** `Rules.skipped` (router/board.py) collects one sentence per rule or
setting not honoured (unused constraint types, conditions applied board-wide, Default track width capped, Default via
shrunk, netclass via sizes, differential pair settings, keepouts the router cannot enforce). The router prints each as
`warning: ...` at the start of a run and writes the list to `report.json` as `skipped_rules`
(`out/best/report.json` for `pcbroute auto`). Not covered by it: the PNS/portfolio path (below). The text that follows
is the original finding, kept for the record.

Original finding (2026-12-06): No. The GPU router has no log/warn in router/board.py (grep for warn/log/print: none). _dru skips unknown constraint types, unevaluated conditions and relaxations silently (docstring "shortcut" comment board.py:299-301 only documents it). Only the post-hoc kicad-cli DRC (route.py:1432-1440, report.json `kicad_drc.routing_by_type`) reveals consequences, and only for rules KiCad enforces. The one explicit refusal: `auto --router gpu` rejects -c/--constraints, --guides and existing tracks without --rip-existing (cli.py:223-234). On the PNS/portfolio path drop_rules (writeback.py:49-66, called ~112) silently removes user rules containing "?." layer names (silkscreen/text rules).

## Top gaps (could give DRC-failing or wrong board, GPU router)
1. One via for the whole board; per-netclass via sizes and via_diameter/hole_size rules ignored; Default via >0.6 shrunk. (board.py:393-403, route.py:1344)
2. Netclass track widths: Default capped at 0.25 mm (board.py:386-389); non-Default only when wider and "wherever fits" (necks to min width) -> nets below class width / below a `track_width` DRU min -> DRC track_width errors. track_width rules not read.
3. Condition language is regex-scanned: area (insideArea), layer, reference, `!=`, `||`/`&&`, priorities not evaluated; scoped rules either become board-wide or vanish; any later-rule override ignored (max-merge). Unscoped hole/edge rules apply board-wide.
4. diff_pair_gap / uncoupled / length / skew / via_count / disallow / zone_connection / thermal / silk / courtyard rules not read; diff pairs identified by net-name guess, gap not from rule (route.py:864, quality.py:33).
5. Keepout "no pads"/"no footprints" not read; netclass priority ignored (largest value used, not KiCad's priority class).
6. No user-visible warning for any of the above. (Fixed since for the GPU router: `skipped_rules`, see above.)
