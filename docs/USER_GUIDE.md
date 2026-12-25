# User guide: from schematic to routed board

Status: current, 2026-12-22. This guide is for a new PCB designer who uses Windows and KiCad 10. The steps for native
Windows are first. The commands for WSL2 follow them. We checked
the commands against `copperway --help` and the code. We took the KiCad menu names from general knowledge of KiCad 10
and did not check them again.

## What Copperway does

You give Copperway a schematic and a board file. The board file holds the outline and the parts you placed. Copperway
places the other parts, draws the copper tracks, adds a ground pour, and checks the board with KiCad's design rule
check (DRC).

Copperway does not replace your judgement. You choose the board shape, the position of the connectors and the position
of the important chips. You look at the result before you order a board.

The tool suits small boards with microcontrollers, USB and slow digital signals. It does not suit RF, fast memory or
high-current power stages. See the [limitations](LIMITATIONS.md).

### Words you will see

| Word | Meaning |
|---|---|
| board | The printed circuit board (PCB): a flat card with copper tracks that connect the parts |
| part | One component on the board, for example a resistor or a chip. Its footprint is the shape of its pads |
| pad | The copper area where a lead of a part is soldered |
| net | A group of pads that must be connected, for example all pads on ground |
| track | A line of copper on one layer of the board |
| via | A plated hole that joins a track on one layer to a track on another layer |
| pour | A filled copper area, normally ground |
| clearance | The minimum gap between copper of different nets |
| outline | The edge of the board: a closed shape on the `Edge.Cuts` layer |
| frame | The board file you give to Copperway: the outline plus the parts you placed |
| pinned | A part you placed inside the outline. Copperway never moves it |
| pile | The place outside the outline where KiCad puts all parts after "Update PCB from Schematic" |
| ratsnest | A thin line that shows two pads that still need a track. KiCad also calls them unconnected items |
| DRC | Design rule check: KiCad's check of clearance, width, holes and connections |
| fab | The company that builds your board |

> **Not on Windows with WSL2?** The steps are the same after you install Copperway. On native Linux, follow
> [Native Linux](platforms/NATIVE_LINUX.md), start the page with `copperway ui`, and read the Windows paths below as your own
> folders. On macOS, follow [macOS](platforms/MACOS.md). On native Windows, follow [Native Windows](platforms/NATIVE_WINDOWS.md). Native Windows
> has done full runs on one Windows 11 laptop. Native Linux and macOS have no full run yet.

## 1. Prepare the board in KiCad (about 15 minutes)

1. **Complete the schematic.** Give each part a footprint: in the schematic editor, use *Tools > Assign Footprints*.
   Use *Tools > Annotate Schematic* so that each part has a reference such as `R1`. Copperway does not place a symbol
   that has no footprint. It lists the symbol as `no_footprint` in `placement.json`, and `copperway auto` stops with
   "Missing footprints". One exception: with `--frame`, a symbol with an empty footprint field is not an error when the
   frame board already holds a part with the same reference inside the outline (for example a mounting hole that
   you drew on the board only). That part stays where you put it.
2. **Set layers and rules.** In the PCB editor, open *File > Board Setup*.
   - Choose the number of copper layers. Two layers are the cheapest. Four layers are easier to route.
   - Under *Design Rules*, set the minimum clearance, track width and via size that your fab can make. Look at the
     capability page of your fab.
   - Copperway reads these values from the project's `.kicad_pro` file.
   - A net class sets track width for a group of nets. Give high-current nets a net class with a wide track.
3. **Pull the parts in.** In the PCB editor, run *Tools > Update PCB from Schematic* (F8) and press *Update PCB*. All
   parts appear in the pile outside the board area.
4. **Draw the outline.** Select the `Edge.Cuts` layer and draw a closed shape. A rectangle is enough. You can add
   round corners or holes. Copperway needs a closed outline. Without it you get the error `no Edge.Cuts outline`.
   Draw the outline about 20 % larger than you think you need. A larger board is easier to route. You can make it
   smaller later.
5. **Place the parts that matter**, inside the outline:
   - connectors, switches and LEDs: any part that must sit at an edge or at a fixed spot because of the enclosure;
   - mounting holes (a part that is not in the schematic stays where it is and blocks that area);
   - key chips: the microcontroller, the regulator, the USB chip, a sensor that must sit at a given place;
   - optional: a crystal next to its chip.

   Leave the small parts (resistors, capacitors, diodes) in the pile. Copperway puts decoupling capacitors beside the
   power pins of their chip. It puts a pull-up resistor next to the pin it serves.

   **Warning:** A part counts as placed if any pad is inside the bounding box of the outline. Keep the pile well away
   from the outline. Do not leave a stray resistor inside the board unless you want it exactly there.
6. **Save and close the PCB editor.** Do not draw tracks. The router replaces all tracks and vias that are not
   locked. To keep a track that you routed by hand, lock it: select it and press **L**.

The frame can be the project's own `.kicad_pcb`. If KiCad 9 or an older version saved the frame, Copperway upgrades a
copy to KiCad 10. It does not change your file.

## 2. Run Copperway

### Option A: the web page and one icon

**Note:** We did not test this on a clean Windows machine. The full install and the page worked on the developer's
Windows 11 laptop.

1. Install Copperway once. See the [install guide](INSTALL.md). On native Windows, `Start-copperway` puts the icon on
   your Desktop for you. With WSL2, run this once in the WSL terminal:

   ```bash
   .work/mamba/envs/pcbroute/bin/copperway ui --make-shortcut
   ```

2. Double-click **Copperway** on the Desktop. A console window opens and your browser shows the page. Close the
   console window to stop Copperway.

Without the icon, double-click `Start-copperway` again. In WSL2, run `bash scripts/copperway-ui.sh`, or `copperway ui` (options: `--port N`, `--no-browser`). To
remove the icon, run `copperway ui --remove-shortcut`. Use `--dest DIR` to write the icon to another folder. If
something is missing, run `python -m copperway.ui.doctor`. It names what to fix.

### Option B: the command line

On native Windows, open the extracted folder in File Explorer, click the address bar, type `powershell` and press
Enter. Then run:

```powershell
$py = "$env:USERPROFILE\copperway\mamba\envs\pcbroute\python.exe"
& $py -m copperway.cli auto "C:\Users\you\Documents\KiCad\board\board.kicad_sch" `
    --frame "C:\Users\you\Documents\KiCad\board\board.kicad_pcb" -o "$env:USERPROFILE\copperway-results\board"
```

Put quotes around a path that has spaces. The rest of this guide shows the WSL2 form of the same command.

In WSL2, open a WSL terminal. The Windows folder `C:\Users\you\Documents\KiCad\board` is
`/mnt/c/Users/you/Documents/KiCad/board` in WSL.

```bash
cd ~/copperway
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
copperway auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_sch" \
    --frame "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
```

Use a new `-o` folder for each run. Then the earlier results stay.

What happens during the run:

1. Copperway reads the schematic through `kicad-cli`. It stops if a part or a sheet of the schematic is missing from
   the result. It places the parts of the pile around your parts and prints
   `placed: <file> (W x H mm)`. If cut-outs divide the board into areas with narrow gaps between them, it keeps each
   part in the area of its connections, and says so. It also names a part that did not fit there.
2. The router runs on the GPU, or on the CPU if there is no GPU. It prints what it does: see
   [Read the progress lines](#read-the-progress-lines).
3. The router stops in one of three cases: all nets are routed, the result stops improving, or the time limit
   (`--budget`, default 30 minutes for the whole run) is reached. Easy boards finish much sooner. If connections are open
   and time is left, the router tries them again in other orders. It keeps the finished board unless a try connects more,
   so such a run can take longer, but not longer than the time limit. Placement does not
   use all of the budget: its optional iterations stop at 40 % of the time left, at most 10 minutes. On a large board
   with a short budget (for example 5 minutes), the placement is then less refined and the router gets the time that
   is left.
4. KiCad's DRC checks the result. The run ends with a line such as
   `BOARD CLEAN: <folder> (W x H mm, unrouted 0, DRV 0); report: <file>`.
5. If the first attempt is not clean and time is left, Copperway places the parts again with more spacing and routes
   again. It keeps the best attempt.

### Stop a run early

You can end the search before the time limit and keep the tracks that are finished.

- On the web page, press **Stop** once.
- On the command line, press **Ctrl+C** once.

The router ends its search. It uses at most about 30 seconds more to settle the connections that still compete for space
and to tidy the tracks. Then the run ends as always: it writes the board, KiCad checks it, and you get the report and the
picture. The check can take some minutes on a large board. The result says that you stopped the run and how many
connections are open:

```
You stopped the run while it was resolving conflicts. 12 connection(s) are open.
```

- **To route the rest later**, route the board from the `best` folder and keep all tracks
  ([Route a board that already has tracks](#route-a-board-that-already-has-tracks)).
- **If the run has no tracks yet** (it reads the board or places the parts), there is no result to keep. The run says so
  and ends. If an earlier attempt of the same run has a routed board, you get that one.
- **To end the run at once**, press **End at once** on the page, or press **Ctrl+C** a second time. Then you get no result.

A stop never changes your own files.

### Start from a board of another tool

`copperway auto` also takes a board file from Altium (`.PcbDoc`), Eagle (`.brd`), PADS (`.asc`),
Allegro (`.brd`), EasyEDA (`.json` or `.zip`) or gEDA (`.pcb`). Copperway starts `kicad-cli pcb import` (KiCad 10 or
newer) and writes the KiCad board to `<output folder>/import/`. Then it runs the normal flow on that board.

```bash
copperway auto board.PcbDoc -o out/
copperway import board.PcbDoc -o out/    # import and check only
```

Read the warnings that Copperway prints after the import. Do this before you trust the result:

- **Design rules.** KiCad usually writes no net classes and no board minimums. If the imported board has tracks and
  vias, Copperway takes the track width, via size and clearance from them and prints one line that says so (see
  [Where the design rules come from](#where-the-design-rules-come-from)). On a board with no copper, it uses its own
  defaults (0.2 mm clearance, 0.25 mm track, 0.6 mm via with a 0.3 mm hole) and says so. A board drawn at 0.127 mm
  then gets a clearance that is too large. Put a `.kicad_pro` file with the right rules next to the imported board
  before you route.
- **Outline and nets.** Copperway warns when the board has no outline on `Edge.Cuts` or no nets.
- **Layers.** It warns about items on an undefined layer. KiCad cannot run DRC on these.
- **Formats.** Allegro, EasyEDA and gEDA work through KiCad's automatic format detection, which the KiCad help does
  not list. Treat them as experimental. A zip file with several EasyEDA Pro boards fails: import one board at a time.

The import report is in `<output folder>/import/import_report.json`. An import is not a proof that the geometry is
correct: compare the board with the original in KiCad.

### Route a board that already has tracks

You can give Copperway a board that you placed yourself (`.kicad_pcb`), with some tracks already routed. Copperway then
routes only. By default it keeps all existing tracks, arcs and vias. They are "kept copper".

```bash
copperway auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
```

- The router does not move, cut or remove kept copper. Other nets keep their clearance from it.
- Pads that kept copper already joins count as connected. The router routes only what is missing, from the pads
  or from the open ends of the kept tracks.
- If kept copper blocks a connection, that connection stays open. Move or delete the blocking track in KiCad, then run
  again.
- If you routed one net of a differential pair (for example `USB_D+`) and not the other, the router routes the other
  net beside your tracks, on its own side, at the pair's gap. Then it connects the rest as usual.

To keep only some tracks, lock them in KiCad (select them and press **L**), then run with `--keep-tracks locked`. The
router keeps the locked tracks and vias and replaces all others. `--rip-existing` does the same.

A teardrop is extra copper where a track meets a pad or a via. KiCad stores it as a small zone with a teardrop
attribute. The router removes the teardrops of the tracks that it removes, and keeps those of the tracks that stay. KiCad
makes new teardrops when it checks the routed board, if the settings of the board ask for them. If the router could not run
that check, it says so: then open the output in KiCad and choose **Edit** > **Edit Teardrops...**.

```bash
copperway auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" --keep-tracks locked -o ~/out/board
```

The [web page](#option-a-the-web-page-and-one-icon) has the same choice. Pick a board file that has tracks. An option
named "Tracks already on the board" appears. Choose **Keep all tracks** (the default) or **Keep locked tracks only**.

### Route only some nets

Many designers route the critical nets by hand and give the rest to the router. Critical nets are, for example, a crystal,
a USB pair or a motor supply. Two options choose the nets of a run on a placed board:

- `--only-nets PATTERN` routes only the nets that match.
- `--skip-nets PATTERN` leaves the nets that match out, and routes the rest.

**Critical nets by hand, then the rest.** In this example, the critical nets are the USB pair and the crystal:

1. Route the USB pair and the crystal in KiCad, and save the board.
2. Route the other nets. The router keeps your tracks and routes around them:

   ```bash
   copperway auto board.kicad_pcb --skip-nets "USB_D*" --skip-nets "XTAL*" -o ~/out/rest
   ```

3. Check the whole board. The run in step 2 did not route all the nets, so it never says that the board is ready:

   ```bash
   copperway verify ~/out/rest/best/board.kicad_pcb --strict
   ```

If your critical nets are complete, you can also run step 2 without `--skip-nets`. The router then finds nothing to add
to them, and its result is about the whole board. Use `--skip-nets` when a net must not get a new track, for example
because you want to finish it yourself.

**One group at a time.** Give the result of each run to the next run. The last run has no option, so it checks the whole
board:

```bash
copperway auto board.kicad_pcb --only-nets "SPI_*" --only-nets "class:Power" -o ~/out/one
copperway auto ~/out/one/best/board.kicad_pcb -o ~/out/two
```

How to write a pattern:

- Give the net name as KiCad shows it, with the sheet path, for example `/usb/D+`. Large and small letters are different.
- `*` stands for any text and `?` for one character. Put the pattern in quotes.
- `class:NAME` takes all nets of a net class.
- Repeat the option for each pattern. For a name that starts with a minus sign, write `--only-nets=-5V`.
- A pattern that matches no net stops the run. The message gives similar names.

What happens to the copper:

- **Other nets.** All their tracks and vias stay, also the unlocked ones. The router routes around them.
- **Chosen nets.** Their tracks stay too, and the router adds only what is missing. To route these nets again from the
  start, add `--keep-tracks locked`. This replaces the unlocked tracks and vias of the nets that you chose, and of no other net.
- **Pours of other nets.** The outline of a pour stays, and KiCad fills it again around the new tracks. A new track can cut such
  a pour in two. The router does not repair it, because that needs new copper on a net that you left out. The result says
  how many connections opened in this way. Route that net in a later run.
- **Differential pairs.** The router routes both nets of a pair together. If you choose one, it also routes the other,
  and prints a line that says so. If you leave out only one, the run stops. Leave out both, or neither.

The result has two parts: first the chosen nets, then the whole board. See [Open the result](#3-open-the-result).

### Where the design rules come from

The GPU router takes its rules from the first of these that applies:

1. A rules file that you give with `-c`.
2. The project: the `.kicad_pro` file (net classes and board minimums) and the `.kicad_dru` file next to the board.
3. The tracks and vias that the board already has. This applies only if the board has no project rules: no
   `.kicad_pro`, or one that holds only KiCad's default values. The router takes the narrowest common track width, the
   via size and the smallest gap that the designer used, and prints one line that says so.
4. The router's own defaults: 0.2 mm clearance, 0.25 mm track, 0.6 mm via with a 0.3 mm hole.

The fab minimums (`--fab`) are a floor for every value. Give `--rules-from-copper off` to skip step 3. In step 3, the
output board carries the rules that the router used: it writes them into the `.kicad_pro` next to the output board. KiCad's
design rule check and your own check in KiCad then use the same values. The router never changes your input file. The values are
in `rules_from_copper` of `report.json`. The details are in
[Rules from the existing copper](REFERENCE.md#rules-from-the-existing-copper).

### Give rules that KiCad does not hold (rules file)

Put most rules in KiCad: net classes, board minimums and custom rules. Copperway reads them. Use a rules file for what
KiCad cannot hold: a current, a voltage, an impedance, or a group of nets of equal length. Give it with `-c`:

```bash
copperway auto board.kicad_pcb -c rules.yaml -o ~/out/board
```

Example `rules.yaml`. All keys are optional. A pattern uses `*` and `?` as in KiCad.

```yaml
fab: {profile: pcbway, outer_copper_mm: 0.035, dielectric_h_mm: 0.2, er: 4.5}
nets:
  "+12V": {current_a: 3}         # a width from IPC-2221: 1.37 mm on 35 um copper, 10 C rise
  "HV*": {voltage_v: 300}        # a clearance from IPC-2221B table B2
  "SENSE_A": {width_mm: 0.3}
diff_pairs:
  - {p: USB_D+, n: USB_D-, zdiff_ohm: 90, gap_mm: 0.2}
length_groups:
  - {name: SPI, nets: [SPI_SCK, SPI_MOSI, SPI_MISO], max_skew_mm: 1.0}
keepaway:
  - {a: SW_NODE, b: AUDIO_IN, min_mm: 2.0}
via_necks:
  - {net: M1_LS, min_mm: 1.4, across: y, weights: {F.Cu: 1.0, In4.Cu: 0.434}, window: [105.6, 107.3, 120.3, 109.8]}
```

What the router does with each key:

| Key | Effect |
|---|---|
| `nets.<pattern>.width_mm`, `current_a`, `z0_ohm` | The track width of the net. A wider KiCad net class wins. A current on a board with inner layers is sized for an inner layer. Set `fab.inner_copper_mm` for that |
| `nets.<pattern>.voltage_v` | The clearance of the net, from IPC-2221B table B2 or from `fab.voltage_clearance_table`. It also holds beside a pad with a smaller clearance of its own. KiCad's DRC does not check it there |
| `nets.<pattern>.role` | Recorded in the report only. It changes no routing |
| `diff_pairs` | The two nets route as a pair. `gap_mm` sets the gap, `zdiff_ohm` sets the width |
| `length_groups` | After routing, the shorter nets of the group get bumps until the group is within `max_skew_mm` |
| `keepaway` | The nets of `a` and the nets of `b` stay `min_mm` apart: tracks, vias and pads. Other nets are not affected |
| `fab` | `profile` selects the fab when you do not give `--fab`. The other values feed the widths and clearances above |
| `via_necks` | A via of another net may cut a hole in the net's pour (a bus) only where at least `min_mm` of copper stays across the bus. See [Via necks](#via-necks) |

The run stops before it routes if the file has a problem. It names each problem, for example
`rules.yaml: nets."+12V".widht_mm: unknown key` or `rules.yaml: net_pattern MOTR_*: matches no net`.

The router writes the file's rules into the project of the output: a net class `prt_*` for each set of values, and the
keep-aways and length groups as custom rules in the `.kicad_dru`. So KiCad shows the rules and its DRC checks them.
Your input files do not change. Copy the `.kicad_pro` and `.kicad_dru` back with the board, or KiCad uses the old
rules. The report has the details in `rule_audit.rules_file` and `rules_file`.

Without `-c`, the router reads one rule from your net names: a voltage above 30 V. A net named `+48V` gets the clearance that
IPC-2221B table B2 gives for 48 V (0.6 mm), if its KiCad net class gives less. The router prints a line for each such
net, for example `rule from the net name: +48V gets 0.6 mm clearance`, and writes the rule into the output project as
above. Give `-c none` to use only the KiCad rules. `infer-constraints` guesses more from names (power widths, pairs,
keep-aways). To see all the guesses, run `copperway infer-constraints board.kicad_pcb`. Check the file that it writes,
then give it with `-c`.

#### Via necks

A bus is a wide pour that carries a large current, for example a motor supply. Each via of another net that goes
through the bus cuts a hole in it: the via and its clearance. Two vias side by side can leave too little copper. A
`via_necks` entry sets the copper that must stay across the bus.

| Field | Meaning |
|---|---|
| `net` | The net of the bus pour. The board must have a pour of this net. Required |
| `min_mm` | The copper that must stay across the bus at each via, in mm. Required |
| `across` | `y` (the default): the bus runs along x, and the router measures along y. `x`: the other way |
| `weights` | Copper layers and their weights, for example `{F.Cu: 1.0, In4.Cu: 0.434}` for thinner inner copper. The first layer sets where the bus is. Default: the first layer of the pour, weight 1 |
| `probe_mm` | The router also measures this far to each side of the via. Default 0.3 |
| `window` | `[x0, y0, x1, y1]` in mm: only the bus inside this box counts, and only vias inside it are checked |

The router keeps vias of other nets out of the places where one via alone leaves too little copper. After routing, it
checks all vias. If two vias together leave too little, it routes one of their connections again. A connection that
still breaks the rule stays open. The measure uses the pour fills of the input board, so fill the pours in KiCad
(press B) before you route. An unfilled pour gives a warning, and the router then measures its outline. KiCad has no
such rule, so its DRC does not check it. The report gives the result in `rules_file.checks.via_necks`.

#### Guides

`--guides guides.yaml` steers single nets: `order` routes a net first, `lock_on_success` also holds it once it is
routed, `corridors` (a polygon on one copper layer) and `via_regions` (a circle) make the net cheaper inside them.
`mode_pref`, `anchors` and `weights` are refused: the GPU router has no shove mode, and no router used the other two.

#### Route again with `revise`

`copperway revise ~/out/board --guides guides.yaml` routes the result of an earlier run again with your guides. The
tracks of the guided nets go, the other tracks stay. The result is in `~/out/board/revise-<N>/best/`.

### Read the progress lines

Each line starts with the elapsed time and the time limit. Then it gives the stage, the state and the next step. The web
page shows the same text. For example:

```
[2:10 of 10:00] Resolving conflicts: 112 of 125 connections settled, 13 still competing for space.
```

| Stage | What happens |
|---|---|
| Reading the board | Copperway loads the board and its design rules |
| Placing the parts | Only for a schematic: Copperway puts the parts on the board |
| Routing | The router finds a first path for each connection. Tracks of different nets can still overlap |
| Resolving conflicts | The router moves tracks that need the same space until no two nets overlap |
| Finishing | The router straightens tracks and removes vias that are not needed |
| Checking | KiCad runs its DRC on the new board |

- A connection is **settled** when it has a path that no other net needs. A connection that competes for space has a
  path, but it is not finished.
- In the first pass, a connection that is **tried** has had its turn. It can still compete for space or have no path.
- `Still working` means that Copperway is busy and has no new count. Only the time is new.
- A log file gets fewer lines than a terminal.
- The number of settled connections can go down for a time. One moved track can get in the way of another. For this
  reason Copperway does not show a percentage or the time left.
- Placement and the final checks can finish after the time limit.
- The router counts the connections that it plans. The final `unrouted` number comes from KiCad, which also counts
  connections through the pours. The two numbers can differ.

Options for this run:

- `--layers 4` sets four copper layers. Use it only for a schematic without `--frame`. Otherwise Copperway uses the
  layer count of the frame.
- `--both-sides` allows parts on the bottom of a board whose outline Copperway sizes.
- `--hint` treats your frame as a starting point. Copperway places your passives and single-pin helpers again. Your
  unlocked parts can move. Lock connectors and other parts that must fit the enclosure. The outline stays fixed.
- Only add `--allow-outline-growth` with `auto --frame --hint` if a larger rectangular board will fit.
  Review `outline_delta_mm` and the final Edge.Cuts shape in KiCad.
- `--fab jlcpcb|pcbway|none` selects the fab whose minimum sizes the router keeps (default `jlcpcb`).

## 3. Open the result

1. Open `~/out/board/best/board.kicad_pcb` in KiCad 10. In Windows Explorer, the Linux folder is
   `\\wsl.localhost\<distro>\home\<you>\out\board\best`.
2. If the pour looks empty, press **B** to refill the pours.
3. Look at the board in the 2D editor and in the 3D viewer (*View > 3D Viewer*). Check parts, outline and silkscreen.
4. Read the report in words:

   ```bash
   copperway report ~/out/board
   ```

| Line | What it means for you |
|---|---|
| `BOARD CLEAN` | All connections are made and KiCad finds no DRC error. Look at the board anyway |
| `ROUTER CLEAN (board DRC has errors)` | All connections are made and the tracks are correct, but something else is wrong. Placement is often the cause: see section 4 |
| `CONNECTED, router DRC errors` | All connections are made, but some tracks break a rule. Open KiCad's DRC and fix them |
| `RULES NOT MET (no KiCad error, ...)` | All connections are made, but a rule of your rules file is not met. Each `rule: rule not met:` line names one and by how much. Fix it by hand, or change the rule |
| `CHOSEN NETS CONNECTED; WHOLE BOARD NOT CONNECTED (5 open in nets left out)` | You left nets out. The nets that you chose are connected, and 5 connections of the other nets are open. The board is not ready to order |
| `CHOSEN NETS CONNECTED; WHOLE BOARD CONNECTED (2 net(s) left out: run copperway verify)` | The nets that you left out are connected too, for example by hand. Check the whole board with `copperway verify --strict` |
| `CHOSEN NETS INCOMPLETE; ...` | Some connections of the nets that you chose are not made. See section 5 |
| `INCOMPLETE` | Some connections are not made. `unrouted` gives the count, and each `open:` line names one. See section 5 |

`out/report.json` gives the same result as `connected`, `router_clean` and `board_clean`. `out/best/report.json`
adds `skipped_rules`, `quality` and `geometry`. The [reference](REFERENCE.md#reportjson) explains each field.

## 4. What the warnings mean

When you start from a schematic, `place` and `auto` check the written board in KiCad.
An open connection is normal before routing. A short between a movable capacitor and a
fixed connector can be fixed by moving the capacitor, so `auto` skips that placement and
can try another. It also skips placements with unplaced parts or missing footprint assignments.
An unavailable or unreadable KiCad check stops the attempt.

A conflict between fixed parts, an error inside one footprint, a footprint type mismatch
or a starved thermal stays in the report and allows routing to continue. Check
`kicad_check.blocking_error_counts` and `kicad_check.nonblocking_error_counts` in
`placement.json` or the attempt in `report.json`. The full `kicad_check.errors` list includes
item details. `place` exits with 2 for a blocked placement and 1 if checking failed.
Exit 0 can still leave board errors. Review the final DRC and run `copperway verify --strict`
on the routed board before fabrication.

For example, with 0.2 mm Default clearance and a 0.5 mm Power class, a Power pad needs
at least 0.5 mm to a pad on a different net. Other signal pads on the same component can
still use their own spacing. If a net belongs to several classes, the class with priority
sets the clearance, as in KiCad. Keep the matching `.kicad_pro` beside the schematic.

- **`skipped_rules` is not empty.** Your `.kicad_dru` or Board Setup asks for something the router does not do. An
  example is a rule that applies only inside an area. The list says which rules. The DRC after the run shows whether it
  matters. Details: [DRU audit](design/DRU_AUDIT.md).
- **`skipped_rules` says "Write A.NetName in the rule".** KiCad 10 never finds `A.Net == 'name'` true, so its DRC does
  not test that rule. The router keeps the rule. Change `A.Net` to `A.NetName` in the `.kicad_dru`, and KiCad tests it too.
- **`kicad_cli.by_type` lists types such as `silk_overlap`, `silk_over_copper` or `lib_footprint_issues`.** The list
  counts warnings and errors. The count `errors` decides `board_clean`. Silkscreen overlaps are cosmetic: move or hide
  a label. `lib_footprint_issues` comes only from `copperway verify`: a footprint differs from the library copy, or its
  library is not in your table.
- **`courtyards_overlap` or `copper_edge_clearance`.** Two parts are too close, or copper is too close to the edge.
  Move the part, make the outline larger, and run again.
- **`unplaced` is not empty.** Those parts did not fit, and Copperway did not route that attempt. Make the outline
  larger, move large parts, or try `--hint`.
- **`netclass_wider` and `narrower_than_designer` in `quality`.** They show which nets were routed at which width,
  compared with their net class or with the board you gave. Check power nets by eye. A thin track on a supply is a
  risk.
- **`note: ... via(s) are smaller than their net class asks`.** With the normal size, the search had left
  these connections open. The vias keep the minimums of
  your project and of the fab. If you do not want them, raise the minimum via size in *Board Setup > Design Rules > Constraints* and
  run again. See [Smaller vias](REFERENCE.md#smaller-vias).
- **`must`, `cost` and `should` from `copperway verify`.**
  - `must`: your fab cannot build the board (tracks or vias below its minimum).
  - `cost`: the fab can build it for an extra charge (small vias).
  - `should`: layout advice, for example a decoupling capacitor far from its chip pin.

  Run the check with your fab: `copperway verify ~/out/board/best/board.kicad_pcb --fab jlcpcb` (or `pcbway`, `none`).

## 5. Finish a missing connection by hand

Dense boards often end with a few open connections. To close them in KiCad:

1. Run `copperway report ~/out/board`. Each `open:` line gives the net, the two ends and their positions in mm. The web
   page shows the same list. For example:

   ```
   why:     1 no room between other nets
   open:    VCC: D4 pad 1 at (107.95, 111.89) mm to D2 pad 1 at (107.95, 118.24) mm (other nets hold the room)
   ```

   The `why:` line counts the reasons. See [What to do for each reason](#what-to-do-for-each-reason).

2. Open the board. Run *Inspect > Design Rules Checker* and press *Run DRC*. Look at the **Unconnected items** list.
   Click an entry to jump to it. The ratsnest line shows which two pads are not joined.
3. Select the interactive router (*Route > Route Single Track*, key **X**). Click the first pad, then the other pad.
   If a part or track blocks the way, move it first. Or finish on another layer with a via: press **V** while you route.
4. Run the DRC again until it shows no errors and no unconnected items.

### What to do for each reason

| Text in the report | What it means | What you can do |
|---|---|---|
| No way past the fixed obstacles | A pad is closed in by other pads, keep-outs, kept tracks or the board edge. More time does not help | Look at the pad in KiCad. Move the part that closes it, remove a keep-out, or unlock a track. If your fab allows it, set a smaller clearance, track width or via in the net class |
| No place for a via to the pour | A pad must reach a pour on another layer, but no via fits near it | Make room beside the pad, or draw a short track to a free place |
| No room between other nets | A way exists, but tracks of other nets fill it | Move the parts apart, make the outline larger, or use more copper layers. To close one connection by hand, move the tracks of the nets that the report names |
| Gave way to another net | It had a path, but the router used the room for another connection | As above. You can also route this net first, with `order` in a [guides file](#guides) |
| No way in the area searched | The only way is a long detour | Route it by hand along the detour, or remove the obstacle between the pads |
| Left out of this run | You left the net out with `--only-nets` or `--skip-nets` | Route it by hand, or in a later run |
| Not finished in the time limit | The router stopped before it finished this connection | Give more time with `--budget` |
| A way is left | A legal way exists, but the router did not find it | Route it by hand. This is normally quick |
| Removed for a rule | The path broke a `via_necks` rule | Change the rule, or move parts away from the bus |
| Joined by the router, open in KiCad | The router counts on a pour that does not reach the pad. Tracks often cut the pour into pieces | Refill the pours (press **B**), then add a via or a short track to the main part of the pour |

`open_reasons` in `report.json` has the details: the place, the obstacles or nets in the way, and the rule that would open
a closed pad. The [reference](REFERENCE.md#reasons-for-open-connections) lists the fields.

If many connections are open, fix the placement instead of the tracks. Make the outline larger, move one or two big
parts, and run Copperway again into a new folder. A second run with `--hint` lets Copperway rearrange more parts.

## 6. Before you order

1. Run KiCad's DRC. It must show no errors and no unconnected items.
2. Check that the result does not say `NOT READY TO ORDER`. Run `copperway verify --fab <your fab>`. It must show no
   `must` entries. The router keeps its tracks and vias within the minimum sizes of the fab (`jlcpcb` is the default;
   `pcbway` and `none` are the other choices) and measures the written board. A violation marked `input` comes from
   your footprints, pours or board rules. Copperway never edits those. Change them in KiCad.
3. Look at the 3D view and at each layer. Check connector positions and orientation against your enclosure.
4. Check power tracks and all tracks that carry current by eye. The router does not know currents.
5. Make the manufacturing files with KiCad (*File > Fabrication Outputs*). View the Gerber files in a viewer.

The output of Copperway is a good first draft that the DRC has checked. It is not a reviewed design. If the board
matters, ask an experienced designer to look at it.

## If it did not work

Read the [troubleshooting table](REFERENCE.md#troubleshooting). Run these two checks first:

```bash
copperway check-env                                 # kicad-cli and the torch device
cat ~/out/board/framed_s1/placed/placement.json    # what was placed, no_footprint, unplaced
```
