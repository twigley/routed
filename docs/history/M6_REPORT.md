# M6 — Autonomous agent loop (2026-11-24)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

`pcbroute auto` runs constraints → scripted revision → headless Claude planner escalation → verify → report with
no human input. `bench --auto` drives it per board with the board's own rules (`constraints="none"`).
Test set: the boards M5's scripted revision could **not** finish (15 smallest D3-B failures, all 1 connection
short; the 5 D3-C boards the planner portfolio could not finish). 300 s budget per board, 6 workers, k = 6,
agent: Claude Haiku via `claude -p`, ≤ 3 agent rounds, ≤ $0.05 per board.

| set | with agent | without agent (`--no-agent`) | agent cost | time / board |
|---|---|---|---|---|
| D3-B M5 failures (14 run in both arms) | **5 / 14** | 4 / 14 | $0.056 total, $0.004 / board | 197 s vs 149 s |
| D3-B board with a space in its id (re-run after the fix) | 0 / 1 (budget used up before any agent round) | 0 / 1 | $0 | 252 s |
| D3-C M5-stage failures | 0 / 5 | 0 / 5 | $0.012 total | 333 s vs 234 s |

- **Zero human interaction** in every run; `human_interaction: 0` is recorded per board.
- **The agent never blocks:** failed or invalid agent calls are reported and the run continues
  (`tests/test_m6_auto.py`); `--no-agent` and an unavailable `claude` both complete with the best candidate.
- **Attribution.** Of the 14 boards in both arms, fresh scripted rounds (new seeds, parallel candidates, planner)
  solve 4 in both arms; the agent solves 1 more (`0288_raspberrypi-3-usb-hub`). Its patch, for $0.0038:
  *"+5V J3.6 to J3.21 … both pin columns are fully populated, so the connection can only leave the header around
  its ends. Route +5V early on B.Cu around the lower end of the header…"* plus a B.Cu corridor; routed on the
  first try.
- **D3-C:** 300 s is too short for these boards: the scripted phase uses most of it and the agent rounds get
  little routing time. A larger `--budget` is needed for large boards.
- Tokens: Haiku, typically 1–2 k cached system-prompt tokens + failures/board JSON + 3–4 renders read per call.

Acceptance: `auto` ran unattended on D3-B and a D3-C subset and improved CP over M5 (M5 solved 0 of these boards;
`auto` solves 5 of 14 D3-B, 1 of them attributable to the agent); `--no-agent` completes. D3-C did not improve
at this budget.

## Measured CLI behaviour that mattered
- `claude -p` with the default model, default system prompt and the user's CLAUDE.md cost $0.38 for a trivial
  call; Haiku + replaced system prompt + `--setting-sources ""` + `--strict-mcp-config` cost $0.00025.
- `--json-schema` rejects a draft 2020-12 `$schema`; the guides schema is written dialect-neutral.
- `structured_output` carries the schema-validated patch.

## Fixes found by the agent runs
- Guide corridors put the pad↔corridor via at the corridor centre instead of the agent's via region next to the
  pad; via placement now uses the nearest via region and searches two rings around a failed via point.
- `revise` restarted from the benchmark's routed working copy; it now starts from the previous best result and
  re-routes only the guided nets.
- Board lists split ids on whitespace; ids with spaces are now read line by line.
