# 📻📺 Ance Streaming

A lightweight live **Radio** (audio) and **TV** (video) streaming platform served entirely via Python.  
Audio and video streams run **independently** from separate processes, so radio listeners and TV viewers are served simultaneously without interfering with each other.

Designed for local development and team collaboration — no cloud infra required to get started.

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  AUDIO STREAMER  (stream_audio.py)                                          │
│                                                                             │
│  media/audio/ (MP3)  ──► FFmpeg ──► Icecast2 :8000/stream  ────────────┐  │
│                                                                        │  │
│  Writes → ./hls/now_playing_audio.json                                 │  │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│  VIDEO STREAMER  (stream_video.py)                                          │
│                                                                             │
│  media/video/ (MP4)  ──► FFmpeg ──► ./hls/ (segments+.m3u8)  ─────────┐  │
│                                                                        │  │
│  Writes → ./hls/now_playing_video.json                                 │  │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│  WEB SERVER  (serve.py :9000)                                               │
│                                                                             │
│   ├── /               → web/index.html   (home)                            │
│   ├── /radio.html     → Ance Radio player                                  │
│   ├── /tv.html        → Ance TV player                                     │
│   ├── /radio_admin.html → Radio admin dashboard                            │
│   ├── /tv_admin.html  → TV admin dashboard                                 │
│   ├── /hls/*          → HLS segments from ./hls/                           │
│   └── /api/*          → JSON API (now_playing, icecast proxy, hls status)  │
│                                                                             │
│  [Future] Mic/Line-in ► BUTT ───────────────────────────────────────────┘  │
│  [Future] Camera/OBS ───────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## File Tree

```
ance-streaming/
├── README.md
├── serve.py                  # Python HTTP server + API proxy
├── stream_audio.py           # FFmpeg-based audio streamer → Icecast
├── stream_video.py           # FFmpeg-based video streamer → HLS
├── hls/                      # HLS segments + now-playing JSONs (auto-created)
├── media/
│   ├── audio/                # Place MP3/FLAC/OGG/AAC files here
│   │   └── playlist.txt      # (optional) ordered playlist
│   └── video/                # Place MP4/MKV/MOV files here
│       └── playlist.txt      # (optional) ordered playlist
└── web/
    ├── index.html            # Landing / home page
    ├── radio.html            # Ance Radio — listener page
    ├── tv.html               # Ance TV — viewer page
    ├── radio_admin.html      # Radio admin (Icecast stats + controls)
    └── tv_admin.html         # TV admin (HLS status + pipeline view)
```

---

## Quick Start

### Prerequisites

| Dependency | Version | Purpose |
|---|---|---|
| Python | 3.8+ | Serve files, API proxy |
| FFmpeg | 4.0+ | Encode and stream audio/video |
| Icecast2 | 2.4+ | Audio streaming server |

---

## Linux Setup (Debian / Ubuntu / Kali)

### 1. Install system packages

```bash
sudo apt update
sudo apt install -y ffmpeg icecast2 python3
```

During Icecast2 install, a config wizard may appear. Set passwords when prompted, or edit manually after.

### 2. Configure Icecast2

Edit `/etc/icecast2/icecast.xml`:

```xml
<icecast>
  <location>Earth</location>
  <admin>admin@ance.local</admin>
  <limits>
    <clients>100</clients>
    <sources>2</sources>
    <burst-size>65536</burst-size>
  </limits>
  <authentication>
    <source-password>hackme</source-password>
    <relay-password>hackme</relay-password>
    <admin-user>admin</admin-user>
    <admin-password>hackme</admin-password>
  </authentication>
  <hostname>localhost</hostname>
  <listen-socket>
    <port>8000</port>
  </listen-socket>
  <http-headers>
    <header name="Access-Control-Allow-Origin" value="*" />
  </http-headers>
  <paths>
    <basedir>/usr/share/icecast2</basedir>
    <logdir>/var/log/icecast2</logdir>
    <webroot>/usr/share/icecast2/web</webroot>
    <adminroot>/usr/share/icecast2/admin</adminroot>
  </paths>
  <logging>
    <accesslog>access.log</accesslog>
    <errorlog>error.log</errorlog>
    <loglevel>3</loglevel>
  </logging>
</icecast>
```

> ⚠️ Change passwords before any public deployment!

### 3. Start Icecast2

```bash
sudo systemctl enable icecast2
sudo systemctl start icecast2
# Verify:
sudo systemctl status icecast2
```

Icecast web UI → http://localhost:8000  
Admin panel   → http://localhost:8000/admin  (user: `admin`, pass: `hackme`)

### 4. Clone the repository & add media

```bash
git clone https://github.com/YOUR_ORG/ance-streaming.git
cd ance-streaming

# Copy your audio/video files:
cp ~/Music/*.mp3    media/audio/
cp ~/Videos/*.mp4   media/video/
```

### 5. Run the streamers and web server (3 terminals)

**Terminal 1 — Audio streamer:**
```bash
python3 stream_audio.py
```

**Terminal 2 — Video streamer:**
```bash
python3 stream_video.py
```

**Terminal 3 — Web server:**
```bash
python3 serve.py
```

Open your browser: **http://localhost:9000**

---

## Windows Setup

### 1. Install Python 3.8+

Download from https://www.python.org/downloads/windows/  
During install, tick **"Add Python to PATH"**.

Verify:
```cmd
python --version
```

### 2. Install FFmpeg

1. Download a Windows build from https://www.gyan.dev/ffmpeg/builds/ (get the `ffmpeg-release-essentials.zip`)
2. Extract to `C:\ffmpeg\`
3. Add `C:\ffmpeg\bin` to your **System PATH**:
   - Start → "Edit the system environment variables" → Environment Variables → Path → Edit → New → `C:\ffmpeg\bin`

Verify:
```cmd
ffmpeg -version
```

### 3. Install Icecast2 for Windows

Download the Windows installer from: https://www.icecast.org/download/  

After install, edit `C:\Program Files\Icecast2\icecast.xml` with the same settings shown in the Linux config above.

Start Icecast from Start Menu or run:
```cmd
"C:\Program Files\Icecast2\icecast.exe" -c "C:\Program Files\Icecast2\icecast.xml"
```

### 4. Clone the repository & add media

```cmd
git clone https://github.com/YOUR_ORG/ance-streaming.git
cd ance-streaming

REM Copy your files:
copy C:\Users\YourName\Music\*.mp3 media\audio\
copy C:\Users\YourName\Videos\*.mp4 media\video\
```

### 5. Run (three Command Prompt windows)

**Window 1 — Audio streamer:**
```cmd
python stream_audio.py
```

**Window 2 — Video streamer:**
```cmd
python stream_video.py
```

**Window 3 — Web server:**
```cmd
python serve.py
```

Open: **http://localhost:9000**

---

## Configuration Reference

All configuration is at the top of each script:

### `stream_audio.py`

| Variable | Default | Description |
|---|---|---|
| `AUDIO_DIR` | `./media/audio` | Directory for audio files |
| `HLS_DIR` | `./hls` | HLS / now-playing output directory |
| `ICECAST_HOST` | `127.0.0.1` | Icecast server host |
| `ICECAST_PORT` | `8000` | Icecast server port |
| `ICECAST_MOUNT` | `/stream` | Icecast mount point |
| `SOURCE_PASS` | `hackme` | Icecast source password |
| `BITRATE` | `128k` | Audio encoding bitrate |
| `LOOP` | `True` | Loop playlist endlessly |

### `stream_video.py`

| Variable | Default | Description |
|---|---|---|
| `VIDEO_DIR` | `./media/video` | Directory for video files |
| `HLS_DIR` | `./hls` | HLS segment output directory |
| `HLS_TIME` | `4` | HLS segment duration (seconds) |
| `HLS_LIST` | `5` | Number of segments in playlist |
| `LOOP` | `True` | Loop playlist endlessly |

### `serve.py`

| Variable | Default | Description |
|---|---|---|
| `PORT` | `9000` | HTTP server port |
| `HLS_DIR` | `./hls` | HLS segment directory to serve |
| `ICECAST_HOST` | `127.0.0.1` | Icecast host (for API proxy) |
| `ICECAST_PORT` | `8000` | Icecast port |
| `ADMIN_PASS` | `hackme` | Icecast admin password |

---

## Optional Playlist Files

Create `media/audio/playlist.txt` to control playback order:

```text
# Lines starting with # are comments
Alpha and Omega by Moses.mp3
You're still the one - Shania twain.mp3
```

Same format for `media/video/playlist.txt`.  
If no `playlist.txt` exists, files are played in A-Z order.

---

## API Endpoints (served by serve.py)

| Endpoint | Method | Description |
|---|---|---|
| `/api/now_playing?type=audio` | GET | Current audio track info (JSON) |
| `/api/now_playing?type=video` | GET | Current video track info (JSON) |
| `/api/now_playing` | GET | Most recently updated track (auto-detects audio vs video) |
| `/api/icecast/stats` | GET | Icecast mount point stats (JSON) |
| `/api/icecast/clients?mount=/stream` | GET | Active listeners list (JSON) |
| `/api/icecast/kick?mount=/stream&id=X` | GET | Kick a listener by ID |
| `/api/hls/status` | GET | HLS stream status (JSON) |

---

## Planned: BUTT (Broadcast Using This Tool) — Live Radio

[BUTT](https://danielnoethen.de/butt/) replaces `stream_audio.py` for live mic/line-in broadcasting.

### Linux install

```bash
sudo apt install butt
```

### Windows install

Download from https://danielnoethen.de/butt/

### BUTT configuration

1. Open BUTT → Settings → Server tab
2. Add server:
   - **Type:** Icecast
   - **Address:** `127.0.0.1`
   - **Port:** `8000`
   - **Password:** `hackme`
   - **Mount:** `/stream`
3. Settings → Audio: select your microphone / line-in device
4. Press **Play** in BUTT to go live

---

## Planned: OBS Studio — Live TV

[OBS Studio](https://obsproject.com/) replaces `stream_video.py` for live camera broadcasting.

### Install

Download from https://obsproject.com/ (Linux + Windows builds available)

### OBS → HLS output configuration

1. Open OBS → Settings → Stream
2. **Service:** Custom...
3. **Server:** `rtmp://127.0.0.1/hls`  *(or use FFmpeg custom output below)*

**Alternative — OBS Custom FFmpeg output:**

Settings → Output → Output Mode: Advanced → Recording tab → Type: Custom FFmpeg  
FFmpeg Output Type: Output to URL  
URL: `./hls/stream.m3u8`

Add output flags:
```
-f hls -hls_time 4 -hls_list_size 5 -hls_flags delete_segments+append_list
-hls_segment_filename ./hls/seg%03d.ts
```

> The web server (`serve.py`) will automatically pick up the segments from `./hls/` and serve them at `/hls/stream.m3u8`.

---

## Web Pages

| URL | Page | Role |
|---|---|---|
| `http://localhost:9000/` | Home | Navigation hub |
| `http://localhost:9000/radio.html` | Ance Radio | End-user audio player |
| `http://localhost:9000/tv.html` | Ance TV | End-user video player |
| `http://localhost:9000/radio_admin.html` | Radio Admin | Icecast stats + listener management |
| `http://localhost:9000/tv_admin.html` | TV Admin | HLS stream status + pipeline view |

---

## Troubleshooting

### "Connection refused" on port 8000
Icecast2 is not running. Start it:
- Linux: `sudo systemctl start icecast2`
- Windows: Launch Icecast from Start Menu

### No audio in radio.html
- Check Icecast is running and `stream_audio.py` is running
- Open http://localhost:8000/stream directly in the browser to test

### Video player shows "No live stream"
- Check `stream_video.py` is running and a video file is currently playing
- Confirm `./hls/stream.m3u8` exists: `ls ./hls/`

### FFmpeg errors on Windows
- Ensure `ffmpeg.exe` is in PATH
- Test: open CMD and type `ffmpeg -version`

### Port 9000 already in use
Change `PORT = 9000` in `serve.py` to another port, e.g. `9090`.

### Admin pages show "Icecast unreachable"
- Confirm `ADMIN_PASS` in `serve.py` matches `<admin-password>` in `icecast.xml`
- Verify Icecast is running: http://localhost:8000/admin

### Radio and TV showing each other's content
- Ensure you are running `stream_audio.py` and `stream_video.py` separately
- Each page polls its own endpoint (`?type=audio` vs `?type=video`)
- Check that `./hls/now_playing_audio.json` and `./hls/now_playing_video.json` exist

---

## Contributing

1. Fork → feature branch → pull request
2. Keep Python 3.8 compatible (no walrus operator, no `match` statements)
3. No external Python packages required — standard library only
4. HTML pages are self-contained — no npm / build step needed

---

## License

MIT — see LICENSE file.

---

*Ance Streaming — built with Python, FFmpeg, Icecast2 and HLS.js*
