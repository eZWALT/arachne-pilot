#!/usr/bin/env python3
"""Local relay for The Models Resource downloads (ARACHNE-HACK).

In-page harvester (blessed Cloudflare-passed tab) fetches each zip with
credentials, then POSTs the blob to /put/<double-encoded-rel-path>.
Writes to <root>/<rel path>; 200 if written, "exists" (200) skip.

Usage: relay_server.py [port] [root]   (default 8978 ./downloads/models-resource-pokemon)
"""
import os
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8978
ROOT = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "downloads",
    "models-resource-pokemon"))


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        # Chrome Private Network Access: HTTPS page -> localhost relay
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_HEAD(self):
        p = urllib.parse.unquote(urllib.parse.unquote(self.path.lstrip("/")))
        p = p[4:] if p.startswith("put/") else p
        dest = os.path.join(ROOT, p)
        code = 200 if (os.path.isfile(dest) and os.path.getsize(dest) > 0) else 404
        self.send_response(code)
        self._cors()
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        body = b"relay ok"
        self.send_response(200)
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _store(self):
        """Handle POST/PUT body write. Never raises: one bad request must
        not kill the relay (workers retry)."""
        p = urllib.parse.unquote(urllib.parse.unquote(self.path.lstrip("/")))
        p = p[4:] if p.startswith("put/") else p  # strip /put/ if present
        dest = os.path.join(ROOT, p)
        if not os.path.abspath(dest).startswith(ROOT):
            self.send_response(400); self.end_headers(); return
        n = int(self.headers.get("Content-Length", 0))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        # unique temp per request: concurrent workers + retries can race on a
        # shared <dest>.part name (os.replace FileNotFoundError under threads)
        tmp = f"{dest}.{os.getpid()}.{id(self):x}.part"
        with open(tmp, "wb") as f:
            while n > 0:
                chunk = self.rfile.read(min(n, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                n -= len(chunk)
        os.replace(tmp, dest)
        body = b"ok"
        self.send_response(200)
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_PUT = _store
    do_POST = _store

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"relay on :{PORT} root={ROOT}", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    while True:
        try:
            srv.serve_forever(poll_interval=0.5)
        except Exception as e:  # noqa: BLE001
            print(f"serve error (continuing): {e}", flush=True)
            time.sleep(1)
