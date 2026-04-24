#!/usr/bin/env python3
"""
Ance Streaming — Audio Streamer (Radio)

  Audio (MP3/FLAC/…) → FFmpeg → Icecast2 :8000/stream

  Writes hls/now_playing_audio.json so the web UI always knows
  what is currently playing.

Usage:
    python3 stream_audio.py

Playlist:
    Put a playlist.txt in media/audio/ (one filename
    per line; # = comment) to override the automatic A-Z scan.
    If no playlist.txt is found, files are played in A-Z order.
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# ── CONFIG ────────────────────────────────────────────────────────────────────
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR    = os.path.join(SCRIPT_DIR, "media", "audio")
HLS_DIR      = os.path.join(SCRIPT_DIR, "hls")
NOW_PLAYING  = os.path.join(HLS_DIR, "now_playing_audio.json")

ICECAST_HOST  = "127.0.0.1"
ICECAST_PORT  = 8000
ICECAST_MOUNT = "/stream"
SOURCE_PASS   = "hackme"
ADMIN_PASS    = "hackme"
STATION_NAME  = "Ance Radio"
BITRATE       = "128k"
LOOP          = True

AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".aac", ".wav", ".m4a"}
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
    audio_list = load_playlist_txt(AUDIO_DIR) or scan_dir(AUDIO_DIR, AUDIO_EXTS)
    audio_items = [(os.path.join(AUDIO_DIR, fn), "audio") for fn in audio_list]

    print(f"  Playlist: {len(audio_items)} audio tracks")
    return audio_items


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


def write_now_playing(title, artist, media_type):
    os.makedirs(HLS_DIR, exist_ok=True)
    payload = {
        "title":      title,
        "artist":     artist,
        "type":       media_type,
        "hls_url":    "",
        "updated_at": time.time(),
    }
    with open(NOW_PLAYING, "w", encoding="utf-8") as f:
        json.dump(payload, f)


def push_icecast_metadata(display_title):
    encoded = urllib.parse.quote(display_title)
    url = (f"http://{ICECAST_HOST}:{ICECAST_PORT}/admin/metadata"
           f"?mount={ICECAST_MOUNT}&mode=updinfo&song={encoded}")
    try:
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, "admin", ADMIN_PASS)
        opener = urllib.request.build_opener(
            urllib.request.HTTPBasicAuthHandler(mgr))
        opener.open(url, timeout=3)
        print(f"  ↳ Icecast metadata → {display_title}")
    except Exception as exc:
        print(f"  ↳ Icecast metadata push failed: {exc}")


def stream_audio(filepath, title, artist):
    display = f"{artist} - {title}" if artist else title
    write_now_playing(title, artist, "audio")

    cmd = [
        "ffmpeg", "-re",
        "-i", filepath,
        "-vn",
        "-c:a", "libmp3lame", "-b:a", BITRATE, "-ar", "44100",
        "-f", "mp3",
        "-ice_name",  STATION_NAME,
        "-ice_genre", "Gospel / Afro / Mix",
        "-ice_url",   f"http://{ICECAST_HOST}:{ICECAST_PORT}",
        "-content_type", "audio/mpeg",
        "-metadata", f"title={display}",
        f"icecast://source:{SOURCE_PASS}@{ICECAST_HOST}:{ICECAST_PORT}{ICECAST_MOUNT}",
    ]
    print(f"\n[AUDIO] {display}")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
    time.sleep(1.5)
    push_icecast_metadata(display)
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
    os.makedirs(AUDIO_DIR,  exist_ok=True)

    playlist = build_playlist()
    if not playlist:
        print(f"[ERROR] No playable audio files found.\n"
              f"  Audio → {AUDIO_DIR}")
        sys.exit(1)

    print("=" * 60)
    print(f"  {STATION_NAME}  —  Audio Streamer")
    print(f"  Audio → icecast://{ICECAST_HOST}:{ICECAST_PORT}{ICECAST_MOUNT}")
    print(f"  Status → {NOW_PLAYING}")
    print(f"  Tracks: {len(playlist)}  |  loop={LOOP}")
    print("=" * 60)
    print("  Press Ctrl+C to stop.\n")

    write_now_playing(STATION_NAME, "", "audio")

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
                rc = stream_audio(filepath, title, artist)

                if rc not in (0, 255):
                    print(f"  [WARN] FFmpeg exited with code {rc}")

            if not LOOP:
                print("\nPlaylist finished.")
                break

    except KeyboardInterrupt:
        print("\n\nStopped.")
        write_now_playing("Offline", "", "audio")
        sys.exit(0)


if __name__ == "__main__":
    main()
