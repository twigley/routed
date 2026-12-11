# Writing style

Apply these rules to all prose in this repository: README files, guides, CLI help, error messages, code comments and
commit messages. They apply to about 80 %: use them by default, and keep exact numbers, code, quotes and necessary
technical terms. Never bend a sentence into something unclear to fit a rule.

History documents (`docs/history/`) are records. Do not rewrite them. Fix only links and obvious errors.

## Rule 1: Simplified Technical English (ASD-STE100), about 80 %

- Write short sentences: up to about 20 words for instructions, 25 for descriptions.
- Put one idea in each sentence. Put no more than 6 sentences in a paragraph.
- Use the active voice. Use the present tense for instructions.
- Write steps in the imperative: "Open the board", not "The board should be opened".
- Put warnings first, before the step they apply to.
- Use plain verbs: "use", not "utilize"; "start", not "initiate"; "show", not "demonstrate".
- Do not use idioms, filler or marketing words ("simply", "just", "easily", "out of the box").
- Keep the articles (a, an, the). Do not drop them to save words.
- Use one word for one thing. Do not switch between synonyms.

## Rule 2: Write for the reader

- Match the depth and the jargon to the reader. The user guide is for a new PCB designer: explain each PCB term the
  first time it appears.
- Keep three kinds of text apart: overviews (what and why), tasks (step by step) and reference (tables and lists
  of facts). Do not mix them in one section.

## Rule 3: Structure for scanning

- Use clear headings. Use a bulleted list for a group of items and a numbered list for a sequence.
- Give a working example or code block for each command a reader must run.

## Rule 4: Stay consistent and accessible

- Define an acronym on first use, unless everyone knows it (USB, GPU). Example: "design rule check (DRC)".
- Use inclusive language.
- Write descriptive link text: "the [install guide](INSTALL.md)", never "click here". Give every image alt text.
- Update the docs in the same change as the code or product change.

## Project terms

Use one word for each thing.

| Term | Meaning | Do not use |
|---|---|---|
| board | the PCB (printed circuit board) design or file | PCB, card, layout (for the file) |
| part | one component placed on the board | component, device, chip (unless it is an IC) |
| pad | the copper area of a part where a lead is soldered | land, terminal |
| net | the set of pads that must connect | signal, wire |
| track | a copper line on one layer | trace, wire, segment |
| via | a plated hole that joins a track on one layer to a track on another | plated through hole, PTH |
| pour | a filled copper area, normally ground | zone, plane, fill (use "zone" only for a KiCad menu name) |
| clearance | the minimum gap between copper of different nets | spacing, isolation |
| fab | the company that builds the board, and its minimum sizes | manufacturer, fab house |
| route | to draw the tracks and vias (verb) | wire up, autoroute |
| place | to put the parts on the board (verb) | arrange, lay out |
| frame | the board file with the outline and the parts you placed | template, skeleton |

## Examples from this repository

Each pair shows the original text and the rewrite.

**1. Long sentence, passive voice**

Before: "It stops when everything is routed, when it stops improving, or at the time ceiling (`--budget`, default 30
minutes for the whole run), and it is a ceiling, not a duration: easy boards finish much earlier."

After: "The router stops in one of three cases: all nets are routed, the result stops improving, or the time limit
(`--budget`, default 30 minutes) is reached. Easy boards finish much sooner."

**2. Filler and an idiom**

Before: "Start generously: a board 20 % larger than you think you need is easier to route, and you can shrink it later."

After: "Draw the outline about 20 % larger than you think you need. A larger board is easier to route. You can make it
smaller later."

**3. Steps hidden in a paragraph, warning last**

Before: "Open the result in KiCad and press B to refill the zones if the pour looks empty, but your input files are
never changed."

After: "Your input files are not changed. Open `best/board.kicad_pcb` in KiCad. If the pour looks empty, press **B** to
refill it."

**4. Two terms for one thing**

Before: "The trace is routed on the top layer; the copper tracks end at a via."

After: "The router puts the track on the top layer. The track ends at a via."
