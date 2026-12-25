# Copperway

Copperway turns a KiCad schematic and your floorplan into a placed and routed KiCad board. It uses its own GPU router
and checks the result with KiCad's design rule check (DRC). It can also route a board that is already placed.

**Who it is for.** Makers and designers of small and mid-size microcontroller and slow digital boards.
You place the parts that matter (connectors, edge parts, key chips) and draw the outline in KiCad. Copperway places
the other parts without moving yours and attempts to route each net. Check the report for connections to finish by hand.

**What it is not for.** RF, fast memory, high-speed serial buses and high-current power stages. Read the
[limitations](docs/LIMITATIONS.md) before you order a board.

New to PCB design? Start with the [user guide](docs/USER_GUIDE.md).

## Install

These steps are for Windows 10 or 11. You do not need WSL, git, a GPU or administrator rights.

1. Install [KiCad 10 for Windows](https://www.kicad.org/download/windows/). Keep the folder that the installer suggests.
2. Download [Copperway as a ZIP file](https://github.com/twigley/copperway/archive/refs/heads/main.zip).
3. Right-click the ZIP file and select **Extract All**. Open the new folder until you see `Start-copperway`.
4. Double-click `Start-copperway`. If Windows shows a warning, read the
   [install guide](docs/INSTALL.md#if-windows-shows-a-warning).
5. Press Enter to start the setup. It downloads about 0.4 GB, once, and uses about 2.6 GB of disk space. It takes
   about 3 to 10 minutes, depending on your internet connection.

Your browser then opens the Copperway page. A **Copperway** icon on your Desktop opens it the next time.

**Status:** a full install into an empty folder worked on the developer's Windows 11 laptop (2026-12-22). Nobody
outside the project has installed it on a clean PC yet. If you are the first, the
[feedback form](docs/release/FEEDBACK.md) is for you.

Do you use WSL2, Linux or macOS, or do you want to use a GPU? Read the [install guide](docs/INSTALL.md).

## What works now, and what does not

<!-- RELEASE-NUMBERS: the coordinator updates every number in this section after the run on 135 boards. Keep the dates. -->

Copperway is a first release. Read this section before you trust a result.

**What works well now.** Small and mid-size boards with 2 or 4 copper layers and up to about 400 connections, with
slow digital logic, microcontrollers and power parts that you place yourself or leave to Copperway.

- On 2026-12-23, 54 of 78 boards of this kind were fully connected, and 51 of them had no routing error. The median run
  took about 57 s, on a laptop with an Nvidia RTX 3070 Laptop GPU, with Copperway in WSL2 (Linux inside Windows). The
  Windows start file installs the CPU build by default. It offers the GPU build when it finds an Nvidia card, or you
  start it with `-Gpu`. That Windows build ran clean on one other card (RTX 3070 Ti), but we did not run this benchmark
  with it. The
  [benchmark](docs/design/BENCHMARK_2026-12-23.md) has the details. <!-- RELEASE-NUMBERS: 54 of 78, 51, 57 s, 2026-12-23 -->
- **Without an Nvidia GPU,** the router runs on the CPU. On 2026-12-22, three small boards were fully connected on a
  laptop with an Intel Core Ultra 7 258V and no Nvidia GPU: 8 connections in 10 s, 20 connections in 11 s and 125
  connections in 121 s (the very first run took 16 s longer, because it prepares the router).
  <!-- RELEASE-NUMBERS: CPU times of 2026-12-22 -->
  We did not measure a board of 400 connections on the CPU, and we did not run these three boards on the Nvidia laptop.
  The time grows faster than the number of connections, so expect several minutes for a big board. To use an
  Nvidia GPU, read the [GPU support](docs/INSTALL.md#gpu-support) section of the install guide.

**What does not work well yet.**

- **Large boards.** Boards with more than about 400 connections often stay incomplete. On 2026-12-23, 77 of the 135
  test boards of all sizes were fully connected. Of the 36 boards with more than 500 connections, 11 were.
  <!-- RELEASE-NUMBERS: 77 of 135, 11 of 36, 2026-12-23 -->
- **Big BGA chips and FPGA or SoC boards.** We did not qualify them. Route them by hand, or expect many open connections.
- **Placement from a schematic.** This is the weaker half. On 2026-12-21 and 2026-12-22, 8 of 28 runs and 7 of 28 runs
  from a schematic ended fully connected. <!-- RELEASE-NUMBERS: 8 of 28, 7 of 28 -->
  The more parts you place yourself, the better the result. Place the key parts, the connectors and the
  edge parts in KiCad first.
- **RF, fast memory, high-speed serial buses and high-current power stages.** Route these by hand.
- **KiCad 10 only.** The boards and schematics must be KiCad 10 files (older boards are upgraded on a copy).
- **Platforms.** Full runs exist for WSL2 and for native Windows on one laptop. An AMD card (Radeon RX 6700 XT) passed a
  short test on native Linux with small boards. macOS has had no run.

**What the result words mean.**

| Word | Meaning |
|---|---|
| `BOARD CLEAN` | Every connection is routed and KiCad's DRC found no error on the board. It does not mean that the board is right: the DRC cannot see a wrong schematic, a wrong footprint or a wrong part |
| `ROUTER CLEAN (board DRC has errors)` | Every connection is routed and the new tracks are clean. KiCad still reports errors that the input board already had |
| `RULES NOT MET` | Every connection is routed, but the board misses a rule of the rules file that you gave with `-c`. The message names each rule and by how much. KiCad's DRC does not look at these rules |
| `INCOMPLETE` | Some connections are open. The report lists them. Finish them by hand |
| `NOT READY TO ORDER` | The board has an open connection, a routing error, or a track, via or hole below the minimum that your fab can make. Do not order it. Read the message: it names the cause |
| `NOT CHECKED` | KiCad's DRC did not finish, so nobody checked the board. Open it in KiCad, press B to fill the pours, run *Inspect > Design Rules Checker*, and then decide |

**Check the result before you order.** Copperway is not a certified tool. A fab check covers track width, via size,
annular rings, hole spacing, copper gaps, copper to board edge and pad spacing. It does not cover solder mask webs,
silkscreen, assembly access or electrical function. Open the board in KiCad, run the DRC, look at every power net and
every connector, and compare the result with the schematic before you send files to a fab. If you are not sure, ask
a person who builds boards.

## Quick start

1. In KiCad, assign footprints, run *Tools > Update PCB from Schematic*, and draw the board outline on `Edge.Cuts`.
2. Move your connectors and key chips inside the outline. Leave all other parts in the pile outside it. Save.
3. On the Copperway page, press **Choose KiCad file** and select your project. Then press **Route my board**.
   The first run needs some extra time to prepare the router.
4. When the run ends, press **Open board in KiCad**. The result is in a new `copperway-out` folder in your project folder.
   Your input files are not changed.

If you prefer a terminal, use the command line. Open the extracted folder in File Explorer, click the address bar,
type `powershell` and press Enter. Then run:

```powershell
$py = "$env:USERPROFILE\copperway\mamba\envs\pcbroute\python.exe"
& $py -m copperway.cli auto "C:\Users\you\Documents\KiCad\board\board.kicad_sch" `
    --frame "C:\Users\you\Documents\KiCad\board\board.kicad_pcb" -o "$env:USERPROFILE\copperway-results\board"
& $py -m copperway.cli report "$env:USERPROFILE\copperway-results\board"        # the result in words
```

To route a board that is already placed, give the `.kicad_pcb` file only. The
[quick start](docs/release/QUICK_START.md) has a sample board and the expected output. WSL2 and Linux users: see the
[install guide](docs/INSTALL.md#windows-with-wsl2).

## Main options

| Option | Meaning |
|---|---|
| `--frame F.kicad_pcb` | The board with your outline and placed parts. Parts on the board stay where they are. Parts in the pile are placed by Copperway |
| `--hint` | Allow unlocked parts to move. The frame outline stays fixed |
| `--allow-outline-growth` | With `auto --frame --hint`, let the placer try larger rectangular boards. Check the fit before ordering |
| `--budget 30m` | Approximate time budget. Placement, setup and final checks can finish after the deadline |
| `--layers N`, `--both-sides` | For a schematic without a frame: number of copper layers (default 2), and parts on the bottom side |
| `--fab jlcpcb\|pcbway\|none` | The fab whose minimum sizes the router keeps and the board is checked against (default `jlcpcb`). A violation gives `NOT READY TO ORDER` |
| `--keep-tracks all\|locked` | For a placed board: keep all existing tracks and vias (the default), or only the locked ones. The router routes around them |
| `--rip-existing` | For a placed board: remove the existing tracks first, except the locked ones |
| `--only-nets PATTERN`, `--skip-nets PATTERN` | For a placed board: route only these nets, or leave these nets out. The tracks and vias of the other nets stay. See [Route only some nets](docs/USER_GUIDE.md#route-only-some-nets) |

Other commands: `copperway place` (placement only), `copperway verify` (DRC and fab checks), `copperway report`
(summary of a run). `copperway auto` exits with 0 when routing and the selected fab checks pass.
It exits with 2 if either fails or no board was placed, and with 3 if the chosen nets are done but you left nets out. Check `board_clean` for errors elsewhere on the board.
The [reference](docs/REFERENCE.md) lists the output files, the `report.json` fields
and a troubleshooting table.

For automated checks, run `copperway verify out/best/board.kicad_pcb --strict --fab jlcpcb`.
Add `--schematic board.kicad_sch` to check the output against the original schematic.
This requires clean whole-board KiCad DRC and a passing fab check. See [strict verification](docs/REFERENCE.md#strict-verification).

## More

- [Documentation index](docs/README.md)
- [User guide](docs/USER_GUIDE.md): step by step, for a new PCB designer
- [Limitations](docs/LIMITATIONS.md): what the tool does not do well
- [Writing style](docs/WRITING_STYLE.md): the rule for all text in this repository

## Licence

Copperway is source-available under the [PolyForm Shield License 1.0.0](LICENSE). It is not open source. This is a
summary. The licence text decides.

- You can use Copperway free of charge, also at work, to design boards that you sell.
- You can change it for your own use.
- You cannot provide a product or a service that competes with Copperway. This includes a hosted routing service, a paid
  copy and a competing fork, also when it is free.

Versions published before this change stay under the GNU General Public License, version 3 or later.

The code that came from KiCad (a patch of the KiCad-based PCBWorld routing engine) is removed as of 2026-12-22. Commit `938b28b` is the last version that has it, with the legacy router that used it. The licence itself
did not change.

Some files come from other projects and keep their own licences. [THIRD_PARTY.md](THIRD_PARTY.md) lists them. Read it
before you redistribute the test boards or the benchmark results.
