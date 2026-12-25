# Native Windows (no WSL)

Status: implemented 2026-12-09. **Run end to end on a native Windows machine on 2026-12-20** (see
"Native Windows run, 2026-12-20" below). The run covered the command line only. **An Nvidia card ran on native Windows on
2026-12-23** (see "Nvidia card on native Windows, 2026-12-23"). The web page and the Desktop icon were not tried. Copperway is a single-user local tool. The WSL2 route in the [README](../../README.md) keeps working
unchanged.

## What was simulated and what was run

The code was developed on WSL2.

**Simulated.** `tests/test_native_windows.py` simulates these items (the 2026-12-20 run below also ran them for
real):

- detection (`COPPERWAY_FAKE_WINDOWS=1`)
- the `kicad-cli` search, library folders and pasted paths
- the open helpers, job stop, launcher text and doctor rows

All tests point their environment variables at a temporary folder on a Linux file system.

**Run on Windows from WSL.** Test setup: Windows 10/11 host, PowerShell 5.1, KiCad 10.0.6 in
`C:\Program Files\KiCad\10.0`, and a stock Python 3.14 without the Copperway environment. Every file created on the
Windows side was deleted afterwards.

- The real `kicad-cli.exe` ran with plain Windows paths and no `wslpath`:
  - `--version` printed 10.0.6.
  - `pcb drc --format json --severity-all --units mm -o C:\...\drc.json C:\...\b.kicad_pcb` wrote the JSON file.
    It found 17 violations on the fixture.
  - `pcb render` wrote a PNG to the same folder.
  - So the commands in `verify/drc_kicad.py` and the preview work with native paths.
  - `sch export netlist` and `pcb upgrade` were not run (no schematic fixture). They use the same path helper.
- `scripts/setup_env.ps1 -DryRun` ran under Windows PowerShell 5.1 (`-ExecutionPolicy Bypass`). It prints every step
  and creates nothing. `-WithEngine` was refused with exit code 1 (the switch is removed since 2026-12-22). PowerShell 7 and a real (not dry) run were not tried.
- `platform_windows.py` ran under that Python 3.14 (a copy of the module):
  - The `kicad-cli` search finds the Program Files install. The share, config, 3rdparty and start folders resolve.
    The Desktop is read from the registry.
  - Job stop: a child in a new process group with a grandchild. `taskkill /PID n /T /F` killed both in about 1 s.
  - The generated `.cmd` file ran under the real `cmd.exe` with a stub in place of python. It ran `pushd` into a
    folder with a space and passed `-m copperway.cli ui` and `PYTHONUTF8=1`.
  - A second server bind on a busy port is refused. Python's `ThreadingHTTPServer` is safe on Windows. No change is
    needed.
- Facts about that Windows Python:
  - Output redirected to a file is cp1252, and `print("\u03a9")` raises `UnicodeEncodeError`. This is why the code has
    `setup_console()`.
  - UTF-8 mode is off. `ctypes.RTLD_GLOBAL` exists.
  - Neither `triton` nor `pcbroute_core` can be imported. This is the expected state.
- `winget search KiCad.KiCad` lists the id `KiCad.KiCad` (10.0.8).
- `nvidia-smi` is not on the PATH of this host (no NVIDIA GPU). The CUDA branch of the setup script ran on 2026-12-22 without a card: it installs, and PyTorch sees no GPU.
- Intel GPU detection (2026-12-09, real Windows PowerShell 5.1 started from WSL):
  - `Get-CimInstance Win32_VideoController` returns Name `Intel(R) Arc(TM) 140V GPU (16GB)`, DriverVersion
    `32.0.101.9175` and AdapterCompatibility `Intel Corporation`.
  - `setup_env.ps1 -DryRun` there decides "Intel GPU ... -> Intel XPU wheels (https://download.pytorch.org/whl/xpu)"
    and prints the pip command.
  - With `-AdaptersJson` (fake adapter lists), the same PowerShell gave the decisions for NVIDIA, AMD, `-NoXpu`, `-Xpu`,
    `-TorchIndex` and an old driver (`tests/test_windows_xpu.py`; skipped where no `powershell.exe` is reachable).
  - Nothing was installed.

**Not verified at all:**

- The micromamba install and the conda environment creation.
- `pip install` of torch, askiff and Copperway on Windows.
- The whole UI in a real session: browser opening with `os.startfile`, the Stop button and the preview.
- A double-click on the Desktop icon.
- Any GPU, including Intel XPU.
- Non-ASCII user names, OneDrive-redirected folders (only simulated), paths longer than 260 characters and
  antivirus interference.

## Native Windows run, 2026-12-20

This section records what was run for real with the Windows Python of the Copperway environment. Nothing ran under WSL.
The times are indicative only: other programs shared the laptop.

**Machine and versions**

- Windows 11 Home 10.0.26300, a laptop with 8 threads and 15 GB.
- Python 3.12.16 (the conda environment in `.work\mamba\envs\pcbroute`), torch 2.15.0+xpu, numba 0.68.1.
- KiCad 10.0.6 in `C:\Program Files\KiCad\10.0`. Claude Code 2.1.353.
- GPU: Intel Arc 140V. torch reports `xpu_available=True`.
- Device chosen by Copperway (`--device` not given): **cpu** (numba scans, 8 threads). This matches
  "Which device Copperway uses" below: Intel without Triton scans runs on the CPU.

**Commands.** Run from the folder with the copied files. `PYTHONPATH` pointed at the checkout.

1. `python -m copperway.cli check-env`: every row OK, overall OK. torch 8.0 s, askiff round trip 1.7 s,
   `kicad-cli.exe` 10.0.6 found at the Program Files path and the DRC of `ecc83-pp.kicad_pcb` gave 17 violations
   (169 s while the laptop was busy). The engine rows are SKIP ("not possible on native Windows"). The Claude CLI was
   found.
2. Placed board, route only: copy of `tests/fixtures/pic_programmer/pic_programmer.kicad_pcb`.
   `python -m copperway.cli auto pic_programmer.kicad_pcb --rip-existing -o out --budget 5m`.
   Result: 125 of 125 connections routed, 470 segments, 3 vias, device cpu, KiCad DRC 0 errors and 0 unconnected.
   Route time 123 s, whole run 145 s (153 s wall). The last line was `BOARD CLEAN`.
3. `python -m copperway.cli report out`: `BOARD CLEAN`, "kicad-cli passed, fab passed". 0.2 s.
4. `python -m copperway.cli verify --strict out\best\pic_programmer.kicad_pcb`: exit code 0, `"ok": true`, 10 s.
5. Schematic with a frame, `pic_programmer`: the KiCad 10 demo schematic, with the placed board above as the frame.
   For a real placement test the frame had its tracks and vias removed and 41 resistors, capacitors and diodes moved
   to a pile below the outline (y = 165 mm and more). The outline spans y = 40.6 to 139.7 mm.
   `python -m copperway.cli auto pic_programmer.kicad_sch --frame frame.kicad_pcb -o <absolute path> --budget 8m --rules-only`.
   Result: 63 parts, 0 unplaced, 0 missing footprints, 125 of 125 connections routed, no DRC errors
   (`BOARD CLEAN`). Placement and checks 165 s, route 166 s, about 6.5 min wall time under load.
   `report` and `verify --strict` on the result gave the same passes (`"ok": true`, 38 s).
6. Schematic with a frame, `ecc83`: the KiCad demo `ecc83-pp.kicad_sch` with its own board as the frame (6 parts
   moved out of the outline, tracks removed, KiCad 9 file format that Copperway upgraded). 15 parts, 0 unplaced,
   20 of 20 connections routed, `BOARD CLEAN`, 82 s wall. `report` and `verify --strict`: exit code 0, 17 s.

The fixtures have no schematics, so the schematic runs used the demo projects of the KiCad install
(`share\kicad\demos\pic_programmer` and `...\ecc83`).

**What this proves.** The command line works on native Windows for a placed board and for a schematic with a frame,
on the CPU, with the real `kicad-cli.exe` and `verify --strict`. Paths with backslashes, UTF-8 output and the
`kicad-cli` search worked.

**Still untested on native Windows**

- Running on the Intel GPU (`--device xpu`) and CUDA. No Nvidia card on this machine.
- The web page (`copperway ui`), the Stop button, the browser opening and the Desktop icon. Tests for them run with
  fakes only.
- `setup_env.ps1` without `-DryRun` on a clean machine. The environment used here was built earlier.
- Folders with spaces or non-ASCII names, OneDrive-redirected folders, paths over 260 characters.
- The Claude passes (`--agent`) and the `copperway plan` command were not tested. We removed them on 2026-12-21.

**Scripts need LF line endings.** A Windows checkout with `core.autocrlf=true` gives the `.sh` files CRLF endings.
Then `bash scripts/setup_env.sh` and `bash -n` fail (`syntax error near unexpected token do\r`). The repository has
no `.gitattributes`. This breaks `tests/test_macos.py::test_scripts_portable_to_bash32_and_bsd` on such a checkout.
Suggested fix: add `*.sh text eol=lf` to a `.gitattributes` file.

## Nvidia card on native Windows, 2026-12-23

A second laptop with an RTX 3070 Ti (8 GB, driver 621.47), Windows 11 and KiCad 10.0.9. The commit was `3c656b3`. The Windows
wheel is the one in `wheels\`. `scripts/amd_session.py --check-wheel` said that it fits these sources. Nothing else used the
card during the timed runs. The laptop was plugged in. Everything ran in its own folder, with no administrator rights.

**Install** (`Start-copperway.cmd -Gpu -Yes -NoShortcut -NoStart`, with `COPPERWAY_WORK` set for that one window):

- It worked at the first try. It chose the `cu132` wheels, installed the Rust core and ended with the doctor line
  `PyTorch 2.15.0+cu132 on cuda: NVIDIA GeForce RTX 3070 Ti Laptop GPU, search path: Rust core`.
- Time: 559 s (the developer laptop: 212 s). Torch itself downloaded in 35 s. The rest was unpacking and the small packages.
- Disk: 4.4 GB in the work folder (the table above says 5.4 GB for the same step on the developer laptop).
- `-DryRun` and `-CheckOnly` printed the right decision and the exact pip command.

**What is proved**

| Question | Answer | How we know |
|---|---|---|
| Does torch see the card? | Yes: `cuda.is_available()` is true, a matrix product ran on the card | script, output read |
| Does the Rust core load? | Yes: `core.load()` returns the module, `arch()` is `sm_86`, `abi()` is 2, no warning. Triton is `None` | script, output read |
| Does the router use it? | Yes. In one run of `sensor_node` the core had 219 `relax`, 219 `trace` and 213 `costs` calls (we counted them with a wrapper around the module). The card showed 100 % load and 3.5 GB of memory | counted, and sampled with `nvidia-smi` |
| Which device does Copperway pick without `--device`? | `cuda` (`pick_device()`), and the report says `search path: Rust core` | output read |

**Routes.** Five of the boards of [`examples/boards`](../../examples/boards/README.md) and the fixture `pic_programmer`, with
`copperway auto` and a budget of 5 minutes. One run each, one after the other. The files that a board has (`rules.yaml`) were given
with `-c`. The result was the same in all 18 runs: 0 open connections, KiCad found 0 errors. "Windows GPU" is the Rust core.
"WSL GPU" is Ubuntu in WSL2 on the same laptop. It ran the plain path (this laptop has no C compiler, so Triton did not start; inferred from the machine, not logged). The Linux wheel of the core was not installed there either.
The time is the whole run in seconds. The time in brackets is the search only.

| Board | Connections | Windows GPU | Windows CPU (numba) | WSL GPU |
|---|---:|---:|---:|---:|
| `sensor_node` | 50 | 41 (16) | 56 (35) | 131 (119) |
| `buck_5v` | 29 | 51 (25) | 50 (27) | 119 (109) |
| `adc_frontend` | 47 | 39 (17) | 50 (26) | 81 (70) |
| `macropad_4x4` | 65 | 51 (13) | 92 (55) | 314 (300, budget used) |
| `si` (fixture) | small | 27 (5) | 30 (8) | 38 (30) |
| `pic_programmer` (fixture) | 125 | 109 (59) | 252 (209) | 318 (301, budget used) |

- The search on the Windows GPU is faster than on the Windows CPU on every board: 1.1 to 4.3 times, and more on larger boards.
  The whole run has about 25 s of fixed cost (reading, KiCad's two checks), so small boards gain less. For the whole run the
  gain is 0.98 to 2.3 times: `buck_5v` took 51 s on the GPU and 50 s on the CPU.
- The WSL2 column was the slowest of the three. It ran the plain path (no C compiler on that laptop, so Triton did not start; inferred
  from the machine, not logged). It says nothing about Triton, and nothing about the card with the core. On the two largest boards
  it used the whole budget of 300 s and was still clean. We did not measure the CPU in WSL2. `scripts/setup_env.sh` did not
  install the core there (it does now, from `wheels/`), and it did not install a compiler. The WSL2 column and the three-order FPGA
  run in `examples/boards/README.md` are plain-path numbers.
- **WSL2 with the core, 2026-12-24.** See the next table. It replaces the WSL2 column for the question "how fast is WSL2?".
- Another program used the card from 08:30 to 09:23 of the same day. We discarded every time taken before that.

**WSL2 on the same laptop, set up by `scripts/setup_env.sh`, 2026-12-24** (commit `00abb90`, one run for each cell). With the
Linux wheel in `wheels/`, the script installed the core and said "the core starts on this GPU". A wheel from other sources was refused
with a warning, as intended. With no core and no C compiler, Copperway then chose the CPU by itself. For the Triton column we turned
the core off (`COPPERWAY_CORE=0`) and put a C compiler in the environment. All 14 runs ended with 0 open connections and 0 errors.
The time is the whole run in seconds, with the search in brackets.

| Board | Rust core | Triton | CPU (numba) |
|---|---:|---:|---:|
| `sensor_node` | 11 (2.7) | not run | 27 (19) |
| `buck_5v` | 13 (3.1) | not run | 13 (4.5) |
| `adc_frontend` | 11 (2.5) | not run | 13 (5.4) |
| `macropad_4x4` | 17 (2.8) | 18 (5.1) | 23 (12) |
| `si` (fixture) | 10 (0.7) | not run | 8 (1.4) |
| `pic_programmer` (fixture) | 25 (8.1) | 29 (12) | 47 (32) |

Do not compare these times with the table above: the code is one day newer. We did not repeat the native Windows runs. The
[FPGA board](../../examples/boards/README.md) also ran there with the core.

**Tests.** `pytest` on native Windows over the files that touch the device (`test_router`, `test_blocked_skip`, `test_core`,
`test_windows_cuda`, `test_cpu_scan`, `test_windows_xpu`, `test_native_windows`): 160 passed, 19 skipped, 1 failed. The CUDA cases of
`test_router.py` and `test_blocked_skip.py` ran on the card and passed. `test_core.py` is skipped on Windows (it compares with
Triton). `test_windows_cuda.py` needs the Microsoft C++ compiler `cl` and was skipped. The failure was a fault of the test
`test_xpu_without_triton_scans_yields_to_cpu_numba`: it made a tensor on `xpu`, which a CUDA build of torch cannot do. It
passed only where torch has XPU support. We fixed the test.

**The test script of the card.** `scripts/gpu_test.py --quick` (boards `si` and `ecc83`, 3 fixed rounds each) ended with
"OK. The GPU path works and its tracks are right". The seconds of routing, without reading, writing and checks:

| Board | CPU | GPU without the core | GPU, Rust core | CPU / core |
|---|---:|---:|---:|---:|
| `si` | 6.1 | 275.4 | 1.9 | 3.2 x |
| `ecc83` | 9.0 | 304.6 | 4.4 | 2.0 x |

The tracks of the core are the same as on the CPU and as in the stored Linux reference. This is the proof that the real driver takes
the kernels and gives the right bits. The GPU without the core (the plain path) is 60 to 140 times slower than with it, which is
why Copperway needs the core on Windows. We did not run `windows_gpu_test.ps1` itself (its own install into a second folder).

**Stop.** We stopped three runs with the stop file (`COPPERWAY_STOP_FILE`, the file that the web page makes), during routing and during the
checks. The router said "Stopping" in the same second. The search ended 0.4 to 2.7 s after the file appeared. The board was
complete in these runs, so the stop kept all tracks. The rest of the time (15 to 35 s) is KiCad's check of the finished board. We
did not stop a board that was far from done.

**Faults in the documents and scripts**

- The set-up time (212 s) and disk size (5.4 GB) in the table above came from one laptop. The second laptop needed 559 s and 4.4 GB.
  The table now gives both.
- `scripts\windows_gpu_test.ps1` writes its set-up log with `*>`. Windows PowerShell 5.1 makes that file UTF-16, and most tools
  show it with a space between the letters. We changed it to UTF-8.
- The test fault above.
- `INSTALL.md` says to download the ZIP file of the main branch. That ZIP file has no `wheels` folder, so `-Gpu` finds no core and
  the card is not used. The text of the GPU row names the ZIP file of a release, but the Windows steps do not. We added a line.

## What differs from WSL2 and native Linux

| | WSL2 | Native Linux | Native Windows |
|---|---|---|---|
| Detection | `is_wsl()` | `is_native_linux()` | `platform_env.is_windows()`: `sys.platform == "win32"`, or `COPPERWAY_FAKE_WINDOWS=1` (tests) |
| kicad-cli | env, PATH, `/mnt/c/Program Files/KiCad/*` | env, PATH, `/usr/bin`... | `$COPPERWAY_KICAD_CLI`, PATH, `%ProgramFiles%\KiCad\*\bin\kicad-cli.exe` (also `ProgramW6432`, x86), `%LocalAppData%\Programs\KiCad\*\bin`; newest first |
| Paths to kicad-cli | `wslpath -w` | plain | plain Windows paths (verified above) |
| Library dirs | Windows share dir under `/mnt/c` | `/usr/share/kicad`... | `<install>\share\kicad`, `%APPDATA%\kicad\10.0\fp-lib-table`, `Documents\KiCad\10.0\3rdparty` (also `OneDrive*\Documents`) |
| UI start folder | Windows `Documents/KiCad` | `~/Documents/KiCad` | `Documents\KiCad` (or OneDrive's), else the user folder |
| UI pasted paths | `C:\`, `\\wsl.localhost` converted | passed through | quotes, `~`, `%VAR%`, `/mnt/c/...` -> `C:\...`; UNC kept |
| Open browser / folder | wslview, explorer.exe | xdg-open | `os.startfile` (a `.kicad_pcb` opens in KiCad); falls back to `webbrowser` |
| UI job stop | `killpg(SIGTERM)` | same | `CREATE_NEW_PROCESS_GROUP` + `taskkill /T /F` (kills the engine and kicad-cli children too) |
| Desktop shortcut | `copperway.cmd` via `wsl.exe` | `.desktop` | `copperway.cmd` calling the env python directly (`pushd`, `PYTHONUTF8=1`); Desktop from the registry; `--dest DIR` overrides. No `.lnk` (a `.cmd` is enough, shows a console window which is the server) |
| Setup | `setup_env.sh` | `setup_env.sh` | `scripts\setup_env.ps1` |
| check-env `platform` | ok, wsl2 true | ok, note | ok, note |
| KiCad 9 engine (`--router portfolio`, removed 2026-12-22) | yes (build) | yes (build) | **no** |

Logic lives in `copperway/platform_windows.py`; `platform_env.py`, `launcher.py`, `check_env.py`, `ui/*` and `cli.py` only dispatch.

## Install steps (native Windows)

1. **Install KiCad 10 for Windows.** Use the [KiCad download page](https://www.kicad.org/download/windows/) (default
   folder) or run `winget install KiCad.KiCad`. If you install it elsewhere, set `COPPERWAY_KICAD_CLI` to the full path
   of `kicad-cli.exe`: `setx COPPERWAY_KICAD_CLI "D:\KiCad\10.0\bin\kicad-cli.exe"`.
2. **Install git** (askiff needs it): `winget install Git.Git`. Windows 10 1803 and later already have `tar.exe`.
   The setup script uses it to unpack micromamba.
3. **Choose a GPU (optional).** The script decides from what Windows reports. `-DryRun` prints the decision and the
   exact pip command.
   - NVIDIA: install a current driver so that `nvidia-smi` works. The script then installs the CUDA build. The default
     index is `cu132`. It needs driver 595 or newer. See [GPU facts](#gpu-facts).
   - Intel: the script looks for an adapter in `Get-CimInstance Win32_VideoController` whose name starts with
     `Intel(R)` and contains Arc, Graphics, Iris, UHD or Xe. It then installs the **XPU build** from
     `https://download.pytorch.org/whl/xpu`. Install the Intel graphics driver first. PyTorch names
     **32.0.101.9175 WHQL** as the validated Windows driver and recommends it or a newer one. You do not need to
     install oneAPI: "the runtime libraries come with the wheel dependencies" (see the table below).
   - Otherwise the script installs the CPU build. For an AMD card there is a test, [Test-AMD](AMD_TEST.md). `-Amd gfx1100` installs
     AMD's PyTorch build by hand.

   Switches: `-Xpu` forces the XPU build. `-NoXpu` forbids it. `-TorchIndex xpu|cpu|cu126|<url>` sets the index.
   A second run skips torch when the right build can be imported (for XPU: `torch.xpu.is_available()`). If a CPU torch
   is next to an Intel GPU, the script prints a command to replace it (`pip uninstall -y torch`, then the install).
   The script does not uninstall anything. After an XPU install the script runs the `xpu_compat` self-check. If
   `torch.xpu` is not available, the script says why in plain words.
4. **Install Copperway.** In PowerShell, run these commands. The script needs no administrator rights. It puts
   everything under `.work\`. You can run it again.

       git clone <this repository>
       cd copperway
       .\scripts\setup_env.ps1 -DryRun
       .\scripts\setup_env.ps1

   If Windows blocks scripts, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_env.ps1`.
5. **Check the install.** Run these two commands. You can also put `.work\mamba\envs\pcbroute\Scripts` on your PATH
   and use `copperway ...`.

       .\.work\mamba\envs\pcbroute\python.exe -m copperway.cli check-env
       .\.work\mamba\envs\pcbroute\python.exe -m copperway.ui.doctor

6. **Run Copperway.** Run `... -m copperway.cli ui`. Run `... -m copperway.cli ui --make-shortcut` to put `copperway.cmd`
   on the Desktop. `--remove-shortcut` deletes it.

Sources for the script:

- micromamba for Windows is `https://micro.mamba.pm/api/micromamba/win-64/latest`. It is a `.tar.bz2` archive.
  `Library/bin/micromamba.exe` in it is the program. See the
  [micromamba installation page](https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html).
  We read the archive listing on 2026-12-09.
- PyTorch Windows wheels are at `https://download.pytorch.org/whl/<cpu|cu126|cu128|cu130|...>`. We read the index
  listing on 2026-12-09 and found cp312 win_amd64 wheels. The selector page needs JavaScript, so we could not read it.
  On 2026-12-22 we read them again: PyTorch 2.15.0 is there for `cpu`, `cu132`, `cu134` and `xpu`. The default is `cu132`.

## GPU facts

**The GPU path ran on native Windows with an Nvidia card on 2026-12-23**, on one laptop with an RTX 3070 Ti. See
[the results](#nvidia-card-on-native-windows-2026-12-23). It was clean on six boards. In the search it was 1.1 to 4.3 times faster than the CPU, and for the whole run 0.98 to 2.3 times. The CPU
build stays the default until a second card has confirmed this.

An Nvidia GPU has two fast search paths. Both do the same work and give the same tracks:

- **Triton** is a compiler package for GPU code. PyTorch has it on Linux only. A community build for Windows exists
  (`triton-windows`). We did not try it.
- **The Rust core** (`pcbroute_core`) is our own compiled file. Since 2026-12-22 it also builds for Windows. It is the only
  fast path that Copperway offers there.

Without both, the GPU runs the plain path: one cell in each round, not a whole straight run. That is slow, so Copperway then
chooses the CPU with numba (`copperway/device.py`). `--device cuda` still forces the card.

### The GPU build

| Item | Value |
|---|---|
| Command | `Start-copperway.cmd -Gpu`. The first start also offers it when it sees an Nvidia card. `-Cpu` goes back |
| Download | 2.4 GB, of which PyTorch is 2.1 GB (CPU build: 0.4 GB) |
| Disk | 5.4 GB, measured on 2026-12-22, and 4.4 GB on a second laptop (CPU build: 2.6 GB). The setup asks for 10 GB free, because the download needs space too |
| Setup time | 212 s on the developer laptop, 559 s on a second laptop (2026-12-23) |
| PyTorch | `torch 2.15.0+cu132`. PyTorch 2.15 for Windows exists for CUDA 13.2 and 13.4 only |
| Nvidia driver | 595 or newer. CUDA 13 starts at 580, but an older driver than 595 refuses the kernels of CUDA 13.2 |
| Rust core | `wheels\pcbroute_core-...-win_amd64.whl`, 0.15 MB. The ZIP file of a release holds it. The setup never builds it |

Until 2026-12-22 the setup used the index `cu128`. It has no PyTorch 2.15, so `-Gpu` could not install.

How the core finds its libraries (`copperway/router/core.py`): the driver is `nvcuda.dll` in System32. The run-time compiler NVRTC
is `torch\lib\nvrtc64_130_0.dll`, which the CUDA build of PyTorch brings. If one is missing or too old, `copperway doctor` says
which, and what to do.

### What is proved without a card

A pretend `nvcuda.dll` (`tests/fake_hip/mock_hip.cpp`) runs our kernels on the CPU, behind the real Windows wheel and the real
NVRTC of PyTorch 2.15.0+cu132. With it, on native Windows:

- The core starts, and each failure of the driver gives one clear message.
- NVRTC compiles all 16 kernels, with no fused multiply-add.
- Each kernel gives the same bits as the CPU path. The board `si` gets the same tracks as on the CPU.

Only a card can prove the speed, and that the real driver takes the kernels. The run on a real card is below.

### Test a PC with an Nvidia card

1. On the development PC, put both wheels (`win_amd64` and `manylinux`) into the folder `wheels`. Then make the ZIP file:

       python scripts/gpu_test.py --pack copperway-gpu-test.zip --corpus CORPUS

2. On the test PC, install KiCad 10 and Nvidia driver 595 or newer. Extract the ZIP file into a short folder, for example `C:\pt`.
   Connect the charger, and close other programs.
3. If the PC has WSL2, run the Linux half first. In the WSL2 terminal, with a copy in the Linux home folder:

       cp -r /mnt/c/pt/copperway-gpu-test ~/pt && cd ~/pt && bash scripts/setup_env.sh
       .work/mamba/envs/pcbroute/bin/python scripts/gpu_test.py
       cp gpu-test-results/wsl2/tracks.json /mnt/c/pt/wsl2-tracks.json

4. In PowerShell, in the folder `C:\pt\copperway-gpu-test`:

       powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows_gpu_test.ps1 -Reference C:\pt\wsl2-tracks.json

   Add `-Quick` for a first try with two small boards.
5. Read the summary at the end. Send back the ZIP file that it names, and the one from WSL2.
6. Delete `C:\pt` and `%USERPROFILE%\copperway-gpu-test`.

The test routes each board with 3 fixed rounds: on the CPU, on the GPU without the core (small boards) and on the GPU with the core
three times. It compares the tracks with each other, with `scripts/gpu_reference.json` (Linux) and with the WSL2 run.

### Build the Windows wheel

This is for developers. You need the Visual Studio Build Tools (C++) and Rust. Then:

    cd rust\pcbroute-core
    maturin build --release --locked
    copy target\wheels\pcbroute_core-*-win_amd64.whl ..\..\wheels\

One wheel works for Python 3.12 and newer. It holds the Nvidia and the AMD back end.

### Other devices

- **CPU** works. The doctor warns that it is slower.
- **CuPy** is used only by `bench/gpu_kernels.py`. The setup script does not install it.

## Intel GPU (XPU) on native Windows

Researched 2026-12-09. Target machine: an Intel Arc 140V integrated GPU (Lunar Lake) with Windows graphics driver
32.0.101.9175. This machine already runs the XPU path under WSL2 (see [Intel XPU](INTEL_XPU.md)). Each answer has a
label: **verified** (with source and date), **inferred** or **unknown**.

| Question | Answer | Label |
|---|---|---|
| Official XPU wheels for native Windows? | Yes: `https://download.pytorch.org/whl/xpu/torch/` lists `torch-<v>+xpu-cp312-cp312-win_amd64.whl` for 2.8.0 ... 2.15.0 (also cp310, cp311, cp313, cp314) | verified: index listing, 2026-12-09 |
| Same version as the Linux env (2.15.0+xpu)? | Yes: 2.15.0+xpu, cp312 win_amd64 present next to the Linux wheel; plain `pip install torch --index-url .../whl/xpu` takes the newest | verified: index, 2026-12-09 |
| Runtime bundled? | Yes, as pip dependencies: the 2.15.0+xpu wheel requires `intel-sycl-rt`, `intel-cmplr-lib-rt`, `intel-opencl-rt`, `onemkl-sycl-*`, `mkl`, `tbb`, `umf`, `intel-pti` ... (all `==2026.1.x`), pulled by pip. Intel's prerequisites page: for the official wheels "you only need the Intel GPU driver"; "the runtime libraries come with the wheel dependencies" | verified: wheel METADATA (Requires-Dist), 2026-12-09; Intel page (version 2.16 of it), 2026-12-09 |
| Windows version | "Windows 11" is the listed OS for client GPUs; no build number given. Windows 10: not listed | verified (PyTorch 2.15 `get_start_xpu` page, 2026-12-09); Win 10 behaviour unknown |
| Supported GPUs | The page lists Arc A-/B-Series, Core Ultra (Series 1) Meteor Lake-H, Core Ultra (Series 2) Arrow Lake-H and "Core Ultra Mobile Processors (Series 2) with Intel Arc Graphics (Lunar Lake)", Panther Lake. The name "Arc 140V" is not written out; Lunar Lake is the 140V/130V iGPU | verified (page); 140V = Lunar Lake: inferred (general knowledge) |
| Driver | Intel: "validated against Windows graphics driver 32.0.101.9175 WHQL Certified. We recommend using this version or newer." The author's driver is exactly that one. Older drivers: unknown | verified: Intel prerequisites page, 2026-12-09 |
| Visual C++ redistributable, Windows build minimum | not mentioned by either page | unknown (a missing VC++ runtime would show as a DLL load error on `import torch`; that is the generic torch-on-Windows cause, inferred) |
| `torch.xpu` prints warnings on Windows? | None known. On Linux/WSL2 stock torch prints "Can't initialize Level Zero Sysman"; the Windows behaviour was not seen. Copperway's own code suppresses it around `is_available()` | unknown |
| Triton for XPU on Windows? | Yes, wheels exist: `triton_xpu-3.6.0 ... 3.9.0-cp312-cp312-win_amd64.whl` (about 247 MB for 3.9.0), and torch 2.15.0+xpu **requires `triton-xpu~=3.9.0`** on every platform, so pip installs it with torch (same 3.9.0 as the Linux env) | verified: index + METADATA, 2026-12-09 |
| What does Triton-XPU need on Windows to compile kernels? | A C compiler (MSVC, from Visual Studio / Build Tools: needs an administrator install) and Level Zero headers. PyTorch's Intel page: "include LevelZeroSDK in the installation package for `torch.compile` usage on Windows". Community reports: the headers are not in the driver; a `level-zero-win-sdk-*.zip` from https://github.com/oneapi-src/level-zero/releases unzipped with `ZE_PATH` pointing at it (tested with v1.19.2 by that report) | Intel page: verified 2026-12-09; the rest: web search of Intel xpu-backend issue 3386 and a torch-xpu-ops discussion, not reproduced here; whether the wheel bundles headers/launcher sources: unknown (the wheel was not downloaded) |
| Optional flag in the script? | **No**: MSVC Build Tools need administrator rights, so this stays a manual step (below); nothing is installed for you | decision |
| Stock-op bugs (nonzero, bool index, unique, repeat_interleave) on Windows drivers? | **Unknown.** Seen on Linux compute runtime 26.01, fixed by 26.40 under WSL2. Windows ships its own user-mode driver (32.0.101.9175); whether it has the same bug was not measured | unknown |

What this means for Copperway: nothing breaks if Triton cannot compile.

- `sweep.available()` does one trial launch. If any exception occurs (no compiler, no headers), it prints one warning,
  "Triton scans unavailable, using the plain relaxation".
- The router then runs the plain path. The answer is the same, but it needs about 20 to 60x more rounds on Linux
  (`si`: 75.6 s plain, 3.9 s Triton; see [Intel XPU](INTEL_XPU.md)).
- The `xpu_compat` shim probes for the bugs (`COPPERWAY_XPU_SHIM=0|1` forces it) and has no code for one operating
  system. `tests/test_windows_xpu.py` runs it under `COPPERWAY_FAKE_WINDOWS=1`.
- Only an XPU run on a real Windows machine shows whether the shim is needed there.

**Optional manual step for Triton scans.** This step is untested. Do it only after the plain XPU path works.

1. Install Visual Studio Build Tools with the "Desktop development with C++" workload. This needs administrator rights.
2. Unzip the Level Zero SDK.
3. Set `ZE_PATH` to the unzipped folder.
4. Run Copperway from a "Developer Command Prompt", so that `cl.exe` is on the PATH.

The doctor still reports OK for the torch row. To see the speed, look at the route time in `scripts\xpu_smoke.py`
and check that the "Triton scans unavailable" warning is gone.

**Smoke script and what to send back.** After `setup_env.ps1`, run:

    .\.work\mamba\envs\pcbroute\python.exe scripts\xpu_smoke.py

Add `--skip-cpu` to skip the 5 minute CPU route. The script does these steps:

1. It prints the torch version, the XPU availability, the device and the driver. The `driver` value is the Level Zero
   driver version, not the Windows driver version.
2. It runs the stock-operation probe.
3. It routes `tests/fixtures/si` on xpu and on cpu, and compares the two results.
4. It ends with a JSON block.

Send back this information:

- the whole output from `==== SUMMARY`
- the output of the "PyTorch" and "Intel GPU check" steps of the setup script
- the output of `Get-CimInstance Win32_VideoController | Select Name,DriverVersion`
- the text of any "Triton scans unavailable" warning

If `torch.xpu` is not available, the script says why in plain words (driver, CPU build of torch, or remote desktop).

Reference run on the WSL2 machine of the author (Linux, torch 2.15.0+xpu, triton 3.9.0, compute runtime 26.40): `si`
routes in 3.3 s on xpu (6.6 s wall) and in 85.1 s on cpu. Both runs give 49 segments, 0 vias, 0 unrouted and 255.2 mm.
The four stock operations are ok.

## Audit

Line numbers are those of the audit commit and drift. "Fix" is what the code does now. "none" = checked, nothing breaks.

| file:line | assumption | fix |
|---|---|---|
| `ui/__main__.py:91,200` (`start_new_session`, `os.killpg`, `signal.SIGTERM`) | POSIX sessions and process groups | `platform_env.job_popen_kwargs()` / `terminate_job()`; Windows: `CREATE_NEW_PROCESS_GROUP`, `taskkill /T /F` (run for real) |
| `ui/__main__.py:91` (`text=True`) | child pipes decoded in the locale (cp1252) | Windows kwargs add `encoding="utf-8"`, `errors="replace"`, `PYTHONUTF8=1` for the child |
| `ui/__main__.py:165-190` | `.exe` kicad-cli means "write the preview to the Windows temp dir" | only when also `is_wsl()`; native uses plain paths and the normal temp dir (render run for real) |
| `ui/__main__.py:307-312`, `platform_env.py` | wslview/xdg-open | `os.startfile` |
| `ui/__main__.py:313-319` | port-busy detection | none (verified: Windows refuses a second bind) |
| `ui/__main__.py` Ctrl+C | `KeyboardInterrupt` then `stop_job()` | none; the job is in its own group so Ctrl+C does not hit it, `stop_job` kills it |
| `ui/__init__.py:6-17` | C:\ paths only meaningful on WSL | `platform_windows.to_native_path` |
| `ui/projects.py:16-55` | `/mnt/c/Users`, `wslpath`; `win_path` None off WSL | `start_folder()` from Documents; `win_path` returns the path itself on Windows |
| `ui/projects.py:83` `os.access(d, R_OK)` | meaningful on POSIX | none (always true on Windows; `iterdir` errors are caught elsewhere) |
| `ui/projects.py:132` `parent` of `C:\` is itself | no drive list | known gap: other drives are reached by pasting a path |
| `ui/page.py:179,204` | `/` splitting in JS | none: already splits on `[\\/]` |
| `ui/doctor.py:26-36,62,77` | linux-only platform row, `.exe` means WSL, `setup_env.sh`, engine hint | Windows row, engine row "not available on Windows", `setup_hint()`, Triton WARN |
| `check_env.py:46-52` | `ok` needs linux; `/etc/os-release` | Windows ok with a note, `platform.platform()` |
| `verify/drc_kicad.py:13-38` | candidates, `.exe` => wslpath | `platform_windows.kicad_cli_candidates`; `_arg_path` already plain unless `is_wsl()` |
| `verify/drc_kicad.py:35,84` | `text=True` decoding of kicad-cli output | `encoding="utf-8", errors="replace"` |
| `verify/drc_kicad.py:78` | `TemporaryDirectory` cleanup fails if a file is still open (antivirus) | `ignore_cleanup_errors=True`; the `.drc-*` dir sits next to the board |
| `place/footprints.py:18-41` | `/mnt/c` translation, `/usr/share/kicad` defaults | table `C:/` paths are used as they are on Windows (`_host_path` only converts under WSL); share/config/3rdparty dirs via `platform_env` |
| `place/run.py:28,315`, `place/netlist.py:34` | `_arg_path` | covered |
| `place/board.py:268`, `place/run.py:124,328,397`, `io/downconvert.py:125`, `router/route.py:1429` | `write_text` writes CRLF on Windows | `newline="\n"` (KiCad files stay LF; `io/splice.py` already did) |
| `executor/via_neck.py:31`, `executor/worker.py:42` | `read_text()` uses cp1252: a board with an Omega or micro sign fails | `encoding="utf-8"` |
| `cli.py:32,109,220,278,315,372,400,426,450,1537`, `auto.py:92-147`, `bench/*` `read_text()`/`write_text()` without encoding | cp1252 | none needed: the content is `json.dumps` (ASCII) or the stdlib decides; the bench is Linux-side. `setup_console()` plus child `PYTHONUTF8=1` cover prints and pipes |
| `cli.py` start of `main` | stdout/stderr are cp1252 when redirected (verified: `print("\u03a9")` fails) | `platform_windows.setup_console()` reconfigures to UTF-8 |
| `cli.py:62` `_default_workers` | `/sys/devices/system/cpu` | removed with the legacy router (2026-12-22) |
| `cli.py:512-537`, `launcher.py` | shortcut is WSL `.cmd` or Linux `.desktop` | Windows `.cmd` (`platform_windows.cmd_text`, pure and tested); `copperway.cmd` run for real with a stub |
| `launcher.py:70-90` | `cmd.exe`, `wslpath` | `platform_windows.desktop_dirs()` (registry, `%USERPROFILE%\Desktop`, OneDrive) |
| `executor/engine_client.py:77-100` | `AF_UNIX` socket, `python3`, KiCad 9 `.so` | removed with the legacy router (2026-12-22) |
| `router/core.py` | `libnvrtc.so`, `RTLD_GLOBAL` | loads `nvcuda.dll` and `torch\lib\nvrtc64_*_0.dll` (see GPU facts) |
| `router/sweep.py:17-30` | `bin/gcc`, triton import | degrades (see GPU facts); the `CC` fixup only fires if `Prefix\bin\gcc` exists |
| `bench/*` (`ProcessPoolExecutor`, `/proc/cpuinfo`, `Path(sys.executable).with_name("copperway")`, `java`) | Linux layout, fork | not ported; benchmarks are run on Linux (spawn needs `if __name__ == "__main__"` guards, `Scripts\copperway.exe` is not next to python) |
| `scripts/*.sh` | bash | `setup_env.ps1` replaces `setup_env.sh`; `prepare_data.sh`, demo/bench scripts stay Linux/WSL only |
| shell=True / `sh -c` / fork / fcntl / flock / symlinks / `os.chmod` / `rtk`-style wrappers | any? | none found in `copperway/` (grepped) |
| case-insensitive FS | `suffix in KINDS` | files KiCad writes are lowercase; a hand-renamed `.KiCad_Pcb` is not listed (known, minor) |
| long paths (>260) | KiCad projects in deep folders | not handled; enable Windows long paths or keep projects near the drive root (unverified) |
| `.work\` env lives in the checkout | space or non-ASCII in the checkout path | `.cmd` quotes every path and switches to code page 65001 for non-ASCII; conda may dislike spaces in the prefix (unverified: keep the checkout in a simple path) |

## Known gaps

- The command line ran end to end on a real native Windows machine (see above). The web page, the Desktop icon and any
  GPU did not (see "Not verified at all" above).
- The older router (`--router portfolio`) is removed (2026-12-22). `-c` and `--guides` work on the GPU router.
- There is no `.lnk` shortcut, no installer and no PowerShell 7 test.
- The Rust core with CUDA ran on one real Nvidia card on native Windows (RTX 3070 Ti, 2026-12-23). Other cards and
  `triton-windows` are untried.
- The setup script sets up Intel XPU on Windows, but Copperway never routed on the Intel GPU there (torch sees it; the
  router runs on the CPU). AMD is not set up.

## Which device Copperway uses

On Windows the Intel GPU has no Triton scans, unless you set up MSVC Build Tools and the Level Zero SDK by hand. It
then runs the slow plain path. So Copperway routes on the CPU with numba scans (`setup_env.ps1` installs them). It
uses the GPU only if its Triton scans work.

Measured on a laptop with an Arc 140V: `si` takes 99 s on the GPU plain path and 3.1 s on the CPU with numba (see
[CPU scans](CPU_SCAN.md), section 4c).

Force a device with `--device xpu|cpu` or `COPPERWAY_DEVICE`.

An Nvidia card without the compiled search core says so at the start of a run and in the doctor (`device.core_note`). The words name the path that runs. With the Triton scans the note is mild: they were about 1.4 times
slower than the core on an RTX 3070 (`docs/history/M10_REPORT.md`, `hackrf` 94.8 s against 66.7 s). Without Triton the card runs the plain path,
which is much slower than the core (60 to 140 times in `gpu_test.py`) and slower than the CPU with numba. Since 2026-12-23
`pick_device()` takes the CPU with numba on every system when the card has neither the core nor working Triton (before, only on Windows).
Triton needs a C compiler, which `setup_env.sh` now installs into the environment when an Nvidia card has no core file. `--device cuda` is never changed.
