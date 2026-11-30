# Tholvex Clean

Offline deep metadata remover & privacy auditor for Windows, styled in the Tholvex Tactile Paper theme.

## What It Removes

Hidden data your files carry without you noticing — GPS location, camera model, author/creator names, software/encoder tags, timestamps, and AI C2PA / Content Credentials tags.

## Supported Files

- **Images:** JPG, PNG, WEBP, BMP, TIFF, GIF, HEIC, AVIF
- **Videos & Audio:** MP4, MOV, MKV, WEBM, AVI, M4V, MP3, WAV, FLAC, M4A, OGG, AAC
- **PDFs:** deep rewrite
- **Office:** DOCX, XLSX, PPTX (core + app properties emptied)

## Key Features

- **Inspect First:** audit any file's hidden tags before cleaning, each tag rated HIGH / MEDIUM / LOW risk (GPS, author, serial, and C2PA count as HIGH).
- **Deep Scrub:** images via Pillow + ExifTool, video/audio via FFmpeg, PDFs rewritten, Office properties emptied.
- **Auto-Verify:** after every clean, the file is re-checked to confirm zero metadata remains.
- **Safe by Default:** the original is kept as a backup and the clean copy goes to a `TholvexClean_Output` folder. Timestamps can be randomized so the exact original shooting second is gone.
- **Batch History:** last 50 cleaned files with before/after tag counts.
- **100% Local:** runs on `127.0.0.1` only. Zero telemetry, zero uploads.

## 1-Click Setup (Windows)

1. Double-click `AUTO_SETUP_THOLVEX_CLEAN.bat`. It auto-installs anything missing (`Python 3.12`, `FFmpeg`, `ExifTool`) via Windows `winget`, installs the Python libraries (`pywebview`, `pillow`, `pypdf`, `pyinstaller`), builds a standalone `TholvexClean.exe`, and places it on your Desktop.
2. Or run it directly without building: `python tholvex_clean.py` (or double-click `run_tholvex_clean.bat`).
