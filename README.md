# pcbroute

Schematic + your floorplan -> placed and routed KiCad board, for small and mid-size boards. You place the parts that
carry design intent (connectors, edge parts, key ICs) and draw the outline in KiCad; pcbroute places the rest without
moving yours, routes with its own GPU router, and checks the result with KiCad's own DRC. It also routes an
already placed board.

New to PCB design? Start with [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md). Every document is listed in
[`docs/README.md`](docs/README.md). Read [Known limitations](#known-limitations) before you order a board.

Status of this file: current, 2026-12-09.

## Quick start (WSL2, KiCad 10 on Windows)

**Easiest path (web page, one icon).** Not tested on a clean Windows machine: the Desktop-icon steps were only run
here with a stub in place of pcbroute (the generated `.cmd` started through `cmd.exe`, passed the right folder and
kept the window open on a non-zero exit).

```bash
bash scripts/setup_env.sh                  # once: lite install, see Install below
.work/mamba/envs/pcbroute/bin/pcbroute ui --make-shortcut   # once: puts "pcbroute" on your Windows Desktop
```

Then double-click **pcbroute** on the Desktop: a console window opens and your browser shows the page; close the
console window to stop. Without the icon: `bash scripts/pcbroute-ui.sh` (or `.work/mamba/envs/pcbroute/bin/pcbroute ui`, or plain `pcbroute ui` once that `bin` folder is on your `PATH`; `--port N`, `--no-browser`).
`pcbroute ui --remove-shortcut` (same full path) deletes the icon; `--dest DIR` writes it somewhere else. If something is missing, run
`python -m pcbroute.ui.doctor` (it names what to fix). The command-line flow follows.

1. In KiCad: assign footprints, open the PCB editor, run *Tools > Update PCB from Schematic*, draw the board outline
   on `Edge.Cuts`, move your connectors and key ICs inside it, leave all other parts in KiCad's pile outside, save.
2. In a WSL terminal (Windows `C:\Users\you\...` is `/mnt/c/Users/you/...`; quote paths with spaces):

```bash
cd ~/pcbroute                                    # where you cloned this repo
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
pcbroute auto "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_sch" \
    --frame "/mnt/c/Users/you/Documents/KiCad/board/board.kicad_pcb" -o ~/out/board
pcbroute report ~/out/board                      # result in words
```

3. Open `~/out/board/best/board.kicad_pcb` in KiCad (from Windows: `\\wsl.localhost\<distro>\home\<you>\out\board\best`).
   Your input files are never changed.

`pcbroute auto` takes a schematic (`.kicad_sch`, place then route) or an already placed board (`.kicad_pcb`, route
only). Our GPU router is the default. The older KiCad push-and-shove router (legacy, see [Other commands](#other-commands))
is used only if you ask for it with `--router portfolio`, or when you pass `-c`, `--guides` or a board with tracks to
keep, which the GPU router cannot honour; `auto` then says so. `pcbroute route` takes only a placed `.kicad_pcb`; given
a schematic it stops and tells you to use `pcbroute auto`.

## Install

Needs WSL2 Ubuntu 24.04 (or one of the native options below), `git`, `curl`, and KiCad 10 installed on Windows in its
default folder (pcbroute finds `/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe`). A native `kicad-cli` on `PATH` or
the variable `PCBROUTE_KICAD_CLI` (full path to `kicad-cli`) also work.

**Native Linux** (no WSL; Ubuntu/Debian/Fedora desktop with a native KiCad 10): supported in code, **untested on a real
native machine**. Same `setup_env.sh`; `kicad-cli` is found on `PATH` or via `PCBROUTE_KICAD_CLI`; `pcbroute ui`
opens your browser with `xdg-open` and `pcbroute ui --make-shortcut` adds an application-menu entry. Details, install
steps and known gaps: [`docs/NATIVE_LINUX.md`](docs/NATIVE_LINUX.md).

**macOS** (Apple Silicon first): supported in code, **untested on a real Mac**, CPU by default (the Apple GPU, `--device mps`, is opt-in and untested), lite
install only. KiCad 10 from the dmg or `brew install --cask kicad`, then the same `setup_env.sh`. Steps, audit and
known gaps: [`docs/MACOS.md`](docs/MACOS.md).

**Native Windows** (no WSL; Windows 10/11 with KiCad 10 installed natively): supported in code, **untested on a real
native Windows machine**. In PowerShell: `.\scripts\setup_env.ps1 -DryRun` to see the steps, then
`.\scripts\setup_env.ps1` (private Python environment under `.work\`, PyTorch CUDA, **Intel GPU (XPU)** or CPU build, picked from what Windows
reports; `scripts\xpu_smoke.py` checks an Intel GPU). The older KiCad 9
engine (`--router portfolio`) is not available there; the GPU router (the default) is. Triton scans on Windows need a
manual compiler setup; without it the GPU router uses a slower plain path. Details, audit and known gaps:
[`docs/NATIVE_WINDOWS.md`](docs/NATIVE_WINDOWS.md). The WSL2 route above keeps working.

```bash
bash scripts/setup_env.sh          # lite, no sudo: micromamba env, torch, pcbroute, a kicad-cli check. Safe to re-run
.work/mamba/envs/pcbroute/bin/pcbroute check-env
```

The default install is lite: it has everything `pcbroute auto` needs with the GPU router, and it skips the build of
the KiCad 9 routing engine, which was the hour-long, 2.2 GB part of the old install (the time and size the plan
measured; the lite steps themselves are not timed). The engine is needed only for `--router portfolio` (rules
files `-c`, `--guides`, keeping existing tracks) and `plan`, `revise`, `bench`. Add it later, on top of a lite
install, without redoing the rest:

```bash
bash scripts/setup_env.sh --with-engine   # the engine build: the hour-long step
bash scripts/setup_env.sh --dry-run       # only print what each step would do (add --with-engine to see the engine steps)
```

`check-env` prints one line per check; `overall: OK` needs platform and kicad-cli DRC, plus the askiff round-trip and
the engine route when the engine is installed. Without the engine those two show `SKIP` / `WARN` with the line
`engine not installed (only needed for --router portfolio): bash scripts/setup_env.sh --with-engine`, and
`overall` can still be OK. The `torch` and `claude_cli` lines are information only.
A command that needs the engine when it is not installed stops at once with that command in its message.

Prefer plain words? `python -m pcbroute.ui.doctor` checks Python, WSL2, the GPU, `kicad-cli`, the engine and the
`claude` command and says how to fix each problem (the engine row is optional). `python -m pcbroute.ui` serves a local page (this machine only) where
you pick a board, press Route, watch the log and download the result; see [`docs/USABILITY_PLAN.md`](docs/USABILITY_PLAN.md).

Where the GPU router runs (`check-env`, `torch` line, shows which):

| Hardware | Status |
|---|---|
| Nvidia (CUDA), WSL2 with the Windows Nvidia driver | fastest; setup installs CUDA torch and CuPy when `nvidia-smi` works |
| Intel GPU (PyTorch XPU) | works, tested on one Lunar Lake iGPU (Arc 140V); Triton scans need `sudo apt install libze-dev` (Ubuntu) and the Intel compute runtime should be 26.40 or newer (older ones return wrong results for four basic operations; pcbroute detects that and works around it, about 20 % slower). See [`docs/INTEL_XPU.md`](docs/INTEL_XPU.md) |
| CPU | works, slower |
| AMD (ROCm) | a plan only, never run: [`docs/AMD_ROCM_PLAN.md`](docs/AMD_ROCM_PLAN.md) |

Setup picks the Intel XPU torch build when no Nvidia GPU is visible; the router then uses `xpu` if the Intel device
is visible and otherwise the CPU. The router's default device is cuda, else xpu, else cpu.

Placement is rule-based by default. Optional: with `--agent` and the `claude` command (Claude Code) on `PATH` or in
`~/.local/bin`, the placement step reads the netlist for functional blocks (about $0.002 in the one run checked). A
benchmark showed no clear gain from it (`docs/MODEL_REVIEW.md`, section 5).

## Use

```bash
pcbroute auto board.kicad_sch --frame board.kicad_pcb -o out/   # schematic + your floorplan (the usual case)
pcbroute auto board.kicad_sch --layers 4 --both-sides -o out/   # schematic only: auto-sized outline
pcbroute auto board.kicad_pcb -o out/ [--rip-existing]                          # placed board, route only
pcbroute place board.kicad_sch --frame board.kicad_pcb -o placed/           # placement only
pcbroute verify out/best/board.kicad_pcb [--fab jlcpcb|pcbway|none]         # DRC and fab / practice checks
pcbroute report out/
```

Options that matter:

| Option | Meaning |
|---|---|
| `--frame F.kicad_pcb` | the board with your outline and placed parts. Parts on the board are pinned, parts left in KiCad's "Update PCB from Schematic" pile outside the outline are placed by pcbroute |
| `--hint` | with `--frame`: your layout is a starting point; passives and parts that serve one pin are re-placed, the rest start where drawn and may move |
| `--budget 30m` | a ceiling, not a duration: the router stops when everything is routed or it stops improving. Default 30m for `auto` |
| `--layers N`, `--both-sides` | schematic without a frame: copper layers (default 2), parts allowed on the bottom |
| `--agent` | add the Claude pass (off by default) |
| `--rip-existing` | board input: remove existing tracks first. The GPU router refuses a board with tracks or vias unless you give this, and it refuses `-c` and `--guides` |

### What you get

For `pcbroute auto <sch> --frame <pcb> -o out`:

```
out/best/<name>.kicad_pcb     the routed board, KiCad 10 format (also .kicad_pro, drc_detail.json)
out/best/report.json          the router's report for that board (quality, skipped_rules, geometry, DRC)
out/report.json               summary over all placement attempts (the file `pcbroute report` reads)
out/framed_s1/placed/         that attempt's placed board, placement.json, netlist, Claude answer
out/framed_s1/best/           that attempt's routed board
out/framed_s1.6/...           a second attempt (more spacing), only if the first was not clean
```

Without `--frame` the attempt folders are `u65`, `u55`, `u45` (tight to roomy auto-sized outlines). For a board
input, `out/best/<name>.kicad_pcb` is your file plus the new copper.

### Reading report.json

Top of `out/report.json` (the best attempt, also repeated under `best` and in `attempts`):

| Field | Meaning |
|---|---|
| `connected` | nothing left unconnected (KiCad DRC after a pour refill) |
| `router_clean` | connected, and no DRC violation involves the router's tracks or vias |
| `board_clean` | connected and no KiCad DRC error on the whole board; `null` if `kicad-cli` did not run |
| `unrouted`, `drv` | connections left open; DRC violations involving router copper |
| `unplaced` | parts the placer could not fit inside the outline (that attempt is not routed) |
| `outline_mm` | board size, width and height |
| `kicad_cli` | `unconnected`, `errors`, `routing_errors`, `by_type` (every DRC type, warnings included) |

`pcbroute report` prints one of: `BOARD CLEAN`, `ROUTER CLEAN (board DRC has errors)`, `ROUTER CLEAN (board DRC not
run)`, `CONNECTED, router DRC errors`, `INCOMPLETE`. `pcbroute auto` exits 0 when the result is clean and 2 when not.

`out/best/report.json` adds:

- `skipped_rules`: design rules from your `.kicad_pro` / `.kicad_dru` that the router does not honour (also printed
  at the start of a run). Read it: an empty list means nothing was skipped.
- `quality`: track length, via count, `netclass_wider` (nets whose class asks for wider tracks),
  `narrower_than_designer` (nets the input board ran wider than we did), plane fill; the designer's own numbers
  (`designer`, `length_ratio`, `via_ratio`) next to ours when the input board had routing.
- `geometry`: acute corners, Y joins, slack (routed length against the shortest possible) per net.
- `device` and `total_s`: where it ran and how long.

Fab minimums: `auto --fab jlcpcb|pcbway|none` (default `jlcpcb`). Our tracks and vias are routed within them, the
written board is measured against them (`fab` and `result` in `report.json`), and a violation, including one from the
input design, means NOT READY TO ORDER. The GPU path does not fill `practice` (placement-distance checks); run
`pcbroute verify` on the result for those. Always run KiCad's own DRC and look at the board before you order it.

### Other commands

These need the engine (`bash scripts/setup_env.sh --with-engine`; not part of the lite install). `pcbroute infer-constraints`,
`constraints` and `report` do not. `pcbroute verify` runs only the kicad-cli check and the practice checks without the engine.
`pcbroute route board.kicad_pcb -c constraints.yaml -o out/` and `auto` with `--router portfolio` (or with `-c` / `--guides`) use the legacy
portfolio router (KiCad's push-and-shove router driven through the PCBWorld engine). It keeps existing copper
locked unless `--rip-existing`, accepts `-c` rules and `--guides`, and can call a Claude planner (`claude -p`,
Haiku) when routing stalls; cap its cost with `--agent-budget` (USD, default 1.0). `pcbroute infer-constraints`,
`constraints`, `plan` (chat with Claude to write `guides.yaml` / `constraints.yaml`), `revise` (re-route guided nets of
a portfolio run) and `bench` (PCBWorld benchmark splits) belong to this path (`infer-constraints` and `constraints` run without the engine). KiCad 10 boards are down-converted to
KiCad 9 for the engine and the routed copper is spliced back into your original file
([`docs/M0_REPORT.md`](docs/M0_REPORT.md), R1). Fab profiles and IPC-2221B voltage clearance
(`pcbroute/constraints/standards.py`) apply on this path through `constraints.yaml` (`fab: {profile: ...}`).

## Troubleshooting

| What you see | Cause and fix |
|---|---|
| `pcbroute route needs a board (.kicad_pcb), but ... is a schematic` (older versions: `AttributeError: 'NoneType' object has no attribute 'children'`) | you gave `route` a `.kicad_sch`. Use `pcbroute auto board.kicad_sch --frame board.kicad_pcb --router gpu` |
| `kicad-cli (KiCad 10) not found` | install KiCad 10 on Windows in the default folder, or set `PCBROUTE_KICAD_CLI="/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"` |
| `no Edge.Cuts outline` | the frame board has no closed outline on `Edge.Cuts`; draw one and save |
| `NOT PLACED: [...]` or `unplaced` in the report, `nothing placed` | those parts did not fit inside the outline. Enlarge the outline, move big parts out of the way, or use `--hint` |
| parts did not move / moved | a part on the board is pinned exactly where you put it; a part left in KiCad's pile outside the outline is placed by pcbroute. Move parts in or out of the outline and save |
| `pcbroute auto --router gpu: not supported: ...` | the GPU router refuses `-c`, `--guides`, and existing tracks or vias without `--rip-existing` rather than ignore them |
| `no_footprint` lists parts in `placement.json` | those symbols have no footprint in the schematic and are not placed; assign footprints in KiCad first |
| no GPU, slow | the router falls back to the CPU; see the hardware table above. `check-env` shows which device torch sees |
| `UserWarning: Can't initialize Level Zero Sysman` on Intel | harmless, ignore it (or run `python -W ignore`) |
| `claude CLI not on PATH` in `placement.json` | harmless: the Claude pass is skipped and rule-based placement is used |
| WSL paths | Windows `C:\a b\x.kicad_sch` is `"/mnt/c/a b/x.kicad_sch"`. pcbroute converts paths for `kicad-cli.exe` itself |
| `... needs the KiCad 9 routing engine, which is not installed (this is the lite install)` | you asked for `--router portfolio`, `-c`, `--guides`, or `plan` / `revise` / `bench`. Add the engine: `bash scripts/setup_env.sh --with-engine`. Or drop those options to use the GPU router |
| `ok: False` for `engine_route` in `check-env` | the engine is installed but its build failed or did not finish: re-run `bash scripts/setup_env.sh --with-engine` |

## Known limitations

Found by routing open-source KiCad boards and checking every result with KiCad's own DRC, against the designer's
own routing of the same placement. Always run KiCad's DRC and look over the result before you order a board.

- **What it is for.** Small and mid-size boards of slow digital logic, microcontrollers and USB. Not RF, fast
  memory or high-speed serial buses, or high-current switching: those still need routing by hand.
- **Placement from a schematic is the weaker half.** On the 14-board baseline of 2026-12-05, 11 of 56
  placed-from-schematic runs came out fully connected, and one board did better than the designer's own
  placement ([`docs/V5_DECISION.md`](docs/V5_DECISION.md)). The more you place yourself, the better the result.
  Expect to finish a few connections by hand ([`docs/USER_GUIDE.md`](docs/USER_GUIDE.md)).
- **Signal integrity.** Differential pairs (found by name, `_P`/`_N` and similar) are routed side by side and length
  matched; impedance is checked on outer layers only. No crosstalk control; return paths only in a rough way (a
  cost on an outer layer that carries a ground pour, and plane islands repaired after routing).
- **Power.** No currents are known to the router: supply nets are found by name (`3V3`, `+5V`, `VBUS`, `PWR3V3` ...)
  and get 2x the track width (0.5-1 mm) or their net class's width, narrowed at tight pins. Give high-current nets
  a wide net class.
- **Design rules.** Clearance, hole and edge rules from `.kicad_dru` are read, but their conditions are only scanned
  for net names, not evaluated; other rule types are not used. One via size for the whole board. Every rule it
  skips is printed at the start of a run and listed in `report.json` (`skipped_rules`); details in
  [`docs/DRU_AUDIT.md`](docs/DRU_AUDIT.md).
- **Vias.** Through vias only. It uses more vias than a designer: 63 against 41 on machdyne-werkzeug, with the via
  clean-up pass.
- **The GPU router takes no rules files.** `auto` switches to the legacy router, with a note, when you pass `-c` or `--guides`; with `--router gpu` they are refused. It reads the
  board's own `.kicad_pro` / `.kicad_dru`.
- **Big boards.** Dense boards simply take longer (`--budget` is the ceiling). Large FPGA / SoC / BGA boards are not
  qualified.
- **Platform.** Linux / WSL2; native Linux and native Windows are untested on real machines. KiCad 10 for the schematic and frame; older frames are upgraded to KiCad 10 with
  `kicad-cli` on a copy.

## Licensing

GPLv3 if distributed: the executor drives the PCBWorld engine (GPLv3, links KiCad); our engine patches are in
`third_party/patches/` (applied by `scripts/setup_env.sh` to a pinned engine checkout in `.work/engine`). PCBWorld's
environment code (benchmark splits, SES converter) is BSD-3-Clause and vendored with attribution. Benchmark boards
come from PCBench via PCBWorld's scripts; check their licences before redistributing results that include boards.
