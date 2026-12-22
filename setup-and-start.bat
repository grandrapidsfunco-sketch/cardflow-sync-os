@echo off
cd /d %~dp0
title CardFlow Sync OS
if not exist sync_os_config.json (
  echo First time setup: registering this computer...
  echo Type the same admin key you made up in the test server window.
  echo Typing is hidden - that is normal.
  python register_device.py --server http://localhost:8766 --name Dustin-PC
  if errorlevel 1 (
    echo.
    echo Setup did not finish. Is the test server window still open?
    pause
    exit /b 1
  )
)
echo Starting CardFlow Sync OS...
echo Dashboard: http://localhost:8765
echo Keep this window open. Close it to stop.
python sync_os.py
pause
