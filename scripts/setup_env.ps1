<#
.SYNOPSIS
  Sudo-free (no administrator) setup of copperway on native Windows 10/11. The equivalent of scripts/setup_env.sh.
.DESCRIPTION
  Most users start Start-copperway.cmd, which checks the PC, calls this script and opens the page. ASCII only on purpose: Windows PowerShell 5.1
  reads a BOM-less file in the ANSI code page.

    .\scripts\setup_env.ps1            micromamba env, PyTorch (CUDA build if nvidia-smi works, else the Intel XPU build
                                       if Windows lists an Intel GPU, else CPU), askiff, copperway, a kicad-cli check.
    .\scripts\setup_env.ps1 -DryRun    print what each step would do (incl. the GPU decision and the exact pip command);
                                       downloads and installs nothing
    -Xpu / -NoXpu                      force / forbid the Intel XPU build; -TorchIndex xpu|cpu|cu126|<url> overrides the index

  Re-running is safe: finished steps are skipped.
  If scripts are blocked:  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_env.ps1
.PARAMETER CudaIndex
  PyTorch CUDA wheel index suffix, default cu132 (https://download.pytorch.org/whl/cu132). PyTorch 2.15 for Windows exists
  for CUDA 13.2 and 13.4 only. cu132 needs Nvidia driver 595 or newer.
.PARAMETER Amd
  The architecture of an AMD card, such as gfx1100: install AMD's own PyTorch build for Windows (ROCm 10.2, from
  https://stable.repo.amd.com) for that card. Untested on real cards. Test-AMD.cmd uses it and finds the name.
.PARAMETER CoreWheel
  The compiled GPU search core, pcbroute_core-...-win_amd64.whl. Without it the script looks in the folder wheels, which the
  ZIP file of a release has. The script never builds it.
.PARAMETER Xpu
  Use the Intel XPU PyTorch build (https://download.pytorch.org/whl/xpu) even if no Intel GPU or an NVIDIA GPU is seen.
.PARAMETER NoXpu
  Never use the XPU build: an Intel GPU then gets the CPU build.
.PARAMETER ReplaceTorch
  If a different PyTorch build is installed, uninstall it and install the chosen one. Without it the script only tells you how.
.PARAMETER TorchIndex
  Full PyTorch wheel index URL, or a suffix such as xpu, cpu, cu126. Wins over the automatic choice.
.PARAMETER AdaptersJson
  For tests: a JSON list of {"Name":..,"DriverVersion":..} used instead of Win32_VideoController (an NVIDIA name then
  counts as a working nvidia-smi).
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$Xpu,
    [switch]$NoXpu,
    [switch]$ReplaceTorch,
    [string]$TorchIndex = '',
    [string]$AdaptersJson = '',
    [string]$CoreWheel = '',
    [ValidatePattern('^(gfx[0-9a-f]{3,4})?$')][string]$Amd = '',
    [string]$CudaIndex = 'cu132'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow with the progress bar (Windows PowerShell 5.1)
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

if ($PSVersionTable.PSVersion.Major -lt 5) { Write-Error 'PowerShell 5.1 or newer is needed.'; exit 2 }

$Root = Split-Path -Parent $PSScriptRoot
$Work = Join-Path $Root '.work'
if ($env:COPPERWAY_WORK) { $Work = $env:COPPERWAY_WORK }
elseif (-not (Test-Path (Join-Path $Work 'mamba\envs\pcbroute\python.exe')) -and $env:USERPROFILE) {
    $userWork = Join-Path $env:USERPROFILE 'copperway'      # the install of Start-copperway.cmd: use it, do not make a second one
    if (Test-Path (Join-Path $userWork 'mamba\envs\pcbroute\python.exe')) { $Work = $userWork }
}
$env:MAMBA_ROOT_PREFIX = Join-Path $Work 'mamba'
$MM = Join-Path $Work 'mm\micromamba.exe'
$EnvDir = Join-Path $env:MAMBA_ROOT_PREFIX 'envs\pcbroute'
$Py = Join-Path $EnvDir 'python.exe'

function Step($t) { Write-Host "==> $t" }
function Skip($t) { Write-Host "    skip: $t" }
# Run-It exe args...: run a native command, or with -DryRun only print it. Stops on a non-zero exit code.
function Run-It {
    param([string]$Exe, [string[]]$Arguments)
    if ($DryRun) { Write-Host "    would run: $Exe $($Arguments -join ' ')"; return }
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # 5.1 turns native stderr into errors under 'Stop'
    & $Exe @Arguments
    $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($code -ne 0) { throw "$Exe failed with exit code $code" }
}
# Test-Quiet exe args...: true if the command exits 0 (output hidden).
function Test-Quiet {
    param([string]$Exe, [string[]]$Arguments)
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments *> $null; return ($LASTEXITCODE -eq 0) } catch { return $false } finally { $ErrorActionPreference = $old }
}

if ($DryRun) { Write-Host '(dry run: nothing is downloaded, installed or changed)' }

Step "work folder $Work"
if ($DryRun) { Write-Host "    would create $Work" } else { New-Item -ItemType Directory -Force -Path $Work | Out-Null }

Step 'micromamba'
if (Test-Path $MM) {
    Skip "already at $MM"
} elseif ($DryRun) {
    Write-Host "    would download micromamba (win-64) from https://micro.mamba.pm/api/micromamba/win-64/latest and unpack Library\bin\micromamba.exe to $MM"
} else {
    $tmp = Join-Path $Work 'mm.tar.bz2'
    New-Item -ItemType Directory -Force -Path (Join-Path $Work 'mm') | Out-Null
    Invoke-WebRequest -Uri 'https://micro.mamba.pm/api/micromamba/win-64/latest' -OutFile $tmp -UseBasicParsing
    $x = Join-Path $Work 'mm-unpack'
    New-Item -ItemType Directory -Force -Path $x | Out-Null
    # the full path: a GNU tar from Git can come first on PATH, and it does not accept C:\ paths
    Run-It (Join-Path $env:SystemRoot 'System32\tar.exe') @('-xf', $tmp, '-C', $x)            # bsdtar ships with Windows 10 1803+ and reads .tar.bz2
    Move-Item -Force (Join-Path $x 'Library\bin\micromamba.exe') $MM
    Remove-Item -Recurse -Force $x
    Remove-Item -Force $tmp
}

Step "environment 'copperway' (Python 3.12)"
$Creating = Join-Path $Work 'env-creating.txt'              # exists only while the environment is being made
if ((Test-Path $Creating) -and (Test-Path $EnvDir) -and -not $DryRun) {
    Write-Host '    the last setup stopped halfway: making the environment again (downloaded packages are kept)'
    Remove-Item -Recurse -Force $EnvDir
}
if (Test-Path $Py) {
    Skip "already at $EnvDir"
} else {
    if (-not $env:CONDA_PKGS_DIRS) { $env:CONDA_PKGS_DIRS = Join-Path $Work 'p' }   # short: package file names have up to 217 characters
    if (-not $DryRun) { Set-Content -Path $Creating -Value 'setup in progress' -Encoding Ascii }
    Run-It $MM @('create', '-y', '-f', (Join-Path $Root 'scripts\env-lite.yml'))
    if (-not $DryRun) { Remove-Item -Force $Creating }
}

# Get-Out exe args...: the command's output as one string (stderr dropped), '' on failure.
function Get-Out {
    param([string]$Exe, [string[]]$Arguments)
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { return ((& $Exe @Arguments 2>$null) -join "`n") } catch { return '' } finally { $ErrorActionPreference = $old }
}

# The GPU decision: NVIDIA (nvidia-smi works) -> cuda, else an Intel GPU Windows lists -> xpu, else cpu.
# Mirrors copperway/platform_windows.py pick_gpu / torch_index (tests/test_windows_xpu.py checks both).
$adapters = @()
$smi = $null
if ($AdaptersJson) {
    $adapters = @($AdaptersJson | ConvertFrom-Json)
    $smiOk = [bool]($adapters | Where-Object { $_.Name -match 'NVIDIA' })
} else {
    try { $adapters = @(Get-CimInstance Win32_VideoController -ErrorAction Stop | Select-Object Name, DriverVersion) } catch { }
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    $smiOk = [bool]($smi -and (Test-Quiet $smi.Source @('-L')))
}
$gpuKind = 'cpu'; $gpuName = ''; $gpuDriver = ''
if ($smiOk) {
    $gpuKind = 'cuda'; $gpuName = 'NVIDIA GPU (nvidia-smi works)'
} else {
    $intel = @($adapters | Where-Object { $_.Name -match '^Intel\(R\)' -and $_.Name -match 'Arc|Graphics|Iris|UHD|Xe' })
    if ($intel.Count -gt 0) {
        $pick = @($intel | Where-Object { $_.Name -match 'Arc' })
        if ($pick.Count -eq 0) { $pick = $intel }
        $gpuKind = 'xpu'; $gpuName = $pick[0].Name; $gpuDriver = [string]$pick[0].DriverVersion
    }
}
$indexBase = 'https://download.pytorch.org/whl/'
$kind = $gpuKind
if ($Xpu -and $NoXpu) { Write-Error '-Xpu and -NoXpu together make no sense.'; exit 2 }
if ($TorchIndex) {
    $indexUrl = if ($TorchIndex -match '^https?://') { $TorchIndex } else { $indexBase + $TorchIndex }
    $tail = ($indexUrl.TrimEnd('/') -split '/')[-1]
    $kind = if ($tail -eq 'xpu') { 'xpu' } elseif ($tail -eq 'cpu') { 'cpu' } else { 'cuda' }
} else {
    if ($Xpu) { $kind = 'xpu' } elseif ($NoXpu -and $kind -eq 'xpu') { $kind = 'cpu' }
    $suffix = if ($kind -eq 'cuda') { $CudaIndex } else { $kind }
    $indexUrl = $indexBase + $suffix
}
# Pinned: torch 2.16.0+cpu failed to load on Windows 11 (DLL procedure not found, 2026-12-20). Raise it after a test.
$TorchSpec = 'torch==2.15.*'
$pipArgs = @('-m', 'pip', 'install', $TorchSpec, '--index-url', $indexUrl)
if ($Amd) {
    # PyTorch's own index has no ROCm build for Windows. AMD's index has: read on 2026-12-22. It has the DLLs of ROCm in packages.
    $kind = 'rocm'
    $indexUrl = 'https://stable.repo.amd.com/rocm/whl-next/'
    $pipArgs = @('-m', 'pip', 'install', "torch[device-$Amd]==2.15.0+rocm10.2.0", '--index-url', $indexUrl)
}

Step 'PyTorch'
switch ($kind) {
    'cuda' {
        Write-Host "    decision: NVIDIA GPU (nvidia-smi works) -> CUDA wheels ($indexUrl)"
        Write-Host '    download 2.1 GB, 3.2 GB on disk'
        $drv = ''
        if ($smi -and $smiOk) { $drv = [regex]::Match((Get-Out $smi.Source @('--query-gpu=driver_version', '--format=csv,noheader')), '\d+\.\d+').Value }
        if ($drv -and [version]$drv -lt [version]'595.0') {
            Write-Warning "Nvidia driver $drv is older than 595. The GPU search core needs 595 or newer: update the driver from https://www.nvidia.com/drivers"
        }
    }
    'rocm' { Write-Host "    decision: AMD card $Amd -> AMD's ROCm wheels ($indexUrl), 1.7 GB of download, 4.6 GB on disk" }
    'xpu'  {
        $why = if ($gpuName) { "Intel GPU '$gpuName' (driver $gpuDriver)" } else { 'forced by -Xpu / -TorchIndex' }
        Write-Host "    decision: $why -> Intel XPU wheels ($indexUrl)"
        if ($gpuDriver -match '^\d+(\.\d+){1,3}$' -and ([version]$gpuDriver -lt [version]'32.0.101.9175')) {
            Write-Warning "Intel graphics driver $gpuDriver is older than 32.0.101.9175, the version PyTorch's Intel page names as validated. Update it (Intel Driver and Support Assistant, or the laptop maker's page) if torch.xpu is not available afterwards."
        }
    }
    default {
        $why = if ($NoXpu -and $gpuKind -eq 'xpu') { "-NoXpu given although '$gpuName' was found" } elseif ($TorchIndex) { 'CPU build requested' } else { 'no NVIDIA (nvidia-smi) or Intel GPU found' }
        Write-Host "    decision: $why -> CPU wheels ($indexUrl)"
    }
}
Write-Host "    pip command: $Py $($pipArgs -join ' ')"
$torchInfo = ''
if (Test-Path $Py) {
    $torchInfo = Get-Out $Py @('-W', 'ignore', '-c', "import torch; print(torch.__version__); print(int(hasattr(torch, 'xpu') and torch.xpu.is_available())); print(int(torch.cuda.is_available()))")
}
$ti = @($torchInfo -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($ReplaceTorch -and $ti.Count -ge 3) {
    $isKind = $ti[0] -match $(if ($kind -eq 'cuda') { '\+cu\d' } else { "\+$kind" })
    if (-not $isKind) {
        Write-Host "    replacing torch $($ti[0]) with the $kind build"
        Run-It $Py @('-m', 'pip', 'uninstall', '-y', 'torch')
        $ti = @()
    }
} elseif ($ti.Count -lt 3 -and (Test-Path $Py) -and (Test-Quiet $Py @('-m', 'pip', 'show', 'torch'))) {
    Write-Host '    torch is installed but does not start: installing it again'
    $pipArgs += '--force-reinstall'
}
if ($ti.Count -ge 3) {
    $tv = $ti[0]; $tXpu = ($ti[1] -eq '1'); $tCuda = ($ti[2] -eq '1')
    if ($kind -eq 'xpu' -and $tXpu) {
        Skip "torch $tv is installed and torch.xpu.is_available() is True"
    } elseif ($kind -eq 'xpu') {
        if ($tv -match '\+xpu') {
            Write-Warning "torch $tv is an XPU build but sees no Intel GPU. Update the Intel graphics driver (32.0.101.9175 or newer); not reinstalling torch."
            Skip 'XPU build already present'
        } else {
            Write-Warning "torch $tv here has no Intel GPU support, but an Intel GPU is the target. Nothing is uninstalled automatically. To switch, run:"
            Write-Host "      & '$Py' -m pip uninstall -y torch"
            Write-Host "      & '$Py' $($pipArgs -join ' ')"
            Write-Host '    (or delete .work\mamba\envs\pcbroute and run this script again). Continuing with the current torch.'
        }
    } else {
        Skip "torch $tv is already importable in the environment"
    }
} else {
    Run-It $Py $pipArgs
}

Step 'askiff, pytest, matplotlib'
if ((Test-Path $Py) -and (Test-Quiet $Py @('-c', 'import askiff, pytest, matplotlib'))) {
    Skip 'already importable'
} else {
    # A ZIP of one fixed commit: needs no git. Its build reads the version from git, so the variable gives it one.
    $env:SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASKIFF = '0.0.0'
    Run-It $Py @('-m', 'pip', 'install', '-q', 'askiff @ https://github.com/antmicro/askiff/archive/11f1820fa90761f1106159b62a0001d6d979ef99.zip', 'pytest', 'matplotlib')
}

Step "copperway (editable install from $Root)"
Run-It $Py @('-m', 'pip', 'install', '-q', '-e', $Root)

Step 'numba (optional: routing on the CPU is 14-35x faster with it; same routes)'
if (-not $DryRun -and (Test-Quiet $Py @('-c', 'import numba'))) {
    Skip 'numba is already importable'
} elseif ($DryRun) {
    Write-Host "    would run: $Py -m pip install -q numba   (non-fatal: copperway works without it)"
} else {
    try { Run-It $Py @('-m', 'pip', 'install', '-q', 'numba') }
    catch { Write-Warning "numba could not be installed; routing on the CPU stays slow (optional: $Py -m pip install numba)" }
}

if ($kind -eq 'cuda' -or $kind -eq 'rocm') {
    # On native Windows there is no Triton, so this compiled core is the only fast path on the GPU.
    Step 'GPU search core (pcbroute_core, a ready-made file: nothing is built on this PC)'
    $wheel = $CoreWheel
    if (-not $wheel) {
        foreach ($d in (Join-Path $Root 'wheels'), $Root) {
            $w = @(Get-ChildItem -Path $d -Filter 'pcbroute_core-*win_amd64.whl' -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
            if ($w.Count -gt 0) { $wheel = $w[0].FullName; break }
        }
    }
    if ($wheel -and -not (Test-Path -LiteralPath $wheel -PathType Leaf)) { throw "the file $wheel does not exist" }
    if ($wheel) {
        Run-It $Py @('-m', 'pip', 'install', '-q', '--no-deps', '--force-reinstall', $wheel)
    } else {
        Write-Warning 'This folder has no file wheels\pcbroute_core-...-win_amd64.whl. Without it Copperway routes on the CPU. The ZIP file of a copperway release has the file.'
    }
}

if ($kind -eq 'xpu') {
    Step 'Intel GPU check (torch.xpu and the stock-op self-check)'
    if ($DryRun) {
        Write-Host "    would run: $Py -W ignore -m copperway.router.xpu_compat   (only if torch.xpu.is_available())"
    } else {
        $avail = Get-Out $Py @('-W', 'ignore', '-c', "import torch; print(int(hasattr(torch, 'xpu') and torch.xpu.is_available())); print(torch.__version__); print(torch.xpu.get_device_name(0) if hasattr(torch, 'xpu') and torch.xpu.is_available() else '')")
        $av = @($avail -split "`n" | ForEach-Object { $_.Trim() })
        if ($av.Count -ge 2 -and $av[0] -eq '1') {
            Write-Host "    torch $($av[1]) sees the Intel GPU: $($av[2])"
            $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
            $rep = & $Py -W ignore -m copperway.router.xpu_compat 2>&1 | Select-Object -First 3
            $ErrorActionPreference = $old
            $rep | ForEach-Object { Write-Host "    $_" }
            Write-Host '    verdict: XPU works. "shim still needed" is fine: copperway installs it by itself only when this probe finds a wrong op.'
            Write-Host '    next: python scripts\xpu_smoke.py   (routes a test board on XPU and CPU; please send back its summary)'
        } else {
            Write-Warning 'torch.xpu is NOT available. Plain words: PyTorch cannot see the Intel GPU. Usual causes: (1) the Intel graphics driver is older than 32.0.101.9175 or a generic Microsoft driver is active: install the current driver from Intel or the laptop maker and reboot; (2) the CPU build of torch got installed: run the two pip commands printed above under PyTorch; (3) a remote desktop session (no GPU there). copperway still works on the CPU.'
        }
    }
}

Step 'kicad-cli (KiCad 10: reads schematics, final DRC)'
if ($DryRun) {
    Write-Host '    would look for kicad-cli (COPPERWAY_KICAD_CLI, PATH, %ProgramFiles%\KiCad\*\bin, %LocalAppData%\Programs\KiCad\*\bin) and warn if it is missing'
} else {
    $found = & $Py -c "from copperway.verify.drc_kicad import find_kicad_cli as f; print(f() or '')"
    if ($found) { Write-Host "    found: $found" } else {
        Write-Warning 'kicad-cli not found. Install KiCad 10: https://www.kicad.org/download/windows/ (default folder) or `winget install KiCad.KiCad`, or set COPPERWAY_KICAD_CLI to the kicad-cli.exe path. Copperway needs it to read schematics and for the final check.'
    }
}

Write-Host ''
if ($DryRun) {
    Write-Host 'dry run finished: nothing was changed.'
} else {
    Write-Host "installed: micromamba env 'copperway' ($EnvDir), torch, askiff, copperway"
}
if ($kind -eq 'xpu') { Write-Host 'Triton scans on Intel (20-60x fewer rounds on Linux) need MSVC Build Tools + the Level Zero SDK: manual, see docs/platforms/INTEL_XPU.md. Without them the plain path runs.' }
Write-Host "check:  & '$Py' -m copperway.cli check-env"
Write-Host "run:    & '$Py' -m copperway.cli ui          (add --make-shortcut for a Desktop icon)"
