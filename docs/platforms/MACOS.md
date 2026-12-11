# macOS

Status: implemented 2026-12-09. The code was developed on WSL2 and tried on **one real Apple-silicon Mac**
(check-env, doctor, GPU smoke test, CPU routing). A full end-to-end run on a Mac is not done. The simulation uses
`PCBROUTE_FAKE_MACOS=1`, monkeypatched paths and a fake `uname` for `setup_env.sh --dry-run` (`tests/test_macos.py`).

Apple Silicon is the first target. Intel Macs work on a best-effort basis: PyTorch publishes no recent Intel-Mac
wheels, so the torch step can fail there. pcbroute is a single-user local tool.

## GPU summary

- The router runs on the CPU by default on a Mac.
- The Apple GPU (`--device mps`, the MPS backend of PyTorch) is opt-in.
- One real run (2026-12-09) showed that every audited operation is exact and has no CPU fallback. A small board
  routes in about the same time as on the CPU, not faster. Bigger boards are not measured. See
  [Apple GPU (MPS)](APPLE_MPS.md), section 0.
- To measure your own Mac, run `python scripts/mps_smoke.py`.

All macOS logic is in `pcbroute/platform_macos.py`. The files `platform_env.py`, the launcher, the doctor and
check-env only call it.

## What differs

| | Linux / WSL2 | macOS |
|---|---|---|
| Detection | `is_wsl()` / `is_native_linux()` | `platform_env.is_macos()` (`sys.platform == "darwin"`; `PCBROUTE_FAKE_MACOS=1` pretends, for tests) |
| kicad-cli | see [Native Linux](NATIVE_LINUX.md) | `$PCBROUTE_KICAD_CLI`, PATH (the Homebrew cask links it into `$(brew --prefix)/bin`), `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`, `~/Applications/...`, `/opt/homebrew/bin`, `/usr/local/bin` |
| Footprint libraries | `/usr/share/kicad` ... | `/Applications/KiCad/KiCad.app/Contents/SharedSupport`, `~/Library/Preferences/kicad/10.0/fp-lib-table`, `~/Documents/KiCad/10.0/3rdparty` |
| Open browser / folder | xdg-open ... | `open` (then Python's `webbrowser`) |
| UI start folder | `~/Documents/KiCad` else `~` | same (KiCad's default project folder on macOS is also `~/Documents/KiCad`) |
| `pcbroute ui --make-shortcut` | `.desktop` / `.cmd` | `~/Desktop/pcbroute.command` (`chmod 755`; double-click opens Terminal); `--remove-shortcut` deletes it; `--dest DIR` overrides |
| `setup_env.sh` | linux-64 | `uname -s/-m` picks micromamba `osx-arm64` / `osx-64` (also `linux-aarch64`); torch from PyPI; no CUDA/XPU probing; `--with-engine` refused |
| check-env / doctor `platform` | | passes, shows macOS version, arch and the GPU note |

## Install steps (macOS)

1. **Install the command line tools.** You need `git`. Run `git --version`. If macOS offers to install the command
   line developer tools, accept. You can also run `xcode-select --install` (the Apple method). The tools provide git
   and the BSD `tar` and `curl` that the setup uses. Homebrew is optional.
2. **Install KiCad 10.** Use one of these two ways:
   - Run `brew install --cask kicad`. The cask `kicad` exists (version 10.0.8 when we read it) for Apple Silicon and
     Intel. It links `kicad-cli` into the Homebrew bin folder.
   - Download the official disk image from the [KiCad download page](https://www.kicad.org/download/macos/)
     (`kicad-unified-universal-10.0.8.dmg` when we read it; macOS 12 or newer). Drag KiCad to `/Applications`.

   Check the install: `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli --version` must print 10.x. If
   `kicad-cli` is somewhere else, set `PCBROUTE_KICAD_CLI` (add the `export` line to `~/.zshrc`). On the first start
   of the dmg app, macOS can show the usual Gatekeeper prompt. This concerns KiCad, not pcbroute.
3. **Install pcbroute.** Use a native arm64 terminal. A terminal under Rosetta reports `x86_64` and gets the Intel
   build. Only the lite install exists on macOS. The script needs no `sudo`. It puts a private Python 3.12
   environment under `.work/`.

       git clone <this repository> ~/pcbroute
       cd ~/pcbroute
       bash scripts/setup_env.sh --dry-run
       bash scripts/setup_env.sh

   Read the dry-run output. Check that the micromamba platform it prints matches your Mac.
4. **Check the install.** Run the commands below. Add the `export` line to `~/.zshrc` to keep it. Expect a
   "Platform" row that names macOS and the CPU-only note, and `kicad-cli` 10.x.

       export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
       pcbroute check-env
       python -m pcbroute.ui.doctor

5. **Run pcbroute.**
   - On a Mac the router already chooses the CPU. To make this explicit, set `PCBROUTE_DEVICE=cpu`.
   - `pcbroute ui` opens your browser with `open`.
   - `pcbroute ui --make-shortcut` writes `~/Desktop/pcbroute.command`. Double-click it.

   If macOS refuses to open the file ("cannot be opened ... unidentified developer"), macOS put it in quarantine.
   This happens only if the file came through a browser or AirDrop. pcbroute writes the file locally, so it normally
   opens. To fix it, right-click the file and choose Open, or run
   `xattr -d com.apple.quarantine ~/Desktop/pcbroute.command`.

## Audit: what breaks on macOS

"Fix" is what the code does now.


| file:line (at audit) | assumption | fix |
|---|---|---|
| `scripts/setup_env.sh` micromamba step | URL `linux-64` hard-coded | `uname -s/-m` case -> `MM_PLAT` (osx-arm64, osx-64, linux-64, linux-aarch64); unknown platform exits 2 |
| `scripts/setup_env.sh` micromamba step | `tar --one-top-level=mm` is GNU-only (BSD tar has no such flag) | `mkdir -p $WORK/mm` + `tar -xj -C $WORK/mm bin/micromamba`; same result on Linux |
| `scripts/setup_env.sh` PyTorch step | `nvidia-smi` probe, `/usr/lib/wsl/lib`, CUDA/CuPy, XPU index | probed only when `uname -s` is Linux; Darwin gets `pip install torch` (PyPI) |
| `scripts/setup_env.sh` `--with-engine` | KiCad 9 engine build is Linux-only | refused on Darwin, exit 2, clear message |
| `scripts/setup_env.sh` git check, kicad warning | `sudo apt install git`, Linux install hints | macOS hints added (`xcode-select --install`, brew cask, download page) |
| `scripts/setup_env.sh`, `scripts/pcbroute-ui.sh` | bashisms for macOS's bash 3.2 | audited: none (no `[[`, arrays, `${v,,}`, `mapfile`, `sed -i`, `readlink -f`, `date -d`, `stat -c`, `nproc`, `grep -P`); a test greps for them. `sed -n`, `command -v`, `printf`, `case` are fine |
| `pcbroute/platform_env.py` | Linux-only candidate dirs, openers, hint | dispatch to `platform_macos` |
| `pcbroute/platform_env.py:is_wsl` | reads `/proc/sys/...` | harmless on macOS (path absent, kernel release has no "microsoft"); short-circuited on macOS anyway |
| `pcbroute/launcher.py` | `.desktop` / `.cmd` only | `~/Desktop/pcbroute.command`, executable |
| `pcbroute/cli.py` (`--make-shortcut` message) | "application menu" wording | Desktop wording on macOS |
| `pcbroute/cli.py:_default_workers` | reads Linux sysfs for physical cores | falls back to `os.cpu_count()`; Apple Silicon has no SMT, so equal to cores. Only the legacy engine path uses it. Left as is |
| `pcbroute/check_env.py:check_platform` | `ok` only on `sys.platform == "linux"`; `/etc/os-release` | ok on macOS, adds `macos`, `arch`, GPU note; os-release read is guarded by `exists()` |
| `pcbroute/ui/doctor.py:_wsl` | "unsupported platform" for non-Linux | macOS row; torch-on-CPU row says expected |
| `pcbroute/ui/doctor.py:_kicad_cli` | none | already warns when version is not 10.x; hint from `kicad_install_hint()` |
| `pcbroute/bench/gpu_kernels.py:33` | `/proc/cpuinfo` | guarded by `exists()`, falls back to `platform.processor()` ("arm" on Apple Silicon). Benchmark label only |
| `pcbroute/ui/__main__.py:91,200` | `start_new_session`, `os.killpg` | fine on macOS (POSIX) |
| `pcbroute/ui/projects.py` | file kinds matched by exact lower-case suffix | APFS is case-insensitive but case-preserving; KiCad writes lower-case; `.KICAD_PCB` would be missed (unchanged, low risk) |
| `pcbroute/executor/engine_client.py` | KiCad 9 engine | Linux-only; not installed on macOS, so `portfolio` router, `-c`, `--guides`, existing tracks are unavailable (the doctor already shows the engine as optional) |
| `pcbroute/device.py` | xpu -> cuda -> mps -> cpu | mps removed from the default (2026-12-09): opt-in with `PCBROUTE_DEVICE=mps` |
| temp files | `tempfile` only; no `/tmp` literals | fine (macOS `$TMPDIR` is a per-user folder) |

## Verified, simulated, unverified

**Read on the web (2026-12-09):**

- The KiCad 10 CLI manual: `kicad-cli` is at `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`
  ([CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html), found through a search result).
- The KiCad 10 manual: the macOS config folder is `/Users/<username>/Library/Preferences/kicad/10.0`, and
  `.../KiCad.app/Contents/SharedSupport/template/` exists ([KiCad manual](https://docs.kicad.org/10.0/en/kicad/kicad.html)).
- The Homebrew cask `kicad` 10.0.8: the binary `kicad-cli` is linked into the brew bin folder, the app is at
  `/Applications/KiCad`, the demos are at `/Library/Application Support/kicad/demos`, and both arm64 and Intel work
  ([cask data](https://formulae.brew.sh/api/cask/kicad.json)).
- The [KiCad download page](https://www.kicad.org/download/macos/): stable 10.0.8, universal dmg, macOS 12 or newer.
- The micromamba `osx-arm64` and `osx-64` URL pattern, and `tar -xvj bin/micromamba`
  ([micromamba installation page](https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html)).
- curl does not set the quarantine attribute, but browsers do (Apple developer forum and Apple Community threads,
  read as search snippets).

**Inferred, not confirmed on a page:**

- `SharedSupport/footprints` (the sibling of the verified `template/`).
- `~/Documents/KiCad/10.0/3rdparty`. The documents name only `KICAD10_3RD_PARTY`. A KiCad 6 forum post shows the same
  shape.
- The PyTorch wheels: arm64 wheels on PyPI with MPS, no CUDA, no recent Intel-Mac builds (search snippets; the
  pytorch.org page did not give usable text).
- A `.command` file opens in Terminal (long-standing macOS behavior).

**Simulated only:** everything in `tests/test_macos.py`.

## Speed on the CPU (numba)

The router runs on the CPU on a Mac. `scripts/setup_env.sh` also installs `numba` (optional, not fatal). It gives the
CPU the fast scan kernels that the NVIDIA and Intel paths use. On one Apple-silicon Mac, `si` went from 24.8 s to 0.7 s
and `ecc83` from 13.2 s to 0.9 s, with identical routes (see [CPU scans](CPU_SCAN.md), section 4b).

- The first run compiles for a few seconds. Later runs use the cache.
- `PCBROUTE_CPU_SCAN=0` turns the numba scans off.
- Without numba everything works, but more slowly.

## Troubleshooting

### OMP error 15 when you import torch

Error text: `OMP: Error #15: Initializing libomp.dylib, but found libomp.dylib already initialized`. The error aborts
`import torch`. Then `pcbroute check-env` and the doctor stop. We saw it on an Apple-silicon Mac on 2026-12-09.

Cause: the conda OpenBLAS is the OpenMP build. It loads the `libomp.dylib` of conda (`llvm-openmp`), and the PyTorch
wheel ships its own copy.

Fix (verified on that one Mac): run `bash scripts/omp_fix.sh symlink`. It makes the `libomp.dylib` of torch a symlink
to the one of conda. To undo it, run `bash scripts/omp_fix.sh undo-symlink`.

- `scripts/setup_env.sh` applies the fix automatically on macOS. Run the script again after you upgrade PyTorch,
  because the upgrade restores the real file.
- `scripts/omp_diag.sh` shows which libraries collide.
- Do not use `KMP_DUPLICATE_LIB_OK=TRUE`. It only hides the error and can give wrong results.

## Known gaps

- The Apple GPU is opt-in (`--device mps`) and not fully tested. The CPU is the default.
- The KiCad 9 engine is not available (`--with-engine` is refused). The older `portfolio` router and its options do
  not exist on macOS.
- Intel Macs: PyTorch can have no wheel. Not tested.
- Not tested: a full end-to-end run on a Mac, the `.command` launcher, Rosetta terminals, and KiCad from the dmg
  compared with the cask.
