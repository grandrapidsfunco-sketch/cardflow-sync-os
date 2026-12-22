@echo off
cd /d %~dp0
title CardFlow Sync OS - live CardFlow
echo CardFlow Sync OS - live CardFlow
echo First time only: you will type the pairing code from
echo CardFlow More/Admin settings. After that, no typing.
echo.
python start_all.py
if errorlevel 1 (
  echo.
  echo If it says Python was not found, install Python from python.org
  echo and check "Add python.exe to PATH", then double-click this file again.
  echo Otherwise read the plain-words message above and follow it.
  pause
  exit /b 1
)
echo.
echo Done. Dashboard should be open in your browser.
echo Sync OS keeps polling live CardFlow in the background.
timeout /t 5 >nul
