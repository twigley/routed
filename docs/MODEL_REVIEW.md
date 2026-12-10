# Model use in pcbroute: should we train our own? (2026-12-10)

Marks: **[M]** measured (here, or in the doc cited), **[C]** read from code, **[W]** web source, **[O]** opinion.

## Answer

**No, do not train a model now.** **[O]** Only one model step is on the default path (placement hints), nobody has shown that it improves a routed board, and the data to train a replacement is thin. First measure whether that step matters. If it does, add a small provider switch. If it does not, turn it off by default.

## 1. Where a model is used

| Step | When it runs | In / out | Validation and fallback |
|---|---|---|---|
| Placement hints: `place/agent.py:refine`, skill `pcbroute-place` | `place` and `auto` on a schematic. CLI: **on** by default (`--no-agent` / `--rules-only`). UI: checkbox, off **[C]** | `netlist.json` (parts, nets, board size) -> blocks, edge, not_edge, escape_room, apart, notes **[C]** | CLI `--json-schema`; `merge()` drops unknown refs and distances outside 0.5-100 mm. Without it: `function.derive` + `sheet_blocks`, escape room on every fine-pitch IC **[C]** |
| Routing planner: `agent/planner_agent.py:ask`, skill `pcbroute-plan` | Only `auto` on the **old portfolio router** (`-c`, `--guides`, kept tracks, or `--router portfolio`). The default GPU router calls no model **[C]** | failures, board JSON, PNG renders -> guides patch **[C]** | `agent/guides.py:validate`, one retry, `--agent-budget`. Without it: scripted rules (`revise/rules.py`) **[C]** |
| `pcbroute plan` (`cli.py:_cmd_plan`) | Interactive Claude session writing `guides.yaml` / `constraints.yaml`; old router only **[C]** | chat | none; hand-write the YAML **[C]** |
| `check_env.check_claude`, `ui/doctor._claude` | status line only **[C]** | | |

The repo holds no trained weights **[M]**.

**Tie to the `claude` CLI [C]:** all calls go through `claude_exe()`; the two headless ones through `run_claude()`, which depends on Claude-only flags (`--json-schema`, `--tools Read`, `--add-dir`, `--setting-sources`, `--max-budget-usd`) and fields (`structured_output`, `total_cost_usd`). Details that matter:
- Placement is hard-wired to Haiku: `--agent-model` reaches only the routing planner.
- `merge()` relies on the CLI to enforce the schema (`b["refs"]` would raise on a malformed answer). Another backend needs `jsonschema.validate` first, or "never blocks" stops being true.
- The netlist (part values, net names) leaves the machine.

## 2. Does it change results?

**Routing planner: barely.**
- M6: 5/14 boards with it, 4/14 without; large boards 0/5 both **[M, M6_REPORT]**.
- Later suite: 5 of 58 rounds beat the scripted best, by 1-2 connections **[M, GAPS 10]**.
- Local reports: 84 rounds, $0.47 total **[M]**. `PROJECT_REVIEW` and `V5_DECISION` already park it.

**Placement hints: unknown for routing.** The M9 suite has no rules-only arm **[C]**; the one related A/B (escape room) showed no routing effect **[M, GAPS 1]**.

Ablation run for this report **[M]**: current placer, saved Claude answers from M9 replayed against rules only, 4 boards x 3 seeds, **placement only, no routing**. Means:

| Board | Wirelength estimate (HPWL), rules -> Claude | Congestion peak | Practice "should" breaches |
|---|---|---|---|
| ecc83 | 308 -> 307 mm (0 %) | 0.61 -> 0.61 | 0 -> 0 |
| pic_programmer | 1928 -> 1975 mm (+2 %) | 0.47 -> 0.43 | 5 -> 5 |
| stickhub_2s | 630 -> 715 mm (**+14 % worse**) | 1.02 -> 1.34 | 0.3 -> 0 |
| dual_sch (with frame) | 1189 -> 1004 mm (**16 % better**) | 0.57 -> 0.77 | 0.3 -> 0.3 |

No part was left unplaced in either arm. So: one board better, one worse, two flat on wirelength. HPWL is not routability, and it ignores what keep-apart is for (noise, heat), which nothing here measures.

The model's answers also vary between runs on the same board **[M]** (overlap of 3 answers, 1.0 = identical): keep-apart pairs 0.08-0.26, block membership 0.60-0.75, escape room 0.67-1.0, edge parts 0.92-1.0. The keep-apart list is largely noise **[O]**.

## 3. Options

**(a) No model.** Routing planner and `plan`: yes, drop them whenever the portfolio router is retired **[O]**. Placement: probably fine, pending the routed A/B. What rules lack: grouping on single-sheet schematics, and knowing that an LED or switch must be reachable. In the hybrid flow the user already pins connectors and key parts, which covers much of this **[O]**.

**(b) Provider-neutral switch (placement only).** About 40-60 lines and one test **[O]**: a second backend beside `run_claude` that POSTs to an OpenAI-compatible `/v1/chat/completions` (stdlib `urllib`), set by two environment variables (URL, model), with `netlist.json` put in the prompt and the answer checked with `jsonschema` (already a dependency). `claude` stays the default. This covers Ollama, llama.cpp and hosted providers. Do not port the planner (needs images and file reads) or `plan` (an agent session).
- Ollama and llama.cpp both accept a JSON schema in `response_format` **[W]** ([Ollama](https://docs.ollama.com/capabilities/structured-outputs), [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)).
- Trap: Ollama defaults to a 4k context under 24 GB VRAM **[W]** ([docs](https://docs.ollama.com/context-length)), and its `/v1` endpoint cannot raise it per request ([docs](https://docs.ollama.com/api/openai-compatibility)). Our netlists are 3-24 kB **[M]**, so the larger ones would not fit with the prompt and answer **[O]**. Set `num_ctx` in a Modelfile.

**(c) Off-the-shelf local model.** Try `qwen3.5:4b` (3.3-4.0 GB) or `:9b` (6.6-7.6 GB, tight on 8 GB) **[W]** ([library](https://ollama.com/library/qwen3.5)); MLX builds exist for the MacBook. The Arc 140V is the doubtful one: llama.cpp has Lunar Lake Vulkan bug reports **[W]** ([issue](https://github.com/ggml-org/llama.cpp/issues/18946)); not tested. I expect usable blocks and edge parts, and worse keep-apart advice than Haiku **[O]**. Not tested; a recent benchmark finds even current large models weak at PCB layout geometry **[W]** ([OmniLayout](https://arxiv.org/abs/2607.03261)), which is why the model should only name groups and never give coordinates **[O]**.

**(d) Train our own.**

Data we have **[M]**: `.work/corpus` has 276 board and 859 schematic files, 122 designer boards DRC-checked; `.work/data/synthetic` has 8429 board files (no schematic meaning, as far as I know **[O]**); about 9600 benchmark result rows, from many code versions.

| Target | Labels | Beats a heuristic? **[O]** |
|---|---|---|
| Placement intent (replace the LLM) | not in the data: blocks would be guessed from designer positions or copied from a large model; keep-apart and escape room have none | **No.** ~100 boards is too few and the labels are circular. Check licences and provider terms before training on corpus files or model outputs |
| Ranking placement seeds | unrouted count from our router: free but slow (300 s a sample, so thousands take days) and noisy (e.g. 74.3 +- 4.6) **[M]** | **Maybe, the only candidate.** Start with logistic regression or boosted trees on HPWL, congestion and size, on CPU. No neural net |
| Net ordering | router logs | **No.** Negotiated rip-up already revises the order |
| Router cost hints / congestion map | router runs | **No.** The router computes congestion itself as it negotiates |
| Critic of routed boards | no good/bad labels | **No.** DRC plus `verify/practice.py` is exact and explains itself. Using the corpus to calibrate its limits, as now, is the data use that works **[C]** |

Hardware is not the obstacle: a LoRA fine-tune of a 3-4B model should fit the 8 GB 3070 **[W]** ([Unsloth](https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements)), and Runpod covers anything larger. Labels and a measurable target are the obstacle **[O]**.

## 4. Plan, smallest first **[O]**

1. **Routed A/B, no new code.** Add to `examples/bench/m9_suite.yaml` the variant `{name: rules_only, args: [--no-agent], schematic_only: true}` and run it on the 3070 machine when free. Change `dual_sch` to `-c none` in both arms, otherwise it uses the old router. Count unrouted and clean boards, more than 3 seeds if the spread overlaps.
2. **If there is no clear gain:** make rules-only the CLI default (matches the UI) and keep Claude as opt-in. Stop here.
3. **If there is a gain:** drop whichever fields do not pull weight (keep-apart first suspect), then add the provider switch and compare Haiku with one local 4B-9B model in the same suite.
4. **With the portfolio router:** retire the routing planner and `pcbroute plan`.
5. **Later, only if multi-seed runs show HPWL and congestion pick seeds badly:** try the small seed ranker. First check on existing results whether any feature predicts unrouted count at all.

Not checked: no routing was run, no local model was tried, and the replay skipped KiCad's refill check.
