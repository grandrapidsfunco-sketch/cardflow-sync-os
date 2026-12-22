@echo off
cd /d %~dp0
title CardFlow Sync OS test server
python start_all.py --test-server-only --no-browser
pause
