#!/usr/bin/env python3
"""
Ance Streaming — HTTP Server + API Proxy
Serves:
  - web/          → All HTML pages (radio, tv, admin pages)
  - /hls/*        → HLS segments + playlists from ./hls/
  - /api/*        → JSON APIs (now_playing, icecast proxy, hls status)

Works on Linux and Windows (Python 3.8+)
"""

import http.server
import json
import os
import socketserver
import sys
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

# ── CONFIG ────────────────────────────────────────────────────────────────────
PORT           = 9000
SCRIPT_DIR     = os.path.dirname(os.path.abspath(__file__))
HLS_DIR        = os.path.join(SCRIPT_DIR, "hls")
WEB_DIR        = os.path.join(SCRIPT_DIR, "web")

ICECAST_HOST   = "127.0.0.1"
ICECAST_PORT   = 8000
ICECAST_MOUNT  = "/stream"
ADMIN_PASS     = "hackme"

NOW_PLAYING_AUDIO = os.path.join(HLS_DIR, "now_playing_audio.json")
NOW_PLAYING_VIDEO = os.path.join(HLS_DIR, "now_playing_video.json")

# ── HLS viewer tracking ─────────────────────────────────────────────────────
VIEWER_TIMEOUT = 60   # seconds until a viewer is considered inactive
_hls_viewers = {}     # ip -> {"first_seen": float, "last_seen": float, "user_agent": str, "requests": int}
_blocked_ips = set()  # ips temporarily blocked from HLS
# ─────────────────────────────────────────────────────────────────────────────


class AncestreamHandler(http.server.SimpleHTTPRequestHandler):

    # ── Request dispatcher ────────────────────────────────────────────────────
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        if self.path.startswith("/api/"):
            self._handle_api()
            return

        if self.path.startswith("/hls/"):
            self._serve_hls()
            return

        # Root → index
        if self.path == "/":
            self.path = "/index.html"

        super().do_GET()

    # ── HLS file serving ──────────────────────────────────────────────────────
    def _serve_hls(self):
        rel  = self.path[5:].split("?")[0]
        full = os.path.join(HLS_DIR, rel)
        if not os.path.isfile(full):
            self.send_error(404, "HLS file not found")
            return

        client_ip = self.client_address[0]
        if client_ip in _blocked_ips:
            self.send_error(403, "Access denied")
            return

        # Track viewer activity
        ua = self.headers.get("User-Agent", "")
        now = time.time()
        if client_ip in _hls_viewers:
            _hls_viewers[client_ip]["last_seen"] = now
            _hls_viewers[client_ip]["requests"] += 1
            if ua:
                _hls_viewers[client_ip]["user_agent"] = ua
        else:
            _hls_viewers[client_ip] = {
                "first_seen": now,
                "last_seen": now,
                "user_agent": ua,
                "requests": 1,
            }

        super().do_GET()

    # ── API router ────────────────────────────────────────────────────────────
    def _handle_api(self):
        path = self.path.split("?")[0]

        routes = {
            "/api/now_playing":       self._api_now_playing,
            "/api/icecast/stats":     self._api_icecast_stats,
            "/api/icecast/clients":   self._api_icecast_clients,
            "/api/icecast/kick":      self._api_icecast_kick,
            "/api/hls/status":        self._api_hls_status,
            "/api/streamers/status":  self._api_streamers_status,
            "/api/hls/viewers":       self._api_hls_viewers,
            "/api/hls/kick":          self._api_hls_kick,
            "/api/debug/icecast_xml": self._api_debug_icecast_xml,
        }
        handler = routes.get(path)
        if handler:
            handler()
        else:
            self._json({"error": "Unknown endpoint"}, 404)

    # ── /api/now_playing ──────────────────────────────────────────────────────
    def _api_now_playing(self):
        qs     = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(qs)
        media_type = params.get("type", [""])[0].lower()

        if media_type == "audio":
            path = NOW_PLAYING_AUDIO
        elif media_type == "video":
            path = NOW_PLAYING_VIDEO
        else:
            # No type specified: return the most recently updated one
            path = self._pick_now_playing()

        try:
            with open(path, encoding="utf-8") as f:
                self._raw_json(f.read())
        except FileNotFoundError:
            self._json({"title": "Ance Radio", "artist": "", "type": "audio",
                        "hls_url": "", "updated_at": 0})

    def _pick_now_playing(self):
        """Return path to the most recently updated now_playing file."""
        audio_time = 0
        video_time = 0
        try:
            with open(NOW_PLAYING_AUDIO, encoding="utf-8") as f:
                audio_time = json.load(f).get("updated_at", 0)
        except Exception:
            pass
        try:
            with open(NOW_PLAYING_VIDEO, encoding="utf-8") as f:
                video_time = json.load(f).get("updated_at", 0)
        except Exception:
            pass

        if video_time > audio_time:
            return NOW_PLAYING_VIDEO
        return NOW_PLAYING_AUDIO

    # ── /api/icecast/stats ────────────────────────────────────────────────────
    def _api_icecast_stats(self):
        url = f"http://{ICECAST_HOST}:{ICECAST_PORT}/admin/stats"
        try:
            xml_data = self._icecast_get(url)
            root     = ET.fromstring(xml_data)
            sources  = []
            for src in root.findall("source"):
                sources.append({
                    "mount":         src.get("mount", ""),
                    "listeners":     int(src.findtext("listeners")     or 0),
                    "listener_peak": int(src.findtext("listener_peak") or 0),
                    "stream_start":  src.findtext("stream_start")      or "",
                    "bitrate":       src.findtext("bitrate")           or "",
                    "server_name":   src.findtext("server_name")       or "",
                    "genre":         src.findtext("genre")             or "",
                    "title":         src.findtext("title")             or "",
                    "server_type":   src.findtext("server_type")       or "",
                })
            self._json({
                "server_id": root.findtext("server_id") or "",
                "host":      root.findtext("host")      or "",
                "location":  root.findtext("location")  or "",
                "sources":   sources,
            })
        except Exception as exc:
            self._json({"error": str(exc), "sources": []})

    # ── /api/icecast/clients ──────────────────────────────────────────────────
    def _api_icecast_clients(self):
        mount = self._qparam("mount") or ICECAST_MOUNT
        url   = (f"http://{ICECAST_HOST}:{ICECAST_PORT}/admin/listclients"
                 f"?mount={urllib.parse.quote(mount)}")
        try:
            xml_data  = self._icecast_get(url)
            root      = ET.fromstring(xml_data)
            
            # Check for Icecast error response (reportxml format)
            if root.tag == "report" or root.tag.endswith("}report"):
                # This is an error response
                incident = root.find(".//{http://icecast.org/specs/reportxml-0.0.1}incident")
                if incident is None:
                    incident = root.find(".//incident")
                if incident is not None:
                    state = incident.find(".//{http://icecast.org/specs/reportxml-0.0.1}state")
                    if state is None:
                        state = incident.find(".//state")
                    if state is not None:
                        text_elem = state.find(".//{http://icecast.org/specs/reportxml-0.0.1}text")
                        if text_elem is None:
                            text_elem = state.find(".//text")
                        if text_elem is not None and text_elem.text:
                            self._json({"error": text_elem.text, "listeners": []})
                            return
                self._json({"error": "Source does not exist or is not available", "listeners": []})
                return
            
            listeners = []
            # Try both old and new Icecast XML formats
            for src in root.findall("source"):
                for ln in src.findall("listener"):
                    # Try case-sensitive tags first (old format)
                    listener_id = ln.findtext("ID") or ln.findtext("id") or ""
                    listener_ip = ln.findtext("IP") or ln.findtext("ip") or ""
                    connected = ln.findtext("Connected") or ln.findtext("connected") or "0"
                    user_agent = ln.findtext("UserAgent") or ln.findtext("useragent") or ln.findtext("user-agent") or ""
                    
                    listeners.append({
                        "id":         listener_id,
                        "ip":         listener_ip,
                        "connected":  connected,
                        "user_agent": user_agent,
                    })
            
            # Also check for listeners directly under root (some Icecast versions)
            for ln in root.findall("listener"):
                listener_id = ln.findtext("ID") or ln.findtext("id") or ""
                listener_ip = ln.findtext("IP") or ln.findtext("ip") or ""
                connected = ln.findtext("Connected") or ln.findtext("connected") or "0"
                user_agent = ln.findtext("UserAgent") or ln.findtext("useragent") or ln.findtext("user-agent") or ""
                
                listeners.append({
                    "id":         listener_id,
                    "ip":         listener_ip,
                    "connected":  connected,
                    "user_agent": user_agent,
                })
            
            self._json({"mount": mount, "listeners": listeners})
        except Exception as exc:
            self._json({"error": str(exc), "listeners": []})

    # ── /api/icecast/kick ─────────────────────────────────────────────────────
    def _api_icecast_kick(self):
        mount     = self._qparam("mount") or ICECAST_MOUNT
        client_id = self._qparam("id")
        if not client_id:
            self._json({"error": "Missing ?id= parameter"}, 400)
            return
        url = (f"http://{ICECAST_HOST}:{ICECAST_PORT}/admin/killclient"
               f"?mount={urllib.parse.quote(mount)}&id={urllib.parse.quote(client_id)}")
        try:
            self._icecast_get(url)
            self._json({"success": True, "kicked_id": client_id})
        except Exception as exc:
            self._json({"error": str(exc)}, 500)

    # ── /api/hls/status ───────────────────────────────────────────────────────
    def _api_hls_status(self):
        playlist = os.path.join(HLS_DIR, "stream.m3u8")
        segments = []
        if os.path.isdir(HLS_DIR):
            segments = [f for f in os.listdir(HLS_DIR) if f.endswith(".ts")]
        self._json({
            "active":        os.path.isfile(playlist),
            "segments":      len(segments),
            "playlist_url":  "/hls/stream.m3u8" if os.path.isfile(playlist) else None,
            "hls_dir":       HLS_DIR,
        })

    # ── /api/streamers/status ─────────────────────────────────────────────────
    def _api_streamers_status(self):
        """Return active/inactive status for both audio and video streamers."""
        now = time.time()
        stale_secs = 30   # consider streamer offline if no update in 30s

        def _read_status(path, label):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                age = now - data.get("updated_at", 0)
                active = age < stale_secs and data.get("type") in ("audio", "video")
                return {
                    "label":      label,
                    "active":     active,
                    "title":      data.get("title", "—"),
                    "artist":     data.get("artist", ""),
                    "type":       data.get("type", "—"),
                    "hls_url":    data.get("hls_url", ""),
                    "updated_at": data.get("updated_at", 0),
                    "age_seconds": round(age, 1),
                }
            except Exception:
                return {
                    "label": label, "active": False, "title": "—",
                    "artist": "", "type": "—", "hls_url": "",
                    "updated_at": 0, "age_seconds": None,
                }

        self._json({
            "audio": _read_status(NOW_PLAYING_AUDIO, "stream_audio.py"),
            "video": _read_status(NOW_PLAYING_VIDEO, "stream_video.py"),
            "stale_threshold": stale_secs,
        })

    # ── /api/hls/viewers ──────────────────────────────────────────────────────
    def _api_hls_viewers(self):
        now = time.time()
        cutoff = now - VIEWER_TIMEOUT
        active = []
        stale = []
        for ip, info in list(_hls_viewers.items()):
            if info["last_seen"] < cutoff:
                stale.append(ip)
            else:
                active.append({
                    "ip": ip,
                    "connected": int(now - info["first_seen"]),
                    "last_seen": int(now - info["last_seen"]),
                    "user_agent": info.get("user_agent", ""),
                    "requests": info.get("requests", 0),
                })
        # Clean up stale entries
        for ip in stale:
            _hls_viewers.pop(ip, None)
        self._json({"viewers": active, "count": len(active)})

    # ── /api/hls/kick ─────────────────────────────────────────────────────────
    def _api_hls_kick(self):
        ip = self._qparam("ip")
        if not ip:
            self._json({"error": "Missing ?ip= parameter"}, 400)
            return
        _blocked_ips.add(ip)
        _hls_viewers.pop(ip, None)
        self._json({"success": True, "kicked_ip": ip})

    # ── /api/debug/icecast_xml ────────────────────────────────────────────────
    def _api_debug_icecast_xml(self):
        """Debug endpoint to see raw Icecast XML response"""
        mount = self._qparam("mount") or ICECAST_MOUNT
        url   = (f"http://{ICECAST_HOST}:{ICECAST_PORT}/admin/listclients"
                 f"?mount={urllib.parse.quote(mount)}")
        try:
            xml_data = self._icecast_get(url)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(xml_data)))
            self.end_headers()
            self.wfile.write(xml_data)
        except Exception as exc:
            self._json({"error": str(exc)})

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _icecast_get(self, url):
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, "admin", ADMIN_PASS)
        opener = urllib.request.build_opener(
            urllib.request.HTTPBasicAuthHandler(mgr))
        with opener.open(url, timeout=4) as resp:
            return resp.read()

    def _qparam(self, name):
        qs     = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(qs)
        vals   = params.get(name)
        return vals[0] if vals else None

    def _json(self, data, status=200):
        body = json.dumps(data).encode()
        self._raw_json(body, status)

    def _raw_json(self, data, status=200):
        if isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ── Path translation ──────────────────────────────────────────────────────
    def translate_path(self, path):
        path = path.split("?")[0]
        if path.startswith("/hls/"):
            return os.path.join(HLS_DIR, path[5:])
        rel = path.lstrip("/")
        if not rel:
            return WEB_DIR
        # Prefer web/ dir, fall back to script dir
        candidate = os.path.join(WEB_DIR, rel)
        if os.path.exists(candidate):
            return candidate
        return os.path.join(SCRIPT_DIR, rel)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin",  "*")
        self.send_header("Cache-Control", "no-cache, no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if ".ts" not in str(args[0] if args else ""):
            super().log_message(fmt, *args)

    def log_error(self, fmt, *args):
        if ".ts" not in str(args[0] if args else ""):
            super().log_error(fmt, *args)


# ── Entry point ───────────────────────────────────────────────────────────────
def run():
    os.makedirs(HLS_DIR, exist_ok=True)

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", PORT), AncestreamHandler) as httpd:
        base = f"http://localhost:{PORT}"
        print("=" * 60)
        print("  Ance Streaming  —  Dev Server")
        print(f"  Home        →  {base}/")
        print(f"  Radio       →  {base}/radio.html")
        print(f"  TV          →  {base}/tv.html")
        print(f"  Radio Admin →  {base}/radio_admin.html")
        print(f"  TV Admin    →  {base}/tv_admin.html")
        print("=" * 60)
        print("  Press Ctrl+C to stop.\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped.")
            sys.exit(0)


if __name__ == "__main__":
    run()
