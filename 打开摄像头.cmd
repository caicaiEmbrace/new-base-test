@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-camera.ps1"
if errorlevel 1 pause
