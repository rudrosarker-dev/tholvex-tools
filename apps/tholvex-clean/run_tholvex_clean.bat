@echo off
title Tholvex Clean
cd /d "%~dp0"
python tholvex_clean.py
if %errorlevel% neq 0 pause
