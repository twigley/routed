# Reference

Updated 2026-12-21. Run `copperway <command> --help` for every option.

## Commands

```bash
copperway auto board.kicad_sch --frame board.kicad_pcb -o out/   # schematic and your floorplan (the usual case)
copperway auto board.kicad_sch --layers 4 --both-sides -o out/   # schematic only: outline sized by the tool
copperway auto board.kicad_pcb -o out/ [--keep-tracks all|locked] # placed board: route only
copperway auto board.kicad_pcb --skip-nets "USB_*" -o out/       # placed board: leave some nets out
copperway place board.kicad_sch --frame board.kicad_pcb -o placed/   # placement only
copperway import board.PcbDoc -o out/                            # board of another tool -> out/import/board.kicad_pcb
copperway verify out/best/board.kicad_pcb [--strict] [--schematic board.kicad_sch] [--fab jlcpcb|pcbway|none] [-c rules.yaml] [--critical-nets nets.json]
copperway report out/                                            # the result in words
copperway ui                                                     # local web page
```

`copperway auto` takes a schematic (`.kicad_sch`: place, then route) or a placed board (`.kicad_pcb`: route only).
`auto` routes with the GPU router. It is the only router. It takes a rules file (`-c rules.yaml`) and a guides file
(`--guides guides.yaml`). See
[Give rules that KiCad does not hold](USER_GUIDE.md#give-rules-that-kicad-does-not-hold-rules-file). It reads
`via_necks` in a rules file ([Via necks](USER_GUIDE.md#via-necks)). It refuses, by name, the guides keys that it does
not use (`mode_pref`, `anchors`, `weights`).
Without `-c`, the router takes one kind of rule from net names: a net whose name states more than 30 V (`+48V`)
gets the IPC-2221B clearance for it, where that is more than its KiCad net class gives. The router prints each such
rule and lists it in `rule_audit.rules_file`. `-c none` turns this off.
`auto` also takes a board of another tool (Altium, Eagle, PADS, Allegro, EasyEDA, gEDA). They import it with
`kicad-cli pcb import` into `<output>/import/` and print warnings about missing rules, outline or nets. The import needs
KiCad 10 or newer and stops with a message when `kicad-cli` is too old or missing. `copperway import` does only the import
and the check. The rules that KiCad writes (`.kicad_pro`, `.kicad_dru`) are copied next to the imported board. If it
writes none, Copperway uses its defaults and says so. See [Start from a board of another tool](USER_GUIDE.md#start-from-a-board-of-another-tool).

| Option | Meaning |
|---|---|
| `--frame F.kicad_pcb` | The board with your outline and placed parts. Parts on the board are pinned. Parts in KiCad's pile outside the outline are placed by Copperway |
| `--hint` | With `--frame`, allow unlocked parts to move. Lock parts with strict mechanical requirements in KiCad. The outline stays fixed by default |
| `--allow-outline-growth` | Requires schematic `auto` with `--frame --hint`. Try 10% and 20% enlargement on free sides of eligible rectangular frames. Review `outline_delta_mm` |
| `--fp-board` | Use this board as a footprint source for schematic placement before consulting libraries |
| `--budget 30m` | Time budget for `auto` (default 30m). Placement uses part of the budget. The router accepts less than 60 seconds |
| `--json` | For `auto`, write one JSON result to stdout and progress to stderr |
| `--layers N`, `--both-sides` | Schematic without a frame: copper layers (default 2), and parts allowed on the bottom |
| `--fab` | See "Fab minimums" below |
| `--keep-tracks all\|locked` | Placed board: the existing tracks, arcs and vias to keep. `all` (the default) keeps every one. `locked` keeps only the items that are locked in KiCad, and replaces the others. See "Kept copper" below |
| `--rules-from-copper auto\|off` | Where the board has no project rules, take the track width, via size and clearance from the tracks and vias that it already has. `auto` is the default. `off` uses the router's defaults. See "Rules from the existing copper" below |
| `--rip-existing` | Placed board: remove the existing tracks first. The router still keeps the locked ones: this is the same as `--keep-tracks locked`. Do not combine it with `--keep-tracks all` |
| `--only-nets PATTERN` | Placed board: route only the nets that match. Repeat the option for more patterns. See [Chosen nets](#chosen-nets) |
| `--skip-nets PATTERN` | Placed board: leave the nets that match out, and route the rest. With both options, the run routes the nets of `--only-nets` without those of `--skip-nets` |

The time budget is approximate: the writes and the final checks can finish after the deadline. All calls of KiCad's DRC
after the routing share one limit: as long as the budget, but at least 2 minutes. If less than that is left, a check
that the result needs still gets 1.5 times as long as the first check took. The progress line says `waiting for KiCad`
and shows the time that is left. If the first check does not finish, the board is written and the result is
`NOT CHECKED`. If a later check does not finish, Copperway keeps the last board that KiCad checked.
If time runs out between attempts, `auto` keeps the best completed route.

**Stop a run.** Ctrl+C during `auto` or `revise` brings the end of the time budget forward. The negotiation ends after the
current batch of searches, the router has at most 30 seconds more to settle and tidy, and the run then writes and checks
the board as at the end of the budget. No new placement attempt starts. The web page does the same through a file: the run
looks for the file named in the environment variable `COPPERWAY_STOP_FILE`, so this works on Windows and on Linux. `Copperway
place`, `import` and `verify` have no such stop: Ctrl+C ends them.

| When the stop comes | Result | Exit code |
|---|---|---|
| During the search or the final checks | The board, with `stopped` in both reports | 0 if the board is clean, else 2 |
| Before the first track, with a routed board from an earlier attempt | That board, with `stopped` in `out/report.json` | 0 if the board is clean, else 2 |
| Before the first track, with no routed board | None. A schematic run writes `out/report.json` with the `reason` | 130 |
| A second Ctrl+C | None. The temporary folders are removed | 130 |

Schematic runs limit the optional placement iterations of each attempt: they stop at 40 % of the time left at the start
of the attempt, at most 600 seconds, and always keep a third of the time left (up to 30 seconds) for routing. For a
300-second budget, the first attempt stops its iterations after 120 seconds. If the limit stops the iterations,
`placement_limited` is `true` in `placement.json` and the router gets all the time that is left. After the limit, the
placer stops the detailed moves (`refine`, `tidy`) and starts no repeat legalisation pass. The layout stays legal, and
the parts that no pass could place stay in the `unplaced` list. The first legalisation pass can still
use the reserve, because it gives the legal layout. It has a hard limit too: at most 15 seconds before the end of the
budget, the placement stops with an error if not all parts have a legal spot. A call of `kicad-cli` gets the time that
is left, but at least 20 seconds. `copperway place` has no budget, so it has no limit. Inspect `placement_s`,
`route_wall_s`, `budget_expired` and the unplaced list on each relevant attempt.

For schematic input, `place` and `auto` check the written placement with KiCad before routing.
Open connections are expected here. Missing footprints, unplaced parts and position-dependent
errors involving a movable part block that placement. Examples include a pad short between
parts and a movable pad too close to the board edge. `auto` can retry when time permits.
Conflicts entirely within a footprint or among fixed items, footprint type mismatches,
starved thermals, parity findings and errors without a known movable item remain in the
report and do not prevent routing. A missing footprint assignment requires a schematic change.
`place` retains the diagnostic board and `placement.json` and exits with 2 for an invalid
placement. A missing or unreadable KiCad result is an operational failure (exit 1 if no
earlier route was selected). These checks apply to generated placements. Supplying an
existing board directly to `auto` uses the board routing workflow.

Inside `kicad_check`, `status` describes the full check and can be `failed` on a routable
placement. `error_counts` includes all errors. `blocking_error_counts` and
`nonblocking_error_counts` split the totals. `blocking_error_indices` gives zero-based
positions in `errors`. Inspect `ignored_checks` too. An error can include item references and
`placement_origin`. An item retained from the frame can still conflict with a newly
placed part. Use the full error and its coordinates to identify the conflict.

Placement uses the schematic project's net classes for pad spacing. For pads on different
nets, the larger applicable clearance wins. If a net matches several classes, the class
with priority sets the clearance, as in KiCad. A class or a pad with less than the Default clearance does not bring parts closer. The board minimum, Default clearance, supplier
floor and local pad constraints still apply. Final KiCad DRC remains necessary for custom
rules and geometry that the placer estimates.

`auto` exits with 0 when routing passes, the selected fab has no violations, and the board meets each rule of your
rules file. It exits with 2 for an incomplete route, a routing error, a fab violation, a rule that is not met or no
placement. Check `board_clean` separately for errors elsewhere on the board.
It exits with 3 if `--only-nets` or `--skip-nets` left nets out and the chosen nets passed. Such a run never exits with 0.
By default, `verify` bases its exit code on DRC and on the rules file. Read its practice checks for fab violations.
It takes the rules file from `-c`, or from the `report.json` beside the board. `-c none` leaves these rules out.

## Strict verification

For automated checks, run `copperway verify out/best/board.kicad_pcb --strict --fab jlcpcb`.
The default profile is JLCPCB. The JSON field `ok` follows the command exit code.

| Exit | Meaning with `--strict` |
|---|---|
| 0 | Whole-board KiCad DRC and the selected fab check passed. |
| 1 | A required check could not run or its result was missing. Check the diagnostic on stderr. |
| 2 | A check failed or you disabled the fab check with `--fab none`. |

`checks.kicad_cli` and `checks.fab` show the status of each check. `copper` gives the track segments, vias and track
length from Copperway's own board reader, and KiCad DRC gives the errors and open connections. Cost and layout advice do not block a pass. Check the scope in `practice.fab_coverage`.
The limits cover only the selected fabrication profile. They cannot establish product compliance.

Strict verification stages a writable copy with the board's project and custom rules. KiCad refills zones
and saves that copy for the other checks. The JSON fields `refilled` and `kicad_cli.ignored_checks` describe coverage.
Use `--schematic path/to/design.kicad_sch` to request KiCad parity. Include relative child sheets under the
schematic directory. Inspect `parity.status` and `parity.items`. Parity errors fail verification. Warnings
remain visible. With no schematic the status is `not_requested`.

## Critical nets

Use `verify --critical-nets nets.json` with exact KiCad net names. Each signal needs a distinct reference net.
Omit `layers` to allow all copper layers. For example, this file checks the clock on the front layer.

```json
{"CLK": {"reference": "GND", "layers": ["F.Cu"]}}
```

With KiCad CLI available, the tool refills a copy first. The advisory check samples track centrelines at intervals
of at most 0.1 mm. It checks for the specified reference net in saved fills on an adjacent layer.
`critical_nets.nets` gives the first uncovered point on each affected segment, layer exceptions and via locations.
Missing tracks, an inconsistent or missing copper stack-up, or missing adjacent fills leave the result uncertain.
Read `unknown` even when another issue sets the status to `review`. A `covered_samples` result cannot prove
plane continuity or a return path at a via. Findings do not affect strict verification.
See [supplier and electrical checks](design/SUPPLIER_ELECTRICAL.md) for explicit pair, skew, impedance and
reference layer targets, supplier assumptions, and advisory mask and assembly checks.

## KiCad's check and your libraries

`kicad-cli` loads all libraries of your global library tables at each start. For its own checks, Copperway starts it with
a temporary settings folder that has empty tables. The check then takes about half the time. Your KiCad settings do not
change. The project's own library table, design rules, severities and text variables still count, and so does your
`kicad_advanced` file.

- These checks do not compare footprints with their libraries (`lib_footprint_issues`, `lib_footprint_mismatch`).
  `copperway verify` does, with your own settings. So does every check of a project that makes one of the two an error.
- If KiCad crashes or writes no complete report with this folder, Copperway repeats the check with your own settings.
- The export of the netlist, the import of boards and the search for footprints always use your own settings.

## Placement diagnostics

Three optional experiments test shared routing capacity, pad alignment and power anchors.
See the [benchmark protocol](design/BENCHMARK_PROTOCOL.md) for independent switches and comparisons.

### Boards that cut-outs divide

Cut-outs and slots can divide a board into areas with only narrow gaps between them. When two tracks do not fit side
by side through a gap, the placer keeps each part in the area of its connections. In a small area, the courtyard (the
area reserved for a part) can reach the cut-out. The pads and holes keep their clearance. All other boards place as
before. The [placement and routability note](design/PLACEMENT_ROUTABILITY.md#on-by-default-2026-12-22) gives the
measurements.

When this rule acts, `copperway place` and `copperway auto` print a sentence, and `placement.json` (for `auto`, also the
attempt in `report.json`) has the field `regions`:

| Field | Meaning |
|---|---|
| `count` | The number of areas |
| `in_small` | The parts that belong to an area other than the main one |
| `outside` | The parts that did not fit in their area. The placer put them elsewhere, so some of their connections can stay open |
| `note` | The same in one or two sentences |

The rule reads the areas from the parts that are fixed in the frame, for example connectors. It does not act when no
frame is given, when Copperway cannot read the board edge as closed lines, or when the connections of the fixed parts already pass
the gap. To turn it off, set `COPPERWAY_PLACE_REGIONS=0`.

### Openings in the solder mask

The placer keeps a pad away from an opening drawn on the solder mask (`F.Mask`, `B.Mask`) when the pad would bring a
second net to it. KiCad reports that as `solder_mask_bridge`. An opening over pads of one net does not keep a part away.
It also keeps two pads of different parts apart when the mask expansion and the minimum web of the project need more
room than the copper clearance. This part is off when the project does not make `solder_mask_bridge` an error.
A filled rectangle or polygon that is drawn on the board keeps whole parts away. To use the older, simpler rule, set
`COPPERWAY_PLACE_MASK=0`. See the [measurements](design/PLACEMENT_ROUTABILITY.md#solder-mask-openings-2026-12-22).

### Compare two placements

To compare two placements of one design before you route them, print their measures (wire length of the spanning
trees, crossings, track demand):

```bash
python -m copperway.place.routability designer.kicad_pcb placed.kicad_pcb
```

A net that has a pour on one of the boards is left out on all of them. The measures describe the placement. They
do not predict the result of the router.

Placement copies the schematic project's `.kicad_dru` file. Reconcile different frame rules or affected
frame net names on a copy before you place parts. Use a fresh output directory.

Set `COPPERWAY_PIN_ACCESS=1` for a schematic run to record `pin_access` in each placement log.
This adds a CPU routing grid to the placement time and memory cost. To check an existing placement, run

```bash
python -m copperway.place.pin_access placed/board.kicad_pcb --fab jlcpcb --routed out/best/board.kicad_pcb
```

Use the same fab profile as the router. The standalone probe defaults to `none`. The optional routed board
must have the same pad UUIDs. The comparison counts unconnected pad endpoints named by KiCad.
It can miss failures reported only on tracks or vias. The probe ignores existing tracks and checks local access
independently for each pin. It does not change placement scores.

## Output files

Use a fresh output folder for each design. On a rerun, schematic attempts get a suffix if their folder exists.
The GPU router checks the board in a fresh folder before it publishes the result.
If an old rule file would apply to the new board, the command stops and asks for another folder.

On WSL and Windows, `auto` writes `out/report.json` as a regular file that Windows can open.
A successful rerun replaces an older Copperway link with this file.
On native Linux, `auto` normally links the report to `best/summary.json`.

The router exchanges the complete `best` folder in one step when the filesystem supports it.
On Windows drives such as `/mnt/c`, it moves the previous folder aside, installs the new folder and replaces the report.
If installation or report replacement fails, the router tries to restore the previous result.
These steps are separate. If the process stops abruptly, check for a `.publish-*-old` backup.
Compare `report.json` with `best/summary.json` before using a result from an interrupted run.
Choose a fresh folder if `best` contains subfolders or links.

For `copperway auto <sch> --frame <pcb> -o out`:

```
out/best/<name>.kicad_pcb     the routed board, KiCad 10 format (also .kicad_pro, .kicad_dru if you have one)
out/best/report.json          the router's report for that board (open_connections, quality, skipped_rules, geometry, DRC)
out/report.json               summary over all placement attempts (the file `copperway report` reads)
out/framed_s1/placed/         the placed board of that attempt, placement.json, netlist
out/framed_s1/best/           the routed board of that attempt
out/framed_s1.6/...           a second attempt (more spacing), only if the first was not clean
```

Without `--frame`, the attempt folders are `u65`, `u55` and `u45` (tight to roomy outlines sized by the tool). For a
placed-board input, `out/best/<name>.kicad_pcb` is your file plus the new copper.

## report.json

If no schematic attempt reached routing, `best` is `null`. Read `reason` for the cause and `attempts` for placement details.
For a completed schematic route, `clean` includes the fab check. Use `router_clean` and `fab_ok` to see the two results separately.

Top of `out/report.json` (the best attempt; also repeated under `best` and in `attempts`):

| Field | Meaning |
|---|---|
| `connected` | Nothing is left unconnected (KiCad DRC after a pour refill) |
| `router_clean` | The board is connected, and no DRC violation involves the router's tracks or vias |
| `board_clean` | The board is connected and KiCad finds no DRC error on the whole board. `null` if `kicad-cli` did not run |
| `rules_ok` | Only with a rules file: the board meets each rule of it (pairs, impedance, equal lengths, keep-aways, via necks). KiCad's own result stays in `board_clean` |
| `rules_not_met` | The rules that the board does not meet, one sentence each, with the amount. The measured values are in `rules_file.checks`. Its `reference` and `via_stubs` parts are advice: they do not change the result |
| `drc_error` | Only if KiCad's check did not finish: the reason. The routed board is written, but nobody checked it. `router_clean` is then `false`, and the exit code is 2 |
| `stopped` | Only if the user stopped the run: `stage` (the progress stage at that time) and `after_s` (seconds since the start of the run). The other fields describe the board as always, so a stopped run is `connected` or `router_clean` only if the board is |
| `step_failures` | Only if a step of the run failed and the router went on: a list of `step` and `error`. A tidy-up step that fails (for example straightening, or the final widening) is undone, and the board keeps the result of the step before. The step `search` means that the graphics memory ran out: the search ended, and the connections that were legal stay. The board is written and checked as always |
| `checks` | Explicit KiCad and fab status in auto summaries. Use `checks.fab == "passed"` to require evidence. The older `fab_ok` also allows missing or disabled checks. |
| `unrouted`, `drv` | Connections left open. DRC violations that involve router copper |
| `open_connections` | The connections that KiCad reports as unconnected: see [Open connections](#open-connections) |
| `open_reasons` | Why each connection is open: see [Reasons for open connections](#reasons-for-open-connections) |
| `unplaced` | Parts that did not fit inside the outline (that attempt is not routed) |
| `no_footprint` | Schematic references missing footprint assignments |
| `frame_kept` | Symbols with an empty footprint field whose part stays as drawn in the frame (a mounting hole). Not an error |
| `placement_error` | Why a schematic attempt was rejected before routing |
| `outline_mm` | Board size: width and height |
| `kicad_cli` | `unconnected`, `unconnected_capped`, `errors`, `routing_errors`, `by_type` (every DRC type, warnings included). KiCad stops listing unconnected items at 499. At that count `unconnected_capped` is `true`. KiCad stops at 199 errors of one type. `capped_types` lists these types: errors from the routing can be missing there, so the board does not count as clean: the count means "at least", and messages say so |
| `kept_copper` | GPU router: the existing copper that it kept. See [Kept copper](#kept-copper) |
| `chosen_nets` | Only with `--only-nets` or `--skip-nets`: see [Chosen nets](#chosen-nets). The fields above stay about the whole board |

`copperway report` prints one of these results: `BOARD CLEAN`, `ROUTER CLEAN (board DRC has errors)`,
`ROUTER CLEAN (board DRC not run)`, `CONNECTED, router DRC errors`, `INCOMPLETE`,
`CONNECTED, NOT CHECKED (KiCad's DRC did not finish)`, `RULES NOT MET (no KiCad error, but rules of your rules file are
not met)`. A run that left nets out has its own words: see [Chosen nets](#chosen-nets). With unmet rules, `CONNECTED, router DRC errors` and `INCOMPLETE` end with `, RULES NOT MET`.

### Open connections

`open_connections` is in `out/report.json` and in `out/best/report.json`. It has one row for each item in KiCad's list
of unconnected items, sorted by net, so its length equals `unrouted`. An empty list means that KiCad found none.
KiCad lists at most 499 items. If `kicad_cli.unconnected_capped` is `true`, more connections are open than the list shows.
The router's own count of connections that it did not settle is `unrouted` in the report of `copperway.router.route`.
The field is missing or `null` if KiCad did not check the board.

```json
{"net": "VCC", "ends": [
  {"kind": "pad", "part": "D4", "pad": "1", "layer": null, "x": 107.95, "y": 111.887, "description": "PTH pad 1 [VCC] of D4"},
  {"kind": "track", "part": null, "pad": null, "layer": "F.Cu", "x": 110.418, "y": 78.824, "description": "Track [VCC] on F.Cu, length 10.8725 mm"}]}
```

| Field | Meaning |
|---|---|
| `net` | The net that is not complete |
| `ends` | The two pieces of copper that are not joined |
| `kind` | `pad`, `track`, `via`, `pour` or `other` (text that Copperway does not recognise) |
| `part`, `pad` | The part reference and the pad number. `null` if the end is not a pad |
| `layer` | The layer name that KiCad gives. A via can name two layers. `null` for a through-hole pad, which is on every copper layer |
| `x`, `y` | The position in mm, in the coordinates of the board file |
| `description` | KiCad's own text |
| `reason` | `category` (see the next section), `connection` (the index of the router's row in `open_reasons.connections`, or `null`) and `match` |

`match` says how well KiCad's row fits the router's connection: `ends` (the same two pieces of copper), `one end`, or
`net` (only the net is the same).

`copperway report` and the web page show the first 20 rows in plain words and the number of hidden rows.
`copperway report` also prints a `why:` line with the count of each reason.

### Reasons for open connections

`open_reasons` is in the same files as `open_connections`. The router fills it after the board is written, so it does not
change a route. The [design note](design/OPEN_REASONS.md) says how the router proves each category.

| Field | Meaning |
|---|---|
| `kicad_by_category` | The number of rows of `open_connections` in each category. Missing if KiCad did not check the board |
| `by_category` | The number of the router's own open connections in each category. It can differ from KiCad's number, because a pour can join a connection |
| `connections` | One row for each open connection of the router |
| `complete` | `false` if the time limit of the analysis came first. Then some rows are `unknown` or have no details |
| `seconds` | The time that the analysis took. Its limit is 5 % of the budget, at least 3 and at most 30 seconds, in addition to the budget |
| `error` | Only if the analysis failed. The routed board is not affected |

| Category | Meaning |
|---|---|
| `no_way` | No way exists past the pads, keep-outs, kept copper and board edge with these rules, even without the other nets |
| `no_via_spot` | A pad must reach a pour, but there is no place for its via |
| `congestion` | A way exists, but the tracks and vias of other nets hold it |
| `ripped` | The connection had a path without conflicts. The router removed the path to connect another net, and found no other |
| `outside_window` | The only way is outside the area that the router searched for this connection. The last try searches the whole board, so this is left only if its time ended or a later step opened the way |
| `time` | The time limit came before the router finished with this connection |
| `way_left` | A legal way is left on the finished board, but the router did not find it. The last try looks for these ways (`last_try` below) |
| `removed` | The router removed the path because it broke a `via_necks` rule |
| `left_out` | Only in `open_connections`: the run left the net out (`--only-nets`, `--skip-nets`). `kicad_by_category` does not count these rows |
| `settled` | Only in `open_connections`: the router joined the connection, but KiCad finds it open. The cause is often a pour that tracks cut. The router tries one more track for each (`rejoined` in `out/best/report.json` counts those that helped) |
| `unknown` | The analysis had no time for this connection |

Each row of `connections` has these fields. A field that does not apply is missing.

| Field | Meaning |
|---|---|
| `category`, `net` | The category and the net |
| `ends` | The two ends, with the fields of `open_connections` without `description`. An end of kind `pour` has no position |
| `step` | The step that left the connection open: `not searched`, `legalisation` (the step that makes each route legal), `pour repair` or `via neck repair` |
| `tries` | How often the router tried the connection, over the whole run |
| `in_kicad` | `false` if KiCad has no row for it, for example because a pour joins it |
| `legal_way_now` | `true` if a legal way exists on the finished board |
| `at` | The position of the blockage in mm and its layer. For `no_way`, the closed pad. For the others, the first place where the best path meets another net |
| `layers` | The layers that the closed pad can reach, or the layers on which the best path meets other nets |
| `where` | `pad escape` (within 1 mm of an end), `area` (a larger closed area) or `channel` (away from the ends) |
| `closed_end`, `pocket_mm` | `no_way`: which of the two ends is closed (0 or 1), and how far a track can go from it |
| `blocked_by` | `no_way`: the obstacles around the closed area: `kind`, `name` (part and pad), `net`, and `share` (how much of the border it holds). A `copper graphic` can be on the connection's own net, if it is the copper of a footprint or joins several nets |
| `opens_with` | `no_way`: the single changes that let a track out: `finer grid`, `narrower track`, `smaller clearance`, `smaller via` (half the value each), `narrower net class width`. Empty: none of them. `null`: not tested |
| `nets` | `congestion`, `ripped`, `time`: the nets that hold the best path, and how many of their connections |
| `contested_mm` | The length of the best path that other nets hold |
| `ripped_by` | `ripped`: the net that took the room |
| `rip_limit` | `true` if the router stopped because a net in the way had already moved 3 times |
| `rule` | `removed`: the rule |

`out/best/report.json` adds:

- `rounds`: one row for each negotiation round of the router. `iter` is the round, `of` is the number of connections that
  it routed again, and `routed` is how many of them got a path. `conflicted` connections share space with another net.
  `failed` connections have no path. `s` is the time in seconds. `cut` is the number of connections
  that the round did not reach, because 90 % of the time was over. They keep the paths that they had. `iter` starts again at 0 when the router tries the
  last open connections again.
- `last_try`: the number of connections that the last try connected. It searches again for each open connection, first near
  its pads and then on the whole board, and moves no other track. It takes at most about 5 % of the budget. Missing if no
  connection was open.
- `spare_time`: the tries in the time that was left. The router removes tracks that are in the way of the open connections
  and routes those again, each time in another order. `tries` is the number of orders. `open_before` and `open_after` are
  the open connections before and after them, before the tracks are tidied. `used` is `true` if this result replaced the
  finished board: only if fewer connections are open. `seconds` is the time. Missing if all connections were routed or no
  time was left.
- `small_vias` is there only if the router used vias smaller than their net class asks (see [Smaller vias](#smaller-vias)):
  `count`, `sizes_mm` (diameter, drill and count of each size), `nets`, `extra_price` (at the fab profile, `null` without one) and
  `message`, one sentence for the user. `joined_by_smaller_vias` counts the connections that this step joined.
- `skipped_rules` lists warnings from the rule reader. An empty list does not guarantee full rule support.
- `rules_from_copper` is `null`, or the rules that the router took from the existing copper (see "Rules from the
  existing copper" below): `applied_mm` (track, via_diameter, via_drill, clearance), `defaults_mm` (what the router
  would have used), `samples` (how many tracks, vias and gaps it measured) and `notes` (a floor that raised a value,
  or a value above the default).
- `rule_audit` records GPU search settings, project minima, net classes, net overrides and the fab profile
  with its content hash. The values describe the project supplied to the router, which may be a placement copy.
  Each custom constraint includes its source expression, scope, status and effective minimum where available.
  Check `approximated` and `ignored` entries. KiCad DRC reports the overall result separately.
  A width target can differ from the final copper width.
- `quality`: track length, via count, `netclass_wider` (nets whose class asks for wider tracks),
  `narrower_than_designer` (nets that the input board ran wider than the router did), and plane fill. If the input
  board had routing, the designer's numbers (`designer`, `length_ratio`, `via_ratio`) appear next to ours.
  `pair_gap` gives, for each pair whose net class sets a gap: the gap, the share of the length at that gap
  (`held`), and the length closer than it (`closer_mm`).
  `below_class_width` gives the length, per net, that is narrower than its net class width. This happens only
  close to the net's pads (within 1 mm, or one track width), or on short repair tracks. The router warns about each one.
- `geometry`: acute corners, Y joins, and slack (routed length against the shortest possible) per net.
- `device` and `total_s` cover the router through verification and scoring. `timing_s` separates setup,
  routing and repair, writing, the reasons for open connections (`explain`), and verification and scoring. Use benchmark process time for startup and publication.

## Fab minimums

`auto --fab jlcpcb|pcbway|none` (default `jlcpcb`). The router keeps its tracks and vias within the fab's minimum
sizes. The written board is measured against them (`fab` and `result` in `report.json`). A violation means
`NOT READY TO ORDER`. This includes a violation that comes from the input design.
Each finding includes the worst measured features for its rule and source, their locations in mm and
a suggested correction. See `fab.coverage` for measurement tolerances and unchecked features.

When the GPU router places a schematic, KiCad uses the output project's rules to fill pours.
If the input project's copper-to-edge minimum is below the selected fab minimum, the tool raises it in the output copy.
Stricter rules stay in place. Use `--fab none` to keep the original rule.

### Rules from the existing copper

A board can come with no project rules: it has no `.kicad_pro` file, or the file holds only the values that KiCad
writes into a new project, and there is no `.kicad_dru` and no `-c` file. The router then reads the tracks and vias
that the board already has and uses their sizes. It reads all of them, also those that it will replace.

| Value | Taken from | Limits |
|---|---|---|
| Track width | The 10th percentile of all track widths (the narrowest common width, not the odd stub) | Not below the fab or board minimum |
| Via diameter and drill | The via at the 10th percentile of the diameters, with its most common drill | Not below the fab or board minimum, and the ring stays |
| Clearance | The 5th percentile of the smallest gap that each track or via has to copper of another net | Only below the default 0.2 mm. Not below the fab minimum or 0.05 mm |

A track width or via size above the router's default stays, because the designer used it. The `notes` in the report
say so. The inference needs at least 20 tracks (or 5 vias, or 30 gaps) and gives nothing from less. It sets one value
for the whole board: it makes no net classes. A finer track also gives a finer grid (the cell is about a sixth of
the track plus the clearance), which costs time and memory.

The router prints one line, for example `rules from the existing copper: track 0.1 mm, clearance 0.125 mm, via 0.4 /
0.2 mm (5472 tracks, 928 vias)`. The same values are in `rules_from_copper` of `report.json`. Give
`--rules-from-copper off` to use the router's defaults.

The output board carries these rules. The router writes them into the `.kicad_pro` next to the output board, so that
KiCad's design rule check (DRC) and anyone who opens the board use the same values. If the input has a `.kicad_pro`
with only KiCad's defaults, the router changes a copy in the output folder and never the input file.

- The Default net class, and each class that still holds a KiCad default, takes the track width, via size and
  clearance.
- The board minimums (`min_track_width`, `min_clearance`, `min_via_diameter`, `min_through_hole_diameter`,
  `min_via_annular_width`) come down to the values that the router used. They never go up, and never below the fab
  minimum. A minimum that is KiCad's own default is not taken as a choice of the designer: it does not limit the
  inference.
- The input board gets the same rules for its DRC, so that an old error is not counted as a routing error.
- The `written` key of `rules_from_copper` in `report.json` lists what the router wrote.

Without these rules, KiCad judges a board of 0.1 mm tracks against its own minimums (0.2 mm track, 0.5 mm via, 0.3 mm
hole, 0.2 mm clearance) and reports an error on every track and via.

### Smaller vias

Every connection first uses the via of its net class. When a connection is still open at the very end, also after `last_try` and `spare_time`,
the router tries it again with a smaller via. All other connections keep the via of their class. The step never opens another connection.

The smaller via is the smallest one that all of these allow:

- The project's minimum via diameter, minimum hole and minimum annular ring. If the project does not have a value, KiCad's own
  minimum counts (0.5 mm, 0.3 mm and 0.1 mm). If a value is 0 and no fab is set, there is no smaller via.
- Each custom rule (`.kicad_dru`) for `via_diameter`, `hole_size` or `annular_width`. It counts on the whole board, also with a condition.
- The fab profile, and only sizes that have no extra price there. For `jlcpcb` this is 0.45 mm with a 0.2 mm hole, for
  `pcbway` 0.5 mm with a 0.2 mm hole.

There is no smaller via if the class via is already that small, or if the board has no project rules. The step ends at the time limit,
after a stop, and when the graphics memory is full. The connections that it joined before stay. If the step fails, the board stays as it was, and
`step_failures` names the step. With `--only-nets` or `--skip-nets`, only the chosen nets can get a smaller via, and
the step never moves the copper of the other nets.

While a connection that can get a smaller via is open, the steps before leave up to 5 % of the budget (at most 15 seconds) for it. A complete
board does not run it.
The run prints one line with the number, size and nets of these vias. To switch the step off, set the environment variable
`COPPERWAY_SMALL_VIA=0`.

### Kept copper

The GPU router can keep the tracks, arcs and vias that a placed board already has. "Kept copper" is the name for them.

- Kept copper is fixed. The router does not move, cut or remove it.
- Other nets keep the larger clearance of the two nets from kept copper. Its own net can come close.
- No new via of any net comes nearer to a kept via's hole than the hole-to-hole distance.
- Pads that kept copper joins count as connected. The router connects the rest of the net to the pads, or to the
  free ends of the kept tracks.
- A connection that kept copper blocks stays open. The report lists it in `open_connections`.
- The output has each kept item with its uuid and its `locked` flag. KiCad's DRC saves the board after a refill. If
  a kept item then differs, the result is `NOT READY TO ORDER`, and `kept_copper.changed` lists the item.
- A locked tuning pattern keeps its tracks, and a kept track keeps its tuning pattern.
- If one net of a differential pair has kept tracks, the other net follows them on its own side, at the pair's gap
  and width, as far as they go. Then it joins its pads as usual. The pair's length tuning counts the kept tracks.
- `--rip-existing` and the router module (`python -m copperway.router.route`) keep only the locked items. The
  benchmark uses `--rip-existing`, so the designer's unlocked routing does not count as ours.
- KiCad errors that the input board already had on kept copper do not count as routing errors. The fab check
  reports a problem on kept copper as "the input design", not as "our routing".

`out/best/report.json` and `out/report.json` have `kept_copper`: `mode`, `tracks`, `vias`, `locked` (how many of
the kept items are locked) and `changed`.

`report.json` also has `teardrops`: `removed`, `kept` and `doubt`. KiCad 7 and later store a teardrop as a zone with
the attribute `(attr (teardrop (type padvia)))` or `(type track_end)`. The router does not read it as a pour. When it
removes the tracks of a net, it removes their teardrops. A teardrop stays if a kept track of its net and layer
touches it. `doubt` counts the kept teardrops that a removed track also touches: they stay, and they can be stale.
These numbers are from before KiCad's check. In that check, KiCad refills the pours, removes stale teardrops and makes the ones that
the board's settings ask for. With `--no-drc`, add them in KiCad with **Edit** > **Edit Teardrops...**.

### Chosen nets

`--only-nets` and `--skip-nets` choose the nets that a run on a placed board routes. The
[user guide](USER_GUIDE.md#route-only-some-nets) has examples.

- A pattern is a net name, with `*` and `?` as wildcards, or `class:NAME` for a net class (wildcards work there too). An exact
  name wins over a wildcard. The name can have KiCad's form in the file (`{slash}`) or the form that KiCad shows (`/`).
- The run stops with exit code 1 and writes nothing if a pattern matches no net with two or more pads, if no net is left, or
  if one half of a differential pair is left out.
- All tracks, arcs and vias of the other nets are [kept copper](#kept-copper), whatever `--keep-tracks` says.
  `--keep-tracks locked` and `--rip-existing` replace only the unlocked copper of the nets that you named. The half of a
  pair that the router added keeps its copper.
- `python -m copperway.router.route` has the same options. With them, it keeps all tracks by default.
- No pass of the router adds copper to the other nets: no via to their planes, no repair of their pours, no wider tracks. The
  outlines of their pours stay. KiCad fills all pours of the output again.
- KiCad saves the output board. A board of an older KiCad version then gets the newer file format, so the text of a kept item can
  change. The router compares each kept item with the input (`kept_copper.changed`).
- `copperway revise` keeps the choice of the run. It stops if the guides file names a net that the run left out.
- A schematic input does not take these options.

`chosen_nets` in `out/report.json` and `out/best/report.json`:

| Field | Meaning |
|---|---|
| `only`, `skip` | The patterns that you gave |
| `routed`, `left_out` | The nets that the run routed, and the nets with two or more pads that it left out |
| `added` | The nets in `routed` that you did not name: the other half of a differential pair |
| `connected`, `open` | Whether the chosen nets are connected, and how many of their connections are open |
| `open_in_others` | The open connections of all other nets. `null` if KiCad did not check the board |
| `opened_in_others` | For each net that was left out: the connections that are open now and were joined before the run. The cause is a pour that a new track cut. `null` if the two boards could not be compared |
| `routing_errors` | The design rule errors from the routing |

`connected`, `unrouted` and `board_clean` stay about the whole board. If KiCad did not check it, `connected` is `false` and
`unrouted` is `null`. `result.ok` and `clean_pass` are always `false` when nets were
left out. `result.chosen_ok` is `true` if the chosen nets passed all checks, and the exit code is then 3. If the
patterns cover every net, the run is a normal run with normal results.

| Result words | Meaning |
|---|---|
| `CHOSEN NETS CONNECTED` | All connections of the chosen nets are made. `, router DRC errors`, `, RULES NOT MET` or `, NOT CHECKED (KiCad's DRC did not finish)` can follow |
| `CHOSEN NETS INCOMPLETE` | Some connections of the chosen nets are open |
| `; WHOLE BOARD NOT CONNECTED (5 open in nets left out)` | KiCad finds 5 open connections in the other nets |
| `; WHOLE BOARD CONNECTED (2 net(s) left out: run copperway verify)` | KiCad finds no open connection. Run `copperway verify --strict` for the verdict on the whole board |
| `; WHOLE BOARD NOT CHECKED` | KiCad did not check the board |

`open_connections` lists the chosen nets first.

The GPU path does not fill `practice` (the placement-distance checks). Run `copperway verify` on the result to get
them. `copperway verify` reports `must` (the fab cannot build it), `cost` (extra charge) and `should` (layout advice).

## The legacy router (removed)

The legacy router was KiCad's push-and-shove router, driven through the PCBWorld engine. It is not in the program
since 2026-12-22: the `--router` option, the `route`, `constraints` and `bench` commands, the engine set-up and the
engine DRC in `verify` are gone. The GPU router is the only router. Commit `938b28b` is the last
version that has the legacy router. See [what was ported and what was dropped](design/LEGACY_AND_RULES.md).

Without `-c`, the router takes only the voltage clearances from net names (see [Commands](#commands)). For the other
guesses it uses the board's rules, its own supply widths and its own pair names. To use all of the guesses, run
`copperway infer-constraints`, check the file, and give it with `-c`.

## Troubleshooting

| What you see | Cause and fix |
|---|---|
| `kicad-cli (KiCad 10) not found` | Install KiCad 10 on Windows in the default folder, or set `COPPERWAY_KICAD_CLI="/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"` |
| `no Edge.Cuts outline` | The frame has no closed outline on `Edge.Cuts`. Draw one and save. Lines, arcs, circles, rectangles, polygons and Bezier curves count, on the board and in footprints. Text on that layer does not count |
| `NOT PLACED: [...]`, `unplaced` in the report, or `nothing placed` | Those parts did not fit inside the outline. Enlarge the outline, move big parts out of the way, or use `--hint` |
| Parts did not move, or moved | A part on the board stays exactly where you put it. A part in the pile outside the outline is placed by Copperway. Move parts in or out of the outline and save |
| `copperway auto: rules.yaml: ...` or `copperway: guides.yaml: ...` | The rules file or the guides file has a problem: an unknown key, a wrong value, a pattern that matches no net, or a guides key that the router does not use. The line names the key. Correct the file |
| `no_footprint` lists parts in `placement.json` | Those symbols have no footprint and are not placed. Assign footprints in KiCad first. With `--frame`, a symbol with an empty footprint field is accepted when the frame holds a placed part with the same reference: that part stays fixed. `frame_kept` in `placement.json` lists these parts |
| `warning: the step '...' failed (...)` | A tidy-up step after the search raised an error, often `OutOfMemoryError` on a card with little memory. The router undid that step and went on: the board is written and checked. `step_failures` in the report names the step. Run again with `COPPERWAY_DEVICE=cpu` to run every step, or report the error if it is not a memory error |
| `warning: the graphics memory is full, also with a smaller batch` | The search ended early. The connections that were legal stay, the others are open. Use a card with more memory, or run with `COPPERWAY_DEVICE=cpu` |
| `This board needs more memory than the device ... has` | The maps of the board do not fit in the memory of the card at the start. Run with `COPPERWAY_DEVICE=cpu` (`--device cpu` in `python -m copperway.router.route`), or use a larger `--pitch` for a coarser grid |
| No GPU, slow | The router uses the CPU. `check-env` shows which device torch sees. See [GPU support](INSTALL.md#gpu-support) |
| `UserWarning: Can't initialize Level Zero Sysman` on Intel | Harmless. Ignore it, or run `python -W ignore` |
| `The netlist that kicad-cli made of ... is not complete` | KiCad left out the parts that the message names, twice. It does this with no error when it cannot read a sheet file. Open the schematic in KiCad, make sure that each sheet opens, and try again |
| `The schematic uses the sheet ..., but its file ... does not exist` | Put the sheet file back in the project folder, or correct the file name of the sheet in KiCad |
| `NOT CHECKED: KiCad's design rule check did not finish` | The routed board is written. Open it in KiCad, press B to fill the pours, and run the Design Rules Checker. Do not order the board before that |
| `kicad-cli did not finish the ... in 120 s` | `kicad-cli` stopped responding two times. Stop other `kicad-cli` processes, then try again |
| `Placement stopped at the end of the time budget` | Give more time with `--budget`, or make the board larger. If the message says that pieces of the board edge are not a closed line, run the design rule check of KiCad and correct a malformed outline |
| WSL paths | Windows `C:\a b\x.kicad_sch` is `"/mnt/c/a b/x.kicad_sch"`. Copperway converts paths for `kicad-cli.exe` itself |
