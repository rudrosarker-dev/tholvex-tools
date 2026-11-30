#!/usr/bin/env python3
"""
Tholvex Fetch — Lightweight Universal Media & File Download Manager
Theme: Locked Tactile Editorial Paper (#EDE7D6 + #F4AE3F + #2D30DA)
Features: System Tray background mode, 16x aria2c acceleration, yt-dlp, FFmpeg, gallery-dl
"""

import ctypes
import glob
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 18765
APP_URL = f"http://{HOST}:{PORT}"
CONFIG_PATH = Path.home() / ".tholvex_fetch_config.json"

DEFAULT_CONFIG = {
    "base_dir": str(Path.home() / "Downloads" / "TholvexFetch"),
    "threads": 16,
    "clipboard_monitor": True,
    "minimize_to_tray": True,
    "speed_limit": "",
}


def get_resource_path(filename: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / filename
        if p.exists():
            return p
    return Path(__file__).parent / filename


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg.update(saved)
        except Exception:
            pass
    return cfg


def save_config(cfg: dict):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


CONFIG = load_config()


def get_subfolders() -> dict:
    base = Path(CONFIG.get("base_dir", DEFAULT_CONFIG["base_dir"]))
    folders = {
        "video_best": base / "Videos",
        "video_1080": base / "Videos",
        "video_720": base / "Videos",
        "audio_mp3": base / "Audio",
        "image_gallery": base / "Images",
        "direct_file": base / "Files",
    }
    for f in set(folders.values()):
        f.mkdir(parents=True, exist_ok=True)
    return folders


get_subfolders()

DIRECT_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".svg", ".avif",
    ".mp4", ".mkv", ".webm", ".mov", ".avi",
    ".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac",
    ".pdf", ".zip", ".rar", ".7z", ".exe", ".msi", ".apk", ".iso",
}

MEDIA_DOMAINS = (
    "youtube.com", "youtu.be", "facebook.com", "fb.watch", "instagram.com",
    "tiktok.com", "twitter.com", "x.com", "reddit.com", "redd.it",
    "pinterest.com", "pin.it", "vimeo.com", "dailymotion.com", "twitch.tv",
    "soundcloud.com", "bilibili.com", "threads.net",
)

TASKS = {}
TASKS_LOCK = threading.Lock()
PROCESSES = {}
PENDING_CAPTURES = []
CAPTURE_LOCK = threading.Lock()
WEBVIEW_WINDOW = None
TRAY_ICON = None
FORCE_QUIT = False


def find_executable(name: str) -> str:
    """Find an executable in PATH, WinGet Links, or common Python Scripts folders on Windows."""
    found = shutil.which(name)
    if found:
        return found

    if sys.platform == "win32":
        exe_name = name if name.lower().endswith(".exe") else f"{name}.exe"
        local_app = os.environ.get("LOCALAPPDATA", "")
        roaming_app = os.environ.get("APPDATA", "")
        user_profile = os.environ.get("USERPROFILE", "")

        candidates = [
            os.path.join(local_app, "Microsoft", "WinGet", "Links", exe_name),
            os.path.join(user_profile, "scoop", "shims", exe_name),
            os.path.join(r"C:\ProgramData\chocolatey\bin", exe_name),
        ]
        for pattern in (
            os.path.join(local_app, "Programs", "Python", "Python*", "Scripts", exe_name),
            os.path.join(roaming_app, "Python", "Python*", "Scripts", exe_name),
            os.path.join(local_app, "Microsoft", "WinGet", "Packages", f"*{name}*", "**", exe_name),
        ):
            candidates.extend(glob.glob(pattern, recursive=True))

        for c in candidates:
            if c and os.path.isfile(c):
                return c

    return ""


def check_tools() -> dict:
    return {
        "yt_dlp": bool(find_executable("yt-dlp")),
        "ffmpeg": bool(find_executable("ffmpeg")),
        "aria2c": bool(find_executable("aria2c")),
        "gallery_dl": bool(find_executable("gallery-dl")),
    }


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]+', "_", name).strip()
    return name[:180] if name else f"download_{int(time.time())}"


def extract_filename_from_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        for key in ("filename", "file", "name", "download"):
            vals = qs.get(key)
            if vals and vals[0].strip():
                return sanitize_filename(urllib.parse.unquote(vals[0].strip()))
        base = os.path.basename(urllib.parse.unquote(parsed.path))
        if base and "." in base and len(base) <= 140:
            return sanitize_filename(base)
    except Exception:
        pass
    return ""


def open_path(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def update_task(task_id: str, **kwargs):
    with TASKS_LOCK:
        if task_id in TASKS:
            TASKS[task_id].update(kwargs)


def parse_speed_to_mbps(speed_str: str) -> float:
    if not speed_str:
        return 0.0
    m = re.search(r"([\d.]+)\s*(KiB|MiB|GiB|KB|MB|GB|B)/s", speed_str, re.I)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit in ("gib", "gb"):
        return val * 1024.0
    if unit in ("mib", "mb"):
        return val
    if unit in ("kib", "kb"):
        return val / 1024.0
    return val / (1024.0 * 1024.0)


def is_direct_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    ext = os.path.splitext(parsed.path.lower())[1]
    return ext in DIRECT_EXTS


def guess_default_mode(url: str) -> str:
    lower = url.lower()
    parsed = urllib.parse.urlparse(lower)
    ext = os.path.splitext(parsed.path)[1]
    if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".svg", ".avif"}:
        return "image_gallery"
    if ext in {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac"}:
        return "audio_mp3"
    if ext in {".zip", ".rar", ".7z", ".exe", ".msi", ".apk", ".pdf", ".iso"}:
        return "direct_file"
    if "pinterest." in parsed.netloc or "pin.it" in parsed.netloc:
        return "image_gallery"
    return "video_best"


def get_category(mode: str) -> str:
    if mode.startswith("video"):
        return "video"
    if mode == "audio_mp3":
        return "audio"
    if mode == "image_gallery":
        return "image"
    return "file"


def bring_window_to_front():
    if WEBVIEW_WINDOW is not None:
        try:
            WEBVIEW_WINDOW.show()
            WEBVIEW_WINDOW.restore()
        except Exception:
            pass


def queue_capture_popup(url: str, source: str = "browser", suggested_mode: str = ""):
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return
    mode = suggested_mode or guess_default_mode(url)
    with CAPTURE_LOCK:
        PENDING_CAPTURES.append({
            "id": uuid.uuid4().hex[:8],
            "url": url,
            "mode": mode,
            "source": source,
            "ts": time.time(),
        })
    bring_window_to_front()


def get_windows_clipboard_text() -> str:
    if sys.platform != "win32":
        return ""
    CF_UNICODETEXT = 13
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def clipboard_watcher_loop():
    last_seen = ""
    try:
        last_seen = get_windows_clipboard_text().strip()
    except Exception:
        pass

    while True:
        time.sleep(1.1)
        if not CONFIG.get("clipboard_monitor", True):
            continue
        try:
            text = get_windows_clipboard_text().strip()
            if not text or text == last_seen:
                continue
            last_seen = text
            if text.startswith(("http://", "https://")) and "\n" not in text and " " not in text:
                lower = text.lower()
                if is_direct_url(text) or any(d in lower for d in MEDIA_DOMAINS):
                    queue_capture_popup(text, source="clipboard")
        except Exception:
            pass


def extract_image_from_page(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read(2_000_000).decode("utf-8", errors="ignore")

    patterns = [
        r'(https://i\.pinimg\.com/originals/[^"\'\s<>]+)',
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
    ]
    for pat in patterns:
        m = re.search(pat, raw, re.I)
        if m:
            found = html.unescape(m.group(1)).replace("\\u002F", "/")
            return urllib.parse.urljoin(url, found)
    return ""


def download_direct_python(task_id: str, url: str, target_dir: Path, meta: dict = None):
    meta = meta or {}
    update_task(task_id, status="downloading", detail="Direct download starting...", progress=3, threads=1)
    headers = {
        "User-Agent": meta.get("user_agent") or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
    }
    if meta.get("cookies"):
        headers["Cookie"] = meta["cookies"]
    if meta.get("referrer"):
        headers["Referer"] = meta["referrer"]

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        content_disp = resp.headers.get("Content-Disposition", "")
        filename = meta.get("filename") or ""
        if not filename:
            m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', content_disp, re.I)
            if m:
                filename = urllib.parse.unquote(m.group(1))
        if not filename:
            filename = extract_filename_from_url(url) or os.path.basename(urllib.parse.urlparse(resp.geturl()).path)
        if not filename or "." not in filename:
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
            ext = mimetypes.guess_extension(ctype) or ".bin"
            filename = f"file_{int(time.time())}{ext}"

        filename = sanitize_filename(filename)
        out_path = target_dir / filename
        counter = 1
        while out_path.exists():
            stem, ext = os.path.splitext(filename)
            out_path = target_dir / f"{stem}_{counter}{ext}"
            counter += 1

        total = resp.headers.get("Content-Length")
        total_bytes = int(total) if total and total.isdigit() else 0
        downloaded = 0
        start_time = time.time()

        with open(out_path, "wb") as f:
            while True:
                state = TASKS.get(task_id, {})
                if state.get("paused"):
                    raise InterruptedError("PAUSED")
                if state.get("cancelled"):
                    raise InterruptedError("CANCELLED")
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                elapsed = max(time.time() - start_time, 0.1)
                speed_mb = (downloaded / (1024 * 1024)) / elapsed
                if total_bytes > 0:
                    pct = min(int(downloaded * 100 / total_bytes), 99)
                    detail = f"{downloaded / (1024*1024):.1f} MB / {total_bytes / (1024*1024):.1f} MB"
                else:
                    pct = 50
                    detail = f"{downloaded / (1024*1024):.1f} MB"
                update_task(
                    task_id,
                    progress=pct,
                    speed_mbps=round(speed_mb, 2),
                    speed_text=f"{speed_mb:.1f} MB/s",
                    detail=detail,
                    title=out_path.name,
                    folder=str(target_dir),
                )

    update_task(
        task_id,
        status="completed",
        progress=100,
        speed_mbps=0.0,
        speed_text="",
        title=out_path.name,
        detail=f"{out_path.stat().st_size / (1024*1024):.1f} MB • Saved",
        folder=str(target_dir),
    )


def run_process_stream(task_id: str, cmd: list, target_dir: Path, engine: str, threads: int):
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    with TASKS_LOCK:
        PROCESSES[task_id] = proc

    update_task(task_id, status="downloading", threads=threads, folder=str(target_dir))

    last_line = ""
    current_title = ""
    yt_pct_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+~?([^\s]+)(?:\s+at\s+([^\s]+))?")
    yt_dest_re = re.compile(r"\[(?:download|ExtractAudio|Merger)\]\s+(?:Destination:\s+|Merging formats into\s+\"?|.*?to\s+\"?)([^\r\n\"]+)")
    aria_re = re.compile(r"\((\d+)%\).*?CN:(\d+).*?DL:([^\s\]]+)")
    aria_size_re = re.compile(r"([0-9.]+(?:KiB|MiB|GiB|B))/([0-9.]+(?:KiB|MiB|GiB|B))")
    aria_file_re = re.compile(r"FILE:\s+(.+)")

    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        last_line = line

        if engine == "aria2c":
            mf = aria_file_re.search(line)
            if mf:
                current_title = os.path.basename(mf.group(1).strip())
                update_task(task_id, title=current_title)
            ma = aria_re.search(line)
            if ma:
                pct = int(ma.group(1))
                cn = int(ma.group(2))
                spd = ma.group(3)
                if not spd.endswith("/s"):
                    spd += "/s"
                ms = aria_size_re.search(line)
                size_txt = f"{ms.group(1)} / {ms.group(2)}" if ms else f"{pct}%"
                update_task(
                    task_id,
                    progress=min(pct, 99),
                    threads=cn,
                    speed_mbps=round(parse_speed_to_mbps(spd), 2),
                    speed_text=spd,
                    detail=size_txt,
                )
        else:
            md = yt_dest_re.search(line)
            if md:
                current_title = os.path.basename(md.group(1).strip('"'))
                update_task(task_id, title=current_title)

            mp = yt_pct_re.search(line)
            if mp:
                pct = int(float(mp.group(1)))
                size = mp.group(2) or ""
                spd = mp.group(3) or ""
                update_task(
                    task_id,
                    progress=min(pct, 99),
                    speed_mbps=round(parse_speed_to_mbps(spd), 2),
                    speed_text=spd,
                    detail=f"{pct}% of {size}",
                )
            elif "[Merger]" in line or "[ExtractAudio]" in line:
                update_task(task_id, progress=99, speed_mbps=0.0, speed_text="", detail="FFmpeg merging...")
            else:
                ma = aria_re.search(line)
                if ma:
                    pct = int(ma.group(1))
                    cn = int(ma.group(2))
                    spd = ma.group(3) + ("/s" if not ma.group(3).endswith("/s") else "")
                    ms = aria_size_re.search(line)
                    size_txt = f"{ms.group(1)} / {ms.group(2)}" if ms else f"{pct}%"
                    update_task(
                        task_id,
                        progress=min(pct, 99),
                        threads=cn,
                        speed_mbps=round(parse_speed_to_mbps(spd), 2),
                        speed_text=spd,
                        detail=size_txt,
                    )

    ret = proc.wait()
    with TASKS_LOCK:
        PROCESSES.pop(task_id, None)

    state = TASKS.get(task_id, {})
    if state.get("paused"):
        update_task(task_id, status="paused", speed_mbps=0.0, speed_text="", detail="Paused (Click Play to Resume)")
        return False
    if state.get("cancelled"):
        update_task(task_id, status="cancelled", speed_mbps=0.0, speed_text="", detail="Cancelled")
        return False

    if ret == 0:
        update_task(
            task_id,
            status="completed",
            progress=100,
            speed_mbps=0.0,
            speed_text="",
            detail=f"Saved in {target_dir.name}/" + (f" • {current_title}" if current_title else ""),
        )
        return True

    raise RuntimeError(last_line or f"{engine} exited with code {ret}")


def worker_download(task_id: str, url: str, mode: str, turbo: bool, meta: dict = None):
    meta = meta or {}
    folders = get_subfolders()
    target_dir = folders.get(mode, folders["direct_file"])
    target_dir.mkdir(parents=True, exist_ok=True)
    yt_dlp_bin = find_executable("yt-dlp")
    aria2c_bin = find_executable("aria2c")
    gallery_dl_bin = find_executable("gallery-dl")
    threads = max(1, min(16, int(CONFIG.get("threads", 16)))) if turbo else 1
    speed_limit = (CONFIG.get("speed_limit") or "").strip()
    out_filename = sanitize_filename(meta["filename"]) if meta.get("filename") else extract_filename_from_url(url)

    try:
        # 1. Direct File Download (IDM-style aria2c 16-thread with session cookies & real filename)
        if mode == "direct_file" or (mode == "image_gallery" and is_direct_url(url)):
            if aria2c_bin and turbo:
                cmd = [
                    aria2c_bin,
                    "-d", str(target_dir),
                    "-x", str(threads),
                    "-s", str(threads),
                    "-k", "1M",
                    "--continue=true",
                    "--auto-file-renaming=true",
                    "--content-disposition-default-utf8=true",
                    "--summary-interval=1",
                    "--console-log-level=notice",
                ]
                if out_filename:
                    cmd += ["-o", out_filename]
                    update_task(task_id, title=out_filename)
                if meta.get("cookies"):
                    cmd += [f"--header=Cookie: {meta['cookies']}"]
                if meta.get("referrer"):
                    cmd += [f"--referer={meta['referrer']}"]
                if meta.get("user_agent"):
                    cmd += [f"--user-agent={meta['user_agent']}"]
                if speed_limit:
                    cmd += [f"--max-download-limit={speed_limit}"]
                cmd.append(url)
                run_process_stream(task_id, cmd, target_dir, "aria2c", threads)
            else:
                download_direct_python(task_id, url, target_dir, meta)
            return

        # 2. Image / Gallery Mode
        if mode == "image_gallery":
            if gallery_dl_bin:
                cmd = [gallery_dl_bin, "-d", str(target_dir), url]
                run_process_stream(task_id, cmd, target_dir, "gallery-dl", 4)
                return
            img_url = extract_image_from_page(url)
            if img_url:
                if aria2c_bin and turbo:
                    cmd = [aria2c_bin, "-d", str(target_dir), "-x", str(threads), "-s", str(threads), "--continue=true", img_url]
                    run_process_stream(task_id, cmd, target_dir, "aria2c", threads)
                else:
                    download_direct_python(task_id, img_url, target_dir)
                return
            if yt_dlp_bin:
                mode = "video_best"
                target_dir = folders["video_best"]
            else:
                raise RuntimeError("No image found. Run install_speed_engines.bat for gallery-dl.")

        # 3. Video / Audio via yt-dlp (+ aria2c multi-thread boost)
        if not yt_dlp_bin:
            if is_direct_url(url):
                download_direct_python(task_id, url, target_dir)
                return
            raise RuntimeError("yt-dlp not found in system PATH.")

        out_tmpl = str(target_dir / "%(title).110s [%(id)s].%(ext)s")
        cmd = [yt_dlp_bin, "--newline", "--no-playlist", "--continue", "-o", out_tmpl]

        if aria2c_bin and turbo:
            aria_args = f"aria2c:-x {threads} -s {threads} -k 1M --summary-interval=1"
            cmd += ["--downloader", aria2c_bin, "--downloader-args", aria_args]
        elif turbo:
            cmd += ["-N", str(min(threads, 8))]

        if speed_limit:
            cmd += ["-r", speed_limit]

        if mode == "video_best":
            cmd += ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
        elif mode == "video_1080":
            cmd += ["-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4"]
        elif mode == "video_720":
            cmd += ["-f", "bv*[height<=720]+ba/b[height<=720]/b", "--merge-output-format", "mp4"]
        elif mode == "audio_mp3":
            cmd += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]

        cmd.append(url)
        try:
            run_process_stream(task_id, cmd, target_dir, "yt-dlp", threads)
        except Exception as err:
            if is_direct_url(url):
                download_direct_python(task_id, url, folders["direct_file"])
            else:
                raise err

    except InterruptedError as ie:
        if str(ie) == "PAUSED":
            update_task(task_id, status="paused", speed_mbps=0.0, speed_text="", detail="Paused")
        else:
            update_task(task_id, status="cancelled", speed_mbps=0.0, speed_text="", detail="Cancelled")
    except Exception as exc:
        update_task(task_id, status="error", speed_mbps=0.0, speed_text="", detail=str(exc)[:180])


def create_and_start_task(url: str, mode: str = "video_best", turbo: bool = True, meta: dict = None) -> dict:
    meta = meta or {}
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("Valid http:// or https:// link required.")
    folders = get_subfolders()
    if mode not in folders:
        mode = guess_default_mode(url)

    nice_title = meta.get("filename") or extract_filename_from_url(url) or url.split("?")[0][-64:]
    task_id = uuid.uuid4().hex[:10]
    task = {
        "id": task_id,
        "url": url,
        "mode": mode,
        "category": get_category(mode),
        "turbo": bool(turbo),
        "meta": meta,
        "threads": int(CONFIG.get("threads", 16)) if turbo else 1,
        "title": nice_title,
        "status": "queued",
        "progress": 0,
        "speed_mbps": 0.0,
        "speed_text": "",
        "detail": "Starting...",
        "folder": str(folders[mode]),
        "paused": False,
        "cancelled": False,
        "created_at": time.time(),
    }
    with TASKS_LOCK:
        TASKS[task_id] = task

    threading.Thread(target=worker_download, args=(task_id, url, mode, turbo, meta), daemon=True).start()
    return task


def resume_task(task_id: str):
    with TASKS_LOCK:
        t = TASKS.get(task_id)
        if not t or t["status"] not in ("paused", "error"):
            return False
        t["paused"] = False
        t["cancelled"] = False
        t["status"] = "queued"
        t["detail"] = "Resuming..."
        url, mode, turbo, meta = t["url"], t["mode"], t.get("turbo", True), t.get("meta", {})
    threading.Thread(target=worker_download, args=(task_id, url, mode, turbo, meta), daemon=True).start()
    return True


HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Tholvex Fetch — Fast Download Manager</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@500;600;700&family=JetBrains+Mono:wght@600;700;800&display=swap" rel="stylesheet" />
<style>
  :root {
    --ivory: #EDE7D6;
    --ivory-soft: #F7F3E8;
    --charcoal: #181717;
    --red: #E84A2D;
    --blue: #2D30DA;
    --gold: #F4AE3F;
    --green: #1EA866;
    --muted: #6E6A62;
    --card-shadow:
      0 2px 4px rgba(24,23,23,0.04),
      0 12px 26px rgba(24,23,23,0.09),
      0 22px 44px rgba(24,23,23,0.06),
      inset 0 2px 0 rgba(255,255,255,0.95);
    --pill-shadow:
      0 6px 14px rgba(24,23,23,0.16),
      0 2px 4px rgba(24,23,23,0.10),
      inset 0 2px 1px rgba(255,255,255,0.38);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'Hind Siliguri', -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    color: var(--charcoal);
    min-height: 100vh;
    background:
      radial-gradient(circle at 4% 4%, rgba(244, 174, 63, 0.72) 0%, rgba(244, 174, 63, 0) 42%),
      radial-gradient(circle at 96% 96%, rgba(45, 48, 218, 0.78) 0%, rgba(45, 48, 218, 0) 44%),
      var(--ivory);
    background-attachment: fixed;
    overflow-x: hidden;
  }
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    opacity: 0.22;
    z-index: 0;
    background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.55'/%3E%3C/svg%3E");
  }

  .app-shell {
    position: relative;
    z-index: 2;
    display: grid;
    grid-template-columns: 235px 1fr;
    min-height: 100vh;
    padding: 18px;
    gap: 18px;
  }

  .sidebar {
    background: rgba(250, 247, 239, 0.90);
    backdrop-filter: blur(12px);
    border-radius: 22px;
    padding: 18px 14px;
    box-shadow: var(--card-shadow);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 11px;
    padding: 4px 8px 16px;
    border-bottom: 1px solid rgba(24,23,23,0.08);
    margin-bottom: 12px;
  }
  .brand-logo {
    width: 40px; height: 40px; border-radius: 12px;
    object-fit: cover;
    box-shadow: 0 4px 12px rgba(24,23,23,0.14);
  }
  .brand-name { font-weight: 700; font-size: 17.5px; letter-spacing: -0.02em; line-height: 1.15; }
  .brand-sub { font-family: 'JetBrains Mono', monospace; font-size: 10px; color: var(--muted); margin-top: 2px; }

  .nav-list { display: flex; flex-direction: column; gap: 4px; }
  .nav-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 10px 12px; border-radius: 14px; cursor: pointer;
    font-size: 14.5px; font-weight: 600; color: var(--charcoal);
    border: none; background: transparent; width: 100%; text-align: left;
    transition: all 0.15s ease;
  }
  .nav-item:hover { background: rgba(24,23,23,0.06); }
  .nav-item.active {
    background: #FFFFFF;
    box-shadow: 0 4px 12px rgba(24,23,23,0.08), inset 3px 0 0 var(--charcoal);
  }
  .nav-count {
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px; font-weight: 700;
    background: rgba(24,23,23,0.08); padding: 2px 8px; border-radius: 999px;
  }

  .main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .topbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .url-box {
    flex: 1; min-width: 240px;
    background: #FFFFFF;
    border: 2px solid rgba(255,255,255,0.9);
    border-radius: 16px;
    padding: 12px 16px;
    font-size: 14.5px;
    font-family: 'JetBrains Mono', monospace;
    color: var(--charcoal);
    box-shadow: var(--card-shadow);
    outline: none;
  }
  .url-box:focus { border-color: var(--blue); }

  .pill-btn {
    border: none; border-radius: 999px; padding: 11px 20px;
    font-family: 'JetBrains Mono', monospace; font-size: 12.5px; font-weight: 800;
    cursor: pointer; box-shadow: var(--pill-shadow); transition: transform 0.14s ease;
    display: inline-flex; align-items: center; gap: 7px; white-space: nowrap;
  }
  .pill-btn:hover { transform: translateY(-1.5px); }
  .pill-red { background: linear-gradient(180deg, #F25B3E, #DC3E22); color: #fff; }
  .pill-blue { background: linear-gradient(180deg, #3F43EC, #2528C8); color: #fff; }
  .pill-gold { background: linear-gradient(180deg, #F8BF58, #EAA02C); color: var(--charcoal); }
  .pill-green { background: linear-gradient(180deg, #27BE76, #18965A); color: #fff; }
  .pill-neutral { background: #FFFFFF; color: var(--charcoal); box-shadow: 0 4px 10px rgba(24,23,23,0.08); }

  .speed-badge {
    font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 13px;
    padding: 10px 16px; border-radius: 999px;
    background: linear-gradient(180deg, #F8BF58, #EAA02C);
    color: var(--charcoal); box-shadow: var(--pill-shadow);
  }

  .view-section { display: none; flex: 1; flex-direction: column; gap: 14px; }
  .view-section.active { display: flex; }

  .cards-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
    gap: 16px;
  }
  .dl-card {
    background: #FFFFFF; border-radius: 22px; padding: 18px 20px;
    box-shadow: var(--card-shadow); display: flex; flex-direction: column; gap: 11px;
  }
  .dl-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
  .dl-title { font-family: 'JetBrains Mono', monospace; font-size: 13.5px; font-weight: 700; word-break: break-all; line-height: 1.35; }
  .icon-actions { display: flex; gap: 6px; flex-shrink: 0; }
  .ico-btn {
    width: 30px; height: 30px; border-radius: 10px; border: 1px solid rgba(24,23,23,0.10);
    background: var(--ivory-soft); color: var(--charcoal); cursor: pointer;
    font-size: 13px; font-weight: 700; display: flex; align-items: center; justify-content: center;
  }
  .ico-btn:hover { background: var(--ivory); }

  .prog-row { display: flex; align-items: center; gap: 12px; }
  .pct-txt { font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 14px; min-width: 42px; }
  .bar-track { flex: 1; height: 12px; border-radius: 999px; background: #E9E4D8; overflow: hidden; box-shadow: inset 0 2px 4px rgba(24,23,23,0.10); }
  .bar-fill { height: 100%; border-radius: 999px; background: var(--blue); transition: width 0.25s ease; }
  .bar-fill.green { background: var(--green); }
  .bar-fill.red { background: var(--red); }
  .bar-fill.paused { background: #A39D91; }

  .dl-foot {
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
    font-family: 'JetBrains Mono', monospace; font-size: 11.5px; color: var(--muted);
    word-break: break-word; overflow-wrap: anywhere;
  }
  .tag {
    font-family: 'JetBrains Mono', monospace; font-size: 10.5px; font-weight: 800;
    padding: 4px 10px; border-radius: 999px; display: inline-block;
  }
  .tag-gold { background: var(--gold); color: var(--charcoal); }
  .tag-green { background: var(--green); color: #fff; }
  .tag-red { background: var(--red); color: #fff; }
  .tag-muted { background: #8F8A7F; color: #fff; }

  .panel-card { background: #FFFFFF; border-radius: 22px; padding: 22px; box-shadow: var(--card-shadow); }
  .panel-card h3 { font-size: 17px; margin-bottom: 12px; }
  .setting-row {
    display: flex; justify-content: space-between; align-items: center; gap: 14px;
    padding: 12px 0; border-bottom: 1px solid #EFEAE0; flex-wrap: wrap;
  }
  .setting-row:last-child { border-bottom: none; }

  .engine-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; margin-top: 8px; }
  .engine-pill {
    background: var(--ivory-soft); border-radius: 14px; padding: 12px 14px;
    display: flex; justify-content: space-between; align-items: center;
    font-family: 'JetBrains Mono', monospace; font-size: 12.5px; font-weight: 700;
  }

  .statusbar {
    margin-top: auto;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
    padding: 10px 14px; border-radius: 14px;
    background: rgba(255,255,255,0.65);
    font-family: 'JetBrains Mono', monospace; font-size: 11.5px; font-weight: 700; color: var(--charcoal);
  }

  .modal-backdrop {
    position: fixed; inset: 0; background: rgba(24,23,23,0.45); backdrop-filter: blur(5px);
    display: none; align-items: center; justify-content: center; z-index: 50; padding: 18px;
  }
  .modal-backdrop.open { display: flex; }
  .modal-shell {
    width: 100%; max-width: 540px; border-radius: 26px; padding: 18px;
    background:
      radial-gradient(circle at 8% 8%, rgba(244, 174, 63, 0.78) 0%, rgba(244, 174, 63, 0) 48%),
      radial-gradient(circle at 92% 94%, rgba(45, 48, 218, 0.80) 0%, rgba(45, 48, 218, 0) 50%),
      var(--ivory);
    box-shadow: 0 28px 65px rgba(0,0,0,0.38);
  }
  .modal-card { background: #FFFFFF; border-radius: 20px; padding: 20px; box-shadow: var(--card-shadow); }
  .modal-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
  .modal-head h2 { font-size: 19px; font-weight: 700; }
  .fmt-pills { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 16px; }
  .fmt-pill {
    border: none; border-radius: 999px; padding: 8px 14px; cursor: pointer;
    font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700;
    background: var(--ivory); color: var(--charcoal);
  }
  .fmt-pill.selected { background: linear-gradient(180deg, #3F43EC, #2528C8); color: #fff; box-shadow: var(--pill-shadow); }
  .modal-actions { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-top: 16px; flex-wrap: wrap; }

  .empty-box {
    grid-column: 1 / -1; background: rgba(255,255,255,0.75); border-radius: 22px;
    padding: 40px 20px; text-align: center; color: var(--muted); font-size: 15px;
    box-shadow: var(--card-shadow);
  }
  .toast {
    position: fixed; bottom: 20px; right: 20px; z-index: 99;
    background: var(--charcoal); color: #fff; padding: 10px 18px; border-radius: 999px;
    font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700;
    display: none; box-shadow: var(--pill-shadow);
  }
</style>
</head>
<body>
<div class="app-shell">
  <aside class="sidebar">
    <div>
      <div class="brand">
        <img class="brand-logo" src="/logo.png" alt="Tholvex" />
        <div>
          <div class="brand-name">Tholvex Fetch</div>
          <div class="brand-sub">16x TURBO ENGINE</div>
        </div>
      </div>
      <div class="nav-list">
        <button class="nav-item active" onclick="setFilter('all', this)"><span>All Downloads</span><span class="nav-count" id="cntAll">0</span></button>
        <button class="nav-item" onclick="setFilter('downloading', this)"><span>Downloading</span><span class="nav-count" id="cntRun">0</span></button>
        <button class="nav-item" onclick="setFilter('completed', this)"><span>Completed</span><span class="nav-count" id="cntDone">0</span></button>
        <button class="nav-item" onclick="setFilter('video', this)"><span>Videos</span><span class="nav-count" id="cntVid">0</span></button>
        <button class="nav-item" onclick="setFilter('audio', this)"><span>Audio</span><span class="nav-count" id="cntAud">0</span></button>
        <button class="nav-item" onclick="setFilter('image', this)"><span>Images</span><span class="nav-count" id="cntImg">0</span></button>
        <button class="nav-item" onclick="showTab('browser', this)"><span>Browser Sync</span></button>
      </div>
    </div>
    <div>
      <button class="nav-item" onclick="showTab('settings', this)"><span>Settings</span></button>
    </div>
  </aside>

  <main class="main">
    <div class="topbar">
      <input class="url-box" id="urlInput" type="url" placeholder="Paste any link (YouTube, FB, IG, TikTok, X, Reddit, Pinterest, File)..." />
      <button class="pill-btn pill-red" onclick="openQuickModalFromInput()">PASTE &amp; GO</button>
      <div class="speed-badge" id="globalSpeed">0.0 MB/s</div>
    </div>

    <section class="view-section active" id="viewDownloads">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
        <h2 id="sectionHeading" style="font-size:19px;">All Downloads</h2>
        <div style="display:flex; gap:8px;">
          <button class="pill-btn pill-neutral" style="padding:7px 14px; font-size:11px;" onclick="openBaseFolder()">Open Folder</button>
          <button class="pill-btn pill-neutral" style="padding:7px 14px; font-size:11px;" onclick="clearDone()">Clear Completed</button>
        </div>
      </div>
      <div class="cards-grid" id="cardsGrid">
        <div class="empty-box">No downloads yet. Copy any video/image/file link or click <b>PASTE &amp; GO</b>.</div>
      </div>
    </section>

    <section class="view-section" id="viewBrowser">
      <div class="panel-card">
        <h3>1-Click Browser Integration (Chrome / Edge / Brave)</h3>
        <p style="font-size:14px; color:var(--muted); margin-bottom:14px;">
          Add the included <b>browser_extension</b> folder once. Every video gets a floating red <b>Download Video</b> button, and direct file downloads automatically route to Tholvex Fetch's 16-thread engine.
        </p>
        <ol style="margin-left:20px; font-size:14px; line-height:1.9;">
          <li>Open Chrome, Brave, or Edge and go to <code>chrome://extensions</code>.</li>
          <li>Turn ON <b>Developer mode</b> (top-right switch).</li>
          <li>Click <b>Load unpacked</b> and select the <code>browser_extension</code> folder.</li>
        </ol>
        <div style="margin-top:16px; display:flex; gap:10px; flex-wrap:wrap;">
          <button class="pill-btn pill-blue" onclick="openExtensionFolder()">Open browser_extension Folder</button>
        </div>
      </div>
    </section>

    <section class="view-section" id="viewSettings">
      <div class="panel-card">
        <h3>Download Speed &amp; 1-Click Automation</h3>
        <div class="setting-row">
          <div>
            <b>Simultaneous Connections (aria2c Threads)</b>
            <div style="font-size:12.5px; color:var(--muted);">Splits each file into multiple parts for IDM-level speed.</div>
          </div>
          <div style="display:flex; align-items:center; gap:10px;">
            <input type="range" id="threadsSlider" min="1" max="16" value="16" oninput="document.getElementById('threadsVal').textContent=this.value" />
            <span class="tag tag-gold" id="threadsVal">16</span>
          </div>
        </div>
        <div class="setting-row">
          <div>
            <b>Keep Running in System Tray on Close</b>
            <div style="font-size:12.5px; color:var(--muted);">Clicking X hides Tholvex Fetch to the clock tray so browser capture keeps working.</div>
          </div>
          <input type="checkbox" id="trayToggle" style="width:20px; height:20px; cursor:pointer;" />
        </div>
        <div class="setting-row">
          <div>
            <b>Auto-Detect Copied Links (Clipboard Monitor)</b>
            <div style="font-size:12.5px; color:var(--muted);">Copying a media link (Ctrl+C) opens the Quick Download popup automatically.</div>
          </div>
          <input type="checkbox" id="clipToggle" style="width:20px; height:20px; cursor:pointer;" />
        </div>
        <div class="setting-row">
          <div><b>Speed Limit (Optional, e.g. 5M or leave empty for Unlimited)</b></div>
          <input type="text" id="speedLimitInput" placeholder="Unlimited" style="padding:8px 12px; border-radius:10px; border:1px solid #D7D1C4; font-family:'JetBrains Mono',monospace; width:140px;" />
        </div>
        <div class="setting-row">
          <div>
            <b>Download Base Folder</b>
            <div style="font-size:12.5px; color:var(--muted);" id="baseDirText"></div>
          </div>
          <button class="pill-btn pill-blue" style="padding:8px 16px;" onclick="saveSettings()">Save Settings</button>
        </div>
      </div>

      <div class="panel-card">
        <h3>Built-in Engines Status</h3>
        <div class="engine-grid" id="engineGrid"></div>
      </div>
    </section>

    <div class="statusbar">
      <span id="engineSummary">ENGINE: Checking...</span>
      <span>THOLVEX FETCH • SYSTEM TRAY ACTIVE</span>
    </div>
  </main>
</div>

<div class="modal-backdrop" id="quickModal">
  <div class="modal-shell">
    <div class="modal-card">
      <div class="modal-head">
        <h2>Tholvex Quick Download</h2>
        <button class="ico-btn" onclick="closeModal()">✕</button>
      </div>
      <input class="url-box" id="modalUrl" type="url" style="width:100%; font-size:12.5px; padding:10px 12px; margin-bottom:10px;" />
      <div style="font-size:13px; font-weight:700; color:var(--muted);">Select Format</div>
      <div class="fmt-pills" id="fmtPills">
        <button class="fmt-pill selected" data-mode="video_best" onclick="selectFmt(this)">4K / Best MP4</button>
        <button class="fmt-pill" data-mode="video_1080" onclick="selectFmt(this)">1080p MP4</button>
        <button class="fmt-pill" data-mode="video_720" onclick="selectFmt(this)">720p MP4</button>
        <button class="fmt-pill" data-mode="audio_mp3" onclick="selectFmt(this)">MP3 Audio</button>
        <button class="fmt-pill" data-mode="image_gallery" onclick="selectFmt(this)">Image / Gallery</button>
        <button class="fmt-pill" data-mode="direct_file" onclick="selectFmt(this)">Direct File</button>
      </div>
      <div class="modal-actions">
        <label style="display:flex; align-items:center; gap:8px; font-family:'JetBrains Mono',monospace; font-size:12px; font-weight:700; cursor:pointer;">
          <input type="checkbox" id="modalTurbo" checked style="width:18px; height:18px;" />
          16x Turbo Speed (aria2c)
        </label>
        <button class="pill-btn pill-red" onclick="confirmModalDownload()">DOWNLOAD NOW</button>
      </div>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
let currentFilter = 'all';
let selectedMode = 'video_best';
let allTasks = [];

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.display = 'block';
  setTimeout(() => { el.style.display = 'none'; }, 2400);
}
function escapeHtml(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function setActiveNav(btn) {
  document.querySelectorAll('.nav-item').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
}
function setFilter(filter, btn) {
  currentFilter = filter;
  setActiveNav(btn);
  document.querySelectorAll('.view-section').forEach(v => v.classList.remove('active'));
  document.getElementById('viewDownloads').classList.add('active');
  const titles = {all:'All Downloads', downloading:'Downloading', completed:'Completed', video:'Videos', audio:'Audio', image:'Images'};
  document.getElementById('sectionHeading').textContent = titles[filter] || 'Downloads';
  renderTasks();
}
function showTab(tab, btn) {
  setActiveNav(btn);
  document.querySelectorAll('.view-section').forEach(v => v.classList.remove('active'));
  if (tab === 'browser') document.getElementById('viewBrowser').classList.add('active');
  if (tab === 'settings') document.getElementById('viewSettings').classList.add('active');
}
function selectFmt(btn) {
  document.querySelectorAll('.fmt-pill').forEach(p => p.classList.remove('selected'));
  btn.classList.add('selected');
  selectedMode = btn.dataset.mode;
}
function openQuickModal(url, defaultMode) {
  document.getElementById('modalUrl').value = url || '';
  const match = document.querySelector(`.fmt-pill[data-mode="${defaultMode || 'video_best'}"]`);
  if (match) selectFmt(match);
  document.getElementById('quickModal').classList.add('open');
}
function closeModal() { document.getElementById('quickModal').classList.remove('open'); }

async function openQuickModalFromInput() {
  let url = document.getElementById('urlInput').value.trim();
  if (!url) {
    try {
      const clip = await navigator.clipboard.readText();
      if (clip && clip.trim().startsWith('http')) url = clip.trim();
    } catch (e) {}
  }
  if (!url) return toast('Paste a valid http/https link first');
  document.getElementById('urlInput').value = '';
  openQuickModal(url, 'video_best');
}

async function confirmModalDownload() {
  const url = document.getElementById('modalUrl').value.trim();
  const turbo = document.getElementById('modalTurbo').checked;
  if (!url) return toast('Link required');
  closeModal();
  const res = await fetch('/api/download', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({url, mode: selectedMode, turbo})
  });
  const data = await res.json();
  if (!res.ok) return toast(data.error || 'Failed to start');
  toast('Download started!');
  pollState();
}

async function taskAction(action, id) {
  await fetch(`/api/${action}`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id})
  });
  pollState();
}
async function openBaseFolder() { await fetch('/api/open_folder', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}); }
async function openExtensionFolder() { await fetch('/api/open_extension_folder', {method:'POST'}); }
async function clearDone() { await fetch('/api/clear', {method:'POST'}); pollState(); }

async function saveSettings() {
  const threads = parseInt(document.getElementById('threadsSlider').value, 10);
  const clipboard_monitor = document.getElementById('clipToggle').checked;
  const minimize_to_tray = document.getElementById('trayToggle').checked;
  const speed_limit = document.getElementById('speedLimitInput').value.trim();
  await fetch('/api/settings', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({threads, clipboard_monitor, minimize_to_tray, speed_limit})
  });
  toast('Settings saved!');
}

function renderTasks() {
  const grid = document.getElementById('cardsGrid');
  const filtered = allTasks.filter(t => {
    if (currentFilter === 'all') return true;
    if (currentFilter === 'downloading') return t.status === 'downloading' || t.status === 'queued';
    if (currentFilter === 'completed') return t.status === 'completed';
    return t.category === currentFilter;
  });
  if (!filtered.length) {
    grid.innerHTML = `<div class="empty-box">No items in this view. Paste a link above or click the red button in your browser.</div>`;
    return;
  }
  grid.innerHTML = filtered.map(t => {
    const isRunning = t.status === 'downloading' || t.status === 'queued';
    const isPaused = t.status === 'paused';
    const isDone = t.status === 'completed';
    const isErr = t.status === 'error' || t.status === 'cancelled';
    const barCls = isDone ? 'green' : (isErr ? 'red' : (isPaused ? 'paused' : ''));
    const statusTag = isDone
      ? `<span class="tag tag-green">100% DONE</span>`
      : isPaused
      ? `<span class="tag tag-muted">PAUSED</span>`
      : isErr
      ? `<span class="tag tag-red">${escapeHtml(t.status.toUpperCase())}</span>`
      : `<span class="tag tag-gold">${t.threads} THREADS</span>`;
    return `
      <div class="dl-card">
        <div class="dl-top">
          <div class="dl-title">${escapeHtml(t.title)}</div>
          <div class="icon-actions">
            ${isRunning ? `<button class="ico-btn" title="Pause" onclick="taskAction('pause','${t.id}')">❚❚</button>` : ''}
            ${(isPaused || t.status === 'error') ? `<button class="ico-btn" title="Resume" onclick="taskAction('resume','${t.id}')">▶</button>` : ''}
            <button class="ico-btn" title="Open Folder" onclick="taskAction('open_folder','${t.id}')">📁</button>
            <button class="ico-btn" title="Cancel / Remove" onclick="taskAction('cancel','${t.id}')">✕</button>
          </div>
        </div>
        <div class="prog-row">
          <div class="pct-txt">${t.progress}%</div>
          <div class="bar-track"><div class="bar-fill ${barCls}" style="width:${t.progress}%"></div></div>
        </div>
        <div class="dl-foot">
          <span>${escapeHtml(t.detail)}${t.speed_text ? ' • ' + escapeHtml(t.speed_text) : ''}</span>
          ${statusTag}
        </div>
      </div>
    `;
  }).join('');
}

let settingsLoaded = false;
async function pollState() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();
    allTasks = data.tasks || [];

    document.getElementById('cntAll').textContent = allTasks.length;
    document.getElementById('cntRun').textContent = allTasks.filter(t => t.status === 'downloading' || t.status === 'queued').length;
    document.getElementById('cntDone').textContent = allTasks.filter(t => t.status === 'completed').length;
    document.getElementById('cntVid').textContent = allTasks.filter(t => t.category === 'video').length;
    document.getElementById('cntAud').textContent = allTasks.filter(t => t.category === 'audio').length;
    document.getElementById('cntImg').textContent = allTasks.filter(t => t.category === 'image').length;

    const totalMbps = allTasks.reduce((acc, t) => acc + (t.status === 'downloading' ? (t.speed_mbps || 0) : 0), 0);
    document.getElementById('globalSpeed').textContent = `${totalMbps.toFixed(1)} MB/s`;

    const tl = data.tools;
    const readyList = [];
    if (tl.yt_dlp) readyList.push('yt-dlp');
    if (tl.aria2c) readyList.push('aria2c');
    if (tl.ffmpeg) readyList.push('FFmpeg');
    if (tl.gallery_dl) readyList.push('gallery-dl');
    document.getElementById('engineSummary').textContent = `ENGINE READY: ${readyList.join(' + ') || 'Direct Python Only'}`;

    document.getElementById('engineGrid').innerHTML = [
      ['yt-dlp', tl.yt_dlp],
      ['FFmpeg', tl.ffmpeg],
      ['aria2c (16x)', tl.aria2c],
      ['gallery-dl', tl.gallery_dl],
    ].map(([name, ok]) => `
      <div class="engine-pill">
        <span>${name}</span>
        <span class="tag ${ok ? 'tag-green' : 'tag-muted'}">${ok ? 'ACTIVE' : 'MISSING'}</span>
      </div>
    `).join('');

    if (!settingsLoaded && data.config) {
      settingsLoaded = true;
      document.getElementById('threadsSlider').value = data.config.threads || 16;
      document.getElementById('threadsVal').textContent = data.config.threads || 16;
      document.getElementById('clipToggle').checked = !!data.config.clipboard_monitor;
      document.getElementById('trayToggle').checked = data.config.minimize_to_tray !== false;
      document.getElementById('speedLimitInput').value = data.config.speed_limit || '';
      document.getElementById('baseDirText').textContent = data.config.base_dir || '';
    }

    if (data.capture && data.capture.url) {
      openQuickModal(data.capture.url, data.capture.mode);
    }

    renderTasks();
  } catch (e) {}
}

document.getElementById('urlInput').addEventListener('keydown', e => {
  if (e.key === 'Enter') openQuickModalFromInput();
});

pollState();
setInterval(pollState, 900);
</script>
</body>
</html>
"""


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def _send_json(self, code: int, data: dict):
        raw = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, code: int, content: str):
        raw = content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._send_html(200, HTML_UI)
            return
        if parsed.path == "/logo.png":
            logo_path = get_resource_path("tholvex_logo.png")
            if logo_path.exists():
                raw = logo_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_error(404)
            return
        if parsed.path == "/api/ping":
            self._send_json(200, {"ok": True, "app": "Tholvex Fetch"})
            return
        if parsed.path == "/api/status":
            with TASKS_LOCK:
                items = [
                    {k: v for k, v in t.items() if k != "meta"}
                    for t in sorted(TASKS.values(), key=lambda x: x["created_at"], reverse=True)
                ]
            capture = None
            with CAPTURE_LOCK:
                if PENDING_CAPTURES:
                    capture = PENDING_CAPTURES.pop(0)
            self._send_json(200, {
                "tools": check_tools(),
                "tasks": items,
                "config": CONFIG,
                "capture": capture,
            })
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if self.path == "/api/capture":
            url = body.get("url", "")
            mode = body.get("mode", "")
            auto_start = bool(body.get("auto_start", False))
            meta = {
                "filename": body.get("filename", ""),
                "cookies": body.get("cookies", ""),
                "referrer": body.get("referrer", ""),
                "user_agent": body.get("user_agent", ""),
            }
            if auto_start:
                try:
                    task = create_and_start_task(url, mode or guess_default_mode(url), True, meta=meta)
                    bring_window_to_front()
                    self._send_json(200, {"ok": True, "task": task})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
            else:
                queue_capture_popup(url, source="extension", suggested_mode=mode)
                self._send_json(200, {"ok": True})
            return

        if self.path == "/api/download":
            try:
                task = create_and_start_task(
                    body.get("url", ""),
                    body.get("mode", "video_best"),
                    body.get("turbo", True),
                )
                self._send_json(200, {"ok": True, "task": task})
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/pause":
            tid = body.get("id")
            with TASKS_LOCK:
                if tid in TASKS:
                    TASKS[tid]["paused"] = True
                proc = PROCESSES.get(tid)
            if proc and proc.poll() is None:
                proc.terminate()
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/resume":
            ok = resume_task(body.get("id"))
            self._send_json(200, {"ok": ok})
            return

        if self.path == "/api/cancel":
            tid = body.get("id")
            with TASKS_LOCK:
                t = TASKS.get(tid)
                if t:
                    if t["status"] in ("downloading", "queued"):
                        t["cancelled"] = True
                    else:
                        del TASKS[tid]
                proc = PROCESSES.get(tid)
            if proc and proc.poll() is None:
                proc.terminate()
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/clear":
            with TASKS_LOCK:
                for k in [k for k, v in TASKS.items() if v["status"] in ("completed", "cancelled")]:
                    del TASKS[k]
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/open_folder":
            tid = body.get("id")
            target = Path(CONFIG.get("base_dir", DEFAULT_CONFIG["base_dir"]))
            if tid:
                with TASKS_LOCK:
                    if tid in TASKS and TASKS[tid].get("folder"):
                        target = Path(TASKS[tid]["folder"])
            open_path(target)
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/open_extension_folder":
            app_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
            ext_dir = app_dir / "browser_extension"
            open_path(ext_dir if ext_dir.exists() else app_dir)
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/settings":
            if "threads" in body:
                CONFIG["threads"] = max(1, min(16, int(body["threads"])))
            if "clipboard_monitor" in body:
                CONFIG["clipboard_monitor"] = bool(body["clipboard_monitor"])
            if "minimize_to_tray" in body:
                CONFIG["minimize_to_tray"] = bool(body["minimize_to_tray"])
            if "speed_limit" in body:
                CONFIG["speed_limit"] = str(body["speed_limit"]).strip()
            save_config(CONFIG)
            self._send_json(200, {"ok": True, "config": CONFIG})
            return

        self.send_error(404)


def start_server():
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    server.serve_forever()


def start_system_tray():
    """Creates a persistent Windows System Tray icon using the Tholvex logo."""
    global TRAY_ICON
    try:
        import pystray  # type: ignore
        from PIL import Image  # type: ignore
    except Exception:
        return

    logo_path = get_resource_path("tholvex_logo.png")
    if logo_path.exists():
        icon_img = Image.open(logo_path).convert("RGBA").resize((64, 64))
    else:
        icon_img = Image.new("RGBA", (64, 64), (232, 74, 45, 255))

    def on_open(icon, item):
        bring_window_to_front()

    def on_downloads(icon, item):
        open_path(Path(CONFIG.get("base_dir", DEFAULT_CONFIG["base_dir"])))

    def on_quit(icon, item):
        global FORCE_QUIT
        FORCE_QUIT = True
        try:
            icon.stop()
        except Exception:
            pass
        if WEBVIEW_WINDOW is not None:
            try:
                WEBVIEW_WINDOW.destroy()
            except Exception:
                pass
        os._exit(0)

    menu = pystray.Menu(
        pystray.MenuItem("Open Tholvex Fetch", on_open, default=True),
        pystray.MenuItem("Open Downloads Folder", on_downloads),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Completely", on_quit),
    )
    TRAY_ICON = pystray.Icon("TholvexFetch", icon_img, "Tholvex Fetch (Running)", menu)
    threading.Thread(target=TRAY_ICON.run, daemon=True).start()


def main():
    threading.Thread(target=start_server, daemon=True).start()
    threading.Thread(target=clipboard_watcher_loop, daemon=True).start()
    time.sleep(0.35)

    try:
        import webview  # type: ignore
        global WEBVIEW_WINDOW
        WEBVIEW_WINDOW = webview.create_window(
            "Tholvex Fetch — Fast Download Manager",
            APP_URL,
            width=1140,
            height=720,
            min_size=(860, 560),
        )

        def on_closing():
            if not FORCE_QUIT and CONFIG.get("minimize_to_tray", True):
                WEBVIEW_WINDOW.hide()
                return False  # Cancel close -> stay running in System Tray!
            return True

        WEBVIEW_WINDOW.events.closing += on_closing
        start_system_tray()
        webview.start()
        return
    except Exception:
        pass

    # Fallback if pywebview is unavailable
    for browser_exe in (
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if browser_exe and os.path.exists(browser_exe):
            subprocess.Popen([browser_exe, f"--app={APP_URL}", "--window-size=1140,720"])
            break
    else:
        webbrowser.open(APP_URL)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
