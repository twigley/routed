# Quick start: your first board in 15 minutes

Status: draft for the first release, 2026-12-22. We checked the commands on one Windows 11 laptop. We did not check the
button steps on a clean PC.

This page takes you from nothing to a routed sample board. The sample is a small test board that we made for this
project. It is not a real product: it has 17 single-pad parts and 8 connections. Use it to learn the steps, then use
your own board.

**Before you order any board,** read [what works and what does not](../../README.md#what-works-now-and-what-does-not).

## What you need

- 64-bit Windows 10 or 11, with 4 GB of free disk space and an internet connection
- [KiCad 10 for Windows](https://www.kicad.org/download/windows/), in the folder that the installer suggests
- 10 minutes for the setup, and 2 minutes for the sample

You do not need git, Python, WSL, a GPU or administrator rights.

## 1. Install (about 3 to 10 minutes)

1. Download the Copperway ZIP file. <!-- RELEASE: use the link of the tagged release, not main.zip -->
2. Right-click the ZIP file and select **Extract All**. Do not start Copperway inside the ZIP file.
3. Open the new folder until you see `Start-copperway`. Keep this folder: Copperway runs from it.
4. Double-click `Start-copperway`. If Windows shows "Windows protected your PC", select **More info**, then
   **Run anyway**. The file has no signature, so Windows warns you. Read
   [the install guide](../INSTALL.md#if-windows-shows-a-warning).
5. The black window shows `[ok] KiCad 10.x` and the free disk space. Press Enter.
6. Wait. The window shows the download and the install steps. It ends with `Ready to route.` Your browser then opens the
   Copperway page. The setup uses about 0.4 GB of download and 2.6 GB of disk space.

**Expected:** the page shows **Choose KiCad file**. A **Copperway** icon is on your Desktop.
Keep the black window open while you use the page.

If a step fails, start `Start-copperway` again. It keeps the finished steps.

## 2. Copy the sample board

The sample is in the folder `tests\fixtures\si` of the extracted folder. Copy the whole folder `si` to
`Documents\copperway-sample`. Copperway writes its results next to the board, so use a copy.

The folder holds `si.kicad_pcb` (the board) and `si.kicad_pro` (its rules).

## 3. Route it with the web page

1. On the Copperway page, press **Choose KiCad file** and select `si.kicad_pcb` in your copy.
2. Press **Route my board**.
3. Wait 10 to 30 seconds. The first run is slower, because the router prepares itself.

**Expected result:**

| Item | Value |
|---|---|
| Result word | `BOARD CLEAN` |
| Connections | 8 of 8 routed, 0 open |
| Vias | 2 |
| Time | about 10 s (about 26 s for the first run), on a laptop with no Nvidia GPU |

4. Press **Open board in KiCad**. The result is in the folder `copperway-out` next to your copy. Your input files do not change.

In KiCad you see the sample board with tracks. Two kinds of warning are normal for this sample, because it is a
synthetic board: parts with no courtyard, and parts that are not in a footprint library. KiCad's Design Rules Checker
shows 0 errors and 0 unconnected items, and 35 warnings (17 missing courtyards, 17 library notes, 1 isolated copper
area).

## 4. Route it from the command line (optional)

Open the extracted folder in File Explorer. Click the address bar, type `powershell` and press Enter. Then run:

```powershell
$py = "$env:USERPROFILE\copperway\mamba\envs\pcbroute\python.exe"
& $py -m copperway.cli auto "$env:USERPROFILE\Documents\copperway-sample\si\si.kicad_pcb" -o "$env:USERPROFILE\copperway-results\si"
& $py -m copperway.cli report "$env:USERPROFILE\copperway-results\si"
```

**Expected:** the last line of the first command starts with `BOARD CLEAN:` and the exit code is 0. The second command
prints `BOARD CLEAN`, the number of open connections (0) and the paths of the files.

## 5. Check the result with KiCad's own tool

```powershell
& $py -m copperway.cli verify "$env:USERPROFILE\copperway-results\si\best\si.kicad_pcb" --strict --fab jlcpcb
```

**Expected:** `result: BOARD CLEAN`, `checks: kicad-cli passed, fab passed`, exit code 0.

## 6. Use your own board

1. In KiCad, assign footprints, run *Tools > Update PCB from Schematic*, and draw the board outline on `Edge.Cuts`.
2. Move your connectors and key chips inside the outline. Leave the small parts in the pile outside it. Save.
3. On the Copperway page, select your project and press **Route my board**.
4. Read the result word. Open the board in KiCad. Run the Design Rules Checker. Look at every power net.

The [user guide](../USER_GUIDE.md) explains each step. If the result is not what you wanted, or if you got stuck,
fill in the [feedback form](FEEDBACK.md). It takes 5 minutes, and you do not have to send your board.

## If something goes wrong

| What you see | What to do |
|---|---|
| `KiCad 10 was not found` | Install KiCad 10 in its default folder. Start `Start-copperway` again |
| `Only x GB is free` | Free disk space, or install on another drive: `setx COPPERWAY_WORK "D:\copperway"` |
| The setup stops with a download error | Check your internet connection. Start `Start-copperway` again. A company network can block the download |
| The page does not open | Open `http://localhost:8765/` in your browser. The black window shows the real address |
| `INCOMPLETE` | Some connections stay open. The page lists them. Finish them by hand in KiCad |
| `NOT READY TO ORDER` | Do not order the board. Read the message: it names the open connection, the error or the fab limit |
| `NOT CHECKED` | KiCad's check did not finish. Run the Design Rules Checker in KiCad yourself |
