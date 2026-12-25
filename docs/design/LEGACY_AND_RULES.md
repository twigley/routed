# The legacy router and an external rules file

Status: design note, 2026-12-20, at commit `7f7de94`. The legacy router is removed since 2026-12-22: see the
[removal update](#update-2026-12-22-the-legacy-router-is-removed). The text below describes the code before that
change, and commit `938b28b` is the last version with that code. We read the code and ran small probes: an import trace,
the rule reader on one test board, and six KiCad 10.0.6 checks. We ran no routing trials.

This page uses these terms. DRC is KiCad's design rule check. A net class is a named group of nets in KiCad with
shared sizes. The legacy router is the `portfolio` router. It drives KiCad 9's push-and-shove router through the
PCBWorld engine. Paths are relative to the repository. The short names `cli.py`, `board.py`, `grid.py`, `escape.py` and
`route.py` mean `copperway/cli.py` and the files in `copperway/router/`. `derive_rules.py`, `infer.py`, `writeback.py` and
`impedance.py` are in `copperway/constraints/`. `critical.py` is in `copperway/verify/`.

**Update, 2026-12-20, after this study.** The [impedance module](IMPEDANCE_SOURCES.md) was written again without KiCad
code, and the project moved to the [PolyForm Shield License](../../LICENSE). The text below that calls the old
`impedance.py` a licence problem describes the state before that change.

**Update, 2026-12-21: the GPU router keeps tracks.** Slice 1 and most of slice 2 of
[Keep hand-routed tracks in the GPU router](#keep-hand-routed-tracks-in-the-gpu-router) are implemented. The other
text describes the code at `7f7de94`. What changed:

- `--keep-tracks all|locked` exists in `auto` and in the router module. `all` is the default of `auto` for a placed
  board. `--rip-existing` is the same as `locked`. The router module keeps the locked items by default. `auto` no
  longer switches to the legacy router for a board with tracks. The router no longer stops on locked copper.
- Items 1, 2, 3, 4, 6 and 7 of the list are done. Kept copper is in the obstacle maps at the larger clearance of
  the two nets (`grid.py`, `Grid._kept`). The escape planner checks it. Pads that kept copper joins form one group,
  and free ends of kept tracks are places where a new track can join (`board.kept_joins`). The writer keeps each
  item byte for byte. Old DRC errors on kept copper and fab problems on kept copper count as the input's.
- Item 5 is done in part: new tracks start at pads or at free track ends, never in the middle of a kept track.
  Item 8 is not done: the router does not make one half of a pair follow a kept other half. A blind or buried via
  is not refused. It is an obstacle on its own layers.
- After the run, the router compares each kept item in the saved board with the input. A difference gives
  `NOT READY TO ORDER` (`kept_copper.changed`).
- Tests: `tests/test_keep_tracks.py`, on CPU. One test routes the ecc83 board with 15 locked tracks and checks a clean
  DRC and byte-identical kept tracks. The CUDA path uses the same obstacle maps. We did not run it on CUDA.
- Since 2026-12-21 the web page passes `--keep-tracks all|locked` and asks the user which to keep. Not done: step 4
  of the [plan](#plan) (one comparison of both routers on boards with kept tracks).

**Update, 2026-12-21: `auto` no longer falls back to the legacy router.** Blockers (a) and (c) of the removal are
done. The other text still describes the code at `7f7de94`. What changed:

- **Rules file.** The GPU router reads `-c` (`copperway/constraints/rules_file.py`). It uses the schema of
  `derive_rules.py` and the same derivation (`derive_rules.derive`), so a file gives the same widths and clearances in both
  routers. Each key is applied, mapped or refused by name. `width_mm`, `current_a`, `voltage_v`, `z0_ohm`,
  `diff_pairs`, `fab` and the length groups are applied. A length group gets bumps after routing (`_tune_groups`).
  A keep-away holds between its two sides only (since 2026-12-23; before, it counted against all nets).
  `role` is recorded only, as in the legacy router. `via_necks` is refused. A wrong key, a pattern that matches no
  net, or a current without a copper thickness stops the run. The rules go into the output project as `prt_*` net
  classes and `.kicad_dru` rules, and the input DRC uses the same rules ([Precedence](#precedence) and stage 1 to 4 of
  [Stages](#stages), without the `version: 2` schema).
- **Guides.** The GPU router reads `--guides` (`copperway/router/guides.py`). `order` and `lock_on_success` route a
  net first, and the second also holds it. `corridors` and `via_regions` are soft costs. `mode_pref`, `anchors` and
  `weights` are refused.
- **`auto`.** It always picks the GPU router unless you give `--router portfolio`. A key that only the legacy router
  reads stops the run with its name. The `openesc_dual_smd` example (`via_necks`) now needs `--router portfolio`.
- **Strict verify and SI checks.** `verify/si_rules.py` reads tracks and vias from the board file
  (`board_copper`), not from the engine. `verify` reports `copper` (track segments, vias, length) from this reader with
  or without the engine. In WSL, with the engine, the reader gave the same tracks, vias and lengths as the engine on
  ecc83, ecc83_k10, pic_programmer and multichannel. The SI checks gave identical results from both inputs on the SI
  board routed by the legacy router, with and without its SI plan. KiCad 10 DRC and the engine DRC agreed on all four
  boards (pass, pass, pass, fail), with one difference: 148 open connections in the engine and 147 in KiCad on
  multichannel. The engine reports dangling items as errors, KiCad as warnings. No test board has arcs or blind vias,
  so the reader is not compared with the engine for those.
- **What still blocks the removal:** (b) pair following for a kept half of a pair; (d) the web page choice "Older
  router" and the owner decisions below; step 4 of the [plan](#plan) (one comparison on boards with kept tracks); and
  the legacy-only parts that the GPU router does not replace: inferred rules when no `-c` is given
  (`infer-constraints`), the SI router of the executor (coupled pairs at 0.8 or more on the SI board: the GPU router
  reached 0.77), `via_necks`, and `revise`. The Claude rounds and `plan` were removed on 2026-12-21.

**Update, 2026-12-21: pairs, inferred rules and the comparison.** This closes item 8 of the kept-copper list, the SI
pair gap and step 4 of the [plan](#plan). The other text still describes the code at `7f7de94`. All runs were on CPU.

- **A pair with a kept half.** If one net of a pair has kept tracks, the other net follows them
  (`Router._kept_near`, `_partner_mask`). It runs in the band just outside the pair's gap from the kept tracks, as it
  does beside a routed partner. It stays on its own side of them (`_side_ok`): its first route decides the side. Where
  the kept tracks end, it joins its pads as usual. The pair's length tuning counts the kept copper. On a test board
  with a kept detour of 27 mm, the free half had a coupled fraction of 0.97 (0.98 with only part of the half kept).
  Without this change it was 0.0 (0.45 with part kept). The legacy router also gave 0.0 on that board, and 2.49 mm of
  length mismatch. Tests: `tests/test_keep_tracks.py::test_the_free_half_of_a_pair_follows_the_kept_half`.
- **Pair coupling on the SI board.** The obstacle on the SI board split the USB pair: one net ran on each side of it.
  Now a pair below 0.9 coupled (`ROOM_BELOW`) tries once more (`_couple_with_room`). One net routes again with room
  for the other beside it on both sides, then the other follows it on its own side. The result is kept only if the
  pair is clearly more coupled and its lengths still match. The SI board now gives 0.89 (was 0.77), and all
  SI checks pass, with a clean KiCad 10 DRC. `tests/test_rules_file.py::test_route_with_the_rules_file` checks 0.8 or
  more. The band bonus in this mode is graded (the cell next to the gap is cheapest) and is not given where only the
  neck width fits. The default following of a routed partner did not change.
- **Inferred rules (`infer-constraints`).** Decision: the GPU router takes only the voltage clearances from net names.
  A net whose name states a voltage (`+48V`) gets its IPC-2221B clearance where that is more than its net class gives
  (`rules_file.inferred`). The router prints one line for each such net and records it in `rule_audit.rules_file`.
  The rule also goes into the output project, as for `-c`. `-c none` turns it off. Reasons for the other guesses:
  - Power widths: the GPU router already widens supply nets by name (`POWER_WIDTH`). A second guess would compete.
  - Pairs: the GPU router already pairs nets by name (`quality._pairs`).
  - USB 90 ohm width: it needs a stack-up that most boards do not state. A wrong width is worse than a class width.
  - Keep-aways (3W between switch nodes and sensitive nets): the GPU router can only raise one side's clearance
    against all nets. From a guess, that costs routing room for an unconfirmed need.
  - Roles: they change no routing in either router.
  - A voltage clearance only raises a clearance, and a missing one is a safety problem. So it is the one guess that we
    apply without a file. Since 2026-12-22 it counts only above 30 V (see [the regression on zynq-som](ROUTER_VARIATION.md)). A user who wants all the guesses runs `infer-constraints` and gives the file with `-c`.
- **Step 4: one comparison.** Commit: this change on top of `8f58f0b`. The legacy router ran in WSL with the engine
  of `~/routed/.work` (`copperway route --no-verify`, because WSL cannot start the Windows `kicad-cli`). The GPU router
  ran on native Windows on CPU (`copperway auto`). KiCad 10.0.6 DRC checked both outputs, with pours refilled.

  | Board | Router, budget | Wall time | Open connections | DRC errors | Notes |
  |---|---|---|---|---|---|
  | ecc83, 15 locked tracks kept | Legacy, 2 x 2 min | 16 s | 1 | 3 (silk overlap) | 186 mm of track, engine DRC 5 |
  | ecc83, 15 locked tracks kept | GPU, 2 min | 30 s | 0 | 0 | 290 mm of track |
  | Pair with a kept half (test board) | Legacy, 2 x 2 min | 1 s | 0 (engine) | not run | Coupled 0.0. The splice broke the one-line test file, so KiCad cannot open it |
  | Pair with a kept half (test board) | GPU, 2 min | 24 s | 0 | 0 | Coupled 0.97 |
  | dual_smd, 95 kept vias and pours | Legacy, `via_necks`, 3 x 5 min | 28 min 44 s | 58 | 0 | 569 tracks, 148 vias |
  | dual_smd, 95 kept vias and pours | GPU, `-c none`, 5 min | 5 min 46 s | 172 of 293 | 0 | 177 tracks, 103 vias |

  The GPU router wins on the two small boards. On dual_smd at these CPU budgets the legacy router is far ahead. The
  GPU router on CPU had settled only 65 of 293 connections at its deadline. This does not compare the routers on equal
  hardware: the GPU router is meant for a GPU, and the legacy run had five times the wall time. A run of the GPU router
  on CUDA with 30 minutes is needed before we can say that it replaces the legacy router on this board.
- **What still blocks the removal:** (d) the web page choice "Older router" and the owner decisions below; `via_necks`
  (decision 4); `plan`, `revise` and the Claude rounds (removed or ported later, see the update of 2026-12-21 on Claude); and evidence on dual_smd: a GPU run
  on CUDA at a budget like the legacy one. Pair following, the SI pair coupling and the inferred voltage rules are not
  blockers now. We did not run the new pair code on CUDA.

**Update, 2026-12-21: `via_necks` and the Claude rounds in the GPU router (the Claude part was removed later the same day, see the next update).** The owner decided to remove the legacy
router and to port the legacy-only features that have value first. Decision 4 is now "yes, keep `via_necks`". The
other text still describes the code at `7f7de94`. All runs were on CPU. What changed:

- **`via_necks`.** The rule is not a neck-down of a track at a via. It limits where a via of another net may cut a
  bus pour: at least `min_mm` of weighted copper must stay across the bus. The measure moved to
  `copperway/router/necks.py`, and `executor/via_neck.py` imports it from there, so both routers use one measure. The
  GPU router keeps a via of another net out of each grid cell where one more via would leave too little copper
  (`ViaNecks.ban`, with the kept vias counted). Two new vias can break the rule together, so after routing
  `Router._neck_repair` finds them (`ViaNecks.bad`), routes their connections again with every other via counted, and
  leaves open what still breaks the rule (at most 4 rounds). `rules_file.check_necks` measures the written board, and
  the report has `rules_file.checks.via_necks` and `via_necks` (`rerouted`, `left_open`). The rules file now accepts and
  checks the key. A pour that the board does not have stops the run. An unfilled pour gives a warning, and the rule
  then measures the outline. The measure reads KiCad 10 zones (`(net "X")`), which the legacy code never saw, because
  it read a KiCad 9 copy.
- **dual_smd.** `prep.py` needs no engine now: without one, KiCad 10's DRC finds the dangling vias (95 vias kept, as
  before). The example runs with the GPU router again. One CPU run with `rules.yaml` and 5 min (7 min 22 s wall time) left 172 of 293 connections open, as `-c none` did above, with 0 routing DRC errors and 0 via neck violations. The rule rerouted nothing on that run: few vias reached the buses.
- **Claude rounds, `revise` and `plan`** (`copperway/router/rounds.py`, since removed except `revise`). They drive the GPU router through guides:
  - `auto --agent` (off by default): if the first route is incomplete, each round writes `failures.json` (from the
    report's `open_connections`, with a corridor and the nets with the most track in it), `board.json`, the current
    guides and one PNG for each layer. These come from the board file, not from the engine. Claude returns a patch.
    The router removes the unlocked tracks and vias of the guided nets from the best result, routes that board with
    the merged guides and `--keep-tracks all`, and keeps the result only if it has fewer open connections. The first
    route gets half of the budget. Without the Claude CLI, `auto` prints why and routes once with the whole budget.
  - `revise` on a GPU run does the same with your guides file, without Claude and without the engine. On a portfolio
    run it still uses the legacy router.
  - `plan` writes `board.json` from the board file (no engine) and starts the chat. Without the Claude CLI it writes
    `board.json` and stops with a message.
  - The patch schema (`router/guides.SCHEMA`) has only `order`, `corridors`, `via_regions` and `lock_on_success`, so
    Claude cannot return `mode_pref`, `anchors` or `weights`. The skill (`.claude/skills/copperway-plan`) describes this
    output and the new `failures.json`.
  - Tests mock the Claude call (`tests/test_gpu_rounds.py`). We did not call Claude, and we have no measure of the
    rounds with the GPU router.

**Update, 2026-12-21: Claude and AI removed.** The owner decided to remove all Claude integration, because the
measurements showed no gain: 5 of 58 Claude routing rounds beat the scripted result, by 1 or 2 connections, and the
placement hints showed no clear gain ([model review](../history/MODEL_REVIEW.md), [known gaps](GAPS.md)). The text
above describes the code before this change. What changed:

- **Removed:** `auto --agent`, `--no-agent`, `--agent-rounds`, `--agent-budget`, `--agent-model`, `place --agent`,
  `--rules-only`, the `copperway plan` command, `agent/planner_agent.py`, `agent/render.py`, `place/agent.py`, the two
  skills (`copperway-plan`, `copperway-place`), the Claude check in `check-env` and in the web page doctor, and the
  "Use Claude" box of the web page. The legacy `auto` phase of Claude escalation is gone, and `agent_cost_usd` is no
  longer in its report.
- **Kept:** `copperway revise` with your own guides file, on a GPU run and on a portfolio run, and the guides code
  (`router/guides.py`, `agent/guides.py`, `agent/schema_guides.json`). The strip of the guided nets moved from
  `router/rounds.py` to `router/reroute.py`.
- **Removed later (commit `4602d1d`, 2026-12-22):** `Roles.apart`, `Roles.escape` and `Roles.notes` in the placer, and
  the code that read them. Only the Claude pass filled them. Placements did not change.

Legacy-only capabilities after this change:

| Capability | State | Reason |
|---|---|---|
| Keep existing tracks, pair following of a kept half | Ported | Earlier updates |
| `-c` widths, currents, voltages, impedances, pairs, length groups | Ported | Earlier updates |
| `-c` keep-away | Ported | Since 2026-12-23 the clearance holds between the two sides only (`router/apart.py`). A KiCad rule checks it |
| `-c` `via_necks` | Ported | This update |
| `--guides` `order`, `lock_on_success`, `corridors`, `via_regions` | Ported | Soft costs, not waypoints |
| `--guides` `mode_pref` | Dropped on purpose | The GPU router has no shove or walk-around mode |
| `--guides` `anchors`, `weights` | Dropped on purpose | The legacy router read them but never used them |
| `revise` | Ported | The earlier update. It needs no Claude |
| `plan`, Claude rounds | Dropped on purpose | Removed on 2026-12-21: the evidence was weak |
| Inferred rules other than voltages | Dropped on purpose | See the earlier update: power widths and pairs exist already, the others are guesses that cost room |
| SI router for coupled pairs | Ported | The GPU router couples pairs (0.89 on the SI board) |
| Scripted revision rounds, the candidate portfolio (k candidates, seeds, workers), the differentiable planner (`--planner`) | Dropped on purpose | They search over runs of KiCad's push-and-shove router. Negotiated congestion does this search inside one run |
| Failure reasons per connection (`tried`, `last_reason`, `category` in `failures.json`) | Ported (2026-12-22) | `open_reasons` in `report.json`: see [Why a connection stays open](OPEN_REASONS.md) |
| Engine DRC (second opinion in `verify`) | Dropped on purpose | KiCad 10 DRC is the referee. The engine DRC can fail a board that KiCad passes |
| `bench` (PCBWorld splits), FreeRouting comparison | Dropped on purpose | `bench/suite.py` and KiCad 10 DRC replace them |
| Web page choice "Older router" | Removed | Removed with the router (2026-12-22) |
| Evidence on dual_smd at a legacy-like budget on CUDA | Done | 2 connections open after 701 s, against 58 after 28 min 44 s ([confirmation runs](CONFIRM_2026-12-21.md)) |

## Update 2026-12-22: the legacy router is removed

The owner approved the removal after the GPU router passed the last gate: `dual_smd` on CUDA left 2 connections open
after 701 s, and the legacy router left 58 open after 28 min 44 s ([confirmation runs](CONFIRM_2026-12-21.md)).
Commit `938b28b` is the last version that has the legacy router. The GPU router is the only
router now.

**Removed:**

- **Options and commands.** `auto --router` (both choices), `--workers`, `-k` and `--no-planner`. The commands `route`,
  `constraints` and `bench`. The `--workers` option of `revise`. `_pick_router` and the fall-back logic.
- **Router code.** `portfolio.py`, `auto.py`, the whole `executor/` folder (engine client, worker, SI router, the
  `via_neck.py` shim), `planner/`, `revise/`, `select/`, `grid/` (the waypoint search and the kernel references),
  `agent/guides.py` and `agent/schema_guides.json`, `constraints/prepare.py` and `writeback.py`, `io/downconvert.py`,
  `splice_copper` in `io/splice.py`, `si_plan` and `si_report` in `verify/si_rules.py`, and the root
  `sweep_reference.py`.
- **Benchmarks.** `bench/pcbworld_bench.py`, `freerouting_runner.py`, `ses_to_kicadpcb.py`, `gpu_kernels.py`,
  `RESULTS.md` and `splits/`.
- **Checks.** The engine DRC in `verify` (and `checks.engine`), the engine rows of `check-env` and of the web page
  doctor, and the "Older router" choice of the web page.
- **Set-up.** `--with-engine` in `setup_env.sh`, `-WithEngine` in `setup_env.ps1`, `scripts/env-engine.yml`,
  `scripts/prepare_data.sh`, `COPPERWAY_ENGINE_DIR` and the engine notes. The `jsonschema` dependency left with the
  guides schema.
- **Tests.** The test files that only covered this code (`test_m0_engine`, `test_m0_k10bridge`, `test_m2_astar`,
  `test_m2_executor`, `test_m3_select`, `test_m4_planner`, `test_m5_revise`, `test_m6_auto`, `test_m6_guides`,
  `test_m8_kernels`). Other test files lost only their legacy cases.

**Kept, and why:**

- `router/necks.py` (the `via_necks` measure). The `executor/via_neck.py` shim is gone.
- `router/guides.py` and `router/reroute.py`: `revise` with a guides file runs on the GPU router.
- `constraints/derive_rules.py`, `infer.py`, `impedance.py`, `ipc2221.py`, `standards.py` and `rules_file.py`: the rules file
  and `infer-constraints` use them. The module was `engine.py` until 2026-12-22. It only derives rules, so it has a plain name now.
- `verify/si_rules.py` (the SI checks that `rules_file.check_routed` runs) and `io/outputs.py`. `refuse_overwrite` moved
  there from `io/splice.py`.
- `io/foreign.py` (board import), `bench/suite.py`, `paired.py`, `corpus.py`, `trial_move.py`, `pool.py` and
  `heldout.txt`: the benchmark tools of the GPU router.

**Not ported, as decided earlier:** `mode_pref`, `anchors` and `weights` of the guides, the candidate portfolio,
scripted revision rounds, the differentiable planner, the failure reasons of each connection, and the other inferred
rules. See the table above.

**Licence.** The only KiCad-derived code left in the repository was the patch
`third_party/patches/pcbworld-engine-0001-router-rules.patch`. It is GPL-3.0, because it changed GPL-3.0 code. It is
removed together with the set-up that applied it. The KiCad-derived code is gone as of this change, and
commit `938b28b` is the last version that has it. The licence itself did not change. The
[GPL ties](#gpl-ties) section describes the state before the removal. What it still lists as open: the KiCad demo boards
in `tests/fixtures/`, which carry no stated licence, and the pod image, which contains KiCad.

## Answers

**A. Can we remove the legacy router now?** Decide to remove it now. Delete it when the GPU router can keep complete
hand-routed nets.

- The premise is right about routing from an empty board. The GPU router was as good or better on all 16 comparison
  boards.
- The premise is not right about features. Only the legacy router keeps hand-routed tracks and reads a rules file.
- Keeping tracks has no workaround in the GPU router, so it comes first. KiCad net classes can hold widths and
  clearances, so the rules file does not need to delay the removal. Do not port guides, `plan`, `revise` or the
  candidate search.
- The wanted licence (free to use, but nobody else may sell or host Copperway) also needs the removal. The removal is not
  enough. `impedance.py` and the KiCad demo boards stay, and need their own work ([GPL ties](#gpl-ties)).
- The plan deletes about 4,900 lines of code, tests and setup files, and about 11,100 lines of benchmark lists.

**B. Whose design rules are they?** Mostly the rules of your KiCad project. Copperway adds the limits of the selected
fab and some choices of its own, such as wider tracks for nets with supply names.

- An external rules file is worth having, and most of the schema exists (`copperway/constraints/derive_rules.py:3-11`).
- The file must not be a second, hidden set of rules. Copperway must write the result into the output project. Then
  KiCad shows and checks the same rules where it can.
- The smallest useful first step is one setting: a track width for each net.

## Part A: the legacy router

### What the code depends on

We imported each entry point in a new process and listed the Copperway modules that it loaded.

- The GPU router, the placer and the fab checks load nothing from `executor/`, `planner/`, `revise/`, `select/`,
  `grid/` or `agent/`.
- The `auto` command loads the legacy code on each run, also for the GPU router. The cause is an import at
  `copperway/cli.py:445` (and `cli.py:193`). The engine itself does not start.
- Before 2026-12-21 the placer with `--agent` used `agent/planner_agent.py`. Both are removed, so `agent/` holds
  legacy code only.
- The GPU router uses `constraints/`: name matching and stack-up (`copperway/router/board.py:18-20`), and supply net
  names (`copperway/router/quality.py:27`).

| Module | Class | Detail |
|---|---|---|
| `portfolio.py`, `auto.py` | Legacy only | 223 lines. The command is `auto`, but `auto.py` is only the legacy half of it |
| `executor/` | Legacy only | 1,011 lines. `verify` and `check-env` also call it when the engine is installed |
| `planner/`, `revise/`, `select/` | Legacy only | 566 lines. `bench/gpu_kernels.py` also uses `planner/` |
| `agent/guides.py`, `schema_guides.json` | Legacy only | `planner_agent.py` and `render.py` are removed (2026-12-21) |
| `grid/waypoint_astar.py` | Legacy only | 225 lines |
| `grid/edt.py`, `sweep_torch.py`, `sweep_reference.py` | Benchmark only | 302 lines. The GPU router has its own code in `router/`. The root `sweep_reference.py` is an identical copy |
| `constraints/standards.py`, `derive_rules.py`, `infer.py` | Used by the GPU path | Fab limits, matching, stack-up, supply names. `derive_rules.derive` runs only on the legacy path |
| `constraints/impedance.py` | Shared | Used by `verify --critical-nets` (`copperway/verify/critical.py:11`) |
| `constraints/ipc2221.py` | Legacy only now | Keep it: part B needs it |
| `constraints/prepare.py`, `writeback.py` | Legacy only | 155 lines. They write a KiCad 9 copy. Reuse the net class writer. `cli.py:44` loads `prepare` on each command |
| `io/downconvert.py` | Legacy only | 126 lines. Converts KiCad 10 to KiCad 9 for the engine |
| `io/splice.py` | Split | `refuse_overwrite` is shared (`router/route.py:42`). `splice_copper` is legacy |
| `verify/si_rules.py` | Legacy only | 237 lines. The check functions are useful, but they read tracks from the engine (`si_rules.py:226-237`) |
| `bench/pcbworld_bench.py`, `freerouting_runner.py`, `ses_to_kicadpcb.py`, `splits/` | Legacy only | 694 lines of code and 11,096 lines of lists |
| `bench/suite.py`, `paired.py`, `corpus.py`, `trial_move.py`, `pool.py` | Shared | The current benchmark tools. They start Copperway as a command |

Other places that know about the legacy router:

- **Strict verify.** If the engine is installed, `verify` also runs its DRC (`cli.py:542-558`). It can fail a board that
  KiCad 10 passes. It cannot replace the KiCad 10 check. Removal loses a second opinion, not a required check.
- **Web page.** It offers "Older router" (`copperway/ui/page.py:271`). Without that choice, a board with tracks gets
  `--rip-existing` and a warning (`copperway/ui/__main__.py:76-78`). The page never falls back to the legacy router.
- **Setup.** `scripts/setup_env.sh:150-185`, `scripts/env-engine.yml`, `scripts/prepare_data.sh` and the engine patch.
  Windows refuses the engine (`scripts/setup_env.ps1:47`), and so does macOS (`setup_env.sh:35`).
- **Skills.** Both Claude skills are removed (2026-12-21).
- **Example.** The recorded result in `examples/openesc_dual_smd` came from the legacy router, with a `via_necks` rule.

### What only the legacy router gives

| Capability | GPU router today | Recommendation |
|---|---|---|
| Keep existing tracks | Yes since 2026-12-21: `--keep-tracks all\|locked` (see the update at the top). At `7f7de94` it refused them, or removed them with `--rip-existing`, and stopped on locked tracks | Done, except pairs |
| `-c`: track width, or width from current (IPC-2221) | Width only through a KiCad net class. No currents | Port |
| `-c`: clearance from voltage (IPC-2221B) | None. The legacy path also reads the voltage from a name such as `+48V` with no file (`infer.py:57-58`) | Port, and warn until then |
| `-c`: impedance width | KiCad 10 tuning profiles limit the width (`board.py:624-631`). `verify --critical-nets` checks targets | Port later |
| `-c`: pair gap | Yes, from the net class (`board.py:613-620`) | Port the file key |
| `-c`: length groups | Matches the two nets of a pair only (`route.py:1269-1278`) | Port the check first |
| `-c`: keep two nets apart | No exact equivalent. See the probe below | Port later |
| `-c`: `via_necks` | None | Drop, unless a user needs it |
| `--guides`: order, corridors, via regions | None | Drop |
| `plan`, Claude routing rounds | None | Dropped (removed 2026-12-21). 5 of 58 Claude rounds helped, by 1 or 2 connections (`docs/design/GAPS.md:106-108`) |
| `revise` | Yes since 2026-12-21, without Claude | Done |
| `bench`, engine DRC | `bench/suite.py` and KiCad 10 DRC | Drop |
| Names of the open connections in the report | None now (see the [assessment](../ASSESSMENT.md)) | That fix must land before removal |

**Probe: the GPU router cannot read the legacy rule files correctly.** We gave it the project that the legacy path
writes for "keep A and B 1.5 mm apart". It kept 1.5 mm from A and from B to every net, because it only scans conditions
for names (`board.py:392-408`). It skipped the length rule. So "run the legacy rule writer, then the GPU router" is not
a safe shortcut. It also needs the KiCad 9 conversion.

### Is the GPU router good enough?

| Evidence | Result |
|---|---|
| 16 boards from designers, 2026-11-30 (`docs/history/M10_REPORT.md:113-115`, `208-216`) | As few or fewer open connections on every board, in half the time. Example: `hackrf-one` 5 against 826 |
| The legacy pilot (`M10_REPORT.md:9-12`) | 17 of 18 boards that loaded were incomplete after 10 minutes |
| Fairness (`docs/history/M10_REVIEW.md:254-256`) | KiCad's router is interactive, not an autorouter. The comparison shows that ours is better than this use of it. It does not show that ours is good in general |
| Hand-routed tracks | No evidence. All comparisons removed the tracks first |
| Current commit | No new run of either router after the net class changes of December |

**Conclusion.** "The GPU router works fine" is true for the job that we measured. It is not evidence for the two jobs
that send a run to the legacy router by default: tracks to keep, and a rules file (`cli.py:371-384`).

The cost of removal is smaller than it looks. The default install has no engine. These users already get an error for
both jobs, and Windows and macOS users cannot install the engine.

### Keep hand-routed tracks in the GPU router

Today, `_stitching_vias` (`board.py:660-694`) finds the vias that belong to a pour and not to a track. The router treats
those in pads as fixed (`grid.py:313-325`). It can move or drop the others (`route.py:1831-1868`). The writer removes
all other tracks and vias (`route.py:2003`). This is a useful pattern, but it is not support for hand-routed tracks.

The GPU router needs these parts:

1. **A board model of kept copper.** Read each track, arc and via with its net, width, layer and unique identifier.
   Refuse a blind or buried via at first.
2. **Fixed obstacles.** Draw kept copper into the obstacle maps (`grid.py:243-344`), not into the list of routes. The
   router cannot remove what is in these maps. Use the larger clearance of the two nets. The code for kept vias uses
   only the clearance of the net being routed (`grid.py:316`). That is not enough for a via away from its pad.
3. **Pin escapes.** The escape planner checks pads and other escapes, not tracks (`escape.py:89-108`). It must also
   check kept copper.
4. **Connections.** The router joins all pads of a net with a spanning tree (`route.py:152-153`). It must first group
   the pads that kept copper joins, then connect only the groups. A kept track that reaches a plane needs no new via.
5. **Joints.** KiCad reports a track that ends on the middle of another track as dangling (`route.py:1745-1747`). Start
   new tracks at the ends of kept tracks at first. Splitting a kept track would change the user's copper.
6. **Writing.** Keep the selected items byte for byte. Keep tuning patterns with their tracks.
7. **Blame.** Each DRC error on a track counts as a routing error, also an old one (`route.py:2095`). Old errors
   between kept items must have their own count. The fab check needs the same split.
8. **Pairs.** If one half of a pair is kept, the other half must follow it. Refuse this case at first.

Deliver it in two slices:

- **Slice 1: complete nets.** Keep nets whose pads are all joined by kept copper. Route the other nets around them.
  Refuse a net that is only partly routed, and name it. This protects a hand-routed power stage or antenna.
- **Slice 2: partly routed nets.** Add the grouping and joints (items 4 and 5). Now "finish my board" works.

Offer `--keep-tracks all` and `--keep-tracks locked`. Make `all` the default for a board with tracks. Keep
`--rip-existing` as the explicit way to remove them. Our estimate is 500 to 800 lines with tests. It is a guess from
reading the code.

**Accept slice 1 when** these tests pass: kept items are identical in the output. New copper keeps clearance from them
at two class clearances. A blocked net stays open and does not move kept copper. The router works on CPU and CUDA.

### Plan

| Step | Work | Needs first | Lines |
|---|---|---|---|
| 1. Deprecate | Print a notice for `--router portfolio`, `route`, `plan`, `revise`, `bench` and `--guides`. Add no features. Load `auto.py` only when it is used | Nothing | About +30 |
| 2. Remove spare parts | The root `sweep_reference.py`, `grid/edt.py`, `grid/sweep_torch.py`, `bench/gpu_kernels.py` and `tests/test_m8_kernels.py`. Correct `THIRD_PARTY.md` and the platform pages that name them. `grid/sweep_reference.py` stays until step 5, because `test_m2_astar.py` uses it | The owner agrees to lose this kernel benchmark | About -500 |
| 3. Keep complete nets | Slice 1 above. Then stop the automatic switch for boards with tracks, and change the web page | Tests on a board with real hand routing | +300 to 500 |
| 4. Compare once | Run both routers on boards with kept tracks, and on the dual_smd example. Record the result at one commit | Step 3, and the engine on one Linux machine | None |
| 5. Remove | Delete the legacy modules, commands, setup, patch, skill and tests | Step 4, or the owner accepts the known losses. A git tag for the last version with the engine | About -4,400, and -11,100 of lists |
| 6. Continue | Slice 2, and the rules file in part B | Nothing from the legacy router | +600 to 1,000 |

**If the licence is urgent,** step 3 can follow step 5. Step 4 then uses the tagged version. The cost is clear: until
step 3, no Copperway router keeps hand-routed tracks, and the report must say so. The licence goal is a reason for this
order. It is not evidence that the GPU router replaces the feature. `-c` must give an error, not a silent result, until
part B exists.

Step 5 removes these lines:

| Group | Approximate lines |
|---|---|
| `portfolio`, `auto`, `executor`, `planner`, `revise`, `select`, guides, A*, `downconvert` | 2,450 |
| `grid/sweep_reference.py` | 180 |
| `bench/pcbworld_bench.py`, `freerouting_runner.py`, `ses_to_kicadpcb.py` | 690 |
| Commands in `cli.py` and engine checks in `check_env.py` | 250 to 300 |
| Whole test files that remain after step 2 (other tests need edits) | 580 |
| Setup files, patch and skill, without the block in `setup_env.sh` | 170 |
| `bench/splits/` | 11,096 |

Keep `verify/si_rules.py` until its pair, length and impedance checks read a board file. `verify/critical.py` can take
them over. `si_rules.py` also imports `impedance.py`, so remove its impedance check before you delete that file. Keep
the net class writer of `writeback.py`.

### Risks

- **A user loses a working flow.** The notice and the git tag reduce this. The tag must include the setup script.
- **The GPU port damages hand-routed copper.** Compare kept items in the output with the input on each run. Stop if one
  differs.
- **The JSON output changes.** `checks.engine` in `verify` and `router: portfolio` are visible to scripts. Report the
  engine as `unavailable` for one release, then remove the key.
- **The licence does not change by itself.** See [GPL ties](#gpl-ties).

### GPL ties

The owner wants a licence that lets anyone use Copperway for their own boards, but lets nobody else sell or host it. The
GPL permits sale and hosting, so GPL code from other people cannot be in that product. This section is an engineering
inventory, not legal advice. We searched the repository for stated origins and read `THIRD_PARTY.md`. A copy with no
note about its origin would not show in this search.

**Removal of the legacy router clears these items:**

| Item | Tie |
|---|---|
| The PCBWorld engine, which `setup_env.sh` downloads and builds | GPL-3.0, and it links KiCad. It is not in the repository. Copperway starts it as a separate program (`copperway/executor/engine_client.py:1-7`) |
| `third_party/patches/pcbworld-engine-0001-router-rules.patch` | In the repository. A change to GPL-3.0 code, so it is GPL-3.0 |
| FreeRouting in `prepare_data.sh` and `bench/freerouting_runner.py` | GPL-3.0. Downloaded, and run as a separate program |
| `bench/ses_to_kicadpcb.py` and `bench/splits/` | Not GPL. They are BSD-3-Clause and only need their notice. They leave with the benchmark |

**These items stay after the removal:**

| Item | What to do |
|---|---|
| `impedance.py` | The file says that a part is ported from KiCad's calculator. Replace the whole file from published sources. See the next section |
| `tests/fixtures/ecc83`, `ecc83_k10`, `pic_programmer`, `multichannel` | KiCad demo boards with no stated licence. Tests and `check-env` use them (`copperway/check_env.py:22-25`). Replace them with our own boards, or get permission |
| `kicad-cli` | Copperway runs the user's installed KiCad as a separate program. It copies no KiCad code. The pod image contains KiCad, so a published image keeps KiCad's terms |
| Licence notes in `pyproject.toml:10-11`, `rust/pcbroute-core/Cargo.toml:6` and `THIRD_PARTY.md` | Our own text. Change it with the licence decision. `THIRD_PARTY.md` still says that the Rust file states MIT, which is out of date |
| Old versions | The git history keeps the patch and `impedance.py`. People who received a GPL version keep their rights to that version |

The other listed dependencies have permissive licences. The owner must confirm the rights to all earlier contributions.
The git history has two author names, `tom` and `Tom Wigley`.

### Replacement of impedance.py: interface

This section describes the interface only. The writer of the replacement must not read the current `impedance.py`. The
writer of this note read it, so another person or agent must do the work.

**The router itself calls nothing in this file.** The module loads in each GPU run only because `derive_rules.py:23` imports
it, for the legacy `derive`. The only current caller outside the legacy path is `verify --critical-nets`
(`critical.py:78-120`). All dimensions are in mm and all results are in ohm.

| Function | Caller after the removal | Input | Output |
|---|---|---|---|
| `valid_microstrip(w, h, er)` | `critical.py:105` | Track width, distance to the reference copper, relative permittivity | `True` if the estimate applies. Contract: `w / h` from 0.1 to 2 and `er` from 1 to 15, limits included |
| `microstrip_hj(w, h, t, er)` | `critical.py:115` | As above, and `t`, the copper thickness | Impedance of one outer track over a plane |
| `microstrip_diff_ipc(w, s, h, t, er)` | `critical.py:113` | As above, and `s`, the gap between the copper edges of the two tracks | Differential impedance of two equal tracks |

- **Values from the caller.** Each is one `float`. `h`, `t` and `s` are above zero, and `er` is from 1 to 15. The caller
  checks `valid_microstrip` first. It does not limit `s` or `t`. The result must be finite and above zero, because the
  caller compares it with the target and writes it to JSON.
- **What the caller does.** It takes the lowest and highest value over the tracks, rounds them to 0.001 ohm, and gives
  the largest deviation from the target in percent. Above the user's tolerance the status is `review`.
- **Method names.** The report names the methods: "Hammerstad-Jensen microstrip" and "IPC-2141 differential microstrip"
  (`critical.py:117`). Change these texts if the new formulas differ.

**These functions have only legacy callers.** Write them again only when the rules file supports impedance (part B,
stage 6):

| Function | Caller | Contract |
|---|---|---|
| `width_for_z0(z0, kind, h, t, er, gap=None)` | `derive_rules.py:162`, `208` | `kind` is `microstrip`, `microstrip_diff`, `stripline` or `stripline_diff`. The `_diff` kinds need `gap`. For a stripline, `h` is the distance between the planes. Returns a dictionary with `width_mm` and `valid_range`, and raises `ValueError` if no width gives the target. `derive` also reads `kicad_deviation` for the `microstrip` kind |
| `microstrip_ipc(w, h, t, er)` | `si_rules.py:65` | Impedance of one outer track |
| `solve_width`, `stripline_ipc`, `stripline_diff_ipc`, `stripline_kicad`, `valid_stripline` | Tests, and the file itself | No product caller |

**Accuracy.** The result is advice and does not change the exit code of `verify`. The code states no accuracy target.
The example tolerance in our documents is 10 %. We propose at most 2 % deviation from the published equation for one
track, and at most 5 % from an independent field solver where one is available. Record the source of each equation.

**Tests that cover it:**

| Test | What it checks |
|---|---|
| `tests/test_m1_formulas.py:32-35` | One track: 50 ohm, `er` 4.5, `h` 1.6, `t` 0.035 needs a width between 2.8 and 3.1 mm |
| `tests/test_m1_formulas.py:24-29` | The two formulas for one track agree within 10 % at three sizes |
| `tests/test_m1_formulas.py:38-56` | Striplines, width calculation and range warnings. Legacy functions only |
| `tests/test_electrical.py:58-63` | The report gives an estimate above zero for a pair, and `review` for a wrong target |
| `tests/test_electrical.py:46-55` | The report gives no impedance for an incomplete board or a pair of unequal length |
| `tests/test_m1_constraints.py:62-73`, `tests/test_m7_si.py` | The legacy callers |

No test checks the number for a differential pair against an independent value. Add at least three published or solver
values for one track and for a pair before the replacement. Do not take the expected values from the old file.

**Smallest change:** remove the import from `derive_rules.py` together with `derive`, or move matching and stack-up to their
own module. Put the three functions of the first table in a new file. Then delete `impedance.py`.

## Part B: design rules

### Where each rule comes from now

This is the behavior of the GPU router. "Largest" means that the strictest value wins.

| Rule | Sources | Which wins |
|---|---|---|
| Clearance | `Default` class, board minimum, fab limit, 0.05 mm floor (`board.py:472`). Other net classes (`302-306`). Local pad values. `.kicad_dru` | Largest, with a partial exception for `.kicad_dru` (see below). Since 2026-12-24 a pad's own value replaces the class and `.kicad_dru` values, as in KiCad ([clearances as in KiCad](DRU_AUDIT.md#clearances-as-in-kicad)) |
| Normal track width | `Default` width, at most 0.25 mm, raised to the board minimum and fab limit (`board.py:475`) | The narrowest user class lowers this value for the whole board (`621-622`) |
| Track width of a net class | A value that differs from `Default` (`board.py:597-612`) | It wins over the supply name rule. It can narrow within 1 mm of a pad, or one track width if that is more (`route.py:51`, `343`) |
| Supply and ground width | Our own choice from the net name: 2 times the track width, 0.5 to 1 mm (`route.py:179-184`) | Only if no class sets a width. Applied where it fits |
| `Default` width above 0.25 mm | KiCad project (`board.py:476`) | Applied where it fits. The router prints a warning |
| Via size | `Default`, or a class that differs (`board.py:594-609`) | Raised to the board minimum and fab limit. A `Default` via above 0.6 mm can become smaller |
| Pair width and gap | A class that differs (`board.py:613-620`) | The clearance wins over a smaller gap |
| Edge and hole distances | Board minimum, fab limit (`board.py:496-503`), `.kicad_dru` | Largest. A rule with a condition applies to the whole board |
| Track width, via size and clearance of a board with no project rules | The tracks and vias of the board file, at a low percentile (`router/copper_rules.py`) | Only where there is no `.kicad_pro` (or it holds only KiCad's defaults), no `.kicad_dru` and no `-c` file. Raised to the board minimum and fab limit. `--rules-from-copper off` skips it |
| Cost of vias, layers and so on | Our own constants in `route.py:50-72` | Not design rules. No user setting |

Notes on the table:

- **Net classes.** KiCad copies the `Default` values into each new class. So Copperway cannot see a class value that you
  set to the same number as `Default`.
- **Several classes on one net.** KiCad uses the class with the highest priority, for each value on its own. The
  router does the same since 2026-12-24. Before, it used the largest value (in our probe 1.0 mm, KiCad 0.4 mm).
- **Custom rules.** The router uses four constraint types: clearance, hole clearance, hole to hole, and edge clearance
  (`board.py:309`). It reports `track_width` and via rules as ignored. It drops an earlier rule only if a later rule
  has the same scope or no condition (`board.py:324-351`).
- **Fab limits.** `--fab` selects `jlcpcb` (default), `pcbway` or `none`. The limits are in
  `constraints/standards.py:25-80`. They only raise values. The final fab check measures the written board
  (`route.py:2252-2255`).
- **Output project.** The router copies the project files without changes (`route.py:2175-2177`). The placer raises only
  the edge distance (`place/run.py:628-640`). Thus KiCad does not know the other fab limits.

The [DRU audit](DRU_AUDIT.md) is out of date on these points. Classes now set via size, pair width, pair gap and
narrower tracks. A `Default` width above 0.25 mm is now a target. Later rules can replace earlier ones.

### What KiCad checks

We put one 0.25 mm track on a test board and ran KiCad 10.0.6 DRC.

| Rule in the output project | DRC result |
|---|---|
| Net class width of 0.5 mm | No error. KiCad uses this value for interactive routing |
| Custom rule: `track_width`, `min` 0.5 mm | Error: track width |
| Custom rule: `track_width`, `min` 0.2 mm and `opt` 0.5 mm | No error |
| Net class clearance of 1.2 mm, 0.875 mm present | Error: clearance |
| Custom rule: clearance of 1.5 mm between nets A and B | Error: clearance |

So a clean DRC does not prove that a power track has the width that you asked for. Copperway must report that itself.
It has this measurement for class widths now (`quality.below_class_width`, `route.py:1671-1673`).

### Proposed rules file

**Use.** Give the file with `-c rules.yaml` and the GPU router. Do not search for a file automatically. A forgotten file
must not change a board. Keep the KiCad project as the main place for rules. Use the file for things that KiCad does not
have (current, voltage, a custom fab), for scripts, and for designs from other tools.

**Example: proposed and not implemented.**

```yaml
version: 2                    # required. A file without it is an old legacy file

fab:
  extends: pcbway             # start from a built-in profile
  name: my-fab
  min_track_width: 0.15       # mm. The names match KiCad's board setup
  min_clearance: 0.15
  outer_copper_mm: 0.035      # used if the board has no stack-up
  inner_copper_mm: 0.035
  temp_rise_c: 10

classes:
  motor: {width_mm: 1.5, clearance_mm: 0.3, via_mm: [0.8, 0.4]}   # via: [diameter, drill]

nets:
  "MOTOR_*": {class: motor}
  "+12V": {current_a: 3}      # 1.37 mm on an outer layer, 0.035 mm copper, 10 C rise (IPC-2221)
  "SENSE_A": {width_mm: 0.2}

diff_pairs:
  - {p: USB_D+, n: USB_D-, width_mm: 0.2, gap_mm: 0.15}
```

**Reuse from the existing schema:** `fab`, `nets`, `diff_pairs`, `length_groups`, `keepaway`, and the keys `width_mm`,
`current_a`, `voltage_v`, `z0_ohm`, `zdiff_ohm`, `gap_mm`. **Add:** `version`, `classes`, `class`, `clearance_mm`,
`via_mm`, `width_mm` on a pair, and `extends`.

Change these points of the existing code before the GPU path uses it:

- `load_intent` does not check the file (`derive_rules.py:236-239`). A wrong key has no effect and no message. Add a JSON
  schema. `guides.py` already does this for guides.
- `derive` keeps a wider KiCad class even when you give `width_mm` (`derive_rules.py:172-175`). In version 2, `width_mm` wins.
- `derive` sizes a current for outer layers only (`derive_rules.py:156`). An inner layer needs about 2.6 times the width. Size
  for the layers that the net can use, or keep the net on outer layers.
- A current with no known copper thickness gives only a flag (`derive_rules.py:152-153`). Make it an error.

**A width does not make a net safe for its current.** Necks at pads and vias also limit the current, and a pour can
carry most of it. The report must say this for each net with `current_a`.

### Precedence

Highest first:

1. **Limits of the fab and the board minimum.** They are floors. A lower value in the file is an error.
2. **The rules file.** An exact net name wins over a pattern. A pattern wins over a class. Two patterns that give one
   net different values are an error.
3. **KiCad net classes.**
4. **Our own choices,** such as the supply name width. Any width from the file switches this off for that net.

**Clearance is different.** The largest value always wins, from all sources. If KiCad asks for more than the file, keep
the KiCad value and print a message. The file cannot relax a clearance in the first versions.

**Custom rules in `.kicad_dru` still judge the result.** If the project has a `track_width` or via rule, the router
cannot test it against the file. Print a warning with the rule name. KiCad DRC then decides.

### Messages

Check the whole file before placement or routing starts, and list all problems together. Proposed texts:

```text
rules.yaml: nets."+12V".widht_mm: unknown key. Did you mean width_mm?
rules.yaml: nets."MOTR_*": matches no net on this board.
rules.yaml: nets."+12V".current_a: the copper thickness is unknown. Set fab.outer_copper_mm.
rules.yaml: classes.motor.width_mm: 0.1 mm is below the my-fab minimum of 0.15 mm.
rules.yaml: net "+12V": 1.37 mm replaces 0.5 mm from the KiCad net class "Power".
rules.yaml: net "HV": KiCad net class "Mains" asks for 2.5 mm clearance. The file asks for 0.6 mm. Kept 2.5 mm.
rules.yaml: keepaway: not supported by the GPU router yet. Remove it to continue.
```

The first four and the last one stop the run. The other two are notices. Never ignore a key silently. Put the source of
each value, and a hash of the file, in `rule_audit`.

### How the rules reach the router and KiCad

1. **Read the KiCad rules first,** as now. Apply the file on top in `board.load` (`board.py:507`), as values for each
   net. Do not write a KiCad project and read it back. The reader takes the largest class and cannot see a value that
   equals `Default`.
2. **Give the clearances to the placer** (`place/run.py:599-625`). Otherwise it can put pads closer than the file
   allows. Follow renamed frame nets, as `translate_constraints` does (`place/run.py:412-426`).
3. **Write the rules into the output copy only.** Never change the input project.
   - In `.kicad_pro`: a class `copperway_*` for each set of values, with the highest priority. `writeback.py:27-46` and
     `98-106` do this now. Add the custom fab limits to the board minimums.
   - In `.kicad_dru`: for each width, a rule with `min` set to the neck width and `opt` set to the requested width. A
     full-width `min` would report each planned neck at a pad. Put our rules in a marked block.
4. **Check the input board with the same rules.** The router compares the result with a DRC of the input
   (`route.py:2203-2207`). With stricter rules only on the output, old problems would count as routing errors. Copy the
   input to a temporary folder and add the rules there.
5. **Report the widths that KiCad does not check.** Extend `below_class_width` to each width from the file. A run is not
   complete if a net with `current_a` is narrow away from its pads.

Test these KiCad behaviors before step 3. We did not test them:

- An extra class on a net can change a user rule such as `A.NetClass == 'HV'`. If it does, write only net name rules.
- A later custom rule wins in KiCad. So our block must not contain a clearance that is smaller than a user rule.

The user must also know where the rules are. If they copy only the `.kicad_pcb` file back into their project, KiCad uses
the old rules. Print this next to the result.

### Stages

| Stage | Content | Accept when |
|---|---|---|
| 1. Smallest useful step | `version` and `nets.<pattern>.width_mm`. Strict checks, precedence over net classes, class and width rule in the output, `rule_audit` and the width report | A file width changes the copper. A wrong key or an unmatched net stops the run. The input files do not change. The result opens in KiCad with the same rules |
| 2. Current | `current_a`, `fab.outer_copper_mm`, `inner_copper_mm`, `temp_rise_c` | The width matches `ipc2221.py` for outer and inner layers. Missing copper data is an error |
| 3. Clearance | `clearance_mm`, `voltage_v`, the placer, the input check with the same rules | KiCad DRC gives the same answer as the router on a board with two clearances |
| 4. Classes, vias, pairs | `classes`, `via_mm`, `diff_pairs` with width and gap | The same reports as for KiCad net classes |
| 5. Custom fab | `fab.extends` and limits. Replace the direct lookups in the `FABS` table | The fab check and the router use the same numbers and the same hash |
| 6. Later, if users ask | Impedance (with new formulas, see [the interface](#replacement-of-impedancepy-interface)), length groups, keeping two nets apart | Each needs router work, not only a file key |

Stage 1 needs no change in the search, because the router has a width for each net (`rules.net_width`). One effect needs
a message: a narrow width for one net lowers the normal width of the whole board (`board.py:621-622`). Other nets then
get their usual width only where it fits. Our estimate is 150 to 250 lines with tests.

The GPU router refuses an old file without `version` and lists the keys that need a change. While the legacy router
exists, such a file still works with `--router portfolio`.

## Decisions for the owner

1. Is "complete nets only" useful enough as the first slice of keeping tracks? We recommend yes.
2. Do we want a rules file when KiCad can hold most of these values? We recommend yes for current, voltage and custom
   fabs. Stage 1 proves the path at a low cost.
3. Is the licence change urgent enough to remove the legacy router before the GPU router keeps tracks? We recommend to
   build slice 1 first. It is one bounded piece of work, and `impedance.py` and the demo boards need time anyway.
4. Must `via_necks` survive? Only the dual_smd example uses it. We recommend no.
