@echo off
REM Double-click installer for LinkedIn Apply.
REM Runs install.ps1 with a relaxed execution policy for this process only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
