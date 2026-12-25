# Feedback form and what to send

Status: draft for the first release, 2026-12-22.

Thank you for trying Copperway. This page has a short form and a list of what to send and what to keep.
It takes about 5 minutes. Answer in plain words. Skip any question that you do not want to answer.

**Copperway collects no data.** It does not send anything over the internet, except the downloads of the first setup.
It has no usage counter, no crash report and no update check. We learn only what you choose to send us.

## What to send

Send the answers of the form below, and, if you can, these files from the `copperway-out` folder of your run:

| File | What it holds | Why we want it |
|---|---|---|
| `report.json` | Counts, timings, result words, messages, and the names of the nets that stayed open | It shows what happened. It holds no copper data |
| The text of the black window | The progress lines and error messages | It shows where a run stopped |
| A screenshot of the result page or of the board in KiCad | The picture of your board | It shows what you saw. Hide any part of it that you want to keep private |

The `report.json` file holds the path of your board file, for example `C:\Users\your-name\...`. It also holds the
names of your nets and parts. Open it in a text editor, and replace anything that you want to keep private
before you send it.

## What not to send

- **Do not send your board or your schematic** unless you want to, and unless you may share them. Your design can be
  private. We can learn from the form and from `report.json` alone.
- Do not send a design that belongs to your employer or a customer, if you have no permission.
- Do not send passwords, keys or files from outside your KiCad project.
- If you send a board, say which licence it has (for example "mine, you may use it for tests", or "open source, MIT").
  We use a board only for tests, and only if you say that we may. We do not publish it without your answer.

## How to send

Send the form and the files by the way that the person who gave you Copperway names. <!-- RELEASE: the owner names the address or the issue page here. This text names none. -->

## The form

Copy this text into a message or a file, and fill it in.

```text
copperway feedback

1. About me and the PC (one line each)
   Windows version (10 or 11):
   KiCad version:
   Graphics card (Nvidia, Intel, AMD, none, or not sure):
   My experience with KiCad (new / some / a lot):

2. The install
   Did Start-copperway work the first time (yes / no)?
   How long did the setup take (minutes)?
   Where did you stop, wait or doubt? (a step, a message)

3. The board
   What kind of board is it? (one line, for example "ESP32 sensor board, 2 layers, 4 x 5 cm")
   Number of parts, number of copper layers, size of the board:
   Did you place any parts yourself before you started (none / a few / most)?
   Did you start from a schematic, or from a placed board?

4. What happened
   The result word on the page (BOARD CLEAN, ROUTER CLEAN, INCOMPLETE, NOT READY TO ORDER, NOT CHECKED):
   How many connections stayed open (the page or `copperway report` shows it)?
   How long did the run take?
   Did the board open in KiCad (yes / no)?
   Did the KiCad Design Rules Checker find errors (how many)?
   Did you look at the result in KiCad, and did it look right to you (yes / no / partly)?

5. The decision
   Would you order this board as it is (yes / yes after small fixes by hand / no)?
   If no: what stopped you? (an open connection, an error, a track you do not trust, the placement,
   a missing feature, the doubt about the tool, something else)
   How long would the same work take you by hand (a guess, in hours)?
   Would you use copperway again (yes / maybe / no), and why?

6. Anything else
   A message that you did not understand:
   A word on the page or in the guide that you did not know:
   What do you want that copperway does not do?
```

## What we do with it

We read each answer. We fix what we can, and we change the guide where it confused you. We keep your answers
private. We publish only counts and quotes that do not name you or your design, and only with your permission.
