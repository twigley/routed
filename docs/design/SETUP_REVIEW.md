# Setup review

Status: design note, 2026-12-20, from commit `7f7de94`. We read the scripts, the documents and the installed environment
of one Windows 11 laptop. We did not run a new full install.

The reader in mind designs boards in KiCad on Windows and has perhaps never used WSL, git or a terminal. For the
instructions, read the [install guide](../INSTALL.md).

## Summary

- **Native Windows is now the first path.** It removes WSL, git and the terminal from the steps.
- **One file does the work.** `Start-pcbroute.cmd` checks the PC, sets up pcbroute, makes an icon and opens the page.
- **The CPU build of PyTorch is the default on Windows.** It is a smaller download, and it routes faster than the Intel
  GPU there.
- **The largest open risk:** nobody has done a full install with the new start file on a clean PC.

## The path before this change

### With WSL2 (the old default)

| Step | Friction |
|---|---|
| Install WSL2 and Ubuntu 24.04 | Needs administrator rights, a restart and a Linux user name. The README did not explain it |
| Install `git` and `curl`, get the code | The README had no command for this. The reader must know where to put the folder |
| Run `bash scripts/setup_env.sh` | A terminal, with no disk check. Without Nvidia it downloads the Intel GPU build |
| Run `check-env` | Output for developers, with words such as "askiff round-trip" |
| Run `pcbroute auto` with `/mnt/c/...` paths | The reader must translate Windows paths. The web page came last, in one sentence |
| Open the result | It is in a Linux folder that is hard to find in File Explorer |

### With native Windows

| Step | Friction |
|---|---|
| Find the instructions | They were in a platform note that said "not tested on a real machine" |
| Install git | Needed for one package (askiff) and to get the code |
| Run `setup_env.ps1` | Windows blocks scripts by default. The reader must copy a long command |
| Wait | pip ran with `-q`: no progress during the largest download |
| Missing KiCad | Reported as a warning after all downloads |
| Intel GPU found | It installed the Intel GPU build, which the router then did not use |
| Start | Two more long commands, for the icon and for the page |

### Failure points in the scripts

1. An interrupted setup could leave a half-made Python environment. The next run saw `python.exe` and skipped the step.
2. A PyTorch that does not start was not repaired. pip saw it as installed.
3. `tar.exe` came from `PATH`. A `tar` from Git can come first, and it does not accept `C:\` paths.
4. File names in the package folder have up to 217 characters. Windows allows 259 for the full path by default.
   A longer install folder can break the setup.
5. askiff came from the newest commit, so two installs could differ.

## Why native Windows comes first

| Evidence | Source |
|---|---|
| `si`: 3.1 s on the CPU with numba, 99 s on the Intel GPU without Triton | [CPU scans](../platforms/CPU_SCAN.md), section 4c |
| `pic_programmer`, placed board, native Windows page: clean in 72.5 s on the CPU | [Project assessment](../ASSESSMENT.md) |
| The full Python environment is installed on that laptop and its setup check passes | Checked on 2026-12-20 |
| The default router does not need the KiCad 9 engine, the only part that needs Linux | [Install guide](../INSTALL.md#optional-the-kicad-9-engine) |

Limits of this evidence: it is one laptop and one board in the page. A run from a schematic on native Windows was under
test in a different task on this date. An Nvidia GPU on native Windows is not measured, so WSL2 stays the advice there.

### Download size

We read the sizes on 2026-12-20 from the package index and from the metadata of the installed environment.

| Part | CPU | Intel GPU | Nvidia GPU |
|---|---|---|---|
| Python and libraries (conda-forge) | 190 MB | 190 MB | 190 MB |
| PyTorch file only | 126 MB | 772 MB, plus Triton (247 MB) and Intel libraries | 2626 MB (`cu128`) |

With numba, matplotlib and small packages, we estimate 0.4 GB in total for the CPU. We estimate about 2 GB on disk and
ask for 4 GB. The Intel GPU environment on the laptop uses 4.3 GB.

## What changed

- **`Start-pcbroute.cmd` and `scripts/start_windows.ps1`**
  - They check for 64-bit Windows, KiCad 10, disk space, path length and OneDrive before any download.
  - They tell the user the download size and the folder, and wait for Enter.
  - Each error names the next step, without a PowerShell stack trace.
  - A second start opens the page at once. A damaged install, a moved folder or a new version runs the setup again. The
    setup skips the finished parts.
  - The install goes to `%USERPROFILE%\pcbroute`. This path is short, and a new version uses it again.
  - The script policy changes for that one process only. No step needs administrator rights.
- **`scripts/setup_env.ps1`**
  - It needs no git: askiff comes as a ZIP file of one fixed commit.
  - It repairs a half-made environment and a PyTorch that does not start.
  - It shows the PyTorch download progress and uses the `tar.exe` of Windows.
  - `-ReplaceTorch` changes between the CPU build and a GPU build.
- **`scripts/setup_env.sh`** gets the same askiff and half-made environment changes. A failed micromamba download now
  stops with an error.
- **The setup check (`doctor`)** accepts the CPU with numba as the normal choice on Windows. An absent Claude command is
  no longer a warning. The platform lines give the true test status.
- **The README and the install guide** put the simple path first. The engine, the GPU and other platforms are optional.

## What we tested

| Item | How |
|---|---|
| Start file: first and second start, missing or old KiCad, full disk, failed setup, repair, moved folder, GPU switch | Real PowerShell 5.1 and `cmd.exe`, in a temporary folder. The setup script, `kicad-cli` and `python.exe` were stand-ins |
| Start file with `-DryRun`, with the real KiCad 10.0.6 and the real setup script | Run on the laptop. Nothing was installed |
| Half-made environment | Real setup scripts (Windows and WSL2) with a stand-in micromamba that fails |
| Package folder setting (`CONDA_PKGS_DIRS`) | Real micromamba 2.10.0, with its `info` command only |

**Not tested:**

- A full install with the new start file, and its real download size and time.
- The askiff build from the ZIP file. The version variable follows the setuptools-scm documentation.
- The security warnings of Windows, Smart App Control and other antivirus programs.
- User names with letters outside ASCII, and Windows 10.
- `-Gpu` with a real GPU package.

## Further options, in order of value

| # | Option | Effort | For | Against |
|---|---|---|---|---|
| 1 | Do a full install on a clean Windows PC or virtual machine, and watch one new user do it | Small | Tests the items above. Finds problems that we cannot see from the code | Needs a clean PC |
| 2 | Fix all package versions with a lock file for Windows | Small | Two users get the same tested versions. PyTorch is not fixed now: the index offers 2.16.0, and the laptop uses 2.15.0 | Someone must update the file |
| 3 | Publish releases with a fixed ZIP file | Small | The user does not get an untested commit from `main` | Needs a release check |
| 4 | Prebuilt environment, as one file in a release | Medium | One download. No conda, pip or build steps on the PC of the user | A large file for each release. Licences of all parts need a check, for example Intel MKL |
| 5 | Signed Windows installer (Inno Setup or MSI) on top of option 4 | Medium to large | The normal Windows way, with Start menu and uninstall. A signature reduces warnings | A certificate costs money and needs a verified identity |
| 6 | KiCad plugin through the Plugin and Content Manager | Large | The user stays in KiCad and presses one button | It does not solve the install: PyTorch is too large for a plugin, so it still needs option 4 or a first-start download. KiCad must not wait during a long run |
| 7 | Remove the PyTorch dependency for the CPU path | Large | A much smaller download | The router uses PyTorch throughout |
| 8 | winget package | Small, after option 5 | One command and simple updates | Needs an installer first. A new user does not use a terminal |
| 9 | Hosted web service | Very large | No install | Costs, accounts, and private designs leave the PC of the user |

We recommend options 1, 2 and 3 now. Do option 4 next if option 1 shows that downloads or antivirus programs are a common
cause of failure. Do option 6 after that, because it needs the same prebuilt environment.
