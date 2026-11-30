@echo off
title Tholvex Clean - 1-Click Auto Setup
cd /d "%~dp0"
echo ============================================================
echo   Tholvex Clean - Automatic Check and Build Desktop EXE
echo ============================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [1/4] Installing Python 3.12...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;%PATH%"
) else (
    echo [1/4] Python already installed.
)

where ffmpeg >nul 2>&1
if %errorlevel% neq 0 (
    echo [2/4] Installing FFmpeg for Video and Audio scrubbing...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
) else (
    echo [2/4] FFmpeg already installed.
)

where exiftool >nul 2>&1
if %errorlevel% neq 0 (
    echo [3/4] Installing ExifTool for Deep EXIF and C2PA inspection...
    winget install -e --id OliverBetz.ExifTool --accept-package-agreements --accept-source-agreements
) else (
    echo [3/4] ExifTool already installed.
)

echo.
echo [4/4] Installing Python libraries and building TholvexClean.exe...
python -m pip install --upgrade pywebview pillow pypdf pyinstaller
if %errorlevel% neq 0 (
    echo.
    echo Error: Python/pip failed. Please close and run this file again.
    pause
    exit /b 1
)

python -m PyInstaller --noconfirm --onefile --noconsole --name "TholvexClean" --icon="tholvex_clean.ico" --add-data "tholvex_clean_logo.png;." tholvex_clean.py
if %errorlevel% neq 0 (
    echo.
    echo Build failed! Check the error message above.
    pause
    exit /b 1
)

copy /Y "dist\TholvexClean.exe" "%USERPROFILE%\Desktop\TholvexClean.exe" >nul
echo.
echo ============================================================
echo   SUCCESS! TholvexClean.exe is now on your Desktop!
echo ============================================================
start "" "%USERPROFILE%\Desktop\TholvexClean.exe"
pause
