@echo off
cd /d %~dp0
title CardFlow Sync OS - isolated test mode
echo ISOLATED TEST mode - this does NOT touch live CardFlow.
echo Close any live Sync OS windows first.
python start_all.py --test
if errorlevel 1 pause
