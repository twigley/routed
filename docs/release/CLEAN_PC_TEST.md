# Clean-PC test

Status: draft for the owner, 2026-12-22. Time: 15 to 20 minutes.

Use a Windows 10 or 11 PC that never had Copperway, and ideally never had a Python install on the PATH. KiCad 10 can be
there. Do the steps in order. Write down the time of each step and what you saw. Do not fix anything by hand: if a step
fails, write what the screen said, then go on if you can.

The ZIP file for this test comes from the build of the release (see [release notes](RELEASE_NOTES.md#version-proposal)).
Do not use a folder that is a copy of the development folder.

**Pass:** steps 1 to 9 give the expected result. A step with `(info)` does not decide the pass.

| Field | Entry |
|---|---|
| Date and tester | |
| Windows version (Settings > System > About) | |
| KiCad version | |
| Graphics card | |
| Free disk space before (GB) | |
| Internet speed (rough) | |
| Antivirus (name) | |

## Steps

| # | Step | Expected result | Time | Pass? | Notes |
|---|---|---|---|---|---|
| 1 | If KiCad 10 is not installed, install it from kicad.org in the default folder. Start KiCad once and close it (info) | KiCad opens | | | |
| 2 | Download the ZIP file of the release. Right-click it, select **Extract All**, and open the new folder | The folder shows `Start-copperway`, `README.md`, `docs`, `scripts` | | | |
| 3 | Double-click `Start-copperway` | One of: it starts, or Windows warns ("Windows protected your PC"). With a warning: select **More info**, then **Run anyway**. Write down the exact warning text and each click | | | |
| 4 | Read the black window | `Checking this PC:`, `[ok] KiCad 10.x`, a free disk space line, the text "Download: about 0.4 GB. Disk space used: about 2.6 GB." and `Press Enter to start` | | | |
| 5 | Press Enter. Wait. Note the time that the black window shows each stage | No error. The window shows the steps (micromamba, environment, PyTorch, Copperway, numba). Text is readable, with no strange characters (info). A warning about package scripts is normal. The setup takes about 3 to 10 minutes. It ends with a doctor list with four `[OK]` lines and `Ready to route.` | | | |
| 6 | Wait for the browser | The browser opens the Copperway page with **Choose KiCad file**. A **Copperway** icon is on the Desktop | | | |
| 7 | Copy the folder `tests\fixtures\si` of the extracted folder to `Documents\copperway-sample`. On the page, press **Choose KiCad file**, select `si.kicad_pcb` in the copy, and press **Route my board** | The file dialog opens (it can open behind the browser). The run ends in 10 to 60 s with `BOARD CLEAN`, 8 of 8 connections, 2 vias | | | |
| 8 | Press **Open board in KiCad** | KiCad opens the routed board. It shows tracks. The Design Rules Checker (*Inspect > Design Rules Checker*, **Run DRC**) shows 0 errors and 0 unconnected items. Warnings (courtyard, library) are normal for this sample | | | |
| 9 | Close the browser tab and the black window. Double-click the **Copperway** icon on the Desktop | The black window and the page open again in under 30 s, with no new download | | | |
| 10 | (info) Run the page with your own small board (2 layers, under 100 connections) | The result word and the open connections make sense to you. Note the time and the result word | | | |
| 11 | (info) Command line: open PowerShell in the extracted folder (address bar, type `powershell`, Enter) and run the first two commands of section 4 of the [quick start](QUICK_START.md) | `BOARD CLEAN:` and then the report | | | |
| 12 | (info) Remove Copperway: delete the folder `copperway` in your user folder, the extracted folder and the Desktop icon | Nothing else is left. Windows settings did not change | | | |

## Things to watch

Write a note each time one of these happens:

- You did not know what to do next, or you waited without a message.
- A message was not clear, or a word was new to you.
- A step took more than twice the time that is given here.
- The antivirus program or Windows blocked a file.
- The black window closed by itself.

## After the test

Fill in the [feedback form](FEEDBACK.md) with the answers of this test. Keep the black window text (right-click the
title bar, **Edit > Select All**, Enter) or a screenshot of it.

| Overall | Entry |
|---|---|
| Total time, step 2 to step 8 | |
| Did a newcomer stop anywhere? | |
| Worst moment | |
| Do you release? (yes / after these fixes / no) | |
