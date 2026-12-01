#!/usr/bin/env python3
"""Tiny local sink for browser -> disk dumps (WebGL geometry harvest).

POST /put?name=<label>&kind=<buffers|meta>  body = raw bytes
GET  /ping  -> ok
"""
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

OUT = os.environ.get("CAP_OUT", "/tmp/glcap")
os.makedirs(OUT, exist_ok=True)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        body = b"ok\n" if urlparse(self.path).path == "/ping" else b"?"
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        name = (q.get("name") or ["dump"])[0].replace("/", "_")[:120] or "dump"
        n = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(n) if n else b""
        ext = q.get("ext", ["bin"])[0]
        path = os.path.join(OUT, f"{name}.{ext}")
        with open(path, "wb") as f:
            f.write(data)
        sys.stderr.write(f"[cap] {path} {len(data)}B\n")
        sys.stderr.flush()
        self.send_response(200)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("CAP_PORT", "8765"))
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
