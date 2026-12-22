# Test pcbroute on your AMD graphics card

Thank you for your help. pcbroute places and routes circuit boards for KiCad on the graphics card. It has never run on an
AMD card. This test shows if it works, if the results are right, and how fast it is. You need no KiCad knowledge.

**The test is ready for Linux: go to [On Linux](#on-linux).** The Windows version is not finished. Its section below is a preview,
so do not start it yet.

**Warning: save your work first.** The test uses the card heavily. The screen can stutter or go black for some seconds. A fault in
our code or in the driver can freeze the screen, and then you must restart the computer. Do not run it on a computer that must
not stop.

## On Windows 11 (not ready yet)

| Need | Detail |
|---|---|
| Card | Radeon RX 7600 to 7900 or RX 9050 to 9070. The graphics in a Ryzen processor from 740M on work too, but slowly |
| RX 6000 | AMD does not list these cards for ROCm on Windows. The test asks before it goes on, at your own risk |
| Driver | AMD Software: Adrenalin Edition 26.11.2 or newer |
| Windows | Windows 11. AMD names version 25H2 |
| Disk space | 11 GB free. The test keeps 6.8 GB |
| Download | 2.0 GB |
| Time | About 10 minutes of set-up, then 30 to 60 minutes. You only start it |

You need no administrator rights, no Python and no KiCad. With KiCad 10 installed, the test also runs its design rule check.

1. Open <https://github.com/twigley/routed/tree/amd-test>. Select **Code**, then **Download ZIP**.
2. Right-click the ZIP file and select **Extract All**. Use a short folder outside OneDrive, for example `C:\pcbroute-amd`.
3. Save your work and close other programs.
4. Double-click **Test-AMD** in the extracted folder. Windows can warn about a file from the internet: select **More info**, then
   **Run anyway**.
5. Read the first lines. The test checks your card, the driver and Windows before it downloads anything, and it stops with a
   reason if something is wrong. Press Enter to start.
6. At the end the test shows the name of one ZIP file in the folder `amd-results`. Send this file to the person who asked you. A
   failed step is a useful result too.

If the PC froze or you closed the window, start **Test-AMD** again. It goes on where it stopped.

**To remove everything, delete the folder.** The test changes no Windows settings and installs nothing outside this folder. The AMD
driver can keep some compiled files in its own cache.

## On Linux

You need no KiCad and no knowledge of circuit boards. With KiCad 10 installed, the test also runs its design rule check.

### Which cards

| Card | State | What the test does |
|---|---|---|
| Radeon RX 7600 to 7900, RX 9050 to 9070, PRO W6800, Instinct MI100 or newer | On AMD's list for ROCm 10.2 | Uses AMD's Docker image if Docker is there |
| **RX 6700 XT**, RX 6700 to 6750 (gfx1031), RX 6600 to 6650 (gfx1032), RX 6400 and 6500 (gfx1034, little memory) | **Not on AMD's list, but tried.** AMD publishes files for these chips, and its build project marks them as tested on Linux | Installs everything into the folder of the test. No root and no Docker |
| RX 6800 to 6950 (gfx1030) | Not on the list by name. The PRO W6800 with the same chip is | As for the cards on the list |
| Graphics inside a Ryzen processor (gfx1033, gfx1035, gfx1036) | Not on the list, but tried. Slow | As for the RX 6700 XT |
| RX 5000 and older | Not possible with this test | Stops with a message |

### What you need

| Need | RX 6700 XT and the other cards that are tried | Cards on AMD's list |
|---|---|---|
| System | Linux on the PC itself, 64 bit, not older than Ubuntu 22.04, Debian 12 or Fedora 36. WSL and virtual machines do not work | For example Ubuntu 24.04 |
| Driver | The normal Linux driver: `ls -l /dev/kfd` shows a file. You do not install ROCm. AMD names Linux 6.8 or newer | The same |
| Rights | Your user can open `/dev/kfd`. If not, the test shows the one line to run | Docker |
| Download | 2.2 GB. If the first way fails, 0.6 GB more | About 13 GB with Docker |
| Disk space | 14 GB free. The test keeps about 8 GB | 60 GB free (an estimate) |
| Time | About 10 minutes of set-up, a check of 2 minutes, then 45 to 60 minutes | 5 to 15 minutes of set-up, then 45 to 60 minutes |

### Run it

1. Save your work.
2. Open a terminal and run these lines. You need git (`sudo apt install git`), or download the ZIP file of the branch.

       git clone -b amd-test --depth 1 https://github.com/twigley/routed.git pcbroute-amd-test
       cd pcbroute-amd-test
       bash scripts/amd_run.sh short

3. Wait for the line that starts with `VERDICT`. It comes about two minutes after the set-up, and says if your card can do the test.
4. Then you can close the window: the test goes on. The same command shows it again, or goes on after a stop.
5. At the end you see the name of one file, `amd-results/amd-....tar.gz`. Send this file to the person who asked you, also when
   the test failed.

You set nothing by hand. If the variable `HSA_OVERRIDE_GFX_VERSION` is set on your PC, the test ignores it on the cards that are
tried: it has files for the real chip. Only if the first check fails does it try that way by itself.

### What can go wrong

| What you see | What it means | What to do |
|---|---|---|
| `STOPPED: there is no /dev/kfd` | The Linux driver does not offer the card for computing | Update Linux, then restart the PC |
| `STOPPED: your user may not use /dev/kfd` | Your user is not in the groups `render` and `video` | Run the line that the test shows. Log out and in again |
| `VERDICT: PyTorch does not see the card` | The driver and ROCm do not fit together | Restart the PC. If it stays, send the file |
| `VERDICT: the card took the job ... This is a hang` | The card started the work and never finished it. This is the best known fault of these cards | Wait: the test tries a second way. If the screen freezes, restart the PC and start the test again |
| `VERDICT: the card calculates wrong numbers` | A library of AMD does not fit the card | Nothing. The test tries the second way. Send the file |
| `VERDICT: the job ... found no program for this card` | A file for this chip is missing in AMD's packages | The same |
| The first convolution is very slow | AMD has no ready-made convolution programs for this chip, so the PC makes them | Nothing. The test goes on |
| The screen freezes, or the desktop ends | The driver reset the card | Restart the PC. Start the test again: it goes on where it stopped |

## What the results hold

The test uploads nothing: you send the file yourself. It holds the model of your card and processor, versions of the software,
the names of installed Python packages, times, logs, and the test boards that it routed. The script removes your user name, the
name of your computer and the serial numbers of the card from it. You can open the file and read all of it before you send it.

## Clean up on Linux

For the RX 6700 XT and the other cards that are tried, everything is in one folder:

    rm -rf pcbroute-amd-test

With Docker:

    docker rm -f pcbroute-amd
    docker rmi rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0
    cd .. && sudo rm -rf pcbroute-amd-test

`sudo` is necessary there because the container writes some files as root. Check the folder name before you press Enter.

## For the project

Results from a ZIP file of GitHub name the version as `files-...`. `python scripts/amd_session.py --files-id` prints the same name
in a checkout of that version.

The branch `amd-test` is the working version of 2026-12-22, with the compiled core
in the main folder or in `wheels`: one file for Linux (`...manylinux_2_34_x86_64.whl`) and one for Windows (`...win_amd64.whl`). A ZIP
file or a clone without the Windows file stops with a message. The steps and their meaning are in the
[AMD ROCm plan](AMD_ROCM_PLAN.md). A pass on one card does not prove the other cards.
