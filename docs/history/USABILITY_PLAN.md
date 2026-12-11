# Usability plan: from a heavy CLI to something a newcomer can use

Target user: new to PCB design, KiCad 10 on Windows, WSL2 Ubuntu, Nvidia / Intel / no GPU, boards are private.
Status: investigation plus one prototype (section 5). Nothing here is merged behaviour except one CLI message.

## 1. Pain inventory (measured on the dev machine, Intel XPU env)

| Item | Measured |
|---|---|
| Commands in README setup | 3 (`setup_env.sh`, `prepare_data.sh` optional, `check-env`) |
| Steps `setup_env.sh` actually performs | 9: fetch micromamba, create conda env (C++ toolchain + KiCad 9 build deps), clone engine, 2 submodules (KiCad 9.0.8 source ~700 MB), apply patches, build engine with ninja, pip torch (CUDA+CuPy or XPU index), pip askiff/pytest/matplotlib (askiff from git), pip -e pcbroute |
| Time | about 1 h on 8 cores (script header); RAM: build jobs capped at 6 for 16 GB machines |
| Disk | env 9.4 GB, conda package cache 2.9 GB, engine checkout+build 2.2 GB, micromamba 19 MB: **about 14.5 GB**. Inside the env: torch 1.7 GB, triton 1.7 GB (XPU build), scipy 72 MB, numpy 42 MB |
| Not in the script, needed anyway | WSL2 + Ubuntu itself, KiCad 10 on Windows (provides `kicad-cli.exe`), git, curl, GPU driver on the Windows side, optional `claude` CLI (separate installer + login), Intel only: `sudo apt install libze-dev` (the only sudo step; gives 3.9 s instead of 75 s on `si`) |
| Rust core | optional, CUDA/NVRTC only, built by hand (`rust/pcbroute-core`), not in setup; invisible to users |
| Large moving parts | torch, triton, KiCad 9 engine build, kicad-cli (KiCad 10, Windows), claude CLI, askiff from a git URL (no pin) |

What can go wrong: the engine build (disk, RAM, 1 h, network clones of ~1 GB); unpinned `pip install torch` (index drift, e.g. the XPU `nonzero` bug needed a shim); GitHub being down; Windows Defender slowing `/mnt/c`; micromamba download in minimal Ubuntu images without bzip2 (already patched).

Friction a newcomer hits (seen in practice unless marked):

1. `route` on a `.kicad_sch` crashed with a traceback. **Fixed in this branch** (message pointing at `pcbroute auto`).
2. Parts left in KiCad's off-board pile are not "placed": the user cannot tell why a part is ignored. Needs a plain check with the part names (not yet built).
3. Windows paths vs WSL paths: `C:\Users\me\x.kicad_pcb` is not a path in WSL; `\\wsl.localhost\...` likewise. Prototype converts both.
4. `kicad-cli` is the Windows one (`.exe`, needs `wslpath -w` conversion). Works already (`drc_kicad._arg_path`), but nothing tells the user; doctor now says "the Windows one (fine)".
5. Harmless "Level Zero Sysman" warning looks like an error. Doctor explains it; `-W ignore` hides it in the UI run.
6. Missing Intel dev headers (`level_zero/ze_api.h`): silent slow path (20x). Doctor warns with the one apt line.
7. No progress for minutes: the log is a stream of Python dicts (`{'iter': 5, 'routed': 2, ...}`) with the whole report as one JSON line. No percent, no ETA, no "what stage".
8. Results visible only by opening KiCad; no picture, no one-line verdict besides `BOARD CLEAN` in a long line. Output folder is `out/` in the cwd, not beside the board.
9. Default `auto` uses the portfolio router, which needs the KiCad 9 engine (the 1 h, 2.2 GB part). The GPU router (`--router gpu`) does not: it needs only torch, scipy, numpy and kicad-cli. Verified: the UI routed the KiCad 10 `si` fixture on XPU in 4 s with `--router gpu`, board clean. But GPU refuses `-c`, `--guides`, and existing copper without `--rip-existing`.
10. Three similar commands (`route`, `auto`, `place`) plus `check-env` that runs a 60 s engine proof and prints raw dicts.

## 2. Options

Effort in working days for one developer who knows the code.

| Option | User does | We build | Days | Risks | Cannot do |
|---|---|---|---|---|---|
| (a1) `pcbroute doctor` | runs it, reads plain fixes | prototype exists; add auto-fix prompts | 1-2 | fix commands differ per machine | does not remove install weight |
| (a2) bootstrap script / `pcbroute setup` | one paste in WSL: `curl ... | bash` | script that checks WSL, picks torch index by GPU, pinned wheels, offers GPU-only mode without engine | 3-5 | pip index drift, GPU detection edge cases (Intel on WSL), a pasted curl|bash is a trust ask | still ~5 GB (torch) |
| (a3) uv / pipx tool | `uv tool install pcbroute` | publish a wheel; torch index selection via uv extras | 3-4 | torch has no single wheel for CUDA vs XPU (needs `--index`); needs PyPI release + GPL review; engine is not pip-installable | cannot ship the KiCad 9 engine (C++ build) |
| (a4) conda-lock | `micromamba create -f lock` | lock files per platform/GPU | 2 | pip parts (torch, askiff) not covered; lock rot | engine still built from source unless we publish a binary |
| (b) Docker / WSL distro image | `wsl --import pcbroute pcbroute.tar` or Docker Desktop | image with env + engine built; CUDA via WSL passthrough | 4-6 (Docker pod recipe exists in `docker/pod`) | 8-15 GB download; Intel GPU passthrough in containers is poor; Docker Desktop licence; `/mnt/c` file perf; image rebuild per release | best for Nvidia/CPU only; a WSL tarball is the most realistic of the two |
| (c) single-file bundle (PyInstaller / zipapp) | double-click | n/a | not feasible | torch + triton are ~3.4 GB of native libs, CUDA/XPU builds differ, lazy imports/JIT (triton compiles at run time, needs a compiler/headers), engine `.so` + KiCad data; bundle would be multi-GB and still fragile | zipapp cannot hold native libs at all |
| (d) local web UI | `pcbroute ui`, open localhost in the Windows browser (WSL2 forwards localhost) | prototype exists (stdlib); next: stage-level progress, images, results page | 3-5 for a good one | stays a thin layer over the CLI; one job at a time; needs install first | does not fix install; no live view of the board itself |
| (e) KiCad IPC plugin / action | a button in KiCad's PCB editor | thin plugin (`kicad-python`, plugin.json) that saves the board and calls the local UI/CLI; KiCad 10 builds its own venv for the plugin | 4-6 | KiCad runs plugin with Windows Python, so it cannot import torch: it must call `wsl.exe pcbroute ...` or `http://localhost`. IPC API (official `kicad-python`) is PCB-editor only in 9/10, needs a running GUI, no plotting/export (planned 11); the board must be saved to disk first, reloading result into the open editor is manual | not a replacement for install; pre-board (schematic) step is outside the PCB editor |
| (f) desktop app (Tauri/Electron) | installer .exe | wrapper around (d) | 8-15 | still needs WSL + the Python stack behind it, so it adds code signing, updates, a second toolchain for no install relief | anything (d) cannot; reject for now |
| (g) hosted service | upload board | queue, GPU workers, accounts, billing | 20+ and ongoing | private boards leave the machine (trust, GDPR, IP); GPU cost (4090-class pod roughly a few tenths of a dollar per hour, per project notes); engine GPL implications of a hosted service are lighter than distribution but need review; support burden | works offline never |
| (h) CLI wins | same command, better output | detect input type, friendly errors, `auto` as the one command, progress, accept Windows paths, `--open` | 2-4 total | low | none; but each is small |

(h) in detail: input-type detection (`.kicad_sch` vs `.kicad_pcb`, folder with a project: pick the one `.kicad_pro` sibling), Windows path conversion (done in `pcbroute/ui/__init__.py`, ~10 lines, move into the CLI), `--open` = `explorer.exe`/`cmd.exe /c start` on the result (WSL interop), a one-line stage progress (`placing 12 parts ... routing round 3, 8/20 nets ... checking`), summary at the end with a plain verdict and what to do next, output beside the input board by default.

## 3. Recommendation (opinionated)

Stage 1 (about one week, no new dependencies): **doctor + CLI wins + the local web page.**
- `pcbroute doctor` replaces `check-env` for humans (keep `check-env` for CI). Reason: most install failures are diagnosable in a second; it removes the guesswork.
- Move Windows-path handling and the friendly errors into `cli.py` for every command; `auto` becomes the documented only command; output next to the board; plain-language last line; `--open`.
- Make the **GPU router + kicad-cli the "lite" install**: no KiCad 9 engine build, no 1 h, no 2.2 GB. This is the largest single install win and it matches the product direction (user pins parts, tool places and routes). Reason it is stage 1: it is a documentation + dependency-split change, the code already works (verified on the K10 `si` fixture). Needs: parity check of what the portfolio router does that GPU does not (constraints file, guides, existing copper), and the engine kept as an opt-in `--full` extra.
- Ship the web page (`python -m pcbroute.ui`, later `pcbroute ui`) as the front end. Reason: runs in the user's Windows browser, no new toolchain, reuses the CLI as a subprocess, so it cannot drift.

Stage 2 (1-2 weeks): **`pcbroute setup` bootstrap** (a single script: check WSL, pick torch wheel by GPU, pinned versions, lite by default, offer `libze-dev` line for Intel) and a pinned lock for torch; then **stage-level progress + preview images** (render top/bottom PNG from the result, show in the page; the `render.py` used by the planner is a starting point) and a "parts in the off-board pile / unplaced" check with names.

Stage 3 (only if users ask): **KiCad plugin button** that calls the local server (`localhost`), and a **WSL distro tarball** for users who fail the bootstrap.

Do NOT build: a PyInstaller/zipapp bundle (torch makes it a multi-GB fragile artefact), Tauri/Electron (same install problem plus signing), a hosted service (private boards, GPU bills, support) until there is demand and a privacy answer, a Docker-Desktop path as the primary route (Intel GPU passthrough, licence, 15 GB), a FastAPI rewrite of the UI before the stdlib one is outgrown, a Rust-core install for end users (CUDA-only, optional).

## 4. Pros and cons of the key decision: "lite" (GPU router only)

For: installs in minutes and ~5 GB (torch dominates), no compiler, works with K10 boards natively, fastest on GPUs. Against: no `-c/--guides` support yet, refuses boards with copper unless `--rip-existing`, the planner agent loop and constraint inference live in the portfolio path. So the default for a newcomer with a schematic or a blank board is fine; users with half-routed boards need the full engine.

## 5. The prototype

Files (new only): `pcbroute/ui/__init__.py` (path conversion, input check), `pcbroute/ui/doctor.py`, `pcbroute/ui/__main__.py` (server), `pcbroute/ui/page.py` (page), `tests/test_usability.py`. One edit: `pcbroute/cli.py` `_cmd_route` prints a hint for a `.kicad_sch` and exits 1. Nothing else imports `pcbroute.ui`.

Run (use the env's python):

    python -m pcbroute.ui.doctor      # plain-words checks and fixes, exit 1 only on FAIL
    python -m pcbroute.ui [--port 8765]   # then open http://localhost:8765 in the Windows browser

The page: doctor results; a path box that accepts `C:\Users\...`, `\\wsl.localhost\...` or Linux paths, plus a folder browser; router choice (portfolio / gpu), time limit, optional Claude helper (off by default); Route; live log (polling every 1.5 s); result summary and a download link. It binds to 127.0.0.1, accepts one job at a time, and the start request needs a per-launch token (so a random web page cannot start jobs). Output goes to `<board folder>/pcbroute-out/<board name>/`.

Tested: 15 tests pass (`tests/test_usability.py`, `tests/test_cli.py`); doctor ran on this machine (all OK; Intel XPU, Windows kicad-cli 10.0.6); server started, `/`, `/doctor`, `/ls` with a Windows path, `/status`, a start without token (403), a real run with the K10 `si` fixture on `--router gpu` through the UI (4 s, BOARD CLEAN, exit 0), downloading the result, refusal to download `/etc/passwd`; server stopped afterwards. Not tested: opening the page in a real browser (JS is untested beyond syntax by eye), the portfolio router through the UI, a `.kicad_sch` run through the UI, runs longer than a minute, a machine with no GPU, an Nvidia machine, the missing-header and missing-kicad-cli warnings, Windows-side access to the server from the Windows browser. Known rough edges: the log shows the CLI's raw dicts (needs stage-level progress); no preview image; one global job; the log is lost on restart.

## 6. Open questions for the user

1. Is a "lite" GPU-router-only install acceptable as the default for newcomers (engine opt-in)? What do your target users' boards need from the portfolio router (existing copper, `-c`, guides)?
2. May `auto` default to `--router gpu` for blank/placed boards, or must the default stay portfolio?
3. How should the newcomer get the code: a git clone, a wheel on PyPI (GPL: fine, but a public release), or a tarball? Is a public release intended?
4. Is the `claude` CLI step something to keep for newcomers (login, cost) or hide behind an off-by-default switch (as in the UI)?
5. Which GPUs matter most: do you want Intel XPU treated as first class (needs `libze-dev` + sudo) or "works, slower"?
6. Would you accept a KiCad plugin that needs the local server running, or should it start WSL itself?
7. Privacy: is a hosted option ever wanted, or is "your board never leaves your machine" a selling point?

Sources used for the KiCad IPC facts (treated as untrusted, summarised): the KiCad developer docs page "For Add-on Developers" (dev-docs.kicad.org, IPC API) and the `kicad-python` docs (docs.kicad.org/kicad-python-main). Not independently confirmed against KiCad 10 release notes.

## Decisions (2026-12-09)

- The GPU router is the default. Done in `pcbroute auto`: with no `--router`, it uses the GPU router and falls back
  to the portfolio router, with a note, only for `-c`, `--guides` or a board with tracks to keep (no `--rip-existing`);
  an explicit `--router` is never overridden.
- Open question 1 (a GPU-router-only install as the default for newcomers): answered "GPU should be the default",
  read as yes. Done the same day: the engine build in `scripts/setup_env.sh` is opt-in (`--with-engine`), see the
  last section.

## Stage 1 "lite install": done in code, 2026-12-09

What changed: `scripts/setup_env.sh` is lite by default (micromamba env from the new `scripts/env-lite.yml`, torch,
askiff, pcbroute, a kicad-cli check). `--with-engine` adds the KiCad 9 engine (toolchain added to the existing env,
clone, patches, build) and skips every finished step; `--dry-run` prints the steps and changes nothing. Without the
engine, `pcbroute check-env` is `overall: OK` (engine route and engine KiCad 10 load show SKIP, the askiff round-trip WARN
at worst), `pcbroute.ui.doctor` shows the engine as optional, and every command that needs it
(`auto --router portfolio` or the automatic fallback to it, `route`, `revise`, `plan`, `bench`) stops at once with the
install command (`pcbroute/executor/engine_client.py`: `require_engine`, also checked in `EngineClient`). `verify` runs only
kicad-cli and the practice checks without the engine. The UI page now offers the GPU router first.

Which commands need the engine (checked in code, and run with the engine path pointed at an empty folder):
`auto --router portfolio` / `-c` / `--guides` / tracks to keep, `route`, `revise`, `plan`, `bench`: yes. `auto` (GPU,
board or schematic), `place`, `verify` (kicad-cli + practice part), `report`, `constraints`, `infer-constraints`,
`check-env`, doctor: no.

Verified: `pcbroute auto <si fixture> --router gpu --no-agent` ran to BOARD CLEAN with no engine available;
every engine command above stopped with the message; `check-env` gave `overall: OK`; `bash -n` and `--dry-run` of the
script on an empty work folder (lite and `--with-engine`) and on the existing full install (all finished steps skipped);
new tests in `tests/test_lite_install.py`. Not verified: the real install path of the script (no run of it here: no
download, no micromamba create, no pip install), the lite environment's size and install time (not measured; only the old
full install was measured), `--with-engine` on top of a real lite install, a `.kicad_sch` run without the engine (no
schematic fixture; the placement code imports no engine module, checked by an import test), `shellcheck` (not installed).
Still open: `-c`, `--guides` and existing copper in the GPU router (the plan's parity check), and a lock for torch.

## 2026-12-09: easy to run (start-up part)

Done: `pcbroute ui [--port N] [--no-browser]` (starts the local web page); `pcbroute ui --make-shortcut [--dest DIR]` writes
`pcbroute.cmd` to the Windows Desktop (found through `cmd.exe` + `wslpath`, OneDrive Desktop checked) and
`--remove-shortcut` deletes it (`pcbroute/launcher.py`); `scripts/pcbroute-ui.sh` for a fresh clone (stops with
"run: bash scripts/setup_env.sh" when the env is missing, installs nothing); README and USER_GUIDE lead with it;
`tests/test_ui_launcher.py` (pure .cmd generator, wiring, shortcut write/remove).
Checked here: the generated `.cmd`, with a stub instead of pcbroute, run through `cmd.exe` from WSL: it printed the
start line, ran in a repo folder with a space, and paused only on a non-zero exit. Found on the way: `wsl.exe -d` takes
the distro name unquoted (quotes are taken literally), so names with spaces are refused.
Not done / not verified: a clean Windows machine (no Desktop double-click, no real server started from the icon),
a Desktop `.lnk` with an icon (only a `.cmd`), a one-click installer for WSL + setup_env, any install time or size.
