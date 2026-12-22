@echo off
cd /d %~dp0
set /p SYNC_OS_TEST_ADMIN_KEY=Admin key (pick a long random key, remember it): 
python test_server.py
pause
