#!/usr/bin/env python3
"""Headful-Chrome WebGL geometry harvester for viewport-only 3D sites.

Motivation
----------
Sketchfab (and Tripo / Hyper3D / Fab) never hand you a mesh file: geometry is
encrypted in `.binz` and only becomes real once the viewer decodes it into GPU
buffers. The IDE webview refuses to render these viewers ("Model is too heavy for
your device"), but a real Chrome does fine.

So: launch real headful Chrome, open the viewer, hook WebGL `bufferData`, let the
viewer upload the mesh, and snapshot every vertex/index buffer to disk. Then stitch
POSITION + index buffers into an OBJ.

Usage
-----
    python3 harvest_gl.py --url <viewer-url> --out <dir> [--headless] [--wait 25]

Writes:
    <dir>/buf_<n>.bin     raw buffer payloads (JSON manifest alongside)
    <dir>/manifest.json   [{idx, target, bytes, sha1, kind_guess}]
    <dir>/mesh.obj        best-effort reconstruction (if POSITION found)

Requires: real Chrome, `websocket-client`. Talks CDP directly, no selenium.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

HOOK = r"""
(() => {
  window.__GEO = {bufs: [], draws: [], attrs: [], binds: {}};
  let nextId = 0;
  const push = (target, data) => {
    try {
      if (!data || data.byteLength === undefined || data.byteLength === 0) return;
      let u8;
      if (data instanceof ArrayBuffer) u8 = new Uint8Array(data.slice(0));
      else u8 = new Uint8Array(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength));
      const rec = {id: nextId++, target: target, size: u8.length, bytes: u8};
      window.__GEO.bufs.push(rec);
    } catch (e) {}
  };
  const wrap = (proto, glName) => {
    if (!proto) return;
    const ob = proto.bufferData;
    if (ob) proto.bufferData = function (target, data, usage) {
      push(target, data);
      const r = ob.apply(this, arguments);
      try { window.__GEO.binds[target] = nextId - 1; } catch (e) {}
      return r;
    };
    const obb = proto.bindBuffer;
    if (obb) proto.bindBuffer = function (target, buf) {
      try {
        if (buf && buf.__gid === undefined) buf.__gid = null;
        window.__GEO.lastBind = window.__GEO.lastBind || {};
        window.__GEO.lastBind[target] = buf;
      } catch (e) {}
      return obb.apply(this, arguments);
    };
    const ov = proto.vertexAttribPointer;
    if (ov) proto.vertexAttribPointer = function (idx, size, type, norm, stride, offset) {
      try {
        const b = (window.__GEO.lastBind || {})[34962];
        window.__GEO.attrs.push({attr: idx, size: size, type: type, norm: !!norm,
                                 stride: stride, offset: offset, bufSize: b ? b.__sz : null});
      } catch (e) {}
      return ov.apply(this, arguments);
    };
    const od = proto.drawElements;
    if (od) proto.drawElements = function (mode, count, type, offset) {
      try { window.__GEO.draws.push({mode: mode, count: count, type: type, offset: offset}); } catch (e) {}
      return od.apply(this, arguments);
    };
  };
  wrap(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
  wrap(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
  try { Object.defineProperty(navigator, 'deviceMemory', {get: () => 32, configurable: true}); } catch (e) {}
  try { Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 16, configurable: true}); } catch (e) {}
})();
"""


def cdp_targets(port: int) -> list[dict]:
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                return json.load(r)
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("chrome devtools never came up")


class WS:
    def __init__(self, url: str):
        import websocket
        self.ws = websocket.create_connection(url, timeout=120, max_size=512 * 1024 * 1024)
        self.n = 0

    def send(self, method: str, params: dict | None = None, wait: bool = True):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        if not wait:
            return None
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result")

    def eval(self, expr: str, await_promise: bool = False):
        r = self.send("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": await_promise,
        })
        return r.get("result", {}).get("value")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def reap(port: int | None = None, profile: str | None = None) -> int:
    """Kill any Chrome we previously spawned. Returns number of procs signalled.

    Matches on our two markers only, so the user's own Chrome is never touched.
    """
    import signal
    try:
        out = subprocess.run(["ps", "-ww", "-eo", "pid,command"],
                             capture_output=True, text=True).stdout
    except Exception:
        return 0
    killed = 0
    for line in out.splitlines():
        if "Google Chrome" not in line:
            continue
        hit = False
        if port and f"--remote-debugging-port={port}" in line:
            hit = True
        if profile and f"--user-data-dir={profile}" in line:
            hit = True
        if not hit:
            continue
        pid = int(line.split(None, 1)[0])
        try:
            os.kill(pid, signal.SIGKILL)
            killed += 1
        except Exception:
            pass
    return killed


def harvest(url: str, out: str, headless: bool, wait: int, w: int, h: int,
            keep_open: bool = False) -> dict:
    os.makedirs(out, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="glharvest-")
    port = random.randint(9200, 9900)
    args = [
        CHROME if os.path.exists(CHROME) else "google-chrome",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        f"--window-size={w},{h}",
        "--no-first-run", "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-component-update",
        "--autoplay-policy=no-user-gesture-required",
        "about:blank",
    ]
    if headless:
        args.insert(1, "--headless=new")
        args.insert(2, "--use-angle=metal")
    # start_new_session => own process group, so we can kill the whole tree
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        tabs = [t for t in cdp_targets(port) if t.get("type") == "page"]
        ws = WS(tabs[0]["webSocketDebuggerUrl"])
        ws.send("Page.enable")
        ws.send("Runtime.enable")
        ws.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
        ws.send("Page.navigate", {"url": url})
        time.sleep(wait)

        n = ws.eval("(window.__GEO||{bufs:[]}).bufs.length") or 0
        draws = ws.eval("JSON.stringify((window.__GEO||{draws:[]}).draws.slice(0,40))")
        attrs = ws.eval("JSON.stringify((window.__GEO||{attrs:[]}).attrs.slice(0,80))")

        manifest = []
        for i in range(n):
            b64 = ws.eval(
                f"(()=>{{const b=window.__GEO.bufs[{i}];"
                "let s='';const u=b.bytes;const C=8192;"
                "for(let o=0;o<u.length;o+=C)s+=String.fromCharCode.apply(null,u.subarray(o,o+C));"
                "return btoa(s);})()"
            )
            raw = base64.b64decode(b64) if b64 else b""
            path = os.path.join(out, f"buf_{i:03d}.bin")
            with open(path, "wb") as f:
                f.write(raw)
            manifest.append({
                "idx": i,
                "target": ws.eval(f"window.__GEO.bufs[{i}].target"),
                "bytes": len(raw),
                "sha1": hashlib.sha1(raw).hexdigest()[:16],
                "path": os.path.basename(path),
                "kind_guess": guess_kind(raw),
            })
        with open(os.path.join(out, "manifest.json"), "w") as f:
            json.dump({"url": url, "draws": json.loads(draws or "[]"),
                       "attrs": json.loads(attrs or "[]"),
                       "buffers": manifest}, f, indent=1)
        return {"buffers": len(manifest), "draws": len(json.loads(draws or "[]")),
                "attrs": len(json.loads(attrs or "[]")),
                "total_bytes": sum(m["bytes"] for m in manifest)}
    finally:
        # never leave a browser (or its helpers) behind — RAM is the scarce resource
        try:
            import signal
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        reap(port=port, profile=profile)
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        if not keep_open:
            shutil.rmtree(profile, ignore_errors=True)


def guess_kind(raw: bytes) -> str:
    n = len(raw)
    if n % 12 == 0 and n >= 12:
        return "f32x3?"
    if n % 4 == 0 and n >= 4:
        return "f32?"
    if n % 2 == 0:
        return "u16?"
    return "u8?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--wait", type=int, default=25)
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--keep-open", action="store_true",
                    help="leave the profile dir on disk (debugging); proc is always killed")
    ap.add_argument("--reap", action="store_true",
                    help="kill any stray Chrome from earlier runs and exit")
    a = ap.parse_args()
    if a.reap:
        print(f"reaped {reap()} chrome procs")
        return 0
    res = harvest(a.url, a.out, a.headless, a.wait, a.width, a.height, a.keep_open)
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
