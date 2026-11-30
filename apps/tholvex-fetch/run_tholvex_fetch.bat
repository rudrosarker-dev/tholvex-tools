@echo off
title Tholvex Fetch
cd /d "%~dp0"
python tholvex_fetch.py
if %errorlevel% neq 0 pause
