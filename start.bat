@echo off
chcp 65001 >nul
title Tabletop Engine
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
if errorlevel 1 (
  echo.
  echo Setup failed - see the message above.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
pause
