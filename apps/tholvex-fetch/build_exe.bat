@echo off
title Building TholvexFetch.exe...
cd /d "%~dp0"
echo ========================================================
echo   Building Tholvex Fetch (with Logo + System Tray)
echo ========================================================
echo.
echo [1/3] Installing pywebview, pystray, pillow, pyinstaller...
python -m pip install --upgrade pywebview pystray pillow pyinstaller
if %errorlevel% neq 0 (
    echo Error: Python or pip not found!
    pause
    exit /b 1
)

echo.
echo [2/3] Compiling single-file TholvexFetch.exe with Tholvex icon...
python -m PyInstaller --noconfirm --onefile --noconsole --name "TholvexFetch" --icon="tholvex.ico" --add-data "tholvex_logo.png;." tholvex_fetch.py
if %errorlevel% neq 0 (
    echo Build failed!
    pause
    exit /b 1
)

echo.
echo [3/3] Copying TholvexFetch.exe to your Desktop...
copy /Y "dist\TholvexFetch.exe" "%USERPROFILE%\Desktop\TholvexFetch.exe" >nul
echo.
echo SUCCESS! TholvexFetch.exe is now on your Desktop with the Tholvex logo!
echo Closing the window will minimize it to the System Tray near the clock.
pause
