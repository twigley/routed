@echo off
rem Double-click this file: it sets up copperway the first time, then opens the Copperway page in your browser.
rem ExecutionPolicy Bypass applies only to this one process. No system setting changes.
title copperway
if not exist "%~dp0scripts\start_windows.ps1" echo Extract the whole ZIP file first: right-click it and select Extract All. Then start this file in the extracted folder.
if not exist "%~dp0scripts\start_windows.ps1" pause
if not exist "%~dp0scripts\start_windows.ps1" exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_windows.ps1" %*
set COPPERWAY_EXIT=%errorlevel%
if not "%COPPERWAY_EXIT%"=="0" echo.
if not "%COPPERWAY_EXIT%"=="0" echo Copperway stopped. Read the message above. You can start this file again: it keeps the finished steps.
if not "%COPPERWAY_EXIT%"=="0" pause
exit /b %COPPERWAY_EXIT%
