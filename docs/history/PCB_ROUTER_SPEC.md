# pcbroute — Build Spec (v4) for a Plan-Search PCB Router for KiCad

> **Superseded in part (2026-12-05):** see [`docs/design/V5_DECISION.md`](../design/V5_DECISION.md). The product is now schematic +
> user floorplan -> placed and routed board with our own GPU router; this v4 text is kept as history.

> **For Claude Code:** Treat this file as the source of truth. Build it milestone by milestone (§12). Each milestone has
> acceptance criteria, and you must not start one until the previous milestone passes. When the spec says "verify", check it
> against the real library, repository or tool. Where the spec and reality disagree, stop and report the difference instead of
> quietly working around it. §2 records *why* each decision was made and how deeply each source was read, so that you can
> challenge a decision with evidence.

---

## 1. Goal

Take a placed KiCad board and produce routed candidates that are **fully connected, pass KiCad DRC, and meet the electrical
constraints** (current, impedance, differential pairs, length matching, keep-aways). Do this faster and more reliably than
Freerouting by:
1. **searching over routing *plans*** (net order, topology, corridors, layers, via regions) using GPU/CPU parallelism and
   differentiable optimisation;
2. **executing** each plan with KiCad's own push-and-shove router (PNS), which works without a grid and respects KiCad's design rules;
3. **repairing and revising** failed plans in a loop, run by scripted rules and optionally by Claude acting as the planner;
4. **evaluating many plans in parallel**, keeping the best candidates and verifying each with KiCad DRC.

### Operating model: hands-off (user requirement)
- **One command does everything:** `pcbroute auto board.kicad_pcb`. It infers constraints, plans, routes, revises,
  escalates to the agent planner when needed, verifies, and writes the best candidates and a report. **No human input is needed
  during a run.**
- The human's role is optional and happens **before** a run: approve or edit the inferred `constraints.yaml`, or give planning hints
  in plain English to the planning agent. After a run they review the report. They never route.
- The agent (Claude Code headless) is called **by the tool** as the planner/reviser whenever scripted revision stalls (§8). It is
  not driven by the human.
- The original board file is never modified. All output goes to `out/`.

### Non-goals (v1)
- Placement. A routability-driven placement pre-pass is left for a later milestone (M9).
- A full-wave field solver. v1 uses rule-based signal-integrity checks, plus an optional openEMS stage.
- Sign-off-quality layouts with no human review. Hand-routed critical nets can be locked, and the tool routes around them.

---

## 2. Evidence base (researched Nov 2026; full texts read unless marked)

### 2.1 What actually works on real boards: PCB-specific benchmarks
All three papers below use **PCBWorld-Bench**: real open-source boards (from PCBench) converted to KiCad 9, with their traces
removed and their placement and design rules kept. The main metric is **Clean Pass (CP)**: fully connected with zero DRC violations (DRVs).
Split sizes: D3-A has 100 small boards (2–13 nets), D3-B has 287 medium boards (5–42 nets), and D3-C has 292 large boards (6–451 nets, 2–8 layers).

| Source (depth read) | Key numbers | Takeaway for pcbroute |
|---|---|---|
| **PCBWorld** (arXiv 2607.05915v4, read through the appendices; a few appendices were inaccessible) | Best-of-5 CP on D2 / D3-A / D3-B: **Freerouting 1.00 / 0.80 / 0.78**; **KiCadRoutingTools (grid A\*) 1.00 / 0.74 / 0.20**; **OrthoRoute (GPU lattice PathFinder) 0.01 / 0.02 / 0.00**; PPO policy 1.00 / 0.86 / 0.45. OrthoRoute's grid pitch is fixed at 0.4 mm, and a single global pitch "can't express per-net clearances". Freerouting 2.1.0 was run with `-mp 10` and a 4 GiB heap. KRT used a 0.1 mm grid, heuristic weight 1.9 and via cost 50. The environment wraps a **patched KiCad 9.0.8 PNS router + DRC through pybind11** with 58 step-level APIs and a 38-check DRC error set. | **Grid-based routers collapse on medium and large real boards. Gridless push-and-shove routers (Freerouting, KiCad PNS) do not.** Use KiCad PNS as the executor. Adopt PCBWorld's metrics and potential function. |
| **CADET** (arXiv 2611.16913, full text) | D3-B test (141 boards), single attempt (@1): Freerouting 65.6%, KRT 27.7%, CADET 67.2%; **CADET best-of-3 79.8%**. D3-A: Freerouting 82.1%, CADET 89.5%, best-of-3 96.3%. Vias per board on D3-B: Freerouting 4.1, CADET 10.4. Training: a 6.79M-parameter Transformer; behaviour cloning took about 97 h per seed on 4 RTX PRO 6000 GPUs, and RL about 85 h on an L40. Demonstrations come from best-first search over engine actions. | **Best-of-k selection gives a large quality gain**, and that is exactly what parallel compute buys. Training a learned policy is far beyond a laptop. Reuse released checkpoints only if they exist (verify) and their licence allows it. |
| **PCBRouteAgent** (arXiv 2611.08175v2, read through the results; appendices with schemas inaccessible) | D3-A: Freerouting 0.750, KRT 0.740, **PCBRouteAgent 0.949**. D3-C (10 boards): Freerouting 0.300, KRT 0.000, PCBRouteAgent 0.400, with DRVs per board falling from 32.0 to 6.3. **The same pipeline without LLM revisions:** D2 0.961, D3-A **0.535**, D3-B 0.000, D3-C 0.000. LLM cost across all 247 boards with Claude Haiku: $4.77. | **Plan revision after failure is the biggest single lever** (0.535 → 0.949 on D3-A). The pipeline is MST topology → shortest-first order → bounding-box corridors with a 1.5 mm margin → PNS execution through waypoints → bounded recovery → structured failure feedback → guide patch. pcbroute copies this structure and adds compute-heavy plan search. |

*Note:* Freerouting's numbers differ between papers (D3-A 0.80 / 0.821 / 0.750) because the protocols differ (best-of-5 averaged over 4 seeds, single attempt, or a different subset). **Always compare against our own Freerouting runs under one protocol.**

### 2.2 GPU and parallel routing algorithms (VLSI and FPGA)
| Source (depth read) | Details that matter | Applicability at PCB scale |
|---|---|---|
| **DGR** (DAC'24 PDF, full) | Global routing as a differentiable choice over a "DAG forest" of candidate Steiner trees and L-shaped paths. **Gumbel-Softmax** over the logits. Expected wirelength, vias and edge demand. Overflow uses a **sigmoid** activation, which beat the alternatives in their sweep. Loss = 500·overflow + 4·via + 0.5·WL. **Adam, lr 0.3, 1,000 iterations, temperature ×0.9 every 100.** The best results needed a 100-run hyperparameter search. **Runtime is slightly *slower* than CUGR2 below about 1M nets** and faster above. Works in 2D only; layers are assigned afterwards by dynamic programming. No code released. | PCBs have hundreds to a few thousand connections, so **don't expect a GPU speed advantage; the value is optimising every net at once for quality.** It is cheap enough to run on the CPU or the Arc. Run many optimisations with different seeds in parallel. |
| **DiffRouter** (arXiv 2610.33510, full) | Per-net edge-flow variables inside the pin bounding box expanded by τ. Augmented Lagrangian with wirelength, ReLU overflow, flow conservation and a **connectivity penalty using the algebraic connectivity of the net's Laplacian** (approximated with Lanczos on the GPU). Legalisation: connected components → shortest paths between them → MST → remove branches with no pins. Detailed routing applies **cost penalties proportional to distance outside the global region** (soft corridors). Reported 5.5× faster than RWRoute and 1.18× faster than Potter. Post-processing takes 42% of runtime on large designs. | **Soft corridors** (a distance penalty, not a hard wall) carry over to PCBs. Flow variables are an alternative to candidate enumeration; evaluate later. |
| **InstantGR** (TCAD Jan 2026, full) | Batches nets by **exact segment overlap using bitset interval checks**, not bounding boxes. Node-level parallelism in DAG dynamic programming is 10.7× faster than one thread per net. One layer change per edge, with candidate points spaced max(k/20, 1). On an A800 it is 2.16× faster than the ISPD'24 winner. The authors note GPU launch and transfer overhead can dominate on small designs. | Use bitset batching on the CPU. At PCB scale, **GPU kernels must earn their place by benchmark.** |
| **GAMER** (TCAD 2023; **abstract only, full text paywalled**) | Maze search as alternating horizontal and vertical sweeps, solved as prefix-sum and prefix-min problems. 16× speed-up in CUGR's coarse maze stage. | The sweep formula in §6.4 is **derived by us** from that description and has not been checked against their paper. Test it against Dijkstra. |
| **MultiQueue parallel search** (FPT 2024, full) | Relaxed concurrent priority queue with 4 queues per thread; deterministic tie-breaks. Gains at 12 threads compared with serial VTR: Dijkstra 18.7× and A* 13.2× on Titan, but the production-style *directed* search (A*-like) gains only **1.98×** and levels off after about 6 threads. | Parallelising inside a single search gains about 2× on a CPU. **It is low priority**; parallelism across plans and nets pays far more. |
| **PathFinder route-tree fix** (FCCM 2025; **poster only**, paper not accessible) | Route each net with **several sink orders and keep the tree using the fewest nodes**: −6.4% wirelength and −3.6% routed connections. | Cheap and fully parallel. Apply it when the grid/A* fallback router builds multi-pin trees. |
| **OrthoRoute build log** (full) | PathFinder with present-cost factor 1.15^iteration (capped at 8) and a hotset of 100 nets. A history-decay bug made congestion triple each iteration. **The 8,192-net backplane took 41 h on an 80 GB A100 and peaked at 33.5 GB of VRAM.** | A fine-lattice GPU PathFinder is memory-heavy and still slow. **It is not feasible on a laptop Arc GPU**, which confirms the change of design. |

### 2.3 Platform facts that constrain the build
- **PCBWorld engine:** a patched KiCad 9.0.8 with a pybind11 RLRouter on top of PNS::ROUTER. It runs as a server over a unix socket, on **Linux x86_64 (primary) and macOS. Windows is not mentioned.** The environment code is under the *PCBWorld License 1.0-NC* (research and education only). **The engine is GPLv3** and lives in a separate submodule.
  The datasets are rebuilt from the PCBench repository using scripts.
- **The user is on Windows with an Intel Arc GPU**, so the engine must run under **WSL2 Ubuntu**. PyTorch documents XPU support on WSL2 Ubuntu 24.04/26.04 for recent Core Ultra Arc chips; verify this for the user's exact model.
- **KiCad file formats are not backward-compatible.** Boards saved by KiCad 10 may not load in a KiCad 9.0.8 engine. **This is the top risk (§13).**
- KiCad IPC API: needs a running GUI in KiCad 9/10. Headless `kicad-cli api-server` arrives in KiCad 11, and SWIG is to be removed in 11.
  `kicad-cli pcb drc --format json` is the independent DRC check.
- numba-dpex was archived in July 2026, so do not use it. CuPy is NVIDIA/AMD only. **PyTorch XPU is the GPU stack for the Arc.**

---

## 3. Architecture

```
                ┌──────────────────────────────────────────────────────────────┐
 .kicad_pcb ──▶ │ io/ + constraints/   lossless parse, RouteSpec per net (§5)   │
 constraints ─▶ └───────────────┬──────────────────────────────────────────────┘
                                ▼
                ┌──────────────────────────────────────────────────────────────┐
                │ planner/  (PyTorch: XPU on Arc, CPU fallback)                 │
                │  • topology candidates (MST/Steiner variants, sink orders)    │
                │  • differentiable global selection (DGR-style, §6.2)          │
                │  • soft corridors + layer/via-region hints (§6.3)             │
                │  • net order proposals                                       │
                │  ⇒ emits K diverse Plans (guides.yaml schema)                 │
                └───────────────┬──────────────────────────────────────────────┘
       guides.yaml (agent/human)│ overrides
                                ▼
                ┌──────────────────────────────────────────────────────────────┐
                │ executor/  N parallel worker processes, each owning one       │
                │  KiCad PNS engine instance (PCBWorld engine, WSL2/Linux)      │
                │  • waypoint compiler: corridor → waypoints (§6.4 grid A*)     │
                │  • PNS execute: walkaround → push-and-shove → mark-obstacles  │
                │  • bounded local recovery (§6.5)                              │
                │  • engine DRC after each net                                  │
                └───────────────┬──────────────────────────────────────────────┘
                                ▼
                ┌──────────────────────────────────────────────────────────────┐
                │ revise/   scripted rules → guide patches (§6.6)               │
                │           optional Claude planner via failures.json (§8)      │
                └───────────────┬──────────────────────────────────────────────┘
                                ▼
                ┌──────────────────────────────────────────────────────────────┐
                │ select/ + verify/  potential Φ ranking, best-of-k, Pareto;    │
                │  kicad-cli DRC, SI rule checks, length/skew, report           │
                └──────────────────────────────────────────────────────────────┘
```

**Where the compute goes (in priority order, based on §2):**
1. **Plan-level parallelism (biggest gain):** evaluate K plans × seeds in N engine processes, then keep the best-of-k.
   CADET's single-attempt to best-of-3 jump (67.2% → 79.8%) shows the scale of this gain.
2. **The revision loop:** each failed plan feeds targeted patches into the next round of plans.
3. **Differentiable planning on the GPU:** optimises every net's corridor at once and produces diverse plans cheaply.
4. **GPU grid kernels** (EDT, congestion maps, sweep search) used for waypoint generation: modest gains, kept only where benchmarks show a win.

---

## 4. Platform and dependencies

- **Host OS:** Windows 11 with **WSL2 Ubuntu 24.04** for the engine and workers. Assume the user runs Claude Code inside WSL2.
- **Executor engine:** the PCBWorld engine submodule (GPLv3; patched KiCad 9.0.8 + pybind11 RLRouter). Use the *engine only*. Write pcbroute's own thin client
  against the engine server rather than importing PCBWorld's NC-licensed environment code. If the NC code is ever used, note the
  licence in the README. Because the engine is GPLv3, **pcbroute must be GPLv3 if it is distributed.**
- **GPU:** PyTorch with the XPU build (`pip install torch --index-url https://download.pytorch.org/whl/xpu`). The device order is
  `xpu` → `cuda` → `mps` → `cpu`. Every GPU routine has a CPU reference, and tests compare the two.
- **File I/O:** askiff (Python, KiCad 8–10, lossless), with kiutils-rs as a fallback. Verify a lossless round-trip in M0.
- **Independent DRC:** `kicad-cli pcb drc --format json --severity-all` from the user's own KiCad install (10.x).
- **Benchmark:** PCBWorld-Bench D3-A/B/C, rebuilt from PCBench with their scripts. Also run Freerouting 2.x locally under the same protocol.

---

## 5. Constraints → RouteSpec

Unchanged in intent from v3, but now targeting **KiCad's own rule system**, because PNS enforces netclass and custom-rule clearances and widths
itself (**verify** which `.kicad_dru` constraints PNS honours during routing and which are only checked by DRC afterwards):

1. Parse `.kicad_pro` netclasses and `.kicad_dru` custom rules.
2. Read user intent from `constraints.yaml` (current, Z0, diff pairs, length groups, keep-away, fab profile).
   **If the file is missing, infer it automatically** (`pcbroute infer-constraints`). Use existing netclasses and KiCad diff-pair naming
   (`*_P/_N`, `*+/-`). Use net-name heuristics: power (`VBUS`, `+5V`, `VCC*`, `*_PWR`) gets a wider default width; `USB_D*` becomes a 90 Ω pair;
   `SW*`/`*_SW` nodes are aggressors; `AUDIO*`/`*_IN` are sensitive. Use pad and footprint hints (connector current ratings where the footprint
   metadata has them). Write `constraints.inferred.yaml` with a confidence score per rule. **Low-confidence electrical values, such as current,
   are flagged in the report and never invented silently.** Without a user value, current-driven width falls back to the netclass width.
3. **Derive** values, as pure functions with unit tests:
   - Width from current: IPC-2221 `I = k·ΔT^0.44·A^0.725` (A in mil², k = 0.048 external / 0.024 internal), then `width = A / copper_thickness`.
     This is a conservative baseline, with a hook for user-supplied IPC-2152 data.
   - Width from impedance: microstrip by IPC-2141 `Z0 = 87/√(εr+1.41)·ln(5.98h/(0.8w+t))`. Use Wadell/Hammerstad forms for stripline and differential pairs.
     Cross-check against KiCad's PCB Calculator in the tests. Flag any result outside each formula's valid w/h range.
   - Voltage clearance: taken from a user-supplied table (IPC-2221B Table 6-1). **Never hard-code values from memory.**
   - Crosstalk: a 3W heuristic or `min_spacing_mm`, applied as a keep-away rule.
4. **Write the derived rules back as KiCad netclasses and `.kicad_dru` rules** on a working copy of the board, so PNS and DRC enforce them natively.
   Constraints KiCad cannot express (for example, a reference-plane requirement) become planner costs plus post-route checks.
5. Output `constraints_report.json` listing each rule, its source and its final value.

---

## 6. Algorithms

### 6.1 Connection model
- Group each net's pads into **connectivity clusters** (pads already joined by copper or zones count as one cluster).
- Base topology: an MST over clusters, weighted by the minimum pad-to-pad distance plus a penalty when the pads are on incompatible layers (as in PCBRouteAgent).
- **Topology candidates** for each net: the MST, 1–3 rectilinear Steiner variants, and a few alternative **sink orders** (per the FCCM'25 finding: keep the tree that uses fewest resources).

### 6.2 Differentiable global plan (planner, GPU or CPU)
- Coarse grid of **gcells** sized from the board's typical clearance plus width (default 1.0 mm), across the copper layers. Each gcell edge's capacity is the number of
  default-class tracks that fit, minus blockages from pads, keep-outs and locked copper. Compute it from a fine-grid distance transform.
- For each 2-pin connection, the candidate paths are L-shapes (both orientations) and Z-shapes (2–4 offsets). Each gets a layer-pair assignment from the allowed layers.
- Parameterise each net's tree choice and each connection's path choice with **Gumbel-Softmax** over learnable logits (DGR).
- Loss: `w_o·Σ_e σ(k·(demand_e − cap_e)) + w_v·E[vias] + w_l·E[WL] + w_si·E[SI penalty]`.
  The sigmoid overflow follows DGR. The SI penalty covers crossing a split reference plane, running in parallel with an aggressor net, and a high-speed net placed on a non-preferred layer.
  **Starting values from DGR:** weights 500 / 4 / 0.5, Adam lr 0.3, 1,000 iterations, temperature ×0.9 every 100 iterations. **Retune them for PCBs** in M4, and log the tuned values.
- Extract a solution: take the highest-probability tree, then sample paths with top-p. **Different seeds and samples give diverse plans**, which feeds the best-of-k search in §7.
- The CPU and GPU runs must agree within tolerance for the same seed (test in M4).

### 6.3 Soft corridors and plans
- A **Plan** contains, for each connection: the topology edge, the ordered corridor polygons per layer (gcell path, widened), the via regions,
  and a priority or order rank.
- **Corridors are soft** (DiffRouter style). During waypoint compilation, cells outside the corridor cost extra in proportion to their distance from it.
  They are not forbidden.
- Net order: the default is shortest estimated tree first (PCBRouteAgent). Alternatives are constrained nets first, inside-out, and congestion-ranked from the
  planner's demand map. Order is one of the plan's dimensions.
- Plans are serialised in the **same schema as `guides.yaml`** (§8), so an agent, a human and the planner are interchangeable.

### 6.4 Waypoint compilation (fine grid, per connection)
- A fine grid (default 0.1 mm, matching KRT) holds per-layer obstacle distance fields. Compute an exact separable EDT with PyTorch tensor ops, using SciPy as the CPU reference.
  A cell is legal for net n when `dist ≥ clearance_n + width_n/2`. This handles **per-net clearance**, the thing OrthoRoute's single pitch could not.
- Search: 8-neighbour A* with via moves. Costs: orthogonal 1000, diagonal 1414, via `via_cost·1000` (KRT scale). Add the soft-corridor
  penalty and the history/congestion cost from earlier failures. The heuristic is octile distance plus a lower bound on via cost.
- **GPU option (sweep):** on a layer with a preferred direction, relax the costs along each row with a prefix-min.
  With prefix sums `S[j] = Σ_{i<j} w_i`, the update `d'[j] = S[j] + min_{k≤j}(d[k] − S[k])` is one `torch.cummin`, run in both directions,
  then the same on columns, plus the via relaxation between layers. Repeat until nothing improves. *This formula is derived by us, so test that it matches Dijkstra exactly.*
- Simplify the path to its turning points to get **waypoints for PNS**. Keep only the turns PNS needs, because its walkaround and shove make the final geometry.

### 6.5 Execution and bounded recovery (executor, per worker process)
For each connection in plan order:
1. `net_select` → `start_route` at the source anchor, then `make_line` to each waypoint in turn, in **walkaround** mode. On a layer change, call `make_via` at a
   candidate point in the via region. Finally, `finish` or route to the target anchor.
2. **Success means the source and target clusters are electrically connected** (check engine connectivity, as PCBRouteAgent does), and the engine
   DRC shows no new violations for this net.
3. Recovery uses PCBRouteAgent's bounds as defaults:
   - two stage backtracks;
   - one same-layer grid A* detour (§6.4) executed through PNS;
   - retry in **push-and-shove** mode;
   - two alternative source or target anchors;
   - at most one rip-up per obstructing net, with the ripped net re-queued.
4. If recovery fails, emit a structured **failure packet** (§8) and move on.

Board-level budget defaults: 12 replans, at most 4 per connection, and 5 batch-replanning rounds.

### 6.6 Scripted revision (no LLM required)
Map failure packets to guide patches with a rule table:
- `blocked_by_net X` → raise X's order rank above this net, or give the two nets different corridors.
- `no_room_on_layer` → move to another allowed layer and add a via region.
- `via_region_full` → widen or shift the via region.
- `corridor_too_narrow` → widen the corridor by one gcell.
- `pin_escape_failed` → try another anchor or pad side, and flag a possible placement problem.

Also feed failures back into the planner as **history costs** on the gcells involved (PathFinder-style present cost 1.15^iteration capped at 8, with **no history decay**,
which was OrthoRoute's bug). Re-optimise only the affected nets.

### 6.7 Post-processing
- Length and skew tuning: measure each length group and add meanders in free space with PNS's tuning functions, if the binding exposes them (**verify**). Otherwise
  generate trombone geometry and check it with DRC.
- Differential pairs: if the engine exposes PNS's diff-pair router, route the pair as a unit. Otherwise route a centreline in the planner and create both tracks.
  **Both PCBRouteAgent and CADET ignore diff pairs, so this is new work.** Gate it on the M7 tests.
- Cleanup: remove redundant vias and stubs, re-run DRC, and repeat until no change.

---

## 7. Parallelism and search

| Level | Mechanism | Hardware | Evidence |
|---|---|---|---|
| **P1 Plan portfolio** | N worker processes, each with its own engine instance (PCBWorld allows one engine per env). Each evaluates (plan, seed) jobs from a queue. | CPU cores in WSL2 | CADET: 67.2% → 79.8% CP going from best-of-1 to best-of-3 |
| **P2 Planner restarts** | M differentiable optimisations with different seeds, temperatures and weights, run batched as one tensor job | Arc (XPU) or CPU | Plan diversity; DGR needed a 100-run search for its best results |
| **P3 Sink-order trees** | Several sink orders per multi-pin net, keeping the smallest tree | CPU or GPU batch | FCCM'25 poster: −6.4% wirelength |
| **P4 Grid kernels** | EDT, congestion maps, sweep search | Arc (XPU) | Kept only where benchmarks show a win (InstantGR: GPU overhead dominates small designs) |
| **P5 Intra-search** | MultiQueue A* | CPU | About 2× at best for directed search, so lowest priority |

- **Scheduler:** a simple job queue. Size N to the core count minus one. On an integrated Arc, one planner process owns the GPU and the workers stay on the CPU.
- **Selection:** rank candidates by **PCBWorld's potential Φ = −(f_drv + λ_w·ℓ + λ_v·n_via)**, where `f_drv = 3·ln(1 + x/2) + Σ_i ln(1 + x_i/2)`,
  x is the number of nets with violations and x_i is the violation count on net i. Defaults are λ_w = 0.002 and λ_v = 0.1. Add constraint-margin penalties on top. Keep a Pareto set over (CP, DRV, vias, wirelength, constraint margin).
- **Anytime behaviour:** `--budget 10m` returns the best candidate found so far. Each round's plans are seeded from the best previous plans plus patches (an evolutionary loop).
- **Determinism:** the same seed and worker count give the same result. Commit job results in job-ID order.

---

## 8. Agent-in-the-loop interface (Claude as the planner, invoked automatically)

PCBRouteAgent's LLM revisions raised D3-A CP from 0.535 to 0.949, so a first-class agent interface is a core feature, not an extra.

**Autonomous escalation (default in `pcbroute auto`):**
1. Run rounds of scripted revision (§6.6) until CP is reached or the best potential Φ has not improved for 2 rounds.
2. If still failing, the tool itself calls the planner agent **headless** with `claude -p` (Claude Code non-interactive mode; **verify** the
   current flags for JSON output and tool restrictions). It passes `failures.json`, the renders, the current guides and the JSON schema,
   and asks for a guide patch in return. It never asks the agent to edit board files directly.
3. Validate the patch against the schema, apply it, and run the portfolio again. Repeat up to `--agent-rounds` (default 5) or
   `--agent-budget` (a token or cost cap; default small, and reported).
4. Stop at the first DRC-clean candidate that meets all constraints, or when the budgets run out. Output the best candidate found.
- The agent is optional: `--no-agent` runs scripted rules only. If the agent fails or is unavailable, the run continues and never blocks.
- **Optional pre-run planning chat:** `pcbroute plan board.kicad_pcb` opens a short agent session. The user can state intent in plain
  English (for example, "keep the audio section on the bottom layer, route USB first") and the agent turns it into `guides.yaml` and
  `constraints.yaml`. After that, `auto` runs unattended.

**Interface details:**
- **`guides.yaml`** (same schema the planner emits), per net or connection:
  `order`, `topology` (pairs of clusters), `corridors` (polygons per layer, in order), `via_regions`, `anchors`, `mode_pref` (walkaround or shove),
  `lock_on_success`, and `weights` overrides. All fields are optional, and any field given overrides the planner.
- **`failures.json`**, one packet per unresolved connection: endpoints, attempted operations, last position reached, blocking
  nets and obstacles (with coordinates), the corridor and via regions used, deviation from the guide, engine DRC items, and a suggested patch category.
- **Renders:** a PNG per layer plus a connectivity image highlighting the failures (PCBRouteAgent's planner used four images: layout, front copper, back copper, outstanding connections).
- **Accepted routes stay locked** between iterations.
- **Patches are validated** against the schema before merging. An invalid patch is returned with its errors.
- Ship a **Claude Code skill** (`.claude/skills/pcbroute-plan/SKILL.md`) containing the planner's instructions (schema, patch rules, examples).
  The headless escalation and the optional `pcbroute plan` session both use it.

---

## 9. Verification

1. **Engine DRC** after every net (fast, inside the worker).
2. **`kicad-cli pcb drc`** on every saved candidate, using the user's KiCad 10. A candidate passes only if both are clean. If they disagree, log it as a bug.
3. **SI rule checks:** impedance per segment from the stackup, reference-plane continuity under impedance-controlled nets, parallel run length between aggressor and victim,
   via stubs, diff-pair coupling and uncoupled length, length and skew.
4. **Optional openEMS** stage (gerber2ems / kicad-si-simulation-wrapper) for critical nets on the final candidate.
5. **Benchmark harness:** run PCBWorld-Bench D3-A, D3-B and D3-C, plus local Freerouting under **one protocol**, reporting both @1 and best-of-k.
   Metrics: CP, Φ gain, routability, DRV, wirelength, vias and wall time.

---

## 10. CLI

```
pcbroute auto    board.kicad_pcb [--budget 30m] [--no-agent] [--agent-rounds 5] -o out/   # THE default: fully unattended
pcbroute plan    board.kicad_pcb                 # optional pre-run planning chat → guides.yaml / constraints.yaml
pcbroute infer-constraints board.kicad_pcb       # writes constraints.inferred.yaml with confidence scores
pcbroute check-env                 # WSL2, engine server, torch device (xpu?), kicad-cli version, askiff round-trip
pcbroute constraints board.kicad_pcb -c constraints.yaml
pcbroute route   board.kicad_pcb -c constraints.yaml [--guides guides.yaml] [--budget 10m] [--workers N] [--seed S] -o out/
pcbroute revise  out/ --guides patch.yaml        # apply a patch and re-run only the affected nets
pcbroute verify  out/best/board.kicad_pcb
pcbroute bench   --split D3-A [--compare freerouting] [--k 1,3,5]
pcbroute report  out/
```
Every command supports `--json` for agent use.

---

## 11. Repository layout

```
pcbroute/
  pyproject.toml            # GPLv3 (engine dependency)
  third_party/pcbworld-engine/   # git submodule, engine only (GPLv3)
  pcbroute/
    io/            kicad_pcb.py kicad_pro.py kicad_dru.py
    constraints/   engine.py ipc2221.py impedance.py writeback.py
    planner/       clusters.py candidates.py gcell.py diffplan.py corridors.py order.py
    grid/          edt.py waypoint_astar.py sweep_torch.py
    executor/      engine_client.py worker.py recovery.py connectivity.py
    revise/        rules.py history.py patch.py
    select/        potential.py pareto.py
    verify/        drc_kicad.py si_rules.py openems.py
    agent/         schema_guides.json schema_failures.json render.py
    bench/         pcbworld_bench.py freerouting_runner.py
    cli.py
  .claude/skills/pcbroute-plan/SKILL.md
  tests/
```

---

## 12. Milestones and acceptance criteria

**M0 — Platform proof (do first; it de-risks everything)**
- Build the PCBWorld engine in WSL2 Ubuntu. Run one route action headless and read back the DRC result.
- **Test the KiCad-version gap:** create a board in the user's KiCad 10, then try loading it in the 9.0.8 engine. Report the outcome
  and pick one of the options in §13 (R1) before going further.
- `torch.xpu.is_available()` must be True inside WSL2, with a matrix multiply checked against NumPy. If it is False, record why and continue on the CPU.
- askiff lossless round-trip of the fixtures, and `kicad-cli pcb drc` JSON parsing.
- ✅ All of the above are reported in `check-env --json`.

**M1 — Constraints:** parsers, derived rules, writeback to netclasses and `.kicad_dru`. ✅ Unit tests pass. PNS honours the written rules on a fixture (verify by routing with too-narrow clearance and confirming that PNS refuses).

**M2 — Baseline executor:** MST topology, shortest-first order, bounding-box corridors with a 1.5 mm margin, direct PNS execution, bounded recovery, failure packets.
✅ D2 CP ≥ 0.95 and D3-A CP ≥ 0.50 (PCBRouteAgent's no-LLM result was 0.961 / 0.535). Also report D3-B.

**M3 — Portfolio and selection:** N workers, plan and seed jobs, the Φ ranking, best-of-k.
✅ D3-A best-of-5 CP above the M2 single-attempt result. Report the CP-vs-k curve and the CP-vs-workers wall-time curve.

**M4 — Differentiable planner:** §6.2–6.3 on XPU and CPU, with diverse plans feeding M3.
✅ Beats the M2 plans on D3-A/B CP at equal wall time. CPU and XPU agree within tolerance. The tuned hyperparameters are logged.

**M5 — Scripted revision and history costs:** §6.6.
✅ D3-B CP ≥ local Freerouting under the same protocol.

**M6 — Autonomous agent loop:** `guides.yaml`, `failures.json`, renders, headless `claude -p` escalation, budgets, and the `pcbroute auto` command.
✅ On D3-B and a D3-C subset, `pcbroute auto` runs **with zero human interaction** from start to finish, and CP improves over M5. Report the tokens, cost and time per board.
✅ With `--no-agent` or the agent unavailable, the run still completes and reports its best candidate.

**M7 — Electrical constraints:** diff pairs, length/skew, keep-away, reference-plane checks.
✅ Fixtures with USB, SPI length groups and an audio keep-away pass the SI rules and both DRCs.

**M8 — GPU kernel benchmarks:** EDT, sweep search and congestion maps on the Arc against the CPU. Keep each one only if it wins. ✅ `bench/RESULTS.md`.

**M9 (optional):** a learned ordering or patch heuristic trained on pcbroute's own logs (the CADET RouteDemos dataset is optional, so check its licence), and a routability-driven
placement pre-pass (ideas from Cypress, ported to PyTorch XPU).

**Headline target:** best-of-k CP on D3-A and D3-B at least as good as local Freerouting, *and* D3-C CP above Freerouting, with wall time reported.

---

## 13. Risks

- **R1: KiCad 9 engine vs KiCad 10 boards (highest risk).** The options, in order of preference:
  (a) port the PCBWorld PNS and pybind11 patches to KiCad 10 source (GPLv3; scope it in M0 by measuring the size of the patch set);
  (b) keep boards in KiCad 9 format for routing, then open and save them in KiCad 10 afterwards;
  (c) if neither works, fall back to an IPC-API executor driving the KiCad 10 GUI's interactive router (slower, with one instance per GUI).
  Claude Code should report the measured options to the user before choosing.
- **R2: WSL2 + Arc XPU.** If XPU is unavailable in WSL2, run the planner on the CPU. At PCB scale, DGR-type optimisation is CPU-feasible (§2.2).
- **R3: Licensing.** The engine is GPLv3, and PCBWorld's environment code and benchmarks are NC-licensed. That is fine for personal research use. Check before any distribution.
- **R4: Benchmark validity.** Most published PCB results are 2-layer boards with up to about 100 pads. Results on large multilayer boards are thin (only 10 D3-C boards in PCBRouteAgent).
- **R5: Diff pairs and length matching** are not handled by any of the studied learning or agent systems. Expect engineering effort here.
- **R6: Vias.** CADET used about 2.5× more vias than Freerouting. Watch the via count in the Φ weighting and report it.

---

## 14. Sources (depth read)

- PCBWorld, arXiv 2607.05915v4, read through the appendices: https://arxiv.org/html/2607.05915v4 · repo https://github.com/LGAI-Research/PCBWorld
- CADET, arXiv 2611.16913, full: https://arxiv.org/html/2611.16913 · https://github.com/LGAI-Research/CADET
- PCBRouteAgent, arXiv 2611.08175v2, read through the results: https://arxiv.org/html/2611.08175 · https://github.com/chip-ai-agent/PCBRouteAgent
- DGR, DAC'24, full: https://wadmes.github.io/cv/raw/DAC24.pdf
- DiffRouter, arXiv 2610.33510, full: https://arxiv.org/html/2610.33510
- InstantGR, TCAD 2026, full: https://qqq1357962.github.io/pdf/instantgr2.0.pdf
- MultiQueue router, FPT 2024, full: https://www.eecg.utoronto.ca/~mcj/papers/2024.mqrouter.fpt.pdf
- PathFinder route-tree fix, FCCM 2025, poster only: https://infoscience.epfl.ch/handle/20.500.14299/247877
- GAMER, TCAD 2023, abstract only (paywalled): https://ieeexplore.ieee.org/document/9643563/
- OrthoRoute build log, full: http://bbenchoff.com/pages/OrthoRoute.html
- KiCadRoutingTools architecture doc: https://github.com/drandyhaas/KiCadRoutingTools/blob/main/docs/routing-architecture.md
- Cypress (GPU PCB placement), ISPD'25: https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf
- KiCad IPC API docs: https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/ · kicad-cli: https://docs.kicad.org/10.0/en/cli/cli.html
- PyTorch on Intel GPU (XPU): https://docs.pytorch.org/docs/stable/notes/get_start_xpu.html
- askiff: https://github.com/antmicro/askiff · Freerouting: https://github.com/freerouting/freerouting
