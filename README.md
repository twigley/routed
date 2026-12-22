# pcbroute

pcbroute turns a KiCad schematic and your floorplan into a placed and routed KiCad board. It uses its own GPU router
and checks the result with KiCad's design rule check (DRC). It can also route a board that is already placed.

**Who it is for.** Makers and designers of small and mid-size microcontroller and slow digital boards.
You place the parts that matter (connectors, edge parts, key chips) and draw the outline in KiCad. pcbroute places
the other parts without moving yours and attempts to route each net. Check the report for connections to finish by hand.

**What it is not for.** RF, fast memory, high-speed serial buses and high-current power stages. Read the
[limitations](docs/LIMITATIONS.md) before you order a board.

New to PCB design? Start with the [user guide](docs/USER_GUIDE.md).

## Install

These steps are for Windows 10 or 11. You do not need WSL, git, a GPU or administrator rights.

1. Install [KiCad 10 for Windows](https://www.kicad.org/download/windows/). Keep the folder that the installer suggests.
2. Download [pcbroute as a ZIP file](https://github.com/twigley/routed/archive/refs/heads/main.zip).
3. Right-click the ZIP file and select **Extract All**. Open the new folder until you see `Start-pcbroute`.
4. Double-click `Start-pcbroute`. If Windows shows a warning, read the
   [install guide](docs/INSTALL.md#if-windows-shows-a-warning).
5. Press Enter to start the setup. It downloads about 0.4 GB, once.

Your browser then opens the pcbroute page. A **pcbroute** icon on your Desktop opens it the next time.

**Status:** pcbroute has routed boards on one Windows 11 laptop. This new start file was tested with stand-ins for the
downloads, not yet with a full install on a clean PC.

Do you use WSL2, Linux or macOS, or do you want to use a GPU? Read the [install guide](docs/INSTALL.md).

## Quick start

1. In KiCad, assign footprints, run *Tools > Update PCB from Schematic*, and draw the board outline on `Edge.Cuts`.
2. Move your connectors and key chips inside the outline. Leave all other parts in the pile outside it. Save.
3. On the pcbroute page, press **Choose KiCad file** and select your project. Then press **Route my board**.
   The first run needs some extra time to prepare the router.
4. When the run ends, press **Open board in KiCad**. The result is in a new `pcbroute-out` folder in your project folder.
   Your input files are not changed.

If you prefer a terminal, use the command line. This example is for WSL2 or Linux:

```bash
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
pcbroute auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_sch" \
    --frame "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
pcbroute report ~/out/board                                # the result in words
```

The [install guide](docs/INSTALL.md#the-command-line-on-windows) shows the same command for Windows.

## Main options

| Option | Meaning |
|---|---|
| `--frame F.kicad_pcb` | The board with your outline and placed parts. Parts on the board stay where they are. Parts in the pile are placed by pcbroute |
| `--hint` | Allow unlocked parts to move. The frame outline stays fixed |
| `--allow-outline-growth` | With `auto --frame --hint`, let the placer try larger rectangular boards. Check the fit before ordering |
| `--budget 30m` | Approximate time budget. Placement, setup and final checks can finish after the deadline |
| `--layers N`, `--both-sides` | For a schematic without a frame: number of copper layers (default 2), and parts on the bottom side |
| `--fab jlcpcb\|pcbway\|none` | The fab whose minimum sizes the router keeps and the board is checked against (default `jlcpcb`). A violation gives `NOT READY TO ORDER` |
| `--keep-tracks all\|locked` | For a placed board: keep all existing tracks and vias (the default), or only the locked ones. The router routes around them |
| `--rip-existing` | For a placed board: remove the existing tracks first, except the locked ones |

Other commands: `pcbroute place` (placement only), `pcbroute verify` (DRC and fab checks), `pcbroute report`
(summary of a run). `pcbroute auto` exits with 0 when routing and the selected fab checks pass.
It exits with 2 if either fails or no board was placed. Check `board_clean` for errors elsewhere on the board.
The [reference](docs/REFERENCE.md) lists the output files, the `report.json` fields
and a troubleshooting table.

For automated checks, run `pcbroute verify out/best/board.kicad_pcb --strict --fab jlcpcb`.
Add `--schematic board.kicad_sch` to check the output against the original schematic.
This requires clean whole-board KiCad DRC and a passing fab check. See [strict verification](docs/REFERENCE.md#strict-verification).

## More

- [Documentation index](docs/README.md)
- [User guide](docs/USER_GUIDE.md): step by step, for a new PCB designer
- [Limitations](docs/LIMITATIONS.md): what the tool does not do well
- [Writing style](docs/WRITING_STYLE.md): the rule for all text in this repository

## Licence

pcbroute is source-available under the [PolyForm Shield License 1.0.0](LICENSE). It is not open source. This is a
summary. The licence text decides.

- You can use pcbroute free of charge, also at work, to design boards that you sell.
- You can change it for your own use.
- You cannot provide a product or a service that competes with pcbroute. This includes a hosted routing service, a paid
  copy and a competing fork, also when it is free.

Versions published before this change stay under the GNU General Public License, version 3 or later.

The code that came from KiCad (a patch of the KiCad-based PCBWorld routing engine) is removed as of 2026-12-22. The git
tag `legacy-router-final` marks the last version that has it, with the legacy router that used it. The licence itself
did not change.

Some files come from other projects and keep their own licences. [THIRD_PARTY.md](THIRD_PARTY.md) lists them. Read it
before you redistribute the test boards or the benchmark results.
