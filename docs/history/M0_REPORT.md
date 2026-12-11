# M0 — Platform proof (2026-11-22)
Status: historical (2026-11-22). Platform proof and the KiCad 10 bridge (R1: down-convert for the KiCad 9 engine, splice copper back), which is still how KiCad 10 boards are handled. For how to run the tool today see the README.

`pcbroute check-env --json` → all checks OK. `pytest`: 10 passed.

| Check | Result |
|---|---|
| Platform | WSL2, Ubuntu 24.04.1, 8 CPUs, 15 GB RAM, **no sudo** → everything built in a user-space micromamba env |
| Engine build | PCBWorld-Engine v1.9 (KiCad 9.0.8 + patches), `kicad_rl_router.so` + `kicad-cli` 9 + `pcbnew`, conda toolchain, `-j6`, ~1383 ninja steps, no errors |
| Engine route + DRC | ecc83: rip up 59 items → 14 unrouted → `start_route`/`fix_route` (walkaround) → 13 unrouted; engine DRC returns exactly the 13 missing connections |
| torch XPU | `torch 2.15.0+xpu`, `xpu.is_available()=True` (Arc 140V, Lunar Lake), 1024² fp32 matmul rel err 1.4e-6 vs NumPy, ~3.5 TFLOPS. Harmless warning: "Can't initialize Level Zero Sysman" |
| askiff | byte-identical round-trip (EOL-normalized) on K9 and K10 fixtures; a KiCad 8.99 file gains 5 default lines |
| kicad-cli DRC | Windows KiCad 10.0.6 `kicad-cli.exe` works directly on WSL paths; JSON schema `drc.v1` parsed |

## R1: KiCad 10 boards vs the KiCad 9.0.8 engine

**Measured:** the engine refuses raw KiCad 10 files ("created with a more recent version"). Format changes that
matter: nets referenced by name instead of a net table + codes; new tokens (`duplicate_pad_numbers_are_jumpers`,
footprint `units`/`point`, via-protection `covering/plugging/capping/filling` in setup *and per via*, structured `tenting`).

**Option (a): port the engine to KiCad 10.0.6.** Patch set = 32 modified upstream files (2,092 diff lines,
107 hunks) + 8,813 lines of new C++ (router 4.8k, DRC fork 1.5k, bindings 0.9k, cleaner 0.9k).
Dry-run against 10.0.6: 95/107 hunks apply; 12 fail in 10 files. The failures are real upstream restructuring,
not context drift: the walkaround hull code in `pns_node.cpp` and the clearance cache in `pns_kicad_iface.cpp`
were rewritten, and `DRC_TEST_PROVIDER_CLEARANCE_BASE` (base class of the engine's DRC fork) no longer exists.
It also needs a KiCad 10 build environment and re-validation of the engine's determinism fixes.

**Option (b), implemented and verified:** `pcbroute/io/downconvert.py` makes a K9 working copy for the engine;
`pcbroute/io/splice.py` writes the routed segments/arcs/vias back into the user's original K10 file (all other
bytes untouched, so K10-only data survives). Test: K10 board → down-convert → engine routes one edge → splice →
KiCad 10 DRC reports 0 errors and exactly the remaining unconnected items. Both K10 fixtures load after
down-conversion. Risk: unseen K10 tokens on other boards fail loudly at load and need adding to the drop list.

## Spec vs reality

1. PCBWorld environment code is **BSD-3-Clause**, not "PCBWorld License 1.0-NC" (§2.3, §4, R3). Engine is GPLv3 as stated.
2. askiff is **not on PyPI**; installed from git (`antmicro/askiff`, Apache-2.0).
3. §6.5 names (`net_select`/`make_line`/`make_via`) are PCBWorld *environment* actions; the binding exposes `start_route(x,y,layer)`,
   `move`, `fix_route(x,y,force_finish,…)`, `switch_layer`/`set_via_placement`, `finish`, plus `checkpoint`/`restore`,
   `get_pad_clusters`, `run_drc_incremental`, `get_drc_violations_by_net`. Functionally covers §6.5.
4. Engine crash: `start_route` on layer −2 (THT pad, `UNSELECTED_LAYER`) is accepted, then `fix_route` kills the
   server process. Executor must always pass a concrete copper layer.
5. Engine server requires `seed`, `shove_iter_limit`, `followbranch_iter_limit` in `construct` (no defaults).

**Decision (user, 2026-11-22): option (b), the down-convert + splice workaround, for now.** The port (a) is deferred.

## Found during M1: engine clearance bug (fixed, `third_party/patches/pcbworld-engine-0001-router-rules.patch`)
`initRouter` ran `SyncWorld` before creating the router's DRC engine, so PNS's collision-query radius
(`NODE::m_maxClearance`, cached on the BOARD) came from board minimums (~0.2 mm). Netclass clearances above that
were enforced only when a track already came within ~0.2 mm of an obstacle: a 1.5 mm netclass clearance left a
0.3–1.2 mm gap. The router also never loaded the project's `.kicad_dru`. Patch: load `<project>.kicad_dru`,
then invalidate the board cache and resync. After the patch, 20/20 sweep cases (netclass and `.kicad_dru`,
1.5 and 3.0 mm) hold the exact clearance.
