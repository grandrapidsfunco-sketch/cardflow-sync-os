@echo off
cd /d %~dp0
title Send a test job
echo Sending a REAL Magic catalog job: Lightning Bolt, Magic 2010 (M10) #146, non-foil
echo Sync OS looks it up on Scryfall. No key to type.
python submit_test_job.py Magic "Lightning Bolt" 146 M10 nonfoil
echo.
echo Done. Check the dashboard: http://localhost:8765
pause
