# pcbroute

pcbroute turns a KiCad schematic and your floorplan into a placed and routed KiCad board. It uses its own GPU router
and checks the result with KiCad's design rule check (DRC). It can also route a board that is already placed.

**Who it is for.** Makers and designers of small and mid-size boards: microcontrollers, USB and slow digital logic.
You place the parts that matter (connectors, edge parts, key chips) and draw the outline in KiCad. pcbroute places
the other parts without moving yours, and routes all nets.

**What it is not for.** RF, fast memory, high-speed serial buses and high-current power stages. Read the
[limitations](docs/LIMITATIONS.md) before you order a board.

New to PCB design? Start with the [user guide](docs/USER_GUIDE.md).

## Install

You need WSL2 with Ubuntu 24.04, `git`, `curl`, and KiCad 10 installed on Windows in its default folder.

```bash
bash scripts/setup_env.sh                                  # once; safe to run again
.work/mamba/envs/pcbroute/bin/pcbroute check-env           # one line per check
```

Native Linux, macOS and native Windows are implemented but not tested on a real machine. See the
[install guide](docs/INSTALL.md) for all platforms, GPU support and the optional KiCad 9 engine.

## Quick start

1. In KiCad, assign footprints, run *Tools > Update PCB from Schematic*, and draw the board outline on `Edge.Cuts`.
2. Move your connectors and key chips inside the outline. Leave all other parts in the pile outside it. Save.
3. Run pcbroute in a WSL terminal:

```bash
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
pcbroute auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_sch" \
    --frame "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
pcbroute report ~/out/board                                # the result in words
```

4. Open `~/out/board/best/board.kicad_pcb` in KiCad. Your input files are not changed.

You can also run `pcbroute ui`. It opens a local web page where you pick a board, press Route and download the result.

## Main options

| Option | Meaning |
|---|---|
| `--frame F.kicad_pcb` | The board with your outline and placed parts. Parts on the board stay where they are. Parts in the pile are placed by pcbroute |
| `--hint` | With `--frame`: your layout is a starting point. Passives and parts that serve one pin are placed again |
| `--budget 30m` | Time limit, not a duration. The router stops earlier when all nets are routed or the result stops improving |
| `--layers N`, `--both-sides` | For a schematic without a frame: number of copper layers (default 2), and parts on the bottom side |
| `--fab jlcpcb\|pcbway\|none` | The fab whose minimum sizes the router keeps and the board is checked against (default `jlcpcb`). A violation gives `NOT READY TO ORDER` |
| `--agent` | Add Claude placement hints. Off by default; placement then uses rules only |
| `--rip-existing` | For a placed board: remove the existing tracks first |

Other commands: `pcbroute place` (placement only), `pcbroute verify` (DRC and fab checks), `pcbroute report`
(summary of a run). `pcbroute auto` exits with 0 when the result is clean and 2 when it is not.
The [reference](docs/REFERENCE.md) lists the output files, the `report.json` fields, the legacy router
and a troubleshooting table.

## More

- [Documentation index](docs/README.md)
- [User guide](docs/USER_GUIDE.md): step by step, for a new PCB designer
- [Limitations](docs/LIMITATIONS.md): what the tool does not do well
- [Writing style](docs/WRITING_STYLE.md): the rule for all text in this repository

## Licensing

pcbroute is GPLv3 if you distribute it. The optional engine drives PCBWorld (GPLv3, links KiCad). Our patches for it are
in `third_party/patches/`. PCBWorld's environment code (benchmark splits, SES converter) is BSD-3-Clause and is
included with attribution. The benchmark boards come from PCBench through PCBWorld's scripts. Check their licences
before you redistribute results that include these boards.
