# macOS

Status: implemented 2026-12-09, **untested on a real Mac**. Developed on WSL2; macOS was simulated with
`PCBROUTE_FAKE_MACOS=1`, monkeypatched paths, and a fake `uname` for `setup_env.sh --dry-run`
(`tests/test_macos.py`). Apple Silicon first; Intel Macs best effort (PyTorch publishes no recent Intel-Mac wheels, so
the torch step may fail there). pcbroute remains a single-user local tool.

**GPU:** the router runs on the CPU by default on a Mac. The Apple GPU (`--device mps`, PyTorch's MPS backend) is
opt-in. One real run (2026-12-09): every audited operation exact, no CPU fallbacks, and a small board routes in about the
same time as on the CPU, not faster; bigger boards are unmeasured: see [`APPLE_MPS.md`](APPLE_MPS.md) section 0. Run
`python scripts/mps_smoke.py` to measure your own Mac.

All macOS logic is in `pcbroute/platform_macos.py`; `platform_env.py`, the launcher, doctor and check-env only dispatch to it.

## What differs

| | Linux / WSL2 | macOS |
|---|---|---|
| Detection | `is_wsl()` / `is_native_linux()` | `platform_env.is_macos()` (`sys.platform == "darwin"`; `PCBROUTE_FAKE_MACOS=1` pretends, for tests) |
| kicad-cli | see NATIVE_LINUX.md | `$PCBROUTE_KICAD_CLI`, PATH (the Homebrew cask links it into `$(brew --prefix)/bin`), `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`, `~/Applications/...`, `/opt/homebrew/bin`, `/usr/local/bin` |
| Footprint libraries | `/usr/share/kicad` ... | `/Applications/KiCad/KiCad.app/Contents/SharedSupport`, `~/Library/Preferences/kicad/10.0/fp-lib-table`, `~/Documents/KiCad/10.0/3rdparty` |
| Open browser / folder | xdg-open ... | `open` (then Python's `webbrowser`) |
| UI start folder | `~/Documents/KiCad` else `~` | same (KiCad's default project folder on macOS is also `~/Documents/KiCad`) |
| `pcbroute ui --make-shortcut` | `.desktop` / `.cmd` | `~/Desktop/pcbroute.command` (`chmod 755`; double-click opens Terminal); `--remove-shortcut` deletes it; `--dest DIR` overrides |
| `setup_env.sh` | linux-64 | `uname -s/-m` picks micromamba `osx-arm64` / `osx-64` (also `linux-aarch64`); torch from PyPI; no CUDA/XPU probing; `--with-engine` refused |
| check-env / doctor `platform` | | passes, shows macOS version, arch and the GPU note |

## Install steps (macOS, step by step)

1. **Command line tools.** `git` is needed. Run `git --version`; if macOS offers to install the command line developer
   tools, accept, or run `xcode-select --install` (Apple's mechanism; the tools provide git and the BSD `tar`, `curl` that
   setup uses). Homebrew is optional.
2. **KiCad 10.** Either `brew install --cask kicad` (the cask `kicad` exists, version 10.0.8 when read, Apple silicon and
   Intel, and links `kicad-cli` into Homebrew's bin), or the official disk image from https://www.kicad.org/download/macos/
   (`kicad-unified-universal-10.0.8.dmg` when read; macOS 12 or newer; drag KiCad to `/Applications`). Check:
   `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli --version` prints 10.x. If it lives elsewhere set
   `PCBROUTE_KICAD_CLI` (add the export to `~/.zshrc`). First launch of the dmg app may show the usual Gatekeeper prompt;
   that concerns KiCad, not pcbroute.
3. **pcbroute.** `git clone <this repository> ~/pcbroute`, `cd ~/pcbroute`, `bash scripts/setup_env.sh --dry-run`
   (read what it will do; check the printed micromamba platform matches your Mac), then `bash scripts/setup_env.sh`.
   No sudo; the private Python 3.12 environment goes under `.work/`. Only the lite install exists on macOS.
   A terminal running under Rosetta reports `x86_64` and would get the Intel build: use a native arm64 terminal.
4. **Check.** `export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"` (add to `~/.zshrc`), then
   `pcbroute check-env` and `python -m pcbroute.ui.doctor`. Expect a "Platform" row naming macOS and the CPU-only note,
   and `kicad-cli` 10.x.
5. **Run.** For routing from the command line add `--device cpu`. `pcbroute ui` opens your browser via `open`. `pcbroute ui --make-shortcut` writes
   `~/Desktop/pcbroute.command`; double-click it. If macOS refuses ("cannot be opened ... unidentified developer") the
   file was quarantined, which happens only if it came through a browser or AirDrop: pcbroute writes it locally, so it
   normally opens. Fix otherwise: right-click > Open, or `xattr -d com.apple.quarantine ~/Desktop/pcbroute.command`.

## Audit: what breaks on macOS, and what was done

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

- Read on the web (2026-12-09): KiCad 10 CLI manual, `kicad-cli` is at `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`
  (https://docs.kicad.org/10.0/en/cli/cli.html, via search result); KiCad 10 manual, macOS config folder
  `/Users/<username>/Library/Preferences/kicad/10.0` and `.../KiCad.app/Contents/SharedSupport/template/`
  (https://docs.kicad.org/10.0/en/kicad/kicad.html); Homebrew cask `kicad` 10.0.8, binary `kicad-cli` linked into brew bin,
  app at `/Applications/KiCad`, demos at `/Library/Application Support/kicad/demos`, arm64 and Intel
  (https://formulae.brew.sh/api/cask/kicad.json); KiCad download page, stable 10.0.8, universal dmg, macOS 12+
  (https://www.kicad.org/download/macos/); micromamba `osx-arm64` / `osx-64` URL pattern and `tar -xvj bin/micromamba`
  (https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html); curl does not set the quarantine
  attribute, browsers do (Apple developer forum / Apple Community threads, via search snippets).
- Inferred, not confirmed on a page: `SharedSupport/footprints` (the sibling of the verified `template/`),
  `~/Documents/KiCad/10.0/3rdparty` (the docs only name `KICAD10_3RD_PARTY`; a KiCad 6 forum post shows the same shape),
  PyTorch wheels (search snippets: arm64 wheels on PyPI with MPS, no CUDA, no recent Intel-Mac builds; the pytorch.org
  page did not render usable text), `.command` opening in Terminal (long-standing macOS behaviour).
- Simulated only: everything in `tests/test_macos.py`.

## Speed on the CPU (numba)

The router runs on the CPU here. `scripts/setup_env.sh` also installs `numba` (optional, non-fatal), which gives the CPU
the fast scan kernels the NVIDIA and Intel paths use: on one Apple-silicon Mac, `si` went from 24.8 s to 0.7 s and `ecc83`
from 13.2 s to 0.9 s with identical routes (docs/CPU_SCAN.md section 4b). The first run compiles for a few seconds and is
cached. `PCBROUTE_CPU_SCAN=0` turns it off. Without numba everything still works, only slower.

## Troubleshooting

- **`OMP: Error #15: Initializing libomp.dylib, but found libomp.dylib already initialized`** (aborts `import torch`,
  so `pcbroute check-env` and the doctor die). Seen on an Apple-silicon Mac, 2026-12-09. Cause: conda's OpenBLAS is the
  OpenMP build and loads conda's `libomp.dylib` (`llvm-openmp`), while the PyTorch wheel ships its own. Fix, verified on
  that one Mac: `bash scripts/omp_fix.sh symlink` makes torch's `libomp.dylib` a symlink to conda's (undo with
  `bash scripts/omp_fix.sh undo-symlink`). `scripts/setup_env.sh` applies it automatically on macOS; re-run it after
  upgrading PyTorch, which restores the real file. `scripts/omp_diag.sh` shows which libraries collide. The
  `KMP_DUPLICATE_LIB_OK=TRUE` variable only hides the error and can give wrong results: do not use it for measurements.

## Known gaps

- Apple GPU: opt-in and untested (`--device mps`); CPU by default.
- No KiCad 9 engine (`--with-engine` refused): the older `portfolio` router and its options do not exist on macOS.
- Intel Macs: PyTorch may have no wheel; untested.
- Not tested: a real Mac end to end, the `.command` launcher, Rosetta terminals, KiCad from the dmg versus the cask.
