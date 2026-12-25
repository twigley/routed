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
