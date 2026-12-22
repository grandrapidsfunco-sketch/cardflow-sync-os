@echo off
cd /d %~dp0
title Send a test job
echo Sending a test job: Pokemon Pikachu 049/198
echo Type the admin key you made up. Typing is hidden - that is normal.
python submit_test_job.py Pokemon Pikachu 049/198
echo.
echo Done. Check the dashboard: http://localhost:8765
pause
