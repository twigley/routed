# Native Windows (no WSL)

Status: implemented 2026-12-09, **untested on a real native Windows machine** (nobody ran pcbroute itself under Windows
Python). pcbroute remains a single-user local tool. The WSL2 route in the README keeps working unchanged.

## What was simulated and what was actually run

Developed on WSL2. **Simulated** (`tests/test_native_windows.py`): detection (`PCBROUTE_FAKE_WINDOWS=1`), kicad-cli
lookup, library dirs, pasted paths, open helpers, job stop, launcher text, doctor rows, all with environment variables
pointed at a temp dir on a Linux filesystem.

**Actually run on Windows, from WSL** (Windows 10/11 host, PowerShell 5.1, KiCad 10.0.6 in `C:\Program Files\KiCad\10.0`,
a stock Python 3.14 without pcbroute's environment; every file created on the Windows side was deleted afterwards):

- The real `kicad-cli.exe` with plain Windows paths and no `wslpath`: `--version` (10.0.6), `pcb drc --format json
  --severity-all --units mm -o C:\...\drc.json C:\...\b.kicad_pcb` (JSON written, 17 violations found on the fixture),
  `pcb render` to a PNG in the same folder. So the commands in `verify/drc_kicad.py` and the preview work with native paths.
  `sch export netlist` and `pcb upgrade` were not run (no schematic fixture); they use the same path helper.
- `scripts/setup_env.ps1 -DryRun` under Windows PowerShell 5.1 (`-ExecutionPolicy Bypass`): prints every step, creates
  nothing; `-WithEngine` is refused with exit 1. Not run: PowerShell 7, and any real (non-dry) run.
- `platform_windows.py` itself under that Python 3.14 (a copy of the module): kicad-cli lookup finds the Program Files
  install; share/config/3rdparty/start folder resolve; the Desktop is read from the registry; **job stop**: a child in a
  new process group with a grandchild, `taskkill /PID n /T /F` killed both in about 1 s; the generated `.cmd`, run by
  real `cmd.exe` with a stub in place of python, ran `pushd` into a folder with a space and passed `-m pcbroute.cli ui`
  and `PYTHONUTF8=1`; a second server bind on a busy port is refused (Python's `ThreadingHTTPServer` is safe on Windows,
  no change needed).
- Facts about that Windows Python: stdout redirected to a file is cp1252 and `print("\u03a9")` raises
  `UnicodeEncodeError` (hence `setup_console()`); UTF-8 mode is off; `ctypes.RTLD_GLOBAL` exists; neither `triton` nor
  `pcbroute_core` is importable (the expected state).
- `winget search KiCad.KiCad` lists the id `KiCad.KiCad` (10.0.8). `nvidia-smi` is not on this host's PATH (no
  NVIDIA GPU): the CUDA branch of the setup script was never exercised.

- Intel GPU detection (2026-12-09, real Windows PowerShell 5.1 started from WSL): `Get-CimInstance Win32_VideoController` returns
  Name `Intel(R) Arc(TM) 140V GPU (16GB)`, DriverVersion `32.0.101.9175`, AdapterCompatibility `Intel Corporation`.
  `setup_env.ps1 -DryRun` there decides "Intel GPU ... -> Intel XPU wheels (https://download.pytorch.org/whl/xpu)" and prints the
  pip command; with `-AdaptersJson` (fake adapter lists) the same real PowerShell gave the NVIDIA / AMD / `-NoXpu` / `-Xpu` /
  `-TorchIndex` / old-driver decisions (`tests/test_windows_xpu.py`, skipped where no `powershell.exe` is reachable).
  Nothing was installed.

**Not verified at all:** the micromamba install and conda env creation, `pip install` of torch/askiff/pcbroute on Windows,
the whole UI (browser opening via `os.startfile`, Stop button, preview) on a real session, `.desktop`-style Desktop
icon double-click, any GPU, Intel XPU, paths with non-ASCII user names, OneDrive-redirected folders (only simulated),
long paths over 260 characters, antivirus interference.

## What differs from WSL2 and native Linux

| | WSL2 | Native Linux | Native Windows |
|---|---|---|---|
| Detection | `is_wsl()` | `is_native_linux()` | `platform_env.is_windows()`: `sys.platform == "win32"`, or `PCBROUTE_FAKE_WINDOWS=1` (tests) |
| kicad-cli | env, PATH, `/mnt/c/Program Files/KiCad/*` | env, PATH, `/usr/bin`... | `$PCBROUTE_KICAD_CLI`, PATH, `%ProgramFiles%\KiCad\*\bin\kicad-cli.exe` (also `ProgramW6432`, x86), `%LocalAppData%\Programs\KiCad\*\bin`; newest first |
| Paths to kicad-cli | `wslpath -w` | plain | plain Windows paths (verified above) |
| Library dirs | Windows share dir under `/mnt/c` | `/usr/share/kicad`... | `<install>\share\kicad`, `%APPDATA%\kicad\10.0\fp-lib-table`, `Documents\KiCad\10.0\3rdparty` (also `OneDrive*\Documents`) |
| UI start folder | Windows `Documents/KiCad` | `~/Documents/KiCad` | `Documents\KiCad` (or OneDrive's), else the user folder |
| UI pasted paths | `C:\`, `\\wsl.localhost` converted | passed through | quotes, `~`, `%VAR%`, `/mnt/c/...` -> `C:\...`; UNC kept |
| Open browser / folder | wslview, explorer.exe | xdg-open | `os.startfile` (a `.kicad_pcb` opens in KiCad); falls back to `webbrowser` |
| UI job stop | `killpg(SIGTERM)` | same | `CREATE_NEW_PROCESS_GROUP` + `taskkill /T /F` (kills the engine and kicad-cli children too) |
| Desktop shortcut | `pcbroute.cmd` via `wsl.exe` | `.desktop` | `pcbroute.cmd` calling the env python directly (`pushd`, `PYTHONUTF8=1`); Desktop from the registry; `--dest DIR` overrides. No `.lnk` (a `.cmd` is enough, shows a console window which is the server) |
| Setup | `setup_env.sh` | `setup_env.sh` | `scripts\setup_env.ps1` |
| check-env `platform` | ok, wsl2 true | ok, note | ok, note |
| KiCad 9 engine (`--router portfolio`) | yes (build) | yes (build) | **no** |

Logic lives in `pcbroute/platform_windows.py`; `platform_env.py`, `launcher.py`, `check_env.py`, `ui/*` and `cli.py` only dispatch.

## Install steps (native Windows)

1. **KiCad 10** for Windows: https://www.kicad.org/download/windows/ (default folder) or `winget install KiCad.KiCad`.
   If you installed elsewhere, set `PCBROUTE_KICAD_CLI` to the full path of `kicad-cli.exe` (`setx PCBROUTE_KICAD_CLI "D:\KiCad\10.0\bin\kicad-cli.exe"`).
2. **git** (for askiff): `winget install Git.Git`. Windows 10 1803+ already has `tar.exe` (used to unpack micromamba).
3. **GPU (optional).** The script decides from what Windows reports (`-DryRun` prints the decision and the exact pip command):
   - NVIDIA: a current driver so `nvidia-smi` works -> CUDA build (default index `cu128`, `-CudaIndex cu126` for an old
     driver; see https://pytorch.org/get-started/locally/).
   - else an Intel GPU in `Get-CimInstance Win32_VideoController` (name starts with `Intel(R)` and has Arc, Graphics, Iris,
     UHD or Xe in it) -> **XPU build** from `https://download.pytorch.org/whl/xpu`. Install the Intel graphics driver
     first: PyTorch names **32.0.101.9175 WHQL** as the validated Windows driver and recommends it or newer. No oneAPI
     install is needed: "the runtime libraries come with the wheel dependencies" (see the table below).
   - else the CPU build. AMD is not set up.
   Switches: `-Xpu` forces the XPU build, `-NoXpu` forbids it, `-TorchIndex xpu|cpu|cu126|<url>` overrides the index.
   Re-running skips torch when the right build is importable (for XPU: `torch.xpu.is_available()`); a CPU torch next to an
   Intel GPU gets a printed replace command (`pip uninstall -y torch`, then the install) and nothing is uninstalled for
   you. After an XPU install the script runs the `xpu_compat` self-check and says in plain words if `torch.xpu` is not available.
4. **pcbroute.** In PowerShell: `git clone <this repository>`, `cd pcbroute`, `.\scripts\setup_env.ps1 -DryRun`, then
   `.\scripts\setup_env.ps1` (no administrator rights; everything goes under `.work\`; safe to run again). If scripts are
   blocked: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_env.ps1`.
5. **Check.** `.\.work\mamba\envs\pcbroute\python.exe -m pcbroute.cli check-env`, and `... -m pcbroute.ui.doctor`.
   (Or put `.work\mamba\envs\pcbroute\Scripts` on your PATH and use `pcbroute ...`.)
6. **Run.** `... -m pcbroute.cli ui`; `... -m pcbroute.cli ui --make-shortcut` puts `pcbroute.cmd` on the Desktop,
   `--remove-shortcut` deletes it.

Sources for the script: micromamba for Windows is `https://micro.mamba.pm/api/micromamba/win-64/latest`, a `.tar.bz2` whose
`Library/bin/micromamba.exe` is the program (mamba docs, https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html;
the archive listing was read 2026-12-09). PyTorch's Windows wheels are at `https://download.pytorch.org/whl/<cpu|cu126|cu128|cu130|...>`
(index listing read 2026-12-09, cp312 win_amd64 wheels present; the pytorch.org selector page is JavaScript and could not be read, so
the choice of `cu128` as default is from the index and the selector's published options, not from the selector itself).

## GPU facts

- **CUDA** works on Windows with the CUDA PyTorch wheels (the router's torch path: `grid.py`, `device.pick_device`).
- **Triton** is not an official Windows package. A community build, `triton-windows` on PyPI (now maintained under
  `triton-lang/triton-windows`; its releases are tied to specific PyTorch versions), exists. It was **not installed or tried**. The
  router does not need it: `router/sweep.py` does `try: import triton ... except ImportError: triton = None`, defines its kernels
  only if it imported, and `sweep.available()` returns False (also after a failed trial launch, with a warning), so `grid.search`
  keeps the plain relaxation (one cell per round over shifted tensors). Import-time failure is not possible for a missing
  package; only a package that imports but then raises something other than `ImportError` would be (not seen). The doctor shows a
  WARN row "no Triton: plain path" on Windows+CUDA. **Cost:** the Triton scans cover whole straight runs per round, the plain path
  one cell, so CUDA on Windows without Triton is slower than CUDA on Linux/WSL2. How much was not measured and is not claimed.
- **Rust core `pcbroute_core`** (CUDA/Linux only): `router/core.py` loads it lazily; on Windows the `libnvrtc.so.*` glob matches
  nothing and `import pcbroute_core` raises `ImportError`, which returns None, so callers use the Triton/plain path. Same graceful
  degradation as on a Linux box without the module (`tests/test_core_load.py`). Confirmed here: `pcbroute_core` is not importable.
- **CPU**: works; the doctor warns that it is slower.
- **CuPy** is only used by `bench/gpu_kernels.py`; the setup script does not install it.

## Intel GPU (XPU) on native Windows

Researched 2026-12-09. Target machine of the author: Intel Arc 140V iGPU (Lunar Lake), Windows graphics driver
32.0.101.9175, which already runs the XPU path under WSL2 (`docs/INTEL_XPU.md`). Labels: **verified** (source, date),
**inferred**, **unknown**.

| Question | Answer | Label |
|---|---|---|
| Official XPU wheels for native Windows? | Yes: `https://download.pytorch.org/whl/xpu/torch/` lists `torch-<v>+xpu-cp312-cp312-win_amd64.whl` for 2.8.0 ... 2.15.0 (also cp310, cp311, cp313, cp314) | verified: index listing, 2026-12-09 |
| Same version as the Linux env (2.15.0+xpu)? | Yes: 2.15.0+xpu, cp312 win_amd64 present next to the Linux wheel; plain `pip install torch --index-url .../whl/xpu` takes the newest | verified: index, 2026-12-09 |
| Runtime bundled? | Yes, as pip dependencies: the 2.15.0+xpu wheel requires `intel-sycl-rt`, `intel-cmplr-lib-rt`, `intel-opencl-rt`, `onemkl-sycl-*`, `mkl`, `tbb`, `umf`, `intel-pti` ... (all `==2026.1.x`), pulled by pip. Intel's prerequisites page: for the official wheels "you only need the Intel GPU driver"; "the runtime libraries come with the wheel dependencies" | verified: wheel METADATA (Requires-Dist), 2026-12-09; Intel page (version 2.16 of it), 2026-12-09 |
| Windows version | "Windows 11" is the listed OS for client GPUs; no build number given. Windows 10: not listed | verified (PyTorch 2.15 `get_start_xpu` page, 2026-12-09); Win 10 behaviour unknown |
| Supported GPUs | The page lists Arc A-/B-Series, Core Ultra (Series 1) Meteor Lake-H, Core Ultra (Series 2) Arrow Lake-H and "Core Ultra Mobile Processors (Series 2) with Intel Arc Graphics (Lunar Lake)", Panther Lake. The name "Arc 140V" is not written out; Lunar Lake is the 140V/130V iGPU | verified (page); 140V = Lunar Lake: inferred (general knowledge) |
| Driver | Intel: "validated against Windows graphics driver 32.0.101.9175 WHQL Certified. We recommend using this version or newer." The author's driver is exactly that one. Older drivers: unknown | verified: Intel prerequisites page, 2026-12-09 |
| Visual C++ redistributable, Windows build minimum | not mentioned by either page | unknown (a missing VC++ runtime would show as a DLL load error on `import torch`; that is the generic torch-on-Windows cause, inferred) |
| `torch.xpu` prints warnings on Windows? | None known. On Linux/WSL2 stock torch prints "Can't initialize Level Zero Sysman"; the Windows behaviour was not seen. pcbroute's own code suppresses it around `is_available()` | unknown |
| Triton for XPU on Windows? | Yes, wheels exist: `triton_xpu-3.6.0 ... 3.9.0-cp312-cp312-win_amd64.whl` (about 247 MB for 3.9.0), and torch 2.15.0+xpu **requires `triton-xpu~=3.9.0`** on every platform, so pip installs it with torch (same 3.9.0 as the Linux env) | verified: index + METADATA, 2026-12-09 |
| What does Triton-XPU need on Windows to compile kernels? | A C compiler (MSVC, from Visual Studio / Build Tools: needs an administrator install) and Level Zero headers. PyTorch's Intel page: "include LevelZeroSDK in the installation package for `torch.compile` usage on Windows". Community reports: the headers are not in the driver; a `level-zero-win-sdk-*.zip` from https://github.com/oneapi-src/level-zero/releases unzipped with `ZE_PATH` pointing at it (tested with v1.19.2 by that report) | Intel page: verified 2026-12-09; the rest: web search of Intel xpu-backend issue 3386 and a torch-xpu-ops discussion, not reproduced here; whether the wheel bundles headers/launcher sources: unknown (the wheel was not downloaded) |
| Optional flag in the script? | **No**: MSVC Build Tools need administrator rights, so this stays a manual step (below); nothing is installed for you | decision |
| Stock-op bugs (nonzero, bool index, unique, repeat_interleave) on Windows drivers? | **Unknown.** Seen on Linux compute runtime 26.01, fixed by 26.40 under WSL2. Windows ships its own user-mode driver (32.0.101.9175); whether it has the same bug was not measured | unknown |

What this means for pcbroute: nothing breaks if Triton cannot compile. `sweep.available()` does one trial launch; any
exception (no compiler, no headers) prints one warning "Triton scans unavailable, using the plain relaxation" and the router
runs the plain path (same answer, about 20-60x more rounds on Linux: si 75.6 s plain vs 3.9 s Triton, `docs/INTEL_XPU.md`).
The `xpu_compat` shim is probe-based (`PCBROUTE_XPU_SHIM=0|1` forces it) and has no OS-specific code; `tests/test_windows_xpu.py`
runs it under `PCBROUTE_FAKE_WINDOWS=1`. Only an XPU run on a real Windows machine shows whether it is needed there.

**Optional manual step for Triton scans** (untested; do it only after the plain XPU path works): install Visual Studio Build
Tools with the "Desktop development with C++" workload (administrator), unzip the Level Zero SDK, set `ZE_PATH` to it, and run
from a "Developer Command Prompt" (so `cl.exe` is on PATH). The doctor then still says OK for the torch row; the speed shows in
`scripts\xpu_smoke.py` (the route time) and by the absence of the "Triton scans unavailable" warning.

**Smoke script and what to send back.** After `setup_env.ps1`:

    .\.work\mamba\envs\pcbroute\python.exe scripts\xpu_smoke.py            (add --skip-cpu to skip the 5 minute CPU route)

It prints torch version, XPU availability, device and driver (note: `driver` there is the Level Zero driver version, not the Windows
one), the stock-op probe, routes `tests/fixtures/si` on xpu and cpu, compares them and ends with a JSON block. Send back: the whole
output from `==== SUMMARY`; the setup script's output of the "PyTorch" and "Intel GPU check" steps; `Get-CimInstance
Win32_VideoController | Select Name,DriverVersion`; and any "Triton scans unavailable" warning text. If `torch.xpu` is not
available the script says why in plain words (driver, CPU build of torch, or remote desktop).
Run on this author's WSL2 machine (Linux, torch 2.15.0+xpu, triton 3.9.0, compute runtime 26.40): si on xpu 3.3 s routing (6.6 s wall),
on cpu 85.1 s, both 49 segments, 0 vias, 0 unrouted, 255.2 mm; the four stock ops ok.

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
| `cli.py:62` `_default_workers` | `/sys/devices/system/cpu` | already falls back to `os.cpu_count()` (threads, not cores: a bit more parallelism than ideal; only the engine/bench use it) |
| `cli.py:455` `subprocess.call(["claude", ...])` | bare `claude` | `claude_exe()` (resolves `.exe` through PATH) |
| `agent/planner_agent.py:35` | `~/.local/bin/claude` | also `claude.exe` there |
| `agent/planner_agent.py:70` | long argv (schema + SKILL text, about 6 KB) | fine under the 32767-character CreateProcess limit; a `claude.cmd` shim would mangle quotes and newlines: use the native `claude.exe` (open point) |
| `cli.py:512-537`, `launcher.py` | shortcut is WSL `.cmd` or Linux `.desktop` | Windows `.cmd` (`platform_windows.cmd_text`, pure and tested); `pcbroute.cmd` run for real with a stub |
| `launcher.py:70-90` | `cmd.exe`, `wslpath` | `platform_windows.desktop_dirs()` (registry, `%USERPROFILE%\Desktop`, OneDrive) |
| `executor/engine_client.py:77-100` | `AF_UNIX` socket, `python3`, KiCad 9 `.so` | the engine is Linux-only, not ported; `ENGINE_INSTALL` says so on Windows; `engine_installed()` is False so GPU-only paths never load it |
| `router/core.py:19-34` | `libnvrtc.so`, `RTLD_GLOBAL` | degrades to None (see GPU facts) |
| `router/sweep.py:17-30` | `bin/gcc`, triton import | degrades (see GPU facts); the `CC` fixup only fires if `Prefix\bin\gcc` exists |
| `bench/*` (`ProcessPoolExecutor`, `/proc/cpuinfo`, `Path(sys.executable).with_name("pcbroute")`, `java`) | Linux layout, fork | not ported; benchmarks are run on Linux (spawn needs `if __name__ == "__main__"` guards, `Scripts\pcbroute.exe` is not next to python) |
| `scripts/*.sh` | bash | `setup_env.ps1` replaces `setup_env.sh`; `prepare_data.sh`, demo/bench scripts stay Linux/WSL only |
| shell=True / `sh -c` / fork / fcntl / flock / symlinks / `os.chmod` / `rtk`-style wrappers | any? | none found in `pcbroute/` (grepped) |
| case-insensitive FS | `suffix in KINDS` | files KiCad writes are lowercase; a hand-renamed `.KiCad_Pcb` is not listed (known, minor) |
| long paths (>260) | KiCad projects in deep folders | not handled; enable Windows long paths or keep projects near the drive root (unverified) |
| `.work\` env lives in the checkout | space or non-ASCII in the checkout path | `.cmd` quotes every path and switches to code page 65001 for non-ASCII; conda may dislike spaces in the prefix (unverified: keep the checkout in a simple path) |

## Known gaps

- Never run end to end on a real native Windows machine (see "Not verified" above).
- `--router portfolio`, `-c`/`--guides` (the older router) are unavailable: they need the Linux-only KiCad 9 engine; the tool says so.
- No `.lnk` shortcut; no installer; no PowerShell 7 test.
- CUDA without Triton is slower (unmeasured); `triton-windows` is optional and untried.
- Intel XPU on Windows: set up by the script but never run on native Windows (see the next section). AMD is not set up.


## Which device pcbroute uses

On Windows the Intel GPU has no Triton scans unless you set up MSVC Build Tools + the Level Zero SDK by hand, so it runs the
slow plain path. pcbroute therefore routes on the CPU with numba scans (installed by `setup_env.ps1`) and only takes the GPU
if its Triton scans work. Measured on an Arc 140V laptop: `si` 99 s on the GPU plain path, 3.1 s on the CPU with numba
(docs/CPU_SCAN.md section 4c). Force a device with `--device xpu|cpu` or `PCBROUTE_DEVICE`.
