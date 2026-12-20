@echo off
rem Double-click this file: it sets up pcbroute the first time, then opens the pcbroute page in your browser.
rem ExecutionPolicy Bypass applies only to this one process. No system setting changes.
title pcbroute
if not exist "%~dp0scripts\start_windows.ps1" echo Extract the whole ZIP file first: right-click it and select Extract All. Then start this file in the extracted folder.
if not exist "%~dp0scripts\start_windows.ps1" pause
if not exist "%~dp0scripts\start_windows.ps1" exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_windows.ps1" %*
set PCBROUTE_EXIT=%errorlevel%
if not "%PCBROUTE_EXIT%"=="0" echo.
if not "%PCBROUTE_EXIT%"=="0" echo pcbroute stopped. Read the message above. You can start this file again: it keeps the finished steps.
if not "%PCBROUTE_EXIT%"=="0" pause
exit /b %PCBROUTE_EXIT%
