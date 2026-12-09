<#
.SYNOPSIS
  Sudo-free (no administrator) lite setup of pcbroute on native Windows 10/11. The equivalent of scripts/setup_env.sh.
.DESCRIPTION
  Untested on a real native Windows machine (see docs/NATIVE_WINDOWS.md). ASCII only on purpose: Windows PowerShell 5.1
  reads a BOM-less file in the ANSI code page.

    .\scripts\setup_env.ps1            LITE: micromamba env, PyTorch (CUDA build if nvidia-smi works, else CPU), askiff,
                                       pcbroute, a kicad-cli check. Enough for `pcbroute auto` with the GPU router.
    .\scripts\setup_env.ps1 -DryRun    print what each step would do; downloads and installs nothing

  Re-running is safe: finished steps are skipped.
  -WithEngine is NOT supported on Windows: the KiCad 9 routing engine build is Linux-only (use WSL2 for the older
  --router portfolio).
  If scripts are blocked:  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_env.ps1
.PARAMETER CudaIndex
  PyTorch CUDA wheel index suffix, default cu128 (https://download.pytorch.org/whl/cu128). Change it if your driver is
  too old (cu126) or to follow the selector on https://pytorch.org/get-started/locally/.
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$WithEngine,
    [string]$CudaIndex = 'cu128'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow with the progress bar (Windows PowerShell 5.1)
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

if ($WithEngine) {
    Write-Error "-WithEngine is not supported on Windows: the KiCad 9 routing engine build is Linux-only. The GPU router (the default) does not need it. For the older --router portfolio use WSL2 (scripts/setup_env.sh --with-engine)."
    exit 2
}
if ($PSVersionTable.PSVersion.Major -lt 5) { Write-Error 'PowerShell 5.1 or newer is needed.'; exit 2 }

$Root = Split-Path -Parent $PSScriptRoot
$Work = if ($env:PCBROUTE_WORK) { $env:PCBROUTE_WORK } else { Join-Path $Root '.work' }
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
Write-Host 'mode: lite (GPU router only; the KiCad 9 engine is not available on Windows)'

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
    Run-It 'tar.exe' @('-xf', $tmp, '-C', $x)            # bsdtar ships with Windows 10 1803+ and reads .tar.bz2
    Move-Item -Force (Join-Path $x 'Library\bin\micromamba.exe') $MM
    Remove-Item -Recurse -Force $x
    Remove-Item -Force $tmp
}

Step "environment 'pcbroute' (Python 3.12)"
if (Test-Path $Py) {
    Skip "already at $EnvDir"
} else {
    Run-It $MM @('create', '-y', '-f', (Join-Path $Root 'scripts\env-lite.yml'))
}

Step 'PyTorch'
if ((Test-Path $Py) -and (Test-Quiet $Py @('-c', 'import torch'))) {
    Skip 'torch is already importable in the environment'
} else {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($smi -and (Test-Quiet $smi.Source @('-L'))) {
        Write-Host "    NVIDIA GPU found: CUDA build from the $CudaIndex index"
        Run-It $Py @('-m', 'pip', 'install', '-q', 'torch', '--index-url', "https://download.pytorch.org/whl/$CudaIndex")
    } else {
        Write-Host '    no NVIDIA GPU found (nvidia-smi): CPU build (works, slower). Intel XPU on Windows: see docs/INTEL_XPU.md, not set up here.'
        Run-It $Py @('-m', 'pip', 'install', '-q', 'torch', '--index-url', 'https://download.pytorch.org/whl/cpu')
    }
}

Step 'askiff, pytest, matplotlib'
if ((Test-Path $Py) -and (Test-Quiet $Py @('-c', 'import askiff, pytest, matplotlib'))) {
    Skip 'already importable'
} else {
    if (-not $DryRun -and -not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Error 'git is needed to install askiff: winget install Git.Git (then open a new terminal)'
        exit 1
    }
    Run-It $Py @('-m', 'pip', 'install', '-q', 'git+https://github.com/antmicro/askiff.git', 'pytest', 'matplotlib')
}

Step "pcbroute (editable install from $Root)"
Run-It $Py @('-m', 'pip', 'install', '-q', '-e', $Root)

Step 'kicad-cli (KiCad 10: reads schematics, final DRC)'
if ($DryRun) {
    Write-Host '    would look for kicad-cli (PCBROUTE_KICAD_CLI, PATH, %ProgramFiles%\KiCad\*\bin, %LocalAppData%\Programs\KiCad\*\bin) and warn if it is missing'
} else {
    $found = & $Py -c "from pcbroute.verify.drc_kicad import find_kicad_cli as f; print(f() or '')"
    if ($found) { Write-Host "    found: $found" } else {
        Write-Warning 'kicad-cli not found. Install KiCad 10: https://www.kicad.org/download/windows/ (default folder) or `winget install KiCad.KiCad`, or set PCBROUTE_KICAD_CLI to the kicad-cli.exe path. pcbroute needs it to read schematics and for the final check.'
    }
}

Write-Host ''
if ($DryRun) {
    Write-Host 'dry run finished: nothing was changed.'
} else {
    Write-Host "installed: micromamba env 'pcbroute' ($EnvDir), torch, askiff, pcbroute"
}
Write-Host 'KiCad 9 routing engine: not available on Windows (only --router portfolio needs it; use WSL2 for that).'
Write-Host "check:  & '$Py' -m pcbroute.cli check-env"
Write-Host "run:    & '$Py' -m pcbroute.cli ui          (add --make-shortcut for a Desktop icon)"
