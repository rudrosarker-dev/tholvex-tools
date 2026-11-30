#!/usr/bin/env python3
"""
Tholvex Clean — Offline Deep Metadata Remover & Privacy Auditor
Theme: Locked Tactile Editorial Paper (#EDE7D6 + #F4AE3F + #2D30DA)
Supports: Images (JPG/PNG/WEBP/BMP/TIFF/GIF/HEIC/AVIF), Videos & Audio (MP4/MOV/MKV/MP3/WAV/FLAC/M4A),
          PDFs (deep rewrite), and Office Files (DOCX/XLSX/PPTX).
100% Local & Offline — Zero Telemetry.
"""

import glob
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import webbrowser
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 18766
APP_URL = f"http://{HOST}:{PORT}"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic", ".avif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}
PDF_EXTS = {".pdf"}
OFFICE_EXTS = {".docx", ".xlsx", ".pptx"}
ALL_SUPPORTED = IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS | PDF_EXTS | OFFICE_EXTS

HIGH_RISK_KEYS = (
    "gps", "latitude", "longitude", "location", "author", "creator", "artist",
    "owner", "serial", "camera", "model", "make", "lens", "software", "encoder",
    "c2pa", "jumbf", "contentcredentials", "company", "manager", "lastmodifiedby",
    "hostcomputer", "device", "imei", "datetime", "createdate", "modifydate",
)

FILES_DB = {}
DB_LOCK = threading.Lock()
HISTORY = []
WEBVIEW_WINDOW = None


def get_resource_path(filename: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / filename
        if p.exists():
            return p
    return Path(__file__).parent / filename


def find_executable(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if sys.platform == "win32":
        exe_name = name if name.lower().endswith(".exe") else f"{name}.exe"
        local_app = os.environ.get("LOCALAPPDATA", "")
        user_profile = os.environ.get("USERPROFILE", "")
        candidates = [
            os.path.join(local_app, "Microsoft", "WinGet", "Links", exe_name),
            os.path.join(user_profile, "scoop", "shims", exe_name),
            os.path.join(r"C:\ProgramData\chocolatey\bin", exe_name),
        ]
        for pat in (
            os.path.join(local_app, "Microsoft", "WinGet", "Packages", f"*{name}*", "**", exe_name),
        ):
            candidates.extend(glob.glob(pat, recursive=True))
        for c in candidates:
            if c and os.path.isfile(c):
                return c
    return ""


def check_engines() -> dict:
    has_pil = False
    has_pypdf = False
    try:
        import PIL  # noqa
        has_pil = True
    except Exception:
        pass
    try:
        import pypdf  # noqa
        has_pypdf = True
    except Exception:
        pass
    return {
        "pillow": has_pil,
        "ffmpeg": bool(find_executable("ffmpeg")),
        "pypdf": has_pypdf,
        "exiftool": bool(find_executable("exiftool")),
    }


def classify_risk(key: str) -> str:
    k = key.lower()
    if any(w in k for w in ("gps", "latitude", "longitude", "location", "serial", "owner", "author", "creator", "lastmodifiedby", "c2pa")):
        return "HIGH"
    if any(w in k for w in ("model", "make", "software", "encoder", "device", "date", "time", "company", "lens")):
        return "MEDIUM"
    return "LOW"


def inspect_metadata(file_path: Path) -> list:
    """Returns list of dicts: {key, value, risk}."""
    ext = file_path.suffix.lower()
    tags = []
    seen = set()

    def add_tag(k, v):
        ks = str(k).strip()
        vs = str(v).strip()
        if not ks or not vs or vs in ("None", "{}", "[]"):
            return
        if len(vs) > 180:
            vs = vs[:177] + "..."
        low = ks.lower()
        if low in seen:
            return
        seen.add(low)
        tags.append({"key": ks, "value": vs, "risk": classify_risk(ks)})

    # 1. ExifTool if available (reads deep EXIF/XMP/IPTC/C2PA/QuickTime)
    exiftool_bin = find_executable("exiftool")
    if exiftool_bin:
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            res = subprocess.run(
                [exiftool_bin, "-j", "-G", str(file_path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15, creationflags=creationflags,
            )
            if res.returncode == 0 and res.stdout.strip():
                arr = json.loads(res.stdout)
                if arr and isinstance(arr[0], dict):
                    skip_prefixes = ("File:", "System:", "Composite:", "SourceFile", "ExifTool:")
                    for k, v in arr[0].items():
                        if k.startswith(skip_prefixes):
                            continue
                        if any(k.endswith(x) for x in (":ImageWidth", ":ImageHeight", ":BitDepth", ":ColorType", ":MIME Type", ":Duration")):
                            continue
                        add_tag(k, v)
        except Exception:
            pass

    # 2. Native Python inspection (always works even without ExifTool)
    if ext in IMAGE_EXTS:
        try:
            from PIL import Image, ExifTags
            with Image.open(file_path) as img:
                exif = img.getexif()
                if exif:
                    for tid, val in exif.items():
                        name = ExifTags.TAGS.get(tid, f"EXIF:{tid}")
                        add_tag(f"EXIF:{name}", val)
                    try:
                        gps = exif.get_ifd(0x8825)
                        if gps:
                            add_tag("GPS:Coordinates", str(dict(gps)))
                    except Exception:
                        pass
                for k, v in (img.info or {}).items():
                    if k.lower() in ("icc_profile", "jfif", "jfif_version", "jfif_unit", "jfif_density", "dpi", "transparency", "gamma"):
                        continue
                    add_tag(f"Info:{k}", v)
        except Exception:
            pass

    elif ext in VIDEO_EXTS or ext in AUDIO_EXTS:
        ffprobe_bin = find_executable("ffprobe")
        if ffprobe_bin:
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                res = subprocess.run(
                    [ffprobe_bin, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(file_path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=15, creationflags=creationflags,
                )
                if res.returncode == 0 and res.stdout.strip():
                    data = json.loads(res.stdout)
                    for k, v in (data.get("format", {}).get("tags") or {}).items():
                        add_tag(f"Media:{k}", v)
                    for idx, st in enumerate(data.get("streams") or []):
                        for k, v in (st.get("tags") or {}).items():
                            if k.lower() == "language":
                                continue
                            add_tag(f"Stream{idx}:{k}", v)
            except Exception:
                pass

    elif ext in PDF_EXTS:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(file_path))
            meta = reader.metadata or {}
            for k, v in meta.items():
                add_tag(f"PDF:{str(k).lstrip('/')}", v)
            if reader.xmp_metadata is not None:
                add_tag("PDF:XMP_Metadata", "Present (Embedded XML Stream)")
        except Exception:
            pass

    elif ext in OFFICE_EXTS:
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                for prop_file in ("docProps/core.xml", "docProps/app.xml"):
                    if prop_file in zf.namelist():
                        root = ET.fromstring(zf.read(prop_file))
                        for elem in root:
                            tag_name = elem.tag.split("}")[-1]
                            if elem.text and elem.text.strip():
                                add_tag(f"Office:{tag_name}", elem.text.strip())
        except Exception:
            pass

    # Sort HIGH risk first
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    tags.sort(key=lambda x: (order.get(x["risk"], 3), x["key"]))
    return tags


def make_output_path(src: Path, keep_backup: bool) -> Path:
    if not keep_backup:
        return src
    clean_dir = src.parent / "TholvexClean_Output"
    clean_dir.mkdir(parents=True, exist_ok=True)
    out = clean_dir / f"{src.stem}_clean{src.suffix}"
    counter = 1
    while out.exists():
        out = clean_dir / f"{src.stem}_clean_{counter}{src.suffix}"
        counter += 1
    return out


def apply_timestamp_option(target: Path, randomize_ts: bool):
    if not randomize_ts:
        return
    # Set to a neutral recent rounded timestamp (removes exact original shooting second)
    now = int(time.time())
    offset = random.randint(3600, 86400 * 30)
    neutral = now - offset
    os.utime(target, (neutral, neutral))


def scrub_image(src: Path, dst: Path, opts: dict):
    from PIL import Image, ImageOps
    reencode = bool(opts.get("reencode_image", True))
    scramble = bool(opts.get("pixel_anonymize", False))
    preserve_icc = bool(opts.get("preserve_color", True))

    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img)
        icc = img.info.get("icc_profile") if preserve_icc else None
        ext = src.suffix.lower()

        if scramble:
            rgb = img.convert("RGB")
            px = rgb.load()
            w, h = rgb.size
            # Subtle visually imperceptible sensor-fingerprint scrambling on sampled pixels
            step = max(1, (w * h) // 40000)
            for idx in range(0, w * h, step):
                x = idx % w
                y = idx // w
                r, g, b = px[x, y]
                px[x, y] = (
                    max(0, min(255, r + random.choice((-1, 0, 1)))),
                    max(0, min(255, g + random.choice((-1, 0, 1)))),
                    max(0, min(255, b + random.choice((-1, 0, 1)))),
                )
            clean_img = rgb
        else:
            clean_img = img.copy()

        save_kwargs = {}
        if icc:
            save_kwargs["icc_profile"] = icc

        tmp_out = dst.parent / f".tmp_{uuid.uuid4().hex[:8]}{dst.suffix}"
        if ext in (".jpg", ".jpeg"):
            if clean_img.mode not in ("RGB", "L"):
                clean_img = clean_img.convert("RGB")
            clean_img.save(tmp_out, format="JPEG", quality=95, subsampling=0, **save_kwargs)
        elif ext == ".png":
            clean_img.save(tmp_out, format="PNG", optimize=True, **save_kwargs)
        elif ext == ".webp":
            clean_img.save(tmp_out, format="WEBP", quality=95, **save_kwargs)
        else:
            clean_img.save(tmp_out, **save_kwargs)

    # Extra ExifTool deep pass if installed
    exiftool_bin = find_executable("exiftool")
    if exiftool_bin and not reencode:
        shutil.copy2(src, tmp_out)
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.run(
            [exiftool_bin, "-all=", "-overwrite_original", str(tmp_out)],
            capture_output=True, creationflags=creationflags,
        )
    elif exiftool_bin:
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.run(
            [exiftool_bin, "-all=", "-overwrite_original", str(tmp_out)],
            capture_output=True, creationflags=creationflags,
        )

    shutil.move(str(tmp_out), str(dst))


def scrub_media(src: Path, dst: Path):
    ffmpeg_bin = find_executable("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg not found. Run AUTO_SETUP_THOLVEX_CLEAN.bat first.")
    tmp_out = dst.parent / f".tmp_{uuid.uuid4().hex[:8]}{dst.suffix}"
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    cmd = [
        ffmpeg_bin, "-y", "-i", str(src),
        "-map", "0",
        "-map_metadata", "-1",
        "-map_chapters", "-1",
        "-fflags", "+bitexact",
        "-flags:v", "+bitexact",
        "-flags:a", "+bitexact",
        "-c", "copy",
        str(tmp_out),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=creationflags)
    if res.returncode != 0:
        # Fallback without -map 0 (some MP4s have data/timecode tracks that fail stream copy)
        cmd_fb = [
            ffmpeg_bin, "-y", "-i", str(src),
            "-map_metadata", "-1",
            "-map_chapters", "-1",
            "-c", "copy",
            str(tmp_out),
        ]
        res2 = subprocess.run(cmd_fb, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=creationflags)
        if res2.returncode != 0:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
            raise RuntimeError(res2.stderr[-180:] or "FFmpeg metadata strip failed.")
    shutil.move(str(tmp_out), str(dst))


def scrub_pdf(src: Path, dst: Path):
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({})
    tmp_out = dst.parent / f".tmp_{uuid.uuid4().hex[:8]}.pdf"
    with open(tmp_out, "wb") as f:
        writer.write(f)
    shutil.move(str(tmp_out), str(dst))


def scrub_office(src: Path, dst: Path):
    tmp_out = dst.parent / f".tmp_{uuid.uuid4().hex[:8]}{dst.suffix}"
    empty_core = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"/>'
    empty_app = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"/>'

    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "docProps/core.xml":
                zout.writestr(item, empty_core)
            elif item.filename == "docProps/app.xml":
                zout.writestr(item, empty_app)
            elif item.filename.startswith("docProps/custom"):
                continue
            else:
                zout.writestr(item, zin.read(item.filename))

    shutil.move(str(tmp_out), str(dst))


def add_file_to_queue(path_str: str) -> dict:
    p = Path(path_str)
    if not p.is_file():
        return None
    if p.suffix.lower() not in ALL_SUPPORTED:
        return None
    tags = inspect_metadata(p)
    high_cnt = sum(1 for t in tags if t["risk"] == "HIGH")
    fid = uuid.uuid4().hex[:10]
    rec = {
        "id": fid,
        "name": p.name,
        "path": str(p),
        "ext": p.suffix.lower().lstrip(".").upper(),
        "size_kb": round(p.stat().st_size / 1024.0, 1),
        "tags_before": tags,
        "tags_after": [],
        "before_count": len(tags),
        "after_count": None,
        "high_risk_count": high_cnt,
        "status": "ready",
        "output_path": "",
        "error": "",
    }
    with DB_LOCK:
        FILES_DB[fid] = rec
    return rec


def scrub_single_record(fid: str, opts: dict):
    with DB_LOCK:
        rec = FILES_DB.get(fid)
        if not rec:
            return
        rec["status"] = "cleaning"
        rec["error"] = ""
        src = Path(rec["path"])

    try:
        keep_backup = bool(opts.get("keep_backup", True))
        randomize_ts = bool(opts.get("randomize_timestamps", False))
        dst = make_output_path(src, keep_backup)
        ext = src.suffix.lower()

        if ext in IMAGE_EXTS:
            scrub_image(src, dst, opts)
        elif ext in VIDEO_EXTS or ext in AUDIO_EXTS:
            scrub_media(src, dst)
        elif ext in PDF_EXTS:
            scrub_pdf(src, dst)
        elif ext in OFFICE_EXTS:
            scrub_office(src, dst)
        else:
            raise RuntimeError(f"Unsupported format: {ext}")

        apply_timestamp_option(dst, randomize_ts)

        # Auto-verify zero metadata after cleaning!
        after_tags = inspect_metadata(dst)
        with DB_LOCK:
            rec["status"] = "cleaned"
            rec["output_path"] = str(dst)
            rec["tags_after"] = after_tags
            rec["after_count"] = len(after_tags)
            HISTORY.insert(0, {
                "name": rec["name"],
                "removed": max(0, rec["before_count"] - len(after_tags)),
                "remaining": len(after_tags),
                "output_path": str(dst),
                "time": time.strftime("%H:%M:%S"),
            })
            del HISTORY[50:]
    except Exception as exc:
        with DB_LOCK:
            rec["status"] = "error"
            rec["error"] = str(exc)[:180]


def open_folder(path_str: str):
    p = Path(path_str)
    folder = p.parent if p.is_file() else p
    if not folder.exists():
        return
    if sys.platform == "win32":
        os.startfile(str(folder))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Tholvex Clean — Deep Metadata Remover</title>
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
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: var(--charcoal);
    min-height: 100vh;
    background:
      radial-gradient(circle at 4% 4%, rgba(244,174,63,0.72) 0%, rgba(244,174,63,0) 42%),
      radial-gradient(circle at 96% 96%, rgba(45,48,218,0.78) 0%, rgba(45,48,218,0) 44%),
      var(--ivory);
    background-attachment: fixed;
  }
  .shell {
    display: grid; grid-template-columns: 230px 1fr; min-height: 100vh; padding: 18px; gap: 18px;
  }
  .sidebar {
    background: rgba(250,247,239,0.92); backdrop-filter: blur(12px);
    border-radius: 22px; padding: 18px 14px; box-shadow: var(--card-shadow);
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .brand { display: flex; align-items: center; gap: 11px; padding: 4px 8px 16px; border-bottom: 1px solid rgba(24,23,23,0.08); margin-bottom: 12px; }
  .brand img { width: 40px; height: 40px; border-radius: 12px; box-shadow: 0 4px 12px rgba(24,23,23,0.14); }
  .brand-name { font-weight: 800; font-size: 17px; }
  .brand-sub { font-size: 10.5px; color: var(--muted); font-weight: 700; }

  .nav-list { display: flex; flex-direction: column; gap: 4px; }
  .nav-btn {
    display: flex; justify-content: space-between; align-items: center;
    padding: 10px 12px; border-radius: 14px; border: none; background: transparent;
    font-size: 14px; font-weight: 700; color: var(--charcoal); cursor: pointer; text-align: left;
  }
  .nav-btn:hover { background: rgba(24,23,23,0.06); }
  .nav-btn.active { background: #FFFFFF; box-shadow: 0 4px 12px rgba(24,23,23,0.08), inset 3px 0 0 var(--green); }

  .main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .view { display: none; flex-direction: column; gap: 16px; flex: 1; }
  .view.active { display: flex; }

  .card { background: #FFFFFF; border-radius: 22px; padding: 20px; box-shadow: var(--card-shadow); }
  .dropzone {
    border: 2px dashed #CFC8B8; border-radius: 18px; padding: 28px 20px; text-align: center;
    background: var(--ivory-soft); transition: all 0.16s ease;
  }
  .dropzone.dragover { border-color: var(--blue); background: #EEF2FF; }
  .dropzone h2 { font-size: 20px; font-weight: 800; margin-bottom: 8px; }
  .fmt-row { display: flex; justify-content: center; flex-wrap: wrap; gap: 7px; margin: 10px 0 16px; }
  .fmt-tag { font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 999px; background: #EDE7D6; color: var(--charcoal); }

  .pill-btn {
    border: none; border-radius: 999px; padding: 11px 20px; font-size: 12.5px; font-weight: 800;
    cursor: pointer; box-shadow: var(--pill-shadow); transition: transform 0.14s ease;
  }
  .pill-btn:hover { transform: translateY(-1.5px); }
  .pill-red { background: linear-gradient(180deg, #F25B3E, #DC3E22); color: #fff; }
  .pill-blue { background: linear-gradient(180deg, #3F43EC, #2528C8); color: #fff; }
  .pill-green { background: linear-gradient(180deg, #27BE76, #18965A); color: #fff; }
  .pill-neutral { background: #FFFFFF; color: var(--charcoal); box-shadow: 0 4px 10px rgba(24,23,23,0.10); }

  .queue-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
  .file-card {
    background: #FFFFFF; border-radius: 20px; padding: 16px 18px; box-shadow: var(--card-shadow);
    display: flex; flex-direction: column; gap: 10px;
  }
  .file-name { font-weight: 800; font-size: 14px; word-break: break-all; }
  .tag { display: inline-block; font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 999px; }
  .tag-gold { background: #F8D487; color: var(--charcoal); }
  .tag-green { background: #DCF7E8; color: #137A48; }
  .tag-red { background: #FDDAD2; color: #C53017; }
  .tag-muted { background: #EAE5D9; color: var(--muted); }

  .action-bar {
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    background: #FFFFFF; border-radius: 20px; padding: 14px 20px; box-shadow: var(--card-shadow);
    margin-top: auto;
  }
  .two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }
  .meta-row {
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    padding: 9px 0; border-bottom: 1px solid #EFEAE0; font-size: 13px;
  }
  .meta-row:last-child { border-bottom: none; }
  .meta-key { font-weight: 800; }
  .meta-val { color: var(--muted); word-break: break-word; max-width: 220px; text-align: right; font-size: 12px; }
  .opt-row {
    display: flex; justify-content: space-between; align-items: center; gap: 12px;
    padding: 11px 0; border-bottom: 1px solid #EFEAE0; font-size: 13.5px; font-weight: 700;
  }
  .opt-row:last-child { border-bottom: none; }
  input[type="checkbox"] { width: 19px; height: 19px; cursor: pointer; accent-color: var(--green); }
  .toast {
    position: fixed; bottom: 20px; right: 20px; background: var(--charcoal); color: #fff;
    padding: 10px 18px; border-radius: 999px; font-size: 12.5px; font-weight: 700; display: none; z-index: 99;
  }
</style>
</head>
<body>
<div class="shell">
  <aside class="sidebar">
    <div>
      <div class="brand">
        <img src="/logo.png" alt="Tholvex Clean" />
        <div>
          <div class="brand-name">Tholvex Clean</div>
          <div class="brand-sub">OFFLINE PRIVACY SCRUBBER</div>
        </div>
      </div>
      <div class="nav-list">
        <button class="nav-btn active" onclick="showView('scrub', this)"><span>Drop &amp; Scrub</span><span id="qCount">0</span></button>
        <button class="nav-btn" onclick="showView('inspector', this)"><span>Metadata Inspector</span></button>
        <button class="nav-btn" onclick="showView('history', this)"><span>Batch History</span></button>
        <button class="nav-btn" onclick="showView('settings', this)"><span>Privacy Options</span></button>
      </div>
    </div>
    <div style="font-size:11px;font-weight:700;color:var(--muted);padding:6px 8px;" id="engineFooter">100% Offline • Checking...</div>
  </aside>

  <main class="main">
    <!-- DROP & SCRUB -->
    <section class="view active" id="viewScrub">
      <div class="card">
        <div class="dropzone" id="dropzone">
          <h2>Add Photos, Videos, Audio, PDFs, or Office Files</h2>
          <div class="fmt-row">
            <span class="fmt-tag">JPG / PNG / WEBP / HEIC</span>
            <span class="fmt-tag">MP4 / MOV / MKV</span>
            <span class="fmt-tag">MP3 / WAV / FLAC</span>
            <span class="fmt-tag">PDF / DOCX / XLSX / PPTX</span>
          </div>
          <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap;">
            <button class="pill-btn pill-blue" onclick="pickFiles()">+ Select Files</button>
            <button class="pill-btn pill-neutral" onclick="pickFolder()">+ Select Entire Folder</button>
            <button class="pill-btn pill-neutral" onclick="clearQueue()">Clear Queue</button>
          </div>
        </div>
      </div>

      <div class="queue-grid" id="queueGrid">
        <div class="card" style="grid-column:1/-1;text-align:center;color:var(--muted);">
          No files in queue yet. Click <b>+ Select Files</b> or <b>+ Select Entire Folder</b> to scan hidden metadata.
        </div>
      </div>

      <div class="action-bar">
        <label style="display:flex;align-items:center;gap:9px;font-weight:800;font-size:13.5px;cursor:pointer;">
          <input type="checkbox" id="optBackup" checked />
          Keep Original Backup (Save clean copy in TholvexClean_Output)
        </label>
        <button class="pill-btn pill-red" onclick="scrubAll()">SCRUB ALL METADATA (1-CLICK)</button>
      </div>
    </section>

    <!-- INSPECTOR -->
    <section class="view" id="viewInspector">
      <div class="two-col">
        <div class="card">
          <h3 id="inspTitle" style="margin-bottom:12px;">Metadata Inspector</h3>
          <div id="inspTags" style="max-height:460px;overflow-y:auto;">
            <p style="color:var(--muted);font-size:13.5px;">Click <b>Inspect</b> on any file in the queue to audit its hidden EXIF, GPS, Author, Software, and AI C2PA tags.</p>
          </div>
        </div>
        <div class="card">
          <h3 style="margin-bottom:12px;">After-Clean Verification</h3>
          <div id="inspAfter" style="max-height:460px;overflow-y:auto;">
            <p style="color:var(--muted);font-size:13.5px;">Scrub a file to see its verified post-clean metadata count here.</p>
          </div>
        </div>
      </div>
    </section>

    <!-- HISTORY -->
    <section class="view" id="viewHistory">
      <div class="card">
        <h3 style="margin-bottom:12px;">Cleaned Files History</h3>
        <div id="historyList"><p style="color:var(--muted);font-size:13.5px;">No cleaned files yet.</p></div>
      </div>
    </section>

    <!-- PRIVACY OPTIONS -->
    <section class="view" id="viewSettings">
      <div class="card">
        <h3 style="margin-bottom:12px;">Deep Privacy Options</h3>
        <label class="opt-row"><span>Re-encode Images (Strips EXIF, XMP, IPTC, Thumbnails &amp; AI C2PA)</span><input type="checkbox" id="optReencode" checked /></label>
        <label class="opt-row"><span>Preserve Image Color Profile (sRGB / Display P3)</span><input type="checkbox" id="optColor" checked /></label>
        <label class="opt-row"><span>Pixel Sensor Fingerprint Anonymizer (Invisible ±1 micro-noise)</span><input type="checkbox" id="optScramble" /></label>
        <label class="opt-row"><span>Randomize File Timestamps (Created / Modified Date)</span><input type="checkbox" id="optTimestamp" /></label>
      </div>
      <div class="card">
        <h3 style="margin-bottom:12px;">Local Offline Engines</h3>
        <div id="enginesList" style="display:flex;gap:10px;flex-wrap:wrap;"></div>
      </div>
    </section>
  </main>
</div>
<div class="toast" id="toast"></div>

<script>
let filesList = [];
let inspectedId = null;

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.display = 'block';
  setTimeout(() => { el.style.display = 'none'; }, 2400);
}
function esc(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function showView(name, btn) {
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.getElementById('view' + name.charAt(0).toUpperCase() + name.slice(1)).classList.add('active');
}

function getOptions() {
  return {
    keep_backup: document.getElementById('optBackup').checked,
    reencode_image: document.getElementById('optReencode').checked,
    preserve_color: document.getElementById('optColor').checked,
    pixel_anonymize: document.getElementById('optScramble').checked,
    randomize_timestamps: document.getElementById('optTimestamp').checked,
  };
}

async function pickFiles() {
  const res = await fetch('/api/pick_files', { method: 'POST' });
  const data = await res.json();
  if (data.added) toast(`Added ${data.added} file(s)`);
  poll();
}

async function pickFolder() {
  const res = await fetch('/api/pick_folder', { method: 'POST' });
  const data = await res.json();
  if (data.added) toast(`Scanned & added ${data.added} file(s)`);
  poll();
}

async function clearQueue() {
  await fetch('/api/clear', { method: 'POST' });
  inspectedId = null;
  poll();
}

async function scrubAll() {
  const res = await fetch('/api/scrub_all', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(getOptions())
  });
  const data = await res.json();
  toast(data.count ? `Scrubbing ${data.count} file(s)...` : 'No pending files to scrub');
  poll();
}

async function openOut(path) {
  await fetch('/api/open_folder', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path })
  });
}

function inspectFile(id) {
  inspectedId = id;
  renderInspector();
  showView('inspector', document.querySelectorAll('.nav-btn')[1]);
}

function renderInspector() {
  const rec = filesList.find(f => f.id === inspectedId);
  if (!rec) return;
  document.getElementById('inspTitle').textContent = `Detected Metadata — ${rec.name} (${rec.before_count} Tags)`;
  const beforeEl = document.getElementById('inspTags');
  if (!rec.tags_before.length) {
    beforeEl.innerHTML = `<span class="tag tag-green">No hidden metadata detected in original file</span>`;
  } else {
    beforeEl.innerHTML = rec.tags_before.map(t => {
      const cls = t.risk === 'HIGH' ? 'tag-red' : (t.risk === 'MEDIUM' ? 'tag-gold' : 'tag-muted');
      return `<div class="meta-row">
        <div><span class="meta-key">${esc(t.key)}</span> <span class="tag ${cls}" style="font-size:9.5px;margin-left:4px;">${t.risk}</span></div>
        <div class="meta-val">${esc(t.value)}</div>
      </div>`;
    }).join('');
  }

  const afterEl = document.getElementById('inspAfter');
  if (rec.status !== 'cleaned') {
    afterEl.innerHTML = `<p style="color:var(--muted);font-size:13.5px;">Click <b>SCRUB ALL METADATA</b> to clean and verify this file.</p>`;
  } else if (!rec.tags_after.length) {
    afterEl.innerHTML = `<div style="padding:18px;background:#DCF7E8;border-radius:16px;color:#137A48;font-weight:800;">
      ✓ VERIFIED: 0 Metadata Tags Remaining!<br/>
      <span style="font-size:12px;font-weight:600;">Saved to: ${esc(rec.output_path)}</span>
    </div>`;
  } else {
    afterEl.innerHTML = `<div style="margin-bottom:10px;"><span class="tag tag-gold">${rec.tags_after.length} non-personal structural tag(s) left</span></div>` +
      rec.tags_after.map(t => `<div class="meta-row"><span class="meta-key">${esc(t.key)}</span><span class="meta-val">${esc(t.value)}</span></div>`).join('');
  }
}

async function poll() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();
    filesList = data.files || [];
    document.getElementById('qCount').textContent = filesList.length;

    const eng = data.engines || {};
    const okList = Object.entries(eng).filter(([,v]) => v).map(([k]) => k);
    document.getElementById('engineFooter').textContent = `100% Offline • ${okList.join(' + ')}`;
    document.getElementById('enginesList').innerHTML = Object.entries(eng).map(([k, v]) =>
      `<span class="tag ${v ? 'tag-green' : 'tag-muted'}">${k.toUpperCase()}: ${v ? 'ACTIVE' : 'OPTIONAL'}</span>`
    ).join('');

    const grid = document.getElementById('queueGrid');
    if (!filesList.length) {
      grid.innerHTML = `<div class="card" style="grid-column:1/-1;text-align:center;color:var(--muted);">No files in queue yet. Click <b>+ Select Files</b> or <b>+ Select Entire Folder</b>.</div>`;
    } else {
      grid.innerHTML = filesList.map(f => {
        let badge = '';
        if (f.status === 'cleaned') {
          badge = `<span class="tag tag-green">✓ Cleaned (${f.after_count} Tags)</span>`;
        } else if (f.status === 'cleaning') {
          badge = `<span class="tag tag-gold">Scrubbing...</span>`;
        } else if (f.status === 'error') {
          badge = `<span class="tag tag-red">Error: ${esc(f.error)}</span>`;
        } else {
          const cls = f.high_risk_count > 0 ? 'tag-red' : 'tag-gold';
          badge = `<span class="tag ${cls}">${f.before_count} Tags Found${f.high_risk_count ? ` (${f.high_risk_count} High Risk)` : ''}</span>`;
        }
        return `<div class="file-card">
          <div class="file-name">${esc(f.name)}</div>
          <div>${badge}</div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:4px;">
            <span style="font-size:12px;color:var(--muted);font-weight:700;">${f.ext} • ${f.size_kb} KB</span>
            <div style="display:flex;gap:6px;">
              ${f.output_path ? `<button class="pill-btn pill-neutral" style="padding:5px 11px;font-size:11px;" onclick="openOut('${esc(f.output_path).replace(/\\\\/g,'\\\\\\\\')}')">Folder</button>` : ''}
              <button class="pill-btn pill-blue" style="padding:5px 12px;font-size:11px;" onclick="inspectFile('${f.id}')">Inspect</button>
            </div>
          </div>
        </div>`;
      }).join('');
    }

    const hist = data.history || [];
    const hEl = document.getElementById('historyList');
    if (hist.length) {
      hEl.innerHTML = hist.map(h => `<div class="meta-row">
        <div><b>${esc(h.name)}</b> <span class="tag tag-green" style="margin-left:6px;">-${h.removed} tags (${h.remaining} left)</span></div>
        <div style="font-size:12px;color:var(--muted);">${h.time}</div>
      </div>`).join('');
    }

    if (inspectedId) renderInspector();
  } catch (e) {}
}

poll();
setInterval(poll, 1200);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _json(self, code: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_UI.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/logo.png":
            lp = get_resource_path("tholvex_clean_logo.png")
            if lp.exists():
                raw = lp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_error(404)
            return
        if parsed.path == "/api/status":
            with DB_LOCK:
                flist = list(FILES_DB.values())
                hlist = list(HISTORY)
            self._json(200, {"files": flist, "history": hlist, "engines": check_engines()})
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if self.path == "/api/pick_files":
            added = 0
            if WEBVIEW_WINDOW is not None:
                import webview
                picked = WEBVIEW_WINDOW.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
                for fp in (picked or []):
                    if add_file_to_queue(fp):
                        added += 1
            self._json(200, {"ok": True, "added": added})
            return

        if self.path == "/api/pick_folder":
            added = 0
            if WEBVIEW_WINDOW is not None:
                import webview
                picked = WEBVIEW_WINDOW.create_file_dialog(webview.FOLDER_DIALOG)
                if picked and len(picked) > 0:
                    root = Path(picked[0])
                    for p in root.rglob("*"):
                        if p.is_file() and "TholvexClean_Output" not in p.parts:
                            if add_file_to_queue(str(p)):
                                added += 1
            self._json(200, {"ok": True, "added": added})
            return

        if self.path == "/api/clear":
            with DB_LOCK:
                FILES_DB.clear()
            self._json(200, {"ok": True})
            return

        if self.path == "/api/scrub_all":
            with DB_LOCK:
                pending = [fid for fid, r in FILES_DB.items() if r["status"] in ("ready", "error")]
            for fid in pending:
                threading.Thread(target=scrub_single_record, args=(fid, body), daemon=True).start()
            self._json(200, {"ok": True, "count": len(pending)})
            return

        if self.path == "/api/open_folder":
            open_folder(body.get("path", ""))
            self._json(200, {"ok": True})
            return

        self.send_error(404)


def start_server():
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


def main():
    threading.Thread(target=start_server, daemon=True).start()
    time.sleep(0.3)

    try:
        import webview  # type: ignore
        global WEBVIEW_WINDOW
        WEBVIEW_WINDOW = webview.create_window(
            "Tholvex Clean — Deep Metadata Remover",
            APP_URL,
            width=1140,
            height=720,
            min_size=(860, 560),
        )
        webview.start()
        return
    except Exception:
        webbrowser.open(APP_URL)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
