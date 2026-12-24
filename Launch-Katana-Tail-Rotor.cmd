@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoProfile -Command "& .\scripts\Launch-Katana.ps1 -ApplicationArgs @('gui','--preset','tail-rotor')"
if errorlevel 1 pause
