# Tholvex Fetch

Lightweight Windows universal media & file download manager styled in the Tholvex Tactile Paper theme.

## Key Features
- **Universal Media Support:** YouTube, Facebook, Instagram, TikTok, X (Twitter), Reddit, Pinterest, and direct files via `yt-dlp` and `gallery-dl`.
- **16-Thread Turbo Speed:** Uses `aria2c` segmented downloading for IDM-style multi-connection speed and `FFmpeg` for automatic audio/video merging.
- **System Tray Mode:** Closing the window hides Tholvex Fetch quietly to the Windows System Tray so browser capture stays active.
- **Browser 1-Click Extension:** Adds a floating **Tholvex Download** button to web video players and forwards direct browser downloads with session cookies and original filenames.
- **Clipboard Auto-Capture:** Copying a supported media link automatically opens the Quick Download popup.

## 1-Click Setup (Windows)
1. Double-click `AUTO_SETUP_THOLVEX.bat` to auto-install missing tools (`Python`, `FFmpeg`, `yt-dlp`, `aria2c`, `gallery-dl`) and compile `TholvexFetch.exe` onto your Desktop.
2. Load `browser_extension/` in Chrome/Edge (`chrome://extensions` → Developer mode → **Load unpacked**).
