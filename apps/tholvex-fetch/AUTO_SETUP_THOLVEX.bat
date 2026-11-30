@echo off
title Tholvex Fetch - 1-Click Auto Setup
cd /d "%~dp0"
echo ============================================================
echo   Tholvex Fetch - Automatic Check & Install (New PC Ready)
echo ============================================================
echo.

:: 1. Check & Install Python if missing
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [1/6] Python not found. Installing Python 3.12 automatically...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;%PATH%"
) else (
    echo [1/6] Python already installed.
)

:: 2. Check & Install FFmpeg if missing
where ffmpeg >nul 2>&1
if %errorlevel% neq 0 (
    echo [2/6] FFmpeg not found. Installing FFmpeg automatically...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
) else (
    echo [2/6] FFmpeg already installed.
)

:: 3. Check & Install yt-dlp if missing
where yt-dlp >nul 2>&1
if %errorlevel% neq 0 (
    echo [3/6] yt-dlp not found. Installing yt-dlp automatically...
    winget install -e --id yt-dlp.yt-dlp --accept-package-agreements --accept-source-agreements
    python -m pip install --upgrade yt-dlp >nul 2>&1
) else (
    echo [3/6] yt-dlp already installed.
)

:: 4. Check & Install aria2c (16x Speed) if missing
where aria2c >nul 2>&1
if %errorlevel% neq 0 (
    echo [4/6] aria2c not found. Installing aria2c (16x Speed) automatically...
    winget install -e --id aria2.aria2 --accept-package-agreements --accept-source-agreements
) else (
    echo [4/6] aria2c already installed.
)

:: 5. Check & Install gallery-dl if missing
where gallery-dl >nul 2>&1
if %errorlevel% neq 0 (
    echo [5/6] gallery-dl not found. Installing gallery-dl automatically...
    winget install -e --id mikf.gallery-dl --accept-package-agreements --accept-source-agreements
) else (
    echo [5/6] gallery-dl already installed.
)

:: Refresh PATH for newly installed WinGet packages
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;%PATH%"

:: 6. Build TholvexFetch.exe and place on Desktop
echo.
echo [6/6] Building TholvexFetch.exe for Desktop...
python -m pip install --upgrade pywebview pystray pillow pyinstaller
if %errorlevel% neq 0 (
    echo.
    echo Note: If Python was just installed, please close this window and double-click AUTO_SETUP_THOLVEX.bat once more!
    pause
    exit /b 1
)

python -m PyInstaller --noconfirm --onefile --noconsole --name "TholvexFetch" --icon="tholvex.ico" --add-data "tholvex_logo.png;." tholvex_fetch.py
if %errorlevel% neq 0 (
    echo Build failed! Please run AUTO_SETUP_THOLVEX.bat once more.
    pause
    exit /b 1
)

copy /Y "dist\TholvexFetch.exe" "%USERPROFILE%\Desktop\TholvexFetch.exe" >nul

echo.
echo ============================================================
echo   ALL DONE! TholvexFetch.exe is ready on your Desktop!
echo   Opening TholvexFetch.exe now...
echo ============================================================
start "" "%USERPROFILE%\Desktop\TholvexFetch.exe"
pause
