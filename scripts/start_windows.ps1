<#
.SYNOPSIS
  Sets up copperway on Windows the first time, then opens the Copperway page. Start-copperway.cmd calls this script.
.DESCRIPTION
  ASCII only: Windows PowerShell 5.1 reads a file without a BOM in the ANSI code page.
  The script checks the PC before it downloads anything. It needs no administrator rights, no git and no WSL.
  It installs into one folder: COPPERWAY_WORK if you set it, else .work in this folder if Copperway is already
  installed there, else %USERPROFILE%\copperway.
.PARAMETER CheckOnly
  Run the checks, then stop. Nothing is downloaded or changed.
.PARAMETER DryRun
  Run the checks and print the setup steps. Nothing is downloaded or changed.
.PARAMETER Gpu
  Install the PyTorch build for your GPU instead of the CPU build. For an Nvidia card: 2.4 GB of download, 5.4 GB on disk.
.PARAMETER Cpu
  Go back to the CPU build after -Gpu.
.PARAMETER Yes
  Do not wait for Enter before the download.
.PARAMETER NoShortcut
  Do not put the copperway icon on the Desktop.
.PARAMETER ShortcutFolder
  Put the icon in this folder instead of the Desktop.
.PARAMETER NoStart
  Set up, but do not open the page.
.PARAMETER FreeGB
  For tests: the free disk space to assume.
#>
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$DryRun,
    [switch]$Gpu,
    [switch]$Cpu,
    [switch]$Yes,
    [switch]$NoShortcut,
    [string]$ShortcutFolder = '',
    [switch]$NoStart,
    [double]$FreeGB = -1
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Setup = Join-Path $PSScriptRoot 'setup_env.ps1'
$PowerShellExe = Join-Path $PSHOME 'powershell.exe'

function Say($t) { Write-Host $t }
function Good($t) { Write-Host "  [ok]   $t" }
function Note($t) { Write-Host "  [note] $t" }
# Stop-Plain: print the problem and the next step, without a PowerShell stack trace.
function Stop-Plain([string]$Problem, [string[]]$Next) {
    Write-Host ''
    Write-Host "PROBLEM: $Problem" -ForegroundColor Red
    foreach ($n in $Next) { Write-Host "  $n" }
    exit 1
}
# Invoke-Native exe args...: run a program on this console and put its exit code in $script:Code. It returns nothing:
# PowerShell gives a program a pipe instead of the console if the output is captured, and pip then hides its progress bar.
$script:Code = 0
function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments; $script:Code = $LASTEXITCODE } catch { Write-Host $_; $script:Code = 1 } finally { $ErrorActionPreference = $old }
}
function Read-Native([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try {
        $o = (& $Exe @Arguments 2>$null) -join "`n"
        if ($LASTEXITCODE -eq 0) { return $o }
        return ''
    } catch { return '' } finally { $ErrorActionPreference = $old }
}

# --- where things are -------------------------------------------------------------------------------------------------
$Local = Join-Path $Root '.work'
if ($env:COPPERWAY_WORK) { $Work = $env:COPPERWAY_WORK }
elseif (Test-Path (Join-Path $Local 'mamba\envs\pcbroute\python.exe')) { $Work = $Local }
else { $Work = Join-Path $env:USERPROFILE 'copperway' }
$env:COPPERWAY_WORK = $Work                       # setup_env.ps1 uses the same folder
$Py = Join-Path $Work 'mamba\envs\pcbroute\python.exe'
$DoneFile = Join-Path $Work 'setup-complete.txt'

# The install is complete for this folder and these setup files. A new or moved copperway folder runs the setup again.
# The setup skips the parts that are already there.
$files = @(foreach ($f in 'scripts\setup_env.ps1', 'scripts\env-lite.yml', 'pyproject.toml') { (Get-FileHash (Join-Path $Root $f)).Hash })
$CoreWheel = @(Get-ChildItem -Path (Join-Path $Root 'wheels') -Filter 'pcbroute_core-*win_amd64.whl' -File -ErrorAction SilentlyContinue)
if ($CoreWheel.Count -gt 0) { $files += (Get-FileHash $CoreWheel[0].FullName).Hash }
$stamp = "$Root|$($files -join '|')"
$done = @(); if (Test-Path $DoneFile) { $done = @(Get-Content $DoneFile -Encoding UTF8) }
$hadGpu = $done -contains 'gpu'
$wantGpu = [bool](($Gpu -or $hadGpu) -and -not $Cpu)
$switching = [bool](($Gpu -and -not $hadGpu) -or ($Cpu -and $hadGpu))     # the other PyTorch build is needed

# Find-Nvidia: @(name, driver version) of the first Nvidia card, or an empty list. The driver installs nvidia-smi.
function Find-Nvidia {
    $smi = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue
    if (-not $smi) { return @() }
    $line = @((Read-Native $smi.Source @('--query-gpu=name,driver_version', '--format=csv,noheader')) -split "`n")[0]
    $p = @($line -split ',' | ForEach-Object { $_.Trim() })
    if ($p.Count -ge 2 -and $p[1] -match '^\d+\.\d+') { return $p }
    return @()
}

function Find-KiCad {
    $c = @()
    if ($env:COPPERWAY_KICAD_CLI) { $c += $env:COPPERWAY_KICAD_CLI }
    $onPath = Get-Command 'kicad-cli.exe' -ErrorAction SilentlyContinue
    if ($onPath) { $c += $onPath.Source }
    $dirs = @()
    foreach ($b in $env:ProgramFiles, $env:ProgramW6432, ${env:ProgramFiles(x86)}, $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Programs' })) {
        if ($b -and (Test-Path (Join-Path $b 'KiCad'))) {
            $dirs += @(Get-ChildItem (Join-Path $b 'KiCad') -Directory | Where-Object { $_.Name -match '^\d+(\.\d+)+$' })
        }
    }
    foreach ($d in ($dirs | Sort-Object { [version]$_.Name } -Descending)) { $c += (Join-Path $d.FullName 'bin\kicad-cli.exe') }
    foreach ($x in $c) { if (Test-Path -LiteralPath $x -PathType Leaf) { return $x } }
    return ''
}

function Test-ThisPC {
    Say 'Checking this PC:'
    if (-not [Environment]::Is64BitOperatingSystem) { Stop-Plain 'This is 32-bit Windows. Copperway needs 64-bit Windows 10 or 11.' @() }
    if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { Note 'This PC has an ARM processor. Nobody has tried copperway on one.' }

    $cli = Find-KiCad
    $kicadNext = @('1. Install KiCad 10 from https://www.kicad.org/download/windows/ and keep the folder that it suggests.',
        '2. Start Start-copperway.cmd again.',
        'Is KiCad 10 in a different folder? Press the Windows key, type cmd, press Enter. Then run this line with your folder:',
        '  setx COPPERWAY_KICAD_CLI "D:\KiCad\10.0\bin\kicad-cli.exe"')
    if (-not $cli) { Stop-Plain 'KiCad 10 was not found. Copperway uses it to read the schematic and to check the board.' $kicadNext }
    $v = [regex]::Match((Read-Native $cli @('--version')), '\d+(\.\d+)+').Value
    if (-not $v) { Stop-Plain "KiCad does not start: $cli" @('Open KiCad once by hand. If it does not open, install KiCad 10 again.') }
    if ([int]($v -split '\.')[0] -lt 10) { Stop-Plain "KiCad $v was found, but Copperway needs KiCad 10." $kicadNext }
    Good "KiCad $v"

    $haveEnv = Test-Path $Py
    # GPU build: 5.4 GB installed, and up to 4.2 GB for the download while it installs (measured 2026-12-22)
    $needGB = if ($haveEnv -and -not $switching -and -not $script:chosenGpu) { 1 } elseif ($wantGpu) { 10 } else { 4 }
    $free = $FreeGB
    if ($free -lt 0) {
        try { $free = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Work)))).AvailableFreeSpace / 1GB } catch { $free = -1 }
    }
    if ($free -lt 0) { Note "The free space for $Work could not be read. The setup needs $needGB GB." }
    elseif ($free -lt $needGB) {
        Stop-Plain ("Only {0:n1} GB is free on the drive of {1}. The setup needs {2} GB." -f $free, $Work, $needGB) @(
            'Free some space, then start Start-copperway.cmd again.',
            'To use a different drive, press the Windows key, type cmd, press Enter, and run this line:',
            '  setx COPPERWAY_WORK "D:\copperway"')
    } else { Good ("{0:n0} GB of free disk space ({1} GB needed)" -f $free, $needGB) }

    # The longest file name inside the package folder is 217 characters (measured 2026-12-20). Windows allows 259 by default.
    $long = 0
    try { $long = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -ErrorAction Stop).LongPathsEnabled } catch { }
    if (-not $haveEnv -and $long -ne 1 -and ($Work.Length + 2 + 217) -gt 259) {
        Stop-Plain "The folder name $Work is too long for Windows." @(
            'Press the Windows key, type cmd, press Enter, and run this line. Then start Start-copperway.cmd again:',
            '  setx COPPERWAY_WORK "C:\copperway"')
    }
    if ($env:OneDrive -and $Work.StartsWith($env:OneDrive, [StringComparison]::OrdinalIgnoreCase)) {
        Note "$Work is in OneDrive. OneDrive will upload the whole install. Use a different folder if you can."
    }
}

# --- 1. already installed: open the page ------------------------------------------------------------------------------
$ready = $false
if (($done -contains $stamp) -and -not $switching -and (Test-Path $Py)) {
    Push-Location $Root
    $ready = (Read-Native $Py @('-W', 'ignore', '-c', 'import torch, askiff, copperway; print(1)')).Trim() -eq '1'
    Pop-Location
    if (-not $ready) { Say 'A part of Copperway is damaged or missing. The setup repairs it now.' }
}

if ($CheckOnly -or $DryRun -or -not $ready) {
    # --- 2. checks, before any download -------------------------------------------------------------------------------
    Test-ThisPC
    if ($CheckOnly) { Say ''; Say "Checks passed. Install folder: $Work"; exit 0 }

    $setupArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Setup)
    if (-not $wantGpu -and -not $Cpu -and -not $DryRun) {     # an Nvidia card: offer the GPU build once, the CPU build stays the default
        $nv = @(Find-Nvidia)
        if ($nv.Count -ge 2 -and $CoreWheel.Count -gt 0) {
            Say ''
            Say "This PC has an Nvidia card: $($nv[0]), driver $($nv[1])."
            Say '  Copperway can use it. The GPU build needs 2.4 GB of download and 5.4 GB of disk space.'
            Say '  The CPU build needs 0.4 GB of download and 2.6 GB of disk space.'
            Say '  The GPU helps on large boards. Small boards take a few seconds on the CPU too.'
            Say '  The GPU build is new on Windows without WSL. Nobody has measured its speed there yet.'
            if ([version]([regex]::Match($nv[1], '^\d+\.\d+').Value) -lt [version]'595.0') {
                Say '  Your driver is too old for the GPU build. It needs 595 or newer: https://www.nvidia.com/drivers'
                Say '  After the update, run: Start-copperway.cmd -Gpu'
            } elseif ($Yes) { Say '  To use the card, run: Start-copperway.cmd -Gpu' }
            else {
                $a = Read-Host 'Press Enter for the CPU build, or type G and press Enter for the GPU build'
                if ("$a".Trim() -eq 'G') { $script:chosenGpu = $true; $wantGpu = $true; Test-ThisPC }
            }
        }
    }
    if ($wantGpu) { $setupArgs += '-ReplaceTorch' } else { $setupArgs += @('-TorchIndex', 'cpu') }
    if ($Cpu -and $hadGpu) { $setupArgs += '-ReplaceTorch' }
    if ($DryRun) {
        Invoke-Native $PowerShellExe ($setupArgs + '-DryRun')
        exit $script:Code
    }
    Say ''
    Say 'The first start sets up copperway. You do this only once.'
    if ($wantGpu) { Say '  Download: about 2.4 GB. Disk space used: about 5.4 GB (with GPU support).' } else { Say '  Download: about 0.4 GB. Disk space used: about 2.6 GB.' }
    Say "  Install folder: $Work"
    Say '  It changes no Windows settings. To remove copperway later, delete that folder.'
    Say '  You may see a warning about package scripts. It is normal: it comes from the package tool.'
    if (-not $Yes) { [void](Read-Host 'Press Enter to start, or close this window to cancel') }

    # --- 3. setup -----------------------------------------------------------------------------------------------------
    # The old mark goes away first, so that a setup that stops halfway is never taken for a complete one.
    if (Test-Path $DoneFile) { Remove-Item -LiteralPath $DoneFile -Force }
    Invoke-Native $PowerShellExe $setupArgs
    if ($script:Code -ne 0) {
        Stop-Plain 'The setup did not finish. The lines above show the step that failed.' @(
            '1. Check your internet connection.',
            '2. Start Start-copperway.cmd again. It keeps the finished steps.',
            'If it fails at the same step again: a company network or an antivirus program can block the download.',
            'Copy the text of this window into a bug report.')
    }

    # --- 4. check the result ------------------------------------------------------------------------------------------
    Push-Location $Root
    Say ''
    Invoke-Native $Py @('-W', 'ignore', '-m', 'copperway.ui.doctor')
    $numba = (Read-Native $Py @('-c', 'import numba; print(1)')).Trim() -eq '1'
    Pop-Location
    if ($script:Code -ne 0) { Stop-Plain 'Copperway is installed, but a check failed.' @('Do the step after "->" in each line marked FAIL. Then start Start-copperway.cmd again.') }
    if (-not $numba) { Note 'The package numba is missing. copperway works, but routing on the CPU is many times slower.' }
    $mark = @($stamp); if ($wantGpu) { $mark += 'gpu' }
    $mark | Out-File -LiteralPath $DoneFile -Encoding utf8

    if (-not $NoShortcut) {
        $a = @('-m', 'copperway.cli', 'ui', '--make-shortcut')
        if ($ShortcutFolder) { $a += @('--dest', $ShortcutFolder) }
        Push-Location $Root
        Invoke-Native $Py $a
        if ($script:Code -ne 0) { Note 'The Desktop icon could not be made. Use Start-copperway.cmd instead.' }
        Pop-Location
    }
}

# --- 5. open the page -------------------------------------------------------------------------------------------------
if ($NoStart) { Say 'Copperway is ready.'; exit 0 }
Say ''
Say 'Copperway opens in your browser. Keep this window open while you use it. Close it to stop copperway.'
$env:PYTHONUTF8 = '1'
Push-Location $Root
Invoke-Native $Py @('-m', 'copperway.cli', 'ui')
Pop-Location
exit $script:Code
