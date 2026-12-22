@echo off
cd /d %~dp0
title Send a test job
echo Sending a test job: Pokemon Pikachu 049/198
echo No key to type - it uses the local test key file automatically.
python submit_test_job.py Pokemon Pikachu 049/198
echo.
echo Done. Check the dashboard: http://localhost:8765
pause
