# Native Linux (no WSL)

Status: implemented 2026-12-09, **untested on a real native Linux machine**. Developed on WSL2; the native case was
simulated with `COPPERWAY_NO_WSL=1` and monkeypatched detection (`tests/test_native_linux.py`), plus a doctor run with
`COPPERWAY_NO_WSL=1` and a PATH without Windows entries. Copperway remains a single-user local tool.

## What differs from WSL2

| | WSL2 | Native Linux |
|---|---|---|
| Detection | `platform_env.is_wsl()` (kernel release contains "microsoft", or `/proc/sys/fs/binfmt_misc/WSLInterop`) | otherwise; `COPPERWAY_NO_WSL=1` forces this |
| kicad-cli | `$COPPERWAY_KICAD_CLI`, PATH, newest `/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe` | `$COPPERWAY_KICAD_CLI`, PATH, `/usr/bin`, `/usr/local/bin`, `/opt/kicad*/bin` |
| Paths to kicad-cli | `wslpath -w` for the `.exe` | plain Linux paths |
| UI pasted paths | `C:\...`, `\\wsl.localhost\...` converted | passed through |
| UI start folder | a Windows user's `Documents/KiCad`, else `~` | `~/Documents/KiCad` if present, else `~` |
| Open browser / folder | wslview, explorer.exe, cmd.exe | `xdg-open`, `gio open`, `sensible-browser`, then Python's `webbrowser` |
| `copperway ui --make-shortcut` | `copperway.cmd` on the Windows Desktop | `~/.local/share/applications/copperway.desktop` (`Terminal=true`); `--remove-shortcut` deletes it; `--dest DIR` overrides |
| Footprint libraries | also Windows KiCad share dir, `AppData/Roaming/kicad/10.0`, `Documents/KiCad/10.0/3rdparty` | `/usr/share/kicad`, `/usr/local/share/kicad`, `~/.config/kicad/10.0/fp-lib-table`, `~/.local/share/kicad/10.0/3rdparty` |
| check-env `platform` | passes, `wsl2: true` | passes, `wsl2: false`, with a note |

All of this lives in `copperway/platform_env.py`; the other modules call it.

## Install steps (native Linux, step by step)

Tested only as far as the status line says: follow them in order and run the checks in step 5 after each change.

1. **Basics.** You need `git`, `curl` and Python 3 (any recent one; used only to unpack the environment manager when
   `bzip2` is missing). Ubuntu / Debian: `sudo apt install git curl`. Fedora: `sudo dnf install git curl`.
2. **KiCad 10.** Copperway needs KiCad's `kicad-cli`, version 10 (it reads your schematics and checks the final
   board), and KiCad's footprint libraries. Use your distribution's normal package, from KiCad's own page
   (https://www.kicad.org/download/linux-distros/, read 2026-12-09):
   - Ubuntu: `sudo add-apt-repository ppa:kicad/kicad-10.0-releases`, then `sudo apt update`, then `sudo apt install kicad`
   - Debian (Trixie): `sudo apt install kicad` (Trixie Backports: `sudo apt install kicad/trixie-backports`)
   - Fedora: `sudo dnf install kicad kicad-packages3d kicad-doc` (or the Copr `@kicad/kicad-stable`)
   - Other distributions and the AppImage: https://www.kicad.org/download/linux/

   Check: `kicad-cli --version` must print 10.x. A distribution package may be older; Copperway warns when it is not 10.
   If `kicad-cli` is installed somewhere not on `PATH`, set `COPPERWAY_KICAD_CLI` to its full path (add the line to
   `~/.bashrc` or `~/.zshrc`).
3. **GPU (optional but much faster).**
   - NVIDIA: install your distribution's NVIDIA driver so that `nvidia-smi` works; setup then installs the CUDA build
     of PyTorch by itself.
   - Intel: see [`INTEL_XPU.md`](INTEL_XPU.md) (compute runtime, `libze-dev`).
   - AMD: tested on one card, a Radeon RX 6700 XT. The script installs the ROCm build for a supported card, see [`AMD_ROCM_PLAN.md`](AMD_ROCM_PLAN.md). Without a supported GPU the router runs on the CPU, slower.
4. **Copperway.** `git clone <this repository> ~/copperway`, `cd ~/copperway`, then `bash scripts/setup_env.sh --dry-run`
   to see what it will do, then `bash scripts/setup_env.sh` (no sudo; it installs a private Python environment under
   `.work/` inside the repository). There is one install; the KiCad 9 routing engine and its `--with-engine` option
   are removed (2026-12-22).
5. **Check.** `export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"` (add it to your shell profile to keep it), then
   `copperway check-env` (look for `overall: OK`) and `python -m copperway.ui.doctor` (each problem comes with its fix).
6. **Run.** `copperway ui` opens the web page in your browser (via `xdg-open`). `copperway ui --make-shortcut` adds a
   "copperway" entry to your applications menu; `copperway ui --remove-shortcut` removes it. Command-line use is in the
   README.

Not supported: Flatpak KiCad. Use the distribution package from step 2 (or point `COPPERWAY_KICAD_CLI` at the
`kicad-cli` of an AppImage; not verified).

## GPU

- NVIDIA: CUDA works as on WSL2; setup finds `nvidia-smi` on PATH (the `/usr/lib/wsl/lib` fallback only matters on WSL).
- Intel XPU: needs the Intel compute runtime; see [`INTEL_XPU.md`](INTEL_XPU.md).
- AMD ROCm: one short test on Linux Mint 22.3, without KiCad (2026-12-22): [`AMD_ROCM_PLAN.md`](AMD_ROCM_PLAN.md).

## Audit of WSL/Windows assumptions

Line numbers are those of the audit commit and drift. "Fix" is what the code does now.

| file:line | assumption | fix |
|---|---|---|
| `copperway/verify/drc_kicad.py:13-24` | Windows install glob `/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe` | `find_kicad_cli()` returns the first of `platform_env.kicad_cli_candidates()` |
| `copperway/verify/drc_kicad.py:30-38` | `.exe` implies `wslpath -w` | still keyed on `.exe`, now also requires `is_wsl()`; native CLI gets plain paths |
| `copperway/place/run.py:19,310`, `place/netlist.py:9`, `scripts/demo/render3d.py:10` | call `_arg_path` / `find_kicad_cli` | unchanged: covered by the two fixes above |
| `copperway/check_env.py:46-47` | own WSL2 test; `ok` is `sys.platform == "linux"` | uses `is_wsl()`; native adds a note; missing kicad-cli returns a `fix` with native install options |
| `copperway/place/footprints.py:18-41` | `/mnt/c` share dir, `Users/*/AppData`, `Documents/KiCad`; `C:/` table paths converted if `/mnt` exists | `kicad_share_dirs()`, `user_kicad_config_dirs()`, `third_party_dirs()` (incl. Flatpak config/data dirs); `C:/` conversion only on WSL |
| `copperway/bench/suite.py:31` | demos under `/mnt/c/Program Files/KiCad` | `kicad_demo_dirs()` |
| `copperway/ui/__init__.py:6-14` | `to_wsl_path` converts `C:\` and `\\wsl.localhost` | native: expanduser only |
| `copperway/ui/projects.py:15-28` | start folder from `/mnt/c/Users` | `~/Documents/KiCad` if present, else `~`; `windows_users()` empty off WSL |
| `copperway/ui/projects.py:31-44` | `win_path` uses wslpath / `WSL_DISTRO_NAME` | returns `None` off WSL |
| `copperway/ui/projects.py:62,78` | error text mentions drive C: | not changed (wording only; harmless on native) |
| `copperway/ui/__main__.py:165-180` | Windows `.exe` renders via the Windows temp dir | unchanged: only taken for an `.exe` kicad-cli, `windows_users()` is empty natively |
| `copperway/ui/__main__.py:223-232` | `open_what` prefers explorer.exe | `platform_env.open_path` |
| `copperway/ui/__main__.py:318-327` | browser via wslview / explorer.exe / cmd.exe | `platform_env.open_url`, then `webbrowser` |
| `copperway/ui/doctor.py:26-36,58` | "not running inside WSL2" warning; Windows-only kicad-cli fix text | platform row OK on native; `kicad_install_hint()` |
| `copperway/launcher.py` | `.cmd` only (cmd.exe, wslpath, `WSL_DISTRO_NAME`, wsl.exe) | WSL path unchanged; native writes a `.desktop` file (`desktop_text`, pure) |
| `copperway/cli.py:512-537` | shortcut text says Windows Desktop | text depends on platform |
| `scripts/setup_env.sh:66` | `nvidia-smi` in `/usr/lib/wsl/lib` | `command -v nvidia-smi` is tried first already: no change needed |
| `scripts/setup_env.sh:93-98` | kicad-cli warning names only Windows | names the Ubuntu PPA and the KiCad Linux page |
| `README.md`, `docs/USER_GUIDE.md` | WSL2 only | README gets a "Native Linux" note; USER_GUIDE is still written for Windows + WSL2 (known gap) |
| `.exe` in `bench/freerouting_runner.py`, `scripts/*` | none found (`sys.executable` hits only) | none |

## Flatpak and AppImage

- **Flatpak KiCad is not supported** (decision 2026-12-09: the normal package routes above are enough). Its
  `kicad-cli` is a command prefix and its sandbox hides most folders, which the code does not handle.
- AppImage: not searched for automatically; set `COPPERWAY_KICAD_CLI` if the AppImage provides a runnable `kicad-cli`
  (not verified).

## Known gaps

- Never run on a real native Linux machine; everything above is simulated.
- `docs/USER_GUIDE.md` is written for Windows + WSL2; it points here for native Linux.
- A distro KiCad older than 10 gives a warning in the doctor; the schematic/DRC steps expect 10.
