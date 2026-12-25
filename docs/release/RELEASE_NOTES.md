# Release notes: Copperway 0.1.0 (first public preview)

Status: draft, 2026-12-22. The owner decides the version, the date and the place of the download.

<!-- RELEASE-NUMBERS: the coordinator updates the numbers on this page after the run on 135 boards. Keep the dates. -->

## Version proposal

- **Version:** `0.1.0`. Tag: `v0.1.0`. Name: "first public preview".
- **Why not 1.0:** nobody outside the project has installed Copperway on a clean PC. Large boards and placement from a
  schematic are weak (see below). A number below 1.0 tells the reader that this is early.
- **Now:** `pyproject.toml` says `0.0.1`, and the repository has no tag (423 commits since 2026-11-24). The version
  appears in no other file or screen. The only change before the tag is the line `version = "0.1.0"` in `pyproject.toml`.
- **How:** tag the commit that the 135-board run measured. Build the ZIP file from the tag (`git archive`), not from
  `main`. Use the tag's link in `README.md`, `docs/INSTALL.md` and `docs/release/QUICK_START.md` (they point to
  `main.zip` now). Later versions: `0.1.x` for fixes, `0.2.0` for the next group of features, `1.0.0` after outside
  users have installed it and the clean-PC test passes.

- **GPU search core.** The ZIP file must also hold the two compiled files, the Windows one and the Linux one. Without
  them Nvidia cards get no fast path on native Windows, and WSL2 and Linux run the Triton scans (about 1.4 times slower), or the plain path if the PC has no C compiler
  ([GPU facts](../platforms/NATIVE_WINDOWS.md#gpu-facts)). Git does not track them. Add them when you make the ZIP file:

      git archive --format=zip -o copperway-0.1.0.zip --prefix=copperway-0.1.0/wheels/ \
          --add-file=wheels/pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl \
          --add-file=wheels/pcbroute_core-0.1.0-cp312-abi3-manylinux_2_34_x86_64.whl --prefix=copperway-0.1.0/ v0.1.0

  Check each file first with `python scripts/amd_session.py --check-wheel FILE`.

## What Copperway is

Copperway turns a KiCad 10 schematic and your floorplan into a placed and routed KiCad board, or routes a board that you
placed. It uses its own router. It checks the result with KiCad's design rule check (DRC) and with the minimum sizes of
a fab. It has a web page on your PC (nothing is uploaded) and a command line.

## What works well

- Small and mid-size boards with 2 or 4 copper layers and up to about 400 connections. On 2026-12-23, 54 of 78 such
  boards were fully connected, in a median of about 57 s (Nvidia RTX 3070 Laptop GPU, in WSL2).
- Windows install without git, WSL, Python or administrator rights: double-click `Start-copperway`. It checks the PC
  before it downloads. A full install took 168 s on 2026-12-22.
- No Nvidia GPU needed. On 2026-12-22, on an Intel laptop with no Nvidia GPU, 8, 20 and 125 connections took 10, 11 and
  121 s.
- Plain messages: each progress line says what Copperway does and what comes next. Each open connection is named.
- Result words that you can trust to be strict: `BOARD CLEAN` needs a fully connected board and no KiCad DRC error.
  `NOT READY TO ORDER` and `NOT CHECKED` stop you when something is wrong or unproven.

## What does not work well yet

- **Large boards and big BGA chips.** On 2026-12-23, 77 of 135 test boards of all sizes were fully connected, and 11 of
  the 36 boards with more than 500 connections. FPGA, SoC and BGA boards are not qualified.
- **Placement from a schematic.** 8 of 28 and 7 of 28 runs were fully connected. Place the key parts yourself.
- **RF, fast memory, high-speed serial buses and high-current power stages.** Do not use Copperway for them.
- **Other systems.** macOS has no run. Native Linux and AMD have one short test, on a Radeon RX 6700 XT. Native Windows has full runs on one laptop only.
- **No signature.** Windows can warn you when you start `Start-copperway`.
- **KiCad 10 only.** Older files are upgraded on a copy.

Read [what works and what does not](../../README.md#what-works-now-and-what-does-not) and the
[limitations](../LIMITATIONS.md). Always check the result in KiCad before you order a board.

## What is new since the earlier commits

- `Start-copperway.cmd`: the one-file install for native Windows, with checks before the download, repair of a half-made
  install, and a Desktop icon.
- One router: the GPU router, which also runs on the CPU. The older router and all AI steps are removed.
- Existing tracks and vias are kept as fixed copper. Rules files, guides and rules from the board's own copper.
- Board import from Altium, Eagle, PADS, Allegro, EasyEDA and gEDA through `kicad-cli`. Not tested on a real board of each
  format.
- Clear messages for a missing file, a project file instead of a board, and a `kicad-cli` that does not start.
- The licence changed to PolyForm Shield 1.0.0 (see below).

## Licence

Copperway is source-available under the [PolyForm Shield License 1.0.0](../../LICENSE). It is not open source. You can use
it free, also at work, for the boards that you design and sell. You cannot offer a product or service that competes
with Copperway. Versions published before the change stay under the GNU General Public License. Some test files come
from other projects: read [THIRD_PARTY.md](../../THIRD_PARTY.md).

## Install

Read the [quick start](QUICK_START.md). After the install, read the [feedback form](FEEDBACK.md): we want to hear
what stopped you.
