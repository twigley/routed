@echo off
rem Double-click this file: it tests copperway on the AMD graphics card of this PC. Everything stays in this folder.
rem ExecutionPolicy Bypass applies only to this one process. No system setting changes.
title Copperway AMD test
if not exist "%~dp0scripts\windows_amd_test.ps1" echo Extract the whole ZIP file first: right-click it and select Extract All. Then start this file in the extracted folder.
if not exist "%~dp0scripts\windows_amd_test.ps1" pause
if not exist "%~dp0scripts\windows_amd_test.ps1" exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows_amd_test.ps1" %*
set COPPERWAY_EXIT=%errorlevel%
echo.
pause
exit /b %COPPERWAY_EXIT%
