# Copperway: notes for agents

KiCad schematic or board in, placed and routed KiCad board out, with our own GPU router. Read `docs/README.md` for the
document index.

## Writing rule

Follow [`docs/WRITING_STYLE.md`](docs/WRITING_STYLE.md) for all prose (docs, CLI help, messages, comments, commit
messages). In short, follow ASD-STE100 (Simplified Technical English) to about 80 %:

- Short sentences (about 20 words for instructions, 25 for descriptions), one idea each, active voice, present tense.
- Imperative for steps. Warnings first. No more than 6 sentences per paragraph.
- Plain verbs, no idioms or filler, keep the articles, one word per thing (board, part, pad, net, track, via, pour,
  clearance, fab, route, place).
- Keep exact numbers, code, quotes and needed technical terms. Do not make a sentence unclear to fit the rules.
- Write for the reader: explain PCB terms for newcomers, keep overview, steps and reference apart.
- Use headings, bullets for groups, numbers for sequences, working examples.
- Define acronyms on first use, write descriptive link text (never "here"), give images alt text.
- Do not rewrite `docs/history/`; fix only links and obvious errors there.

## Checklist for every change

- [ ] Update the docs in the same change as the code (README, `docs/USER_GUIDE.md`, CLI help).
- [ ] Run `python scripts/check_md_links.py` (links, anchors, vague link text, image alt text).
- [ ] Run `.work/mamba/envs/pcbroute/bin/python -m pytest -q -p no:cacheprovider`.

## Git

Stage explicit files only. The fixtures in `tests/fixtures/*/` (`.kicad_pro`, `.history/`, `*.lck`) are often dirty:
do not commit them.

## Push

- Push to `main` without a question when the Windows tests and the Linux tests pass.
- For a change of the router, also do the steps in
  [Before a push that changes routes](docs/design/BENCHMARK_PROTOCOL.md#before-a-push-that-changes-routes). Push only if
  they do not show a worse result. If they do, stop and report the numbers.
- Ask before a release.
- Write "fixed" only after the case that failed passes.

## Trials and long runs

- Before a trial, find the cause on saved boards. Write the pass rule before the first run.
- Start with three boards. Start a second trial of the same idea only when you have new evidence.
- When a GPU is idle, start the next issue in **Ready** without a question, if the run is free.
- Some test computers belong to other people. Use such a computer only when the user says that it is free, and stop when
  the user asks. An idle GPU there is not a reason to start.
- Before a run that costs money, give the highest cost and ask. One exception: the full test suite on Modal
  (about $0.20 for each run) needs no question, up to $1 a day.
- Give each background run a time limit for each case, and a log that shows progress.

## Machines and accounts

- Modal and RunPod are already set up. Do not ask for a new account. Look for the existing keys and scripts first:
  `scripts/modal_trial.py`, `copperway/bench/pod_run.sh` and `docker/pod/`.
- Consider Modal first for a trial with many boards. See
  [Many boards at once on rented GPUs](docs/design/BENCHMARK_PROTOCOL.md#many-boards-at-once-on-rented-gpus).
- Start Modal jobs with `modal run --detach`. An attached job stops when the laptop goes to sleep.
- Run KiCad's check at normal process priority. At low priority it can hang.
- Use a new results folder for each trial. Old rows count as completed runs.
