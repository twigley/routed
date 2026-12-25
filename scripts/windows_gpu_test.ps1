<#
.SYNOPSIS
  Tests copperway with an Nvidia card on native Windows: a new install in its own folder, then scripts\gpu_test.py.
.DESCRIPTION
  One command, in the folder of the ZIP file:
      powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows_gpu_test.ps1
  It needs KiCad 10, an Nvidia driver 595 or newer, 10 GB of free disk space and 2.4 GB of download. It needs no administrator
  rights and changes no Windows settings. The results are in gpu-test-results. ASCII only: Windows PowerShell 5.1.
.PARAMETER Folder
  Where to install. Default: %USERPROFILE%\copperway-gpu-test. Delete it after the test.
.PARAMETER Quick
  Two small boards only.
.PARAMETER Reference
  tracks.json from the WSL2 test of the same PC.
#>
[CmdletBinding()]
param([string]$Folder = (Join-Path $env:USERPROFILE 'copperway-gpu-test'), [switch]$Quick, [string]$Reference = '')
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Results = Join-Path $Root 'gpu-test-results'
New-Item -ItemType Directory -Force -Path $Results | Out-Null
$smi = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue
if (-not $smi) { Write-Host 'PROBLEM: nvidia-smi was not found. Install the Nvidia driver from https://www.nvidia.com/drivers, then start again.'; exit 1 }
& $smi.Source '--query-gpu=name,driver_version' '--format=csv,noheader'

$env:COPPERWAY_WORK = $Folder
$Py = Join-Path $Folder 'mamba\envs\pcbroute\python.exe'
$t = Get-Date
$log = Join-Path $Results 'windows-setup.txt'
Write-Host "Installing the GPU build into $Folder (2.4 GB of download). The log is $log"
$old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
& (Join-Path $PSHOME 'powershell.exe') -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'setup_env.ps1') -TorchIndex cu132 -ReplaceTorch 2>&1 | Out-File -FilePath $log -Encoding utf8   # (`*>` writes UTF-16 in PowerShell 5.1)
$code = $LASTEXITCODE
if ($code -ne 0 -or -not (Test-Path $Py)) { Get-Content $log -Tail 15; Write-Host 'PROBLEM: the setup failed. Start the same command again: it keeps the finished steps.'; exit 1 }
$gb = [math]::Round((Get-ChildItem $Folder -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1e9, 1)
"setup: $([int]((Get-Date) - $t).TotalSeconds) s, $gb GB on disk" | Tee-Object -FilePath (Join-Path $Results 'windows-setup-size.txt')

$a = @('-W', 'ignore', (Join-Path $PSScriptRoot 'gpu_test.py'))
if ($Quick) { $a += '--quick' }
if ($Reference) { $a += @('--reference', $Reference) }
Push-Location $Root
& $Py @a
$code = $LASTEXITCODE
Pop-Location
$ErrorActionPreference = $old
exit $code
