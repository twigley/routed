# Integration with other PCB tools

Status: design note, 2026-12-20. This is a feasibility study. No product code changed. We tested the installed
KiCad 10.0.6 on Windows with sample boards from KiCad's own test data.

The question: Copperway reads and writes KiCad files only. How can it accept designs from other tools, and can the
result go back to them?

**Update, 2026-12-20, after this study.** The [impedance module](IMPEDANCE_SOURCES.md) was written again without KiCad
code, and the project moved to the [PolyForm Shield License](../../LICENSE). The text below that calls the old
`impedance.py` a licence problem describes the state before that change.

**Update, 2026-12-21: first step started.** `copperway import`, and `copperway auto` or `route` with a foreign board, now
run `kicad-cli pcb import` (code: `copperway/io/foreign.py`). The source is copied to a temporary folder first. The
result goes to `<output>/import/`, with the KiCad import report and any rule files that KiCad wrote. Copperway then warns
about missing rules (and names its defaults), a missing outline, no nets and undefined layers, and stops with a clear
message when `kicad-cli` is missing or has no `pcb import`. Not done yet: moving items from undefined layers, a refill
and DRC before routing, a stop on a broken outline, and a rules file from the user. The only test sample is a small gEDA
board that we wrote (`tests/samples/mini_geda.pcb`); the other formats have mock tests only. KiCad's gEDA reader drops the
`Net()` list, so that sample imports with no nets.

## Recommendation

1. **First step: import a foreign board through KiCad (input only).** `kicad-cli pcb import` already converts Altium,
   Eagle, PADS, Allegro, EasyEDA and gEDA boards without a window. Wrap it in a Copperway command. The wrapper must do
   one thing that KiCad does not: carry the design rules. The result is a KiCad board.
2. **Second step: Specctra files in and out (round trip).** A design file (`.dsn`) goes in and a session file (`.ses`)
   comes out. This one pair can return tracks to EasyEDA Pro and LibrePCB, and probably to Allegro. Altium has a
   similar path. Start only when real users ask for a round trip.
3. **Decline for now:** a writer for each tool's native format, IPC-2581 or ODB++ as input, and a full neutral board
   model.

**Demand is unknown.** We found no user request, survey or usage figure in this repository. The ranking below uses our
judgement of value. Ask users which tool they use before step 2.

**Planned licence change.** Both steps can work with a source-available licence if Copperway only starts KiCad as a
separate program. See [licence effects](#licence-effects). This is not legal advice.

## What we tested

We ran `kicad-cli pcb import` on one sample per format. We read each result with Copperway's own board reader.

| Source | Sample | Import | Parts, nets to route | Finding |
|---|---|---|---|---|
| Eagle `.brd` (XML) | Adafruit AHT20 | 0.6 s | 19, 6 | KiCad cannot load its own result for DRC: some items are on an `UNDEFINED` layer. After we moved these items to a drawing layer, DRC ran and found 0 open connections |
| PADS `.asc` | Ems4 Rev2, 6 layers | 0.8 s | 375, 277 | Good geometry. A `.kicad_dru` file appears next to the source file, not next to the output |
| Altium `.PcbDoc` | eDP adapter, 4 layers | 1.5 s | 115, 76 | Good geometry. Warnings about inner planes that KiCad skipped |
| Allegro `.brd` (binary) | OpenBreath encoder | 0.6 s | 37, 23 | Good copper. The outline has about 58 self-intersection errors. The parts have no footprint names |
| EasyEDA Standard `.json` | ESP32 watch | 1.2 s | 70, 55 | 188 items are on a disabled layer. 289 connections are open on a routed design, even after a pour refill. Not safe without repair |
| EasyEDA Pro `.zip`, one board | OpenSTM control board | 0.8 s | 152, 66 | Good copper: 0 open connections after a pour refill. The outline has 8 errors |
| EasyEDA Pro `.zip`, several boards | OpenSTM project | fails | none | The command stops with `bad function call` |
| gEDA `.pcb` | KiCad's minimal test | 0.5 s | 2, 1 | Works, but the sample is too small to judge |

Three results matter most:

- **`auto` reads more than the help text says.** The `--format` list has no Allegro, EasyEDA or gEDA. The default
  `auto` mode tries every KiCad board reader, and it worked for all three. The
  [KiCad 10 source](https://gitlab.com/kicad/code/kicad/-/blob/10.0/pcbnew/pcbnew_jobs_handler.cpp) shows the same.
  This is not documented, so it can change.
- **The design rules are lost.** The command writes a `.kicad_pcb` only. Net classes and board minimums belong in a
  `.kicad_pro` file, and it writes none. Copperway then uses its defaults, for example 0.2 mm clearance for a board
  drawn at 0.127 mm. The import report says nothing about this: its `warnings` list was empty each time.
- **The rules are present in KiCad's memory.** KiCad's bundled Python showed them for all six boards that we tried.
  Examples are the Eagle class `highpower` (0.3048 mm tracks) and the Allegro pair classes. Saving the project from
  that Python stopped with a crash.

We also routed the Allegro sample from start to finish on the CPU. Copperway replaced the tracks and connected all 39
connections in 78 s. There were no fab violations. The report still said `NOT READY TO ORDER`. All four errors were
`invalid_outline`, which the imported outline already had. The run used the default rules, not the rules of the
designer.

Limits of the test: one sample per format, one computer, no comparison with the original tool. A successful import does
not prove that the geometry is correct.

## Where Copperway depends on KiCad

36 of the Python files in `copperway/` name KiCad board files or the s-expression parser. The important points are
these:

| Area | Code | Dependence |
|---|---|---|
| Schematic input | `place/netlist.py` | `kicad-cli sch export netlist`, then a parser into `Part` and `Netlist`. These two classes are almost neutral |
| Footprints | `place/footprints.py` | KiCad library tables and `.kicad_mod` files. `Footprint.node` keeps the raw KiCad data |
| Placed board output | `place/board.py` | Copies and edits KiCad footprint data. It also links each part to its schematic symbol |
| Frame | `place/run.py` | Reads the outline and fixed parts from raw KiCad data |
| Board for the router | `router/board.py` | `load()` reads KiCad data into `Board`, `Pad` and `Rules` |
| Rules | `router/board.py` (`_rules`, `_dru`) | `.kicad_pro` (JSON) and `.kicad_dru` |
| Routed output | `router/route.py` (`write`) | Edits the text of the input file: removes old tracks and adds new ones |
| Pours and DRC | `verify/drc_kicad.py` | `kicad-cli pcb drc --refill-zones --save-board`. Both the pour fill and the final verdict come from KiCad |
| Fab and quality checks | `verify/fab.py`, `router/quality.py` | Read the written KiCad file again |

### How far is a neutral board model?

A neutral model needs these items: the layer stack, the outline, parts with poses, pads with shapes and drills, nets,
rules, pours, keep-outs, existing copper and the identity of each source object.

- **The router is close.** `router.board.Board` holds numbers, names and polygons in millimetres. Most of the search
  code uses only this class. Layer names such as `F.Cu` and the `path` field are the main KiCad parts.
- **The placer is halfway.** `Part`, `Netlist` and the placement boxes are neutral. The output step needs the raw
  KiCad footprint.
- **The output and the checks are far.** `write()`, the pour fill, DRC, the fab check and the score need a KiCad file.
- **Some data is missing.** `Board` has no source object identity and no blind vias, and it keeps no general list of
  existing tracks.

**Conclusion:** use the KiCad board as the neutral model. Each new input becomes a KiCad board with a project file.
The router, the pour fill and DRC then work without change. A separate model would need a second pour fill and a second
DRC, and it would add no new user.

## Candidates

"Input" means that the design can reach Copperway. "Output" means that the tracks can return to the original tool. "CLI"
means `kicad-cli` 10.0.6, without a window.

| Candidate | Format open? | Input | Output | Main loss |
|---|---|---|---|---|
| EasyEDA Standard | [Documented](https://docs.easyeda.com/en/DocumentFormat/3-EasyEDA-PCB-File-Format/) | CLI `auto` (tested, poor result) | Not confirmed | Rules. Layers and connections in our sample |
| EasyEDA Pro | [Documented by the vendor](https://prodocs.lceda.cn/en/format/index/), format still changing | CLI `auto` (tested, one board per archive) | [DSN out, SES in](https://prodocs.easyeda.com/en/pcb/export-auto-router-dsn/) | Rules. It imports [KiCad files below version 10 only](https://prodocs.easyeda.com/en/import-export/import-kicad/) and rebuilds pours |
| Altium Designer | Closed binary | CLI (tested) | [DSN out, Specctra routes in](https://www.altium.com/documentation/altium-designer/design-tools-interfacing?version=21), listed as `.rte`. Also a [KiCad importer](https://www.altium.com/documentation/altium-designer/design-tools-interfacing/kicad-import) | Complex rules, some pair rules. Only width and clearance rules go [through DSN](https://www.altium.com/documentation/altium-designer/design-tools-interfacing/specctra-router) |
| Eagle | XML with a vendor DTD | CLI (tested). XML files from [version 6 on](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html) | Not confirmed | A [subset of the rules](https://dev-docs.kicad.org/en/import-formats/eagle/index.html). Autodesk [ended Eagle on 2026-06-07](https://www.autodesk.com/products/fusion-360/blog/eagle-to-autodesk-fusion-transition/) |
| Autodesk Fusion | Closed | Only if the user can save an Eagle `.brd` (not tested) | [Imports KiCad 7 or later](https://help.autodesk.com/cloudhelp/ENU/Fusion-ECAD/files/ECD-KICAD-IMPORTER.htm), boards included | The result is a new design |
| Allegro, OrCAD PCB | [Closed, reverse engineered by KiCad](https://dev-docs.kicad.org/en/import-formats/allegro/index.html) | CLI `auto` (tested) | DSN and SES through the Cadence translator, per a [forum quote of the manual](https://community.cadence.com/cadence_technology_forums/pcb-design/f/pcb-design/17941/help-for-dsn-data-to-brd-data) | Constraints are partial. No schematic import |
| PADS | ASCII export is readable | CLI (tested) | Not confirmed | [Rules are best effort](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html) |
| gEDA, Lepton | Open text | CLI `auto` (tested, tiny sample) | pcb-rnd reads [SES](https://github.com/freerouting/freerouting/blob/master/docs/integrations.md) | KiCad's notes mention no rules import |
| LibrePCB | [Open text](https://librepcb.org/features/file-format/), stable between major versions | KiCad has no importer. DSN works | [DSN out and SES in since 1.2.0](https://librepcb.org/blog/2024-12-01_release_1.2.0) | What DSN cannot hold |
| Horizon EDA | Open JSON | No importer in KiCad | We found no Specctra support in the [feature list](https://docs.horizon-eda.org/en/latest/feature-overview.html) | Needs its own reader and writer |
| Specctra DSN, SES | Text, widely used | Needs our own reader | Needs our own SES writer | Footprint artwork, 3D models, fab data, many pour settings |
| IPC-2581, ODB++ | Published specifications | None in the CLI | Not an editable design | Design intent, rules. They are made for fabs |
| atopile | [MIT](https://github.com/atopile/atopile) | It writes a `.kicad_pcb` | The same file | Little. It has no KiCad schematic for our placer |
| SKiDL | [MIT](https://github.com/devbisme/skidl) | It writes a KiCad netlist. Our parser can probably read it, but the CLI does not accept it | Not needed | Placement needs footprint names |
| tscircuit | Converter says [MIT](https://github.com/tscircuit/circuit-json-to-kicad) | It writes KiCad files. It can also call an [external router by HTTP](https://docs.tscircuit.com/web-apis/autorouting-api) | The HTTP reply returns tracks | The simple request has rectangles, one minimum width and no pours |
| KiCad IPC API, plugin | [Documented](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/index.html) | The open board | The open board | None. It helps present KiCad users only |

Notes:

- KiCad registers IPC-2581 and ODB++ in the list that `auto` uses. KiCad's manual lists both as exports only. We did
  not test them as input.
- KiCad 10 has no `sch import` command. A foreign schematic needs the KiCad window first. The import path therefore
  routes a **placed board**. It does not give schematic placement.
- The KiCad 10 command line has no DSN or SES command. KiCad's Python has both functions, but KiCad 11 [removes that
  Python interface](https://pypi.org/project/kicad-python/).
- A tool that imports KiCad files makes a **new** design. Links to the original schematic, libraries and history can
  break. Call this a migration, not a round trip.

## Ranking

Effort is our estimate for one developer who knows the code, with tests and docs.

| Rank | Option | Type | Value | Effort | Main risk |
|---|---|---|---|---|---|
| 1 | Import through KiCad, with rules | Input only | High: six or more tools at once | 5 to 10 days | Wrong rules look like a good result |
| 2 | DSN in, SES out | Round trip | High if users stay in their tool. Unknown demand | 15 to 30 days | Each tool writes DSN differently |
| 3 | KiCad plugin over the IPC API | KiCad only | High for present users | 8 to 15 days | Needs an open KiCad window in KiCad 10 |
| 4 | SKiDL netlist and atopile board as documented inputs | Input only | Medium, small group | 2 to 5 days | Few users |
| 5 | tscircuit HTTP service | Round trip | Low to medium | 5 to 10 days | Conflicts with "nobody else may host it" for others |
| 6 | Native writers (EasyEDA Pro, Eagle) | Round trip | Medium | 20 to 40 days for each tool | The format changes. A bad file damages user work |
| 7 | IPC-2581, ODB++ | Input only | Low | 15 to 30 days | No rules or design intent |

### First step: import through KiCad

Scope:

1. Add a command that takes a foreign board and an output folder. Copy the source to a temporary folder first, because
   KiCad writes files next to it.
2. Run `kicad-cli pcb import` as a separate program. Give a clear message for an archive with several boards.
3. Get the rules. The safe start is to **require** them from the user: clearance, track width, via size and the
   smallest values. A rules file outside KiCad would also serve here. Never route with silent defaults.
4. Move items from undefined layers to a drawing layer. Keep the PADS `.kicad_dru` file with the board.
5. Refill the pours and run DRC on the import before routing. Stop on a broken outline. Warn when a
   routed design has open connections.
6. Write an import report: what came in, what is missing and which rules apply.

Start with Altium, PADS and Eagle. Mark Allegro, EasyEDA and gEDA as experimental, because the CLI help does not list
them.

For automatic rules, ask KiCad to write the project file during a command line import. That fix helps all users and
keeps our code simple. A helper script in KiCad's Python can also read the rules, but it stops working in KiCad 11 and
raises a licence question.

Tests needed:

- one openly licensed board for each format, with expected counts of parts, pads, nets and layers
- a check that the original rules reach `Rules`, including one net class with a wider track
- a failure test for each case above: several boards, undefined layers, broken outline and missing rules
- one full route and DRC for each supported format, on a computer with KiCad
- one manual comparison with the original tool for each format

Check the licence of each sample before you add it. KiCad's EasyEDA Standard samples are
[non-commercial](https://gitlab.com/kicad/code/kicad/-/blob/10.0/qa/data/pcbnew/plugins/easyeda/sources.txt).

### Second step: DSN in, SES out

Convert the DSN file into a KiCad board and project, then use the present router and DRC. Write the new tracks and vias
as SES. This keeps one board model.

DSN holds the outline, part positions, pad shapes, nets, net classes, and width and clearance rules. It does not hold
everything that a fab needs, so the user must run the final DRC in the original tool.

Begin with EasyEDA Pro and LibrePCB, because both document the two directions. Do not promise Altium until a test shows
that it accepts our route file. Public reports show the risk: an EasyEDA user got a file with a
[scale error of 10 times](https://easyeda.com/forum/topic/Export-to-DSN-Scaling-issue-acd87e29cc1a4ac3acce67004689efc5).

Tests needed: units and Y direction, rotated and bottom parts, custom pads, inner layers, net names with special
characters, and a full loop in each supported tool.

### A plugin for KiCad users

A plugin does not widen the input. It removes the save, run and reload steps for present users, so judge it as a
separate project. In KiCad 10 the API needs a [running KiCad window](https://pypi.org/project/kicad-python/), and it
cannot export or plot. KiCad 11 adds a mode without a window. The present command line path must stay.

## Licence effects

The owner plans a source-available licence: free for your own boards, but nobody else may sell or host Copperway. The
table uses this rule: Copperway may start a program under the GNU General Public License (GPL), but it may not copy or
link GPL code. The Free Software Foundation says that pipes and command-line arguments
[normally mean two separate programs](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation). It adds that a very
close exchange of internal data can change this.

| Route | Licence of the other part | Works with the plan? |
|---|---|---|
| `kicad-cli pcb import`, DRC | GPLv3 or later | **Yes**, as a separate program. Do not bundle KiCad without advice |
| Our own DSN reader and SES writer | None | **Yes**, if written from the format description. Do not copy KiCad or Freerouting code |
| `copperway/bench/ses_to_kicadpcb.py` | BSD-3-Clause | **Yes**. Keep the notice. It reads SES, so it helps with tests |
| `askiff` board library | Apache-2.0 | **Yes**. Keep the notices |
| `import pcbnew` inside Copperway | GPL | **No**. This loads KiCad code into our process |
| A small helper script run by KiCad's Python | GPL on KiCad's side | **Uncertain**. Keep the helper separate and publish it under the GPL. Get advice first |
| IPC API with `kicad-python` | [MIT](https://gitlab.com/kicad/code/kicad-python/-/blob/main/LICENSE) | **Probably yes**. The plugin is a separate process. KiCad states no rule that we could find, so this is uncertain |
| Copying KiCad's API `.proto` files | GPL header | **Do not copy them**. Use the MIT package |
| An old in-process KiCad plugin (SWIG) | GPL | **No**. KiCad 11 also removes it |
| KiCad's official plugin list | Needs a [GPL-compatible open licence](https://dev-docs.kicad.org/en/addons/index.html) | **No** for Copperway itself. A separate repository is allowed for closed packages |
| An open plugin in the official list that starts Copperway | MIT or GPL for the plugin | **Uncertain**. Ask the KiCad team before you build it |
| Freerouting | GPL-3.0 | Separate program only |
| Code from LibrePCB or Horizon EDA | GPL-3.0 | **Do not copy**. Their files may be read by our own code |
| atopile, SKiDL | MIT | **Yes** |
| tscircuit converter | [MIT](https://github.com/tscircuit/circuit-json-to-kicad/blob/main/LICENSE), except some KiCad test files | **Yes**. Do not copy the test files |

Two more points for the licence work:

- Copperway already contains GPL code from KiCad. `copperway/constraints/impedance.py` is a port of KiCad's calculator,
  as [THIRD_PARTY](../../THIRD_PARTY.md) records. Replace it before a licence change. This study did not audit the rest.
- A route service for tscircuit fits only if the owner hosts it, or if each user runs it on their own computer.

## What to decline

- **A full neutral board model now.** It duplicates the pour fill and DRC and adds no user.
- **Native writers.** SES gives the same benefit with less risk to the user's file.
- **IPC-2581 and ODB++ input.** These are fab outputs. A design that has them also has a better source.
- **Horizon EDA.** KiCad has no importer for it, and we found no Specctra support.
- **Promises of a round trip for step 1.** The result is a KiCad board.

## What would change this advice

- Users name one tool clearly. Then test that tool first, in both directions.
- KiCad writes the project file during a command line import. Then step 1 gets smaller.
- KiCad 11 gives a stable API without a window. Then look at the plugin and the rules helper again.
