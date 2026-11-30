@echo off
title Install All Speed & Gallery Engines
echo ========================================================
echo   Installing aria2c (16x Speed) + gallery-dl + yt-dlp
echo ========================================================
echo.
echo [1/3] Installing aria2c via winget...
winget install -e --id aria2.aria2 --accept-package-agreements --accept-source-agreements
echo.
echo [2/3] Installing gallery-dl via winget (auto-adds to Windows PATH)...
winget install -e --id mikf.gallery-dl --accept-package-agreements --accept-source-agreements
echo.
echo [3/3] Updating yt-dlp...
python -m pip install --upgrade yt-dlp
echo.
echo DONE! Close and reopen TholvexFetch.exe to see all 4 engines ACTIVE.
pause
