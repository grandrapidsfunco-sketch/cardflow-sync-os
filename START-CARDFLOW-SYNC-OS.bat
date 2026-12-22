@echo off
cd /d %~dp0
title CardFlow Sync OS
python start_all.py
if errorlevel 1 (
  echo.
  echo If it says Python was not found, install Python from python.org
  echo and check "Add python.exe to PATH", then double-click this file again.
  pause
  exit /b 1
)
echo.
echo Done. Dashboard should be open in your browser.
timeout /t 5 >nul
