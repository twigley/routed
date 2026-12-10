# User guide: from schematic to routed board

Status: current, 2026-12-09. For someone new to PCB design, on Windows with WSL2 and KiCad 10. The commands were
checked against `pcbroute --help` and the code; the KiCad menu names are from general knowledge of KiCad 10 and were
not re-checked in this session.

## What pcbroute does and does not do

You give it a schematic and a board file that holds the outline and the parts you placed. It places the other parts,
draws the copper tracks, adds a ground pour, and checks the board with KiCad's design rule check (DRC). It does not
replace your judgement: you choose the board shape, where the connectors go and where the important chips sit,
and you look at the result before you order anything. It suits small boards with microcontrollers, USB and slow
digital signals. It is not for RF, fast memory, or high-current power stages ([README](../README.md), Known
limitations).

Words you will see:

| Word | Meaning |
|---|---|
| outline | the board's edge, a closed shape drawn on the `Edge.Cuts` layer |
| footprint | the copper pads and drawings of one part on the board |
| frame | the board file you hand to pcbroute: outline plus the parts you placed |
| pinned | a part you placed inside the outline: pcbroute never moves it |
| pile | where KiCad drops all parts outside the outline after "Update PCB from Schematic" |
| unconnected / ratsnest | a thin line showing two pads that still need a track |
| DRC | KiCad's rule check: spacing, widths, holes, connections |
| clearance | minimum gap between copper of different nets |
| via | a plated hole that moves a track between layers |
| pour | a filled copper area, normally ground |

> **Not on Windows?** This guide is written for Windows with WSL2. On a native Linux desktop the steps are the same
> once pcbroute is installed: follow the install steps in [`NATIVE_LINUX.md`](NATIVE_LINUX.md) (KiCad 10 from your
> distribution's package, then `bash scripts/setup_env.sh`), start the page with `pcbroute ui`, and read "Windows"
> paths below as your own folders. On macOS follow [`MACOS.md`](MACOS.md); native Windows (no WSL): [`NATIVE_WINDOWS.md`](NATIVE_WINDOWS.md). Both are implemented but untested on a real machine.

## 1. Prepare in KiCad (about 15 minutes)

1. **Schematic complete.** Every part needs a footprint: in the schematic editor use *Tools > Assign Footprints*
   (and *Tools > Annotate Schematic* so every part has a reference like `R1`). A symbol with no footprint is not
   placed; pcbroute lists it as `no_footprint` in `placement.json`.
2. **Layers and rules.** In the PCB editor open *File > Board Setup*. Choose the copper layers (2 is cheapest; 4
   routes more easily), and under *Design Rules* set the minimum clearance, track width and via size your board
   house can make (look up its capability page). pcbroute reads these from the project's `.kicad_pro`.
   Power nets get wider tracks if their net class says so: give high-current nets a wide net class.
3. **Pull the parts in.** In the PCB editor run *Tools > Update PCB from Schematic* (F8) and press *Update PCB*.
   All parts appear in a pile outside the board area.
4. **Draw the outline.** Select the `Edge.Cuts` layer and draw a closed shape (a rectangle is fine, add rounded
   corners or holes if you want). pcbroute needs a closed outline; without one you get `no Edge.Cuts outline`.
   Start generously: a board 20 % larger than you think you need is easier to route, and you can shrink it later.
5. **Place the parts that matter**, inside the outline:
   - connectors, switches, LEDs, anything that must be at an edge or at a fixed spot because of the enclosure;
   - mounting holes (parts not in the schematic stay where they are and block that area);
   - the key chips: microcontroller, regulator, USB chip, a sensor that has to sit at a certain place;
   - optionally a crystal next to its chip.
   Leave the small parts (resistors, capacitors, diodes) in the pile: pcbroute puts decoupling capacitors beside
   their chip's power pins and pull-ups next to the pin they serve.
   A part counts as placed if any of its pads can reach the outline's bounding box, so keep the pile well away
   from the outline, and do not leave a stray resistor inside the board unless you want it exactly there.
6. **Save and close the PCB editor.** Do not draw tracks; the router replaces all tracks and vias anyway.

The frame can be the project's own `.kicad_pcb`. Frames saved by KiCad 9 or older are upgraded to KiCad 10 on a
copy; your file is not touched.

## 2. Run

**Easiest path (web page, one icon).** Not tested on a clean Windows machine: the Desktop-icon steps were only run
here with a stub in place of pcbroute (the generated `.cmd` started through `cmd.exe`, passed the right folder and
kept the window open on a non-zero exit).

```bash
bash scripts/setup_env.sh                  # once: lite install, see the README, Install
.work/mamba/envs/pcbroute/bin/pcbroute ui --make-shortcut   # once: puts "pcbroute" on your Windows Desktop
```

Then double-click **pcbroute** on the Desktop: a console window opens and your browser shows the page; close the
console window to stop. Without the icon: `bash scripts/pcbroute-ui.sh` (or `.work/mamba/envs/pcbroute/bin/pcbroute ui`, or plain `pcbroute ui` once that `bin` folder is on your `PATH`; `--port N`, `--no-browser`).
`pcbroute ui --remove-shortcut` (same full path) deletes the icon; `--dest DIR` writes it somewhere else. If something is missing, run
`python -m pcbroute.ui.doctor` (it names what to fix). The command-line flow below.

### From the command line

In a WSL terminal. Windows `C:\Users\you\Documents\KiCad\board` is `/mnt/c/Users/you/Documents/KiCad/board`; put
quotes around paths with spaces.

```bash
cd ~/pcbroute
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
pcbroute auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_sch" \
    --frame "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
```

What happens, and what you see:

1. pcbroute reads the schematic through `kicad-cli`, places the pile parts around yours, and prints
   `placed: <file> (W x H mm)`.
2. It routes on the GPU (or the CPU if there is none). The router prints one line per negotiation round. It stops
   when everything is routed, when it stops improving, or at the time ceiling (`--budget`, default 30 minutes for the
   whole run). It is a ceiling, not a duration: easy boards finish much earlier.
3. KiCad's DRC checks the result, and the run ends with a line such as
   `BOARD CLEAN: <folder> (W x H mm, unrouted 0, DRV 0); report: <file>`.
4. If the first attempt is not clean and time is left, it places again with more spacing and routes again; the best
   attempt is kept.

Add `--layers 4` only when you run on a schematic without `--frame` (the frame's own layer count is used
otherwise). `--both-sides` lets parts go on the bottom of an auto-sized board. `--hint` treats your frame as a
starting point: your passives and single-pin helpers are re-placed, your big parts start where you put them but may
move. Placement runs on rules; `--agent` adds Claude's placement hints (needs a Claude CLI).

Use a new `-o` folder for each run so earlier results stay.

## 3. Open the result

Open `~/out/board/best/board.kicad_pcb` in KiCad 10. From Windows Explorer the Linux folder is
`\\wsl.localhost\<distro>\home\<you>\out\board\best`. Press **B** to refill the zones if the pour looks empty.
Look at the board in the 3D viewer (*View > 3D Viewer*) as well as the 2D editor: parts, outline, silkscreen.

Then read the report in words:

```bash
pcbroute report ~/out/board
```

| Line | What it means for you |
|---|---|
| `BOARD CLEAN` | every connection is made and KiCad finds no DRC error. Still look at it |
| `ROUTER CLEAN (board DRC has errors)` | connected, and the tracks are fine, but something else is wrong (often placement: see below) |
| `CONNECTED, router DRC errors` | every connection made, but some tracks break a rule; open KiCad's DRC and fix them |
| `INCOMPLETE` | some connections are not made (`unrouted` says how many); see section 5 |

`out/report.json` has the same words as `connected`, `router_clean`, `board_clean`. `out/best/report.json` has
`skipped_rules`, `quality` and `geometry`; the README explains each field.

## 4. What the warnings mean

- **`skipped_rules` is not empty.** Your `.kicad_dru` or Board Setup asked for something the router does not do
  (for example a rule that only applies inside an area, or a different via size for one net class). The list says
  which. The DRC afterwards shows whether it mattered. Details: [DRU_AUDIT](DRU_AUDIT.md).
- **`kicad_cli.by_type` lists types such as `silk_overlap`, `silk_over_copper`, `lib_footprint_issues`.** It counts
  warnings as well as errors; `errors` is the count that matters for `board_clean`. Silkscreen overlaps are cosmetic
  (move or hide a label). `lib_footprint_issues` means a footprint differs from the library copy.
- **`courtyards_overlap` or `copper_edge_clearance`.** Two parts are too close to each other, or copper is too
  near the edge. Move the part, enlarge the outline, and re-run.
- **`unplaced` is not empty.** Those parts did not fit; the attempt was not routed. Enlarge the outline or move large
  parts, or try `--hint`.
- **`netclass_wider`, `narrower_than_designer` in `quality`.** Which nets were routed at what width relative to
  their net class or to the board you gave. Check power nets by eye: thin tracks on a supply are a risk.
- **`must` / `cost` / `should` from `pcbroute verify`.** `must`: your chosen board house cannot build it (tracks or
  vias below its minimum). `cost`: buildable but extra charge (small vias). `should`: layout guidance, such as a
  decoupling capacitor far from its chip pin. Run
  `pcbroute verify ~/out/board/best/board.kicad_pcb --fab jlcpcb` (or `pcbway`, `none`).

## 5. Finish a missing connection by hand

Dense boards often end with a few connections open. To fix them in KiCad:

1. Open the board, run *Inspect > Design Rules Checker*, press *Run DRC*, and look at the **Unconnected items** list.
   Click an entry to jump to it. The thin ratsnest line shows which two pads are not joined.
2. Choose the interactive router (*Route > Route Single Track*, shortcut **X**), click the first pad and then the
   other. If the way is blocked, move a nearby part or a track out of the way first, or finish on another layer with
   a via (press **V** while routing).
3. Run DRC again until there are no errors and nothing unconnected.

If many connections are open, fixing the placement is better than fixing tracks: enlarge the outline, move one or
two big parts, and run again into a new folder. A second run with `--hint` lets pcbroute rearrange more.

## 6. Before you order

1. KiCad's DRC: no errors, nothing unconnected.
2. The result does not say `NOT READY TO ORDER`, and `pcbroute verify --fab` with your board house shows no `must`
   entries. The router keeps its own tracks and vias within the fab's minimums (`--fab jlcpcb` is the default;
   `pcbway`, `none`) and measures the written board. Violations marked `input` come from your footprints, pours or
   board rules: pcbroute never edits those, so change them in KiCad.
3. Look at the 3D view and the layers one at a time; check connector positions and orientation against your
   enclosure.
4. Check power tracks and anything carrying current by eye. The router does not know currents.
5. Produce the manufacturing files with KiCad (*File > Fabrication Outputs*), and view the Gerbers in a viewer.

pcbroute's output is a good first draft that is checked for rule violations. It is not a reviewed design; if the
board matters, have someone experienced look at it.

## Help, it did not work

See the Troubleshooting table in the [README](../README.md#troubleshooting). Two checks first:

```bash
pcbroute check-env      # kicad-cli, torch device (the engine only if you added it: setup_env.sh --with-engine)
cat ~/out/board/framed_s1/placed/placement.json    # what was placed, no_footprint, unplaced
```
