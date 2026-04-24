#!/usr/bin/env python3
"""
Ance Streaming — Video Streamer (TV)

  Video (MP4/MKV/…)  → FFmpeg → HLS segments in ./hls/

  Writes hls/now_playing_video.json so the web UI always knows
  what is currently playing.

Usage:
    python3 stream_video.py

Playlist:
    Put a playlist.txt in media/video/ (one filename
    per line; # = comment) to override the automatic A-Z scan.
    If no playlist.txt is found, files are played in A-Z order.
"""

import json
import os
import re
import subprocess
import sys
import time

# ── CONFIG ────────────────────────────────────────────────────────────────────
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
VIDEO_DIR    = os.path.join(SCRIPT_DIR, "media", "video")
HLS_DIR      = os.path.join(SCRIPT_DIR, "hls")
NOW_PLAYING  = os.path.join(HLS_DIR, "now_playing_video.json")

HLS_TIME = 4   # seconds per HLS segment
HLS_LIST = 5   # segments kept in playlist
LOOP         = True

VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
# ─────────────────────────────────────────────────────────────────────────────


def scan_dir(directory, exts):
    """Return sorted list of filenames whose extension is in exts."""
    if not os.path.isdir(directory):
        return []
    return sorted(
        fn for fn in os.listdir(directory)
        if os.path.splitext(fn)[1].lower() in exts
    )


def load_playlist_txt(directory):
    """Load playlist.txt from directory; return list of filenames or []."""
    txt = os.path.join(directory, "playlist.txt")
    if not os.path.isfile(txt):
        return []
    entries = []
    with open(txt, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if line and not line.startswith("#"):
                entries.append(line)
    return entries


def build_playlist():
    """
    Returns list of (filepath, media_type) tuples.
    Priority:
      1. playlist.txt if present
      2. Auto-scan A-Z
    """
    video_list = load_playlist_txt(VIDEO_DIR) or scan_dir(VIDEO_DIR, VIDEO_EXTS)
    video_items = [(os.path.join(VIDEO_DIR, fn), "video") for fn in video_list]

    print(f"  Playlist: {len(video_items)} video tracks")
    return video_items


def get_track_info(filepath):
    """Extract title/artist tags via ffprobe; fall back to cleaned filename."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_entries", "format_tags=title,artist", filepath],
            capture_output=True, text=True, timeout=5,
        )
        tags   = json.loads(result.stdout).get("format", {}).get("tags", {})
        title  = tags.get("title")  or tags.get("Title")  or ""
        artist = tags.get("artist") or tags.get("Artist") or ""
        if not title:
            title = clean_filename(filepath)
        return title, artist
    except Exception:
        return clean_filename(filepath), ""


def clean_filename(filepath):
    name = os.path.splitext(os.path.basename(filepath))[0]
    name = re.sub(r"^y2mate\.com\s*-\s*", "", name)
    name = re.sub(r"_\d+[pP]$", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def write_now_playing(title, artist, media_type, hls_url=""):
    os.makedirs(HLS_DIR, exist_ok=True)
    payload = {
        "title":      title,
        "artist":     artist,
        "type":       media_type,
        "hls_url":    hls_url,
        "updated_at": time.time(),
    }
    with open(NOW_PLAYING, "w", encoding="utf-8") as f:
        json.dump(payload, f)


def clear_hls():
    if not os.path.isdir(HLS_DIR):
        return
    for fn in os.listdir(HLS_DIR):
        if fn.endswith((".ts", ".m3u8")):
            try:
                os.remove(os.path.join(HLS_DIR, fn))
            except OSError:
                pass


def stream_video(filepath, title, artist):
    display      = f"{artist} - {title}" if artist else title
    hls_playlist = os.path.join(HLS_DIR, "stream.m3u8")
    hls_url      = "/hls/stream.m3u8"

    os.makedirs(HLS_DIR, exist_ok=True)
    clear_hls()
    write_now_playing(title, artist, "video", hls_url)

    cmd = [
        "ffmpeg", "-re",
        "-i", filepath,
        "-vf", ("scale='min(1280,iw)':'min(720,ih)'"
                ":force_original_aspect_ratio=decrease"),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-f", "hls",
        "-hls_time",             str(HLS_TIME),
        "-hls_list_size",        str(HLS_LIST),
        "-hls_flags",            "delete_segments+append_list",
        "-hls_segment_filename", os.path.join(HLS_DIR, "seg%03d.ts"),
        hls_playlist,
    ]
    print(f"\n[VIDEO] {display}")
    print(f"  ↳ HLS → http://localhost:9000{hls_url}")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)

    # Wait up to 15 s for the first .m3u8 to appear
    for _ in range(30):
        if os.path.exists(hls_playlist):
            break
        time.sleep(0.5)

    # Re-write now_playing so the browser picks up the URL
    write_now_playing(title, artist, "video", hls_url)
    print("  ↳ HLS ready")
    _drain_stderr(proc)
    proc.wait()
    return proc.returncode


def _drain_stderr(proc):
    error_keywords = {"Error", "error", "Invalid", "failed",
                      "No such", "Connection refused"}
    try:
        for line in proc.stderr:
            line = line.rstrip()
            if any(k in line for k in error_keywords):
                print(f"  [FFmpeg] {line}")
    except KeyboardInterrupt:
        proc.terminate()
        raise


def main():
    os.makedirs(HLS_DIR,    exist_ok=True)
    os.makedirs(VIDEO_DIR,  exist_ok=True)

    playlist = build_playlist()
    if not playlist:
        print(f"[ERROR] No playable video files found.\n"
              f"  Video → {VIDEO_DIR}")
        sys.exit(1)

    print("=" * 60)
    print(f"  Ance TV  —  Video Streamer")
    print(f"  Video → HLS in {HLS_DIR}")
    print(f"  Status → {NOW_PLAYING}")
    print(f"  Tracks: {len(playlist)}  |  loop={LOOP}")
    print("=" * 60)
    print("  Press Ctrl+C to stop.\n")

    write_now_playing("Ance TV", "", "video")

    pass_num = 0
    try:
        while True:
            pass_num += 1
            if LOOP and pass_num > 1:
                print(f"\n--- Loop pass {pass_num} ---")

            for filepath, _ in playlist:
                if not os.path.exists(filepath):
                    print(f"[SKIP] Not found: {filepath}")
                    continue

                title, artist = get_track_info(filepath)
                rc = stream_video(filepath, title, artist)

                if rc not in (0, 255):
                    print(f"  [WARN] FFmpeg exited with code {rc}")

            if not LOOP:
                print("\nPlaylist finished.")
                break

    except KeyboardInterrupt:
        print("\n\nStopped.")
        write_now_playing("Offline", "", "video")
        sys.exit(0)


if __name__ == "__main__":
    main()
