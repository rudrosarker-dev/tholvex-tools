# Tholvex Tools

A collection of free, lightweight, privacy-first desktop utilities and browser extensions built with the **Tholvex Tactile Paper** design system. Everything runs 100% locally on your PC with zero ads, zero telemetry, and zero subscriptions.

## Included Tools

| Tool | Type | Description | Folder |
| :--- | :--- | :--- | :--- |
| **Tholvex Fetch** | Windows Desktop App + Chrome/Edge Extension | 1-click universal video, audio, image, and file download manager powered by `yt-dlp`, `aria2c` (16-thread speed), `FFmpeg`, and `gallery-dl`. Runs quietly in the Windows System Tray. | [`apps/tholvex-fetch`](./apps/tholvex-fetch) |
| **Tholvex Pulse** | Chrome / Brave / Edge Extension (Manifest V3) | All-in-one social control & productivity extension featuring Auto-Scroller (YouTube Shorts, Facebook Reels, Instagram Reels, TikTok), Screen Timer, Reels Counter, Ad Blocker, Focus Mode, Daily Site Limits, and Playback Speed Control. | [`apps/tholvex-pulse`](./apps/tholvex-pulse) |
| **Tholvex Clean** | Windows Desktop App | Offline deep metadata remover & privacy auditor for photos, videos, audio, PDFs, and Office files. Inspects hidden EXIF/GPS/Author/C2PA tags with risk levels, scrubs them, and auto-verifies zero metadata remains. | [`apps/tholvex-clean`](./apps/tholvex-clean) |

## Repository Structure

```text
tholvex-tools/
├── apps/
│   ├── tholvex-fetch/          # Universal Download Manager (.exe builder + Browser Extension)
│   │   ├── tholvex_fetch.py
│   │   ├── AUTO_SETUP_THOLVEX.bat
│   │   ├── browser_extension/  # Chrome / Edge 1-Click Capture Extension
│   │   └── README.md
│   ├── tholvex-pulse/          # Auto-Scroller, Screen Timer, Reels Counter & Ad Blocker
│   │   ├── manifest.json
│   │   ├── background.js
│   │   ├── content.js
│   │   ├── popup.html / popup.js
│   │   ├── dashboard.html / dashboard.js
│   │   └── README.md
│   └── tholvex-clean/          # Offline Metadata Remover (Photos/Video/Audio/PDF/Office)
│       ├── tholvex_clean.py
│       ├── AUTO_SETUP_THOLVEX_CLEAN.bat
│       └── README.md
├── CONTRIBUTING.md
├── LICENSE
├── SECURITY.md
└── README.md
```

## Quick Start

### 1. Tholvex Fetch (Universal Download Manager)
1. Open `apps/tholvex-fetch/`.
2. Double-click **`AUTO_SETUP_THOLVEX.bat`**. It automatically checks and installs any missing engines (`Python`, `FFmpeg`, `yt-dlp`, `aria2c`, `gallery-dl`) via Windows `winget`, builds a lightweight standalone `TholvexFetch.exe`, and places it on your Desktop.
3. In Chrome, Brave, or Edge, open `chrome://extensions`, turn ON **Developer mode**, click **Load unpacked**, and select `apps/tholvex-fetch/browser_extension`.

### 2. Tholvex Pulse (Browser Extension — No Desktop App Needed)
1. In Chrome, Brave, or Edge, open `chrome://extensions`.
2. Turn ON **Developer mode** and click **Load unpacked**.
3. Select the `apps/tholvex-pulse` folder and pin the icon to your toolbar.

### 3. Tholvex Clean (Offline Metadata Remover)
1. Open `apps/tholvex-clean/`.
2. Double-click **`AUTO_SETUP_THOLVEX_CLEAN.bat`**. It automatically checks and installs any missing engines (`Python 3.12`, `FFmpeg`, `ExifTool`) via Windows `winget`, builds a lightweight standalone `TholvexClean.exe`, and places it on your Desktop.
3. Or run it directly without building: `python tholvex_clean.py`.

## Roadmap
- [x] **Tholvex Fetch v2.1** — 16-thread `aria2c` acceleration, System Tray mode, authenticated browser cookie/filename capture.
- [x] **Tholvex Pulse v1.8** — Auto-Scroller (YT/FB/IG/TikTok), Always Max Quality for IG/FB Reels, draggable mini widget, Screen Timer, Reels Counter, Ad Blocker, Focus Mode, HD+ clarity toggle, Picture-in-Picture & fullscreen widget buttons.
- [x] **Tholvex Clean** — Offline deep metadata remover for photos, videos, audio, PDFs, and Office files.

## License

This project is open source under the [MIT License](./LICENSE).
