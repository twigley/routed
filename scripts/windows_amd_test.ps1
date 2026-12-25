<#
.SYNOPSIS
  Tests copperway on an AMD graphics card on native Windows. Test-AMD.cmd starts it.
.DESCRIPTION
  It checks the card, the driver and Windows before any download. It installs everything into the folder .work next to the
  scripts folder, then runs scripts\amd_session.py. It needs no administrator rights and changes no Windows settings.
  ASCII only: Windows PowerShell 5.1 reads a file without a BOM in the ANSI code page.
.PARAMETER CheckOnly
  Run the checks, then stop. Nothing is downloaded.
.PARAMETER Yes
  Do not wait for keys. A card that is not on AMD's list still stops the test, unless you give -Risk.
.PARAMETER Risk
  Go on with a card that is not on AMD's list for Windows.
.PARAMETER Fresh
  Run the steps that passed before again.
.PARAMETER FactsFile
  For tests: a JSON file with the facts of a PC in place of this one: {"Cards":[{"Name":"...","Driver":"26.11.2"}],"Build":26200,"FreeGB":100}
#>
[CmdletBinding()]
param([switch]$CheckOnly, [switch]$Yes, [switch]$Risk, [switch]$Fresh, [string]$FactsFile = '')
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Work = Join-Path $Root '.work'
$Py = Join-Path $Work 'mamba\envs\pcbroute\python.exe'

function Say($t) { Write-Host $t }
function Good($t) { Write-Host "  [ok]   $t" }
function Note($t) { Write-Host "  [note] $t" -ForegroundColor Yellow }
function Stop-Plain([string]$Problem, [string[]]$Next) {
    Say ''; Write-Host "STOPPED: $Problem" -ForegroundColor Red
    foreach ($n in $Next) { Say "  $n" }
    exit 1
}

# Get-Gfx name: @(architecture, 'listed' | 'unlisted') of an AMD card or processor graphics, or an empty list.
# 'listed' = on AMD's compatibility matrix of ROCm 10.2.0 for Windows (read on 2026-12-22). The first match counts.
function Get-Gfx([string]$Name) {
    $table = @(
        @('RX 90[78]0|R9[67]00', 'gfx1201', 'listed'), @('RX 90[56]0', 'gfx1200', 'listed'),
        @('RX 7800M|RX 7[78]00 XT|RX 7700\b(?!S)|W7700', 'gfx1101', 'listed'), @('RX 79\d0|W7[89]00', 'gfx1100', 'listed'),
        @('RX 7[67]\d0|W7[56]00', 'gfx1102', 'listed'),
        @('80[456]0S', 'gfx1151', 'listed'), @('8[89]0M', 'gfx1150', 'listed'), @('8[46]0M', 'gfx1152', 'listed'), @('7[468]0M', 'gfx1103', 'listed'),
        @('W6800', 'gfx1030', 'listed'), @('RX 68\d0M', 'gfx1031', 'unlisted'), @('RX 6[89]\d0', 'gfx1030', 'unlisted'), @('RX 67\d0|W6700', 'gfx1031', 'unlisted'),
        @('RX 66\d0|W6600', 'gfx1032', 'unlisted'), @('RX 6[345]00|W6[345]00', 'gfx1034', 'unlisted'))
    foreach ($t in $table) { if ($Name -match $t[0]) { return @($t[1], $t[2]) } }
    return @()
}

# --- the facts of this PC: AMD cards with the Adrenalin version, the Windows build, the free space -------------------
if ($FactsFile) { $facts = Get-Content -Raw $FactsFile | ConvertFrom-Json }
else {
    $cards = @()
    foreach ($k in @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' -ErrorAction SilentlyContinue)) {
        $p = Get-ItemProperty $k.PSPath -ErrorAction SilentlyContinue
        if ($p.ProviderName -match 'Advanced Micro Devices|AMD|ATI') { $cards += [pscustomobject]@{ Name = [string]$p.DriverDesc; Driver = [string]$p.RadeonSoftwareVersion } }
    }
    try {   # the registry can keep old cards: count only those that Windows shows now
        $now = @(Get-CimInstance Win32_VideoController -ErrorAction Stop | ForEach-Object { $_.Name })
        $cards = @($cards | Where-Object { $now -contains $_.Name })
    } catch { }
    $free = -1
    try { $free = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB } catch { }
    $facts = [pscustomobject]@{ Cards = $cards; Build = [Environment]::OSVersion.Version.Build; FreeGB = $free }
}

Say 'Test of copperway on an AMD graphics card'
Say ''
Say 'Checking this PC. Nothing is downloaded yet.'
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Plain 'This is 32-bit Windows. The test needs 64-bit Windows 11.' @() }

$known = @(foreach ($c in @($facts.Cards)) {
        $g = @(Get-Gfx $c.Name)
        if ($g.Count -eq 2) { [pscustomobject]@{ Name = $c.Name; Driver = $c.Driver; Gfx = $g[0]; Listed = ($g[1] -eq 'listed'); Small = ($c.Name -match '\d{3}[MS]\b' -and $c.Name -notmatch 'RX') } }
    })
if (@($facts.Cards).Count -eq 0) {
    Stop-Plain 'No AMD graphics card with an AMD driver was found.' @('Is there an AMD card? Install the driver "AMD Software: Adrenalin Edition" from https://www.amd.com/support, then start again.')
}
if ($known.Count -eq 0) {
    Stop-Plain "This AMD card is too old, or this test does not know it: $(@($facts.Cards | ForEach-Object { $_.Name }) -join ', ')" @(
        'The test needs a Radeon RX 7000 or RX 9000 card, or a Ryzen processor with 740M or newer graphics.')
}
$card = @($known | Sort-Object Small, @{ Expression = { -not $_.Listed } })[0]      # a real card before processor graphics
if ($card.Listed) { Good "$($card.Name) ($($card.Gfx)): AMD lists it for ROCm 10.2 on Windows" }
if ($card.Small) { Note 'These are the graphics inside the processor. The test works on them, but it is slow and shares the memory of the PC.' }

$v = [regex]::Match([string]$card.Driver, '^\d+\.\d+(\.\d+)?').Value
if (-not $v) { Note 'The version of the Adrenalin driver could not be read. The test needs 26.11.2 or newer: see AMD Software, Settings, System.' }
elseif ([version]$v -lt [version]'26.11.2') {
    Stop-Plain "The Adrenalin driver $v is too old. The test needs 26.11.2 or newer." @('Update it in AMD Software, or from https://www.amd.com/support. Restart the PC, then start this file again.')
} else { Good "Adrenalin driver $v" }

if ($facts.Build -lt 22000) { Stop-Plain "This is Windows 10 (build $($facts.Build)). AMD supports ROCm 10.2 on Windows 11 only." @() }
if ($facts.Build -lt 26200) { Note "Windows build $($facts.Build): AMD names Windows 11 25H2 (build 26200). An older Windows 11 may work." } else { Good "Windows 11, build $($facts.Build)" }

$have = Test-Path $Py
$need = if ($have) { 2 } else { 11 }      # measured 2026-12-22: 6.8 GB installed, 2.0 GB of download, and room to unpack
if ($facts.FreeGB -ge 0 -and $facts.FreeGB -lt $need) { Stop-Plain ("Only {0:n1} GB is free on this drive. The test needs {1} GB." -f $facts.FreeGB, $need) @('Free some space, or move this folder to another drive.') }
if ($facts.FreeGB -ge 0) { Good ("{0:n0} GB of free disk space ({1} GB needed)" -f $facts.FreeGB, $need) }
$long = 0
try { $long = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -ErrorAction Stop).LongPathsEnabled } catch { }
if (-not $have -and $long -ne 1 -and ($Work.Length + 2 + 217) -gt 259) {
    Stop-Plain "The folder name is too long for Windows: $Root" @('Move the folder to a short place, for example C:\copperway-amd, and start it there.')
}
if ($env:OneDrive -and $Root.StartsWith($env:OneDrive, [StringComparison]::OrdinalIgnoreCase)) {
    Stop-Plain 'This folder is in OneDrive, which would upload several GB.' @('Move the folder to a place outside OneDrive, for example C:\copperway-amd, and start it there.')
}
$wheel = @(Get-ChildItem (Join-Path $Root 'wheels'), $Root -Filter 'pcbroute_core-*win_amd64.whl' -File -ErrorAction SilentlyContinue)
if ($wheel.Count -eq 0) { Stop-Plain 'The file wheels\pcbroute_core-...-win_amd64.whl is missing.' @('Download the ZIP file of the AMD test again, and extract all of it.') }

if (-not $card.Listed) {
    Say ''
    Note "$($card.Name) ($($card.Gfx)) is NOT on AMD's list for ROCm 10.2 on Windows."
    Say '  AMD publishes files for it, but it does not promise that they work. The test can fail, freeze the screen or restart the PC.'
    Say '  You go on at your own risk.'
    if (-not $Risk) {
        if ($Yes -or $CheckOnly) { Stop-Plain 'The card is not on the list.' @('To try it at your own risk, start: Test-AMD.cmd -Risk') }
        if ("$(Read-Host 'Type TRY and press Enter to go on, or only press Enter to stop')".Trim() -ne 'TRY') { Stop-Plain 'You stopped the test. Nothing was downloaded.' @() }
    }
}
if ($CheckOnly) { Say ''; Say 'Checks passed. Nothing was downloaded.'; exit 0 }

Say ''
Write-Host 'WARNING: save your work and close other programs now.' -ForegroundColor Yellow
Say '  The test uses the graphics card heavily. The screen can stutter, go black for some seconds, or freeze.'
Say '  After a freeze you must restart the PC. Then start this file again: it goes on where it stopped.'
Say ''
if (-not $have) { Say 'Download: 2.0 GB. Disk space: 6.8 GB, all of it in this folder.' }
Say 'Time: about 10 minutes of set-up, then 30 to 60 minutes. You can leave the PC alone. Connect the charger of a laptop.'
Say 'Nothing is uploaded. To remove everything later, delete this folder.'
if (-not $Yes) { [void](Read-Host 'Press Enter to start, or close this window to cancel') }

# --- set-up, all of it inside this folder ----------------------------------------------------------------------------
$env:COPPERWAY_WORK = $Work
$env:NUMBA_CACHE_DIR = Join-Path $Work 'numba-cache'
$env:AMD_COMGR_CACHE_DIR = Join-Path $Work 'comgr-cache'
$env:PIP_NO_CACHE_DIR = '1'
$env:PIP_NO_WARN_SCRIPT_LOCATION = '0'   # (pip reads it the other way round: 0 = no warnings)
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:PYTHONUTF8 = '1'
$Results = Join-Path $Root 'amd-results'
New-Item -ItemType Directory -Force -Path $Work, $Results | Out-Null
$log = Join-Path $Results 'setup.txt'
$ps = Join-Path $PSHOME 'powershell.exe'
$ErrorActionPreference = 'Continue'
if (-not (Test-Path (Join-Path $Work 'amd-setup-complete.txt'))) {
    Say ''; Say 'Installing. This window shows the progress. The full text is also in amd-results\setup.txt'
    # the package tools keep their notes and temporary files in this folder too
    $keep = @{}; foreach ($n in 'USERPROFILE', 'TEMP', 'TMP') { $keep[$n] = [Environment]::GetEnvironmentVariable($n) }
    foreach ($n in 'home', 'tmp') { New-Item -ItemType Directory -Force -Path (Join-Path $Work $n) | Out-Null }
    $env:USERPROFILE = Join-Path $Work 'home'; $env:TEMP = Join-Path $Work 'tmp'; $env:TMP = $env:TEMP
    & $ps -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'setup_env.ps1') -Amd $card.Gfx 2>&1 |
        ForEach-Object { $m = if ($_ -is [Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }; $m.Replace($keep['USERPROFILE'], '~') } |
        Tee-Object -FilePath $log
    $code = $LASTEXITCODE
    foreach ($n in $keep.Keys) { Set-Item "env:$n" $keep[$n] }
    if ($code -ne 0 -or -not (Test-Path $Py)) {
        Stop-Plain 'The set-up did not finish.' @('1. Check your internet connection. 2. Start Test-AMD.cmd again: it keeps the finished steps.', "If it fails again, send the file $log")
    }
    Set-Content -Path (Join-Path $Work 'amd-setup-complete.txt') -Value $card.Gfx -Encoding Ascii
}

# --- which of several AMD chips: the numbers of PyTorch, not those of Windows ----------------------------------------
if (-not $env:HIP_VISIBLE_DEVICES) {
    $list = @(& $Py -W ignore -c "import torch; [print(i, torch.cuda.get_device_properties(i).gcnArchName.split(':')[0]) for i in range(torch.cuda.device_count())]" 2>$null)
    $hit = @($list | Where-Object { ($_ -split ' ')[1] -eq $card.Gfx })
    if ($list.Count -gt 1 -and $hit.Count -gt 0) { $env:HIP_VISIBLE_DEVICES = ($hit[0] -split ' ')[0]; Say "Using chip $($env:HIP_VISIBLE_DEVICES) of $($list.Count): $($card.Name)" }
}

# --- the test ---------------------------------------------------------------------------------------------------------
Say ''
$a = @('-W', 'ignore', (Join-Path $PSScriptRoot 'amd_session.py'), 'short', '--minutes', '90')
if ($Fresh) { $a += '--fresh' }
Push-Location $Root
& $Py @a
$code = $LASTEXITCODE
Pop-Location
$zip = @(Get-ChildItem $Results -Filter 'amd-*.zip' -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
Say ''
if ($zip.Count -gt 0) {
    Write-Host 'The test is finished. Thank you! Please send this one file:' -ForegroundColor Green
    Say "  $($zip[0].FullName)"
    Say 'A failed step is a useful result too. The file holds no user name, computer name or serial number. You can open it and look.'
    Say 'To remove everything, delete this folder.'
    if (-not $Yes) { Start-Process explorer.exe "/select,`"$($zip[0].FullName)`"" }
} else { Say "The test made no results file. Please send the text of this window and $log" }
exit $code
