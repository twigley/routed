# Test pcbroute on your AMD graphics card

Thank you for your help. pcbroute places and routes circuit boards for KiCad on the graphics card. It has never run on an
AMD card. This test shows if it works, if the results are right, and how fast it is. You need no KiCad knowledge.

The test runs on Windows 11 or on Linux. Use the system that you have. On Windows you double-click one file.

**Warning: save your work first.** The test uses the card heavily. The screen can stutter or go black for some seconds. A fault in
our code or in the driver can freeze the screen, and then you must restart the computer. Do not run it on a computer that must
not stop.

## On Windows 11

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

| Need | Detail |
|---|---|
| Card | Radeon RX 7600 to 7900, RX 9050 to 9070, or an AMD Instinct card (MI100 or newer), with 8 GB of memory or more |
| RX 6800 to 6950 | Not on AMD's list for ROCm 10.2 (only the PRO W6800 and V620 with the same chip are). They may work, at your own risk |
| System | For example Ubuntu 24.04. WSL and macOS do not work for this test |
| Driver | The file `/dev/kfd` exists. The normal Linux driver makes it: check with `ls /dev/kfd` |
| Disk space | 60 GB free (an estimate). The download is about 13 GB with Docker |
| Time | A download, 5 to 15 minutes of set-up, then 45 to 60 minutes. You only start it |

### Run it on Linux

1. Install Docker and git, if you do not have them. On Ubuntu: `sudo apt install docker.io git`. To use Docker without
   `sudo`, run `sudo usermod -aG docker $USER`, then log out and in again. Docker keeps everything that the test installs in
   one container, away from your system.
2. Get the test version:

       git clone -b amd-test --depth 1 https://github.com/twigley/routed.git pcbroute-amd-test
       cd pcbroute-amd-test

3. Start the short test:

       bash scripts/amd_run.sh short

   You can close the window: the test goes on. The same command shows it again, or goes on after a stop.
4. At the end you see a table and the name of one file, `amd-results/amd-....tar.gz`. Send this file to the person who asked
   you. If the test stops with an error, send the file if there is one, and the last 50 lines of the window.

**More than one AMD graphics chip?** Many Ryzen processors have a small one built in. If the test names the wrong chip in its
first lines, stop it with `docker rm -f pcbroute-amd`, delete the folder `amd-results`, and start it with
`HIP_VISIBLE_DEVICES=0` or `=1` before the command: `HIP_VISIBLE_DEVICES=1 bash scripts/amd_run.sh short`.

**No Docker?** The same command makes a Python environment in the folder `.work`, and the download is of a similar size. It
installs no system packages without root. Then install `gcc` and KiCad 10 yourself first, or the test runs without KiCad's
check.

## What the results hold

The test uploads nothing: you send the file yourself. It holds the model of your card and processor, versions of the software,
the names of installed Python packages, times, logs, and the test boards that it routed. The script removes your user name, the
name of your computer and the serial numbers of the card from it. You can open the file and read all of it before you send it.

## Clean up on Linux

    docker rm -f pcbroute-amd
    docker rmi rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0
    cd .. && sudo rm -rf pcbroute-amd-test

`sudo` is necessary because the container writes some files as root. Check the folder name before you press Enter.

## For the project

Results from a ZIP file of GitHub name the version as `files-...`. `python scripts/amd_session.py --files-id` prints the same name
in a checkout of that version.

The branch `amd-test` is the working version of 2026-12-22, with the compiled core
in the main folder or in `wheels`: one file for Linux (`...manylinux_2_34_x86_64.whl`) and one for Windows (`...win_amd64.whl`). A ZIP
file or a clone without the Windows file stops with a message. The steps and their meaning are in the
[AMD ROCm plan](AMD_ROCM_PLAN.md). A pass on one card does not prove the other cards.
