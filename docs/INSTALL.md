# Install

Status: current, 2026-12-22.

| Your computer | Use this section | What we tested |
|---|---|---|
| Windows 10 or 11 | [Windows](#windows) | Two runs on one Windows 11 laptop, from a board that was already placed. The run on the CPU was clean in 72.5 s. On 2026-12-22 a full install with the start file into an empty folder worked, and three boards routed on the CPU. Nobody outside the project has tried it on a clean PC |
| Windows with WSL2 (Linux inside Windows) | [WSL2](#windows-with-wsl2) | Most development and testing happens here |
| Mac | [macOS](#macos) | Tried on one Apple Silicon Mac. No full run from start to end |
| Linux | [Linux](#native-linux) | Simulated only |

Start with the Windows section if you are not sure. All other sections are optional.

## Windows

You need:

- 64-bit Windows 10 or 11
- 4 GB of free disk space
- an internet connection for the first start

You do not need WSL, git, Python, a GPU or administrator rights.

1. Install [KiCad 10 for Windows](https://www.kicad.org/download/windows/). Keep the folder that the installer suggests.
2. Download [Copperway as a ZIP file](https://github.com/twigley/copperway/archive/refs/heads/main.zip).
3. Right-click the ZIP file and select **Extract All**. Do not start Copperway inside the ZIP file.
4. Open the new folder until you see `Start-copperway`. Keep this folder: Copperway runs from it.
5. Double-click `Start-copperway`. It looks for KiCad 10 and checks the disk space. It stops here if something is missing,
   and it says what to do.
6. Press Enter. The setup downloads about 0.4 GB and uses about 2.6 GB of disk space in the folder `copperway` in your
   user folder. It takes 3 to 4 minutes on a fast connection (168 s on 2026-12-22, with part of the download cached).
   You can see a warning about package scripts: it is normal.
7. Wait until your browser opens the Copperway page. Keep the black window open while you use the page. Close it to stop
   Copperway.

The next time, double-click the **Copperway** icon on your Desktop.

If the setup stops, for example because the connection fails, double-click `Start-copperway` again. It keeps the finished
steps. It also repairs an install with missing parts.

### If Windows shows a warning

Windows can show "Windows protected your PC" or "Open File - Security Warning", because the file comes from the internet
and has no signature. Check that you downloaded it from the link above. Then select **More info** and **Run anyway**, or
**Run**. We did not test each of these warnings.

`Start-copperway` runs a PowerShell script. It allows scripts for that one run only and does not change the settings of
your PC. A company PC can block scripts. Then ask your administrator.

### Update or remove Copperway

- **Update:** download the new ZIP file, extract it and double-click `Start-copperway` in the new folder. It uses the
  existing install again. It also updates the icon. Then delete the old folder.
- **Remove:** delete the folder `copperway` in your user folder, the extracted folder and the Desktop icon.

### If you have the old version with the name pcbroute

This project had the name `pcbroute` until 2026-12-25. Copperway does not use the old install:

1. Double-click `Start-copperway`. It makes a new install.
2. Delete the folder `pcbroute` in your user folder, the old extracted folder and the old Desktop icon.
3. If you set variables that start with `PCBROUTE_`, change the start to `COPPERWAY_`.

The Python environment inside the install, and the compiled core `pcbroute_core`, still have the old name.

### The command line on Windows

Open the extracted folder in File Explorer. Click the address bar, type `powershell` and press Enter. Then run:

```powershell
$py = "$env:USERPROFILE\copperway\mamba\envs\pcbroute\python.exe"
& $py -m copperway.cli auto "C:\Users\you\Documents\KiCad\board\board.kicad_sch" `
    --frame "C:\Users\you\Documents\KiCad\board\board.kicad_pcb" -o "$env:USERPROFILE\copperway-results\board"
& $py -m copperway.cli report "$env:USERPROFILE\copperway-results\board"
```

`Start-copperway` accepts these options:

| Option | Meaning |
|---|---|
| `-CheckOnly` | Run the checks and stop. Nothing changes |
| `-DryRun` | Run the checks and print the setup steps. Nothing changes |
| `-Gpu` | Install GPU support. Read [GPU support](#gpu-support) first |
| `-NoShortcut` | Do not make the Desktop icon |
| `-NoStart` | Set up, but do not open the page |

For example: `.\Start-copperway.cmd -CheckOnly`.

For an Nvidia card, on Windows, WSL2 or Linux, use the ZIP file of a release, not the ZIP file of the main branch. Only a release has the folder `wheels` with the compiled search core. `-Gpu` needs it, and `scripts/setup_env.sh` installs the Linux file from it. Without the core the card runs a slower path (the Triton scans, or the plain path without a C compiler), and Copperway says so at the start of a run and in the doctor.

To install in a different folder, set the variable `COPPERWAY_WORK` first: `setx COPPERWAY_WORK "D:\copperway"`. Then open a
new window. Developers can call `scripts\setup_env.ps1` directly. See [Native Windows](platforms/NATIVE_WINDOWS.md).

## Check the install

The Copperway page shows a **Setup check**. The same check runs in a terminal:

| Platform | Command, in the Copperway folder |
|---|---|
| Windows | `& $py -m copperway.ui.doctor` (with `$py` from the section above) |
| WSL2, Linux, macOS | `.work/mamba/envs/pcbroute/bin/python -m copperway.ui.doctor` |

It checks Python, the platform, the GPU and `kicad-cli` (the command-line program of KiCad). It says how to fix each
problem. A line marked `FAIL` must be fixed. A line marked `WARN` is for information.

`copperway check-env` is a deeper test for developers. `overall: OK` needs the platform and the KiCad design rule check
(DRC). The askiff round-trip is advisory: a failure shows as `WARN`.

## Windows with WSL2

Use WSL2 only if you already work in it, or if you need an Nvidia GPU at full speed. You need Ubuntu 24.04 in WSL2, `git`, `curl`, and KiCad 10 installed on
Windows in its default folder.

1. Get the code and run the setup script in a WSL terminal. It needs no `sudo`. You can run it again at any time.

   ```bash
   git clone https://github.com/twigley/copperway.git ~/copperway
   cd ~/copperway
   bash scripts/setup_env.sh
   ```

2. Put an icon on the Windows Desktop, then double-click it:

   ```bash
   .work/mamba/envs/pcbroute/bin/copperway ui --make-shortcut
   ```

3. Optional: put the `bin` folder on your `PATH`, so that you can type `copperway` without the full path.

   ```bash
   export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
   ```

For an Nvidia card, take the code from the ZIP file of a release: it has the folder `wheels` with the compiled search core, which `setup_env.sh` installs. A clone has no such file.

Copperway finds `/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe`. If KiCad is in a different folder, set the variable
`COPPERWAY_KICAD_CLI` to the full path of `kicad-cli`.

## macOS

Tried on one Apple Silicon Mac, with no full run from start to end. The router runs on the CPU.

1. Install KiCad 10 from the [KiCad macOS page](https://www.kicad.org/download/macos/), or run
   `brew install --cask kicad`.
2. Get the code and run `bash scripts/setup_env.sh`, as in step 1 for WSL2.
3. Run `.work/mamba/envs/pcbroute/bin/copperway ui --make-shortcut`. It puts `copperway.command` on the Desktop.

See [macOS](platforms/MACOS.md) for details.

## Native Linux

Simulated only: nobody has run it on a real Linux PC. You need Ubuntu, Debian or Fedora with KiCad 10.

1. Get the code and run `bash scripts/setup_env.sh`, as in step 1 for WSL2.
2. Run `.work/mamba/envs/pcbroute/bin/copperway ui --make-shortcut`. It adds an entry to your application menu.

See [Native Linux](platforms/NATIVE_LINUX.md).

## GPU support

A GPU is optional. On Windows the normal choice is the CPU with numba, a package that compiles the search code. On one
Windows laptop it routed the small board `si` in 3.1 s. The Intel GPU of that laptop needed 99 s
([CPU scans](platforms/CPU_SCAN.md), section 4c). The first run needs more time to compile: 21.7 s in that test.

Copperway chooses the device in this order:

1. `cuda` (Nvidia), if PyTorch can use it. On Windows without WSL, only if the compiled search core starts.
2. `xpu` (Intel), but only if its fast Triton scans work or the CPU has no numba scans.
3. `cpu`.

Use `--device cuda|xpu|cpu` or the variable `COPPERWAY_DEVICE` to choose the device yourself.

| Hardware | Status |
|---|---|
| CPU with numba | Works on all platforms. The setup installs numba |
| Nvidia (CUDA), WSL2 with the Windows Nvidia driver | Fastest, with the compiled search core. The setup installs CUDA torch and CuPy when `nvidia-smi` works. It installs the core from the folder `wheels` of a release ZIP file. Without the file the Triton scans run (about 1.4 times slower), or the plain path if there is no C compiler, and then the CPU is used. Copperway says so |
| Nvidia (CUDA), Windows without WSL | New. It ran clean on one card (RTX 3070 Ti, 2026-12-23), 1.1 to 4.3 times faster than the CPU in the search, 0.98 to 2.3 times for the whole run. The setup offers it when it sees a card, or run `.\Start-copperway.cmd -Gpu`. It needs driver 595 or newer, 2.4 GB of download, 5.4 GB of disk (10 GB free during the setup), and the ZIP file of a release, which has the compiled search core. If the core does not start, Copperway uses the CPU. See [Native Windows](platforms/NATIVE_WINDOWS.md#gpu-facts) |
| Intel GPU (PyTorch XPU), WSL2 or Linux | Works. Tested on one Lunar Lake iGPU (Arc 140V). Triton scans need `sudo apt install libze-dev` (Ubuntu). Use Intel compute runtime 26.40 or newer. Older versions return wrong results for four basic operations. Copperway works around this, about 20 % slower. See [Intel XPU](platforms/INTEL_XPU.md) |
| Intel GPU, Windows without WSL | No gain, unless you set up a compiler by hand. See [Native Windows](platforms/NATIVE_WINDOWS.md) |
| Apple GPU (`--device mps`) | Opt-in. It was no faster than the CPU in one test. See [Apple GPU](platforms/APPLE_MPS.md) |
| AMD (ROCm) | Works on Linux on the one card that we tested, a Radeon RX 6700 XT, with small boards. `scripts/setup_env.sh` installs the ROCm build for a card on AMD's list. For an RX 6600 to 6750, set `COPPERWAY_AMD_TRY=1` first. On Windows Copperway uses the CPU. To help us test your card: [AMD test](platforms/AMD_TEST.md). Details: [AMD ROCm plan](platforms/AMD_ROCM_PLAN.md) |

On WSL2 and Linux, the setup installs the Intel XPU build of PyTorch when it sees no Nvidia GPU. That build also runs
on the CPU.

## No routing engine

Copperway has one router, the GPU router. It needs no routing engine and no compiler. The default install has all that
`copperway auto` needs. Earlier versions could also build the KiCad 9 engine for a legacy router (`--with-engine`). That
router and its set-up are removed. Commit `938b28b` is the last version that has them.

```bash
bash scripts/setup_env.sh --dry-run       # prints what each step does
```
