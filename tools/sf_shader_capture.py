#!/usr/bin/env python3
"""Capture Sketchfab viewer's vertex shader + active attribute layout via CDP.

Why: our WebGL buffer harvest decodes loc0 (u16x4) with a guessed
quantization. The viewer's own GLSL tells us exactly how positions are
unpacked (which attribute is position, the scale/offset uniforms, any
octahedral normal decode). This script loads a model embed in headless
Chrome, hooks shaderSource/attachShader/linkProgram, and dumps:
  - every linked program's active attribute (loc -> name -> type)
  - the vertex shader GLSL of programs with >= 4 attributes
Usage:
  python3 tools/sf_shader_capture.py <uid> [--out DIR]
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

HOOK = r"""
(() => {
  window.__SH = [];
  const wrap = (proto) => {
    if (!proto || proto.__shw) return;
    proto.__shw = true;
    const ss = proto.shaderSource;
    const srcs = new WeakMap();
    proto.shaderSource = function(sh, src) {
      try { srcs.set(sh, src); } catch(e) {}
      return ss.apply(this, arguments);
    };
    const as = proto.attachShader;
    const psh = new WeakMap();
    proto.attachShader = function(prog, sh) {
      try {
        let a = psh.get(prog); if (!a) { a = []; psh.set(prog, a); }
        a.push(sh);
      } catch(e) {}
      return as.apply(this, arguments);
    };
    const lp = proto.linkProgram;
    proto.linkProgram = function(prog) {
      const r = lp.apply(this, arguments);
      try {
        const n = this.getProgramParameter(prog, 0x8B89); // ACTIVE_ATTRIBUTES
        const attrs = [];
        for (let i = 0; i < n; i++) {
          const info = this.getActiveAttrib(prog, i);
          if (info) attrs.push({loc: this.getAttribLocation(prog, info.name),
                                name: info.name, type: info.type});
        }
        if (attrs.length >= 3) {
          const vs = (psh.get(prog) || []).map(s => srcs.get(s) || "")
                       .find(s => s.includes("gl_Position")) || "";
          window.__SH.push({attrs, vs});
        }
      } catch(e) {}
      return r;
    };
  };
  if (window.WebGLRenderingContext) wrap(WebGLRenderingContext.prototype);
  if (window.WebGL2RenderingContext) wrap(WebGL2RenderingContext.prototype);
})();
"""


def cdp_connect(port, a, timeout=30):
    """Connect like attic/sf_harvest.py does (page targets + ws_url)."""
    for _ in range(50):
        try:
            tabs = [t for t in json.loads(urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/list").read())
                if t.get("type") == "page"]
            if tabs:
                return websocket.create_connection(
                    ws_url_for(tabs[0], port), timeout=timeout,
                    max_size=1024 * 1024 * 1024)
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("chrome devtools endpoint never came up")


def ws_url_for(tab, port):
    """http://host:port/json returns a complete ws url already."""
    return tab.get("webSocketDebuggerUrl") or (
        f"ws://127.0.0.1:{port}/devtools/page/{tab.get('id')}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("uid")
    ap.add_argument("--out", default="/tmp/sf_shader")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    a = ap.parse_args()
    if a.port is None:
        a.port = random.randint(9200, 9899)
    os.makedirs(a.out, exist_ok=True)

    prof = tempfile.mkdtemp(prefix="sf_shdr_")
    port = a.port
    args = [
        CHROME,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={prof}",
        "--window-size=1280,900",
        "--no-first-run", "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",
        "--autoplay-policy=no-user-gesture-required",
        "--disable-component-update", "--mute-audio",
        "--use-angle=metal",
        "about:blank",
    ]
    if a.headless:
        args.append("--headless=new")
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        ws = cdp_connect(port, a)
        mid = [0]

        def cdp(method, params=None):
            mid[0] += 1
            ws.send(json.dumps({"id": mid[0], "method": method,
                                "params": params or {}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == mid[0]:
                    return r.get("result")

        cdp("Page.enable")
        cdp("Runtime.enable")
        cdp("Emulation.setFocusEmulationEnabled", {"enabled": True})
        try:
            cdp("Page.setWebLifecycleState", {"state": "active"})
        except Exception:
            pass
        cdp("Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 900, "deviceScaleFactor": 1,
             "mobile": False})
        cdp("Page.bringToFront")
        cdp("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
        cdp("Page.navigate", {
            "url": f"https://sketchfab.com/models/{a.uid}/embed?autostart=1"})
        # wait up to 30 s; click through the landing overlay if present
        progs = []
        for _ in range(60):
            time.sleep(0.5)
            # dismiss landing/play overlay (embeds autoplay, but not always)
            cdp("Runtime.evaluate", {"expression": r"""
                (() => {
                  const b = document.querySelector(
                      '.play-button, [data-action="start"], .landing');
                  if (b) b.click();
                  const c = document.querySelector('canvas');
                  if (c) {
                    c.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
                    c.dispatchEvent(new MouseEvent('mouseup',   {bubbles: true}));
                  }
                })()"""})
            res = cdp("Runtime.evaluate", {"expression":
                "JSON.stringify((window.__SH||[]).map(x=>({attrs:x.attrs, n:x.vs.length})))",
                "returnByValue": True})
            progs = json.loads(res["result"]["value"])
            if progs:
                break
        if not progs:
            print(json.dumps({"error": "no multi-attrib programs captured"}))
            return 1

        out = []
        for i, pr in enumerate(progs):
            vs = cdp("Runtime.evaluate", {
                "expression": f"window.__SH[{i}].vs",
                "returnByValue": True})["result"]["value"]
            entry = {"attrs": sorted(pr["attrs"], key=lambda x: x["loc"]),
                     "vs_path": None}
            if vs:
                vp = os.path.join(a.out, f"vs_{i}.glsl")
                open(vp, "w").write(vs)
                entry["vs_path"] = vp
            out.append(entry)
        json.dump(out, open(os.path.join(a.out, "programs.json"), "w"),
                  indent=1)
        print(json.dumps({"programs": len(out), "out": a.out}, indent=1))
        ws.close()
        return 0
    finally:
        p.terminate()
        try:
            os.killpg(os.getpgid(p.pid), 15)
        except Exception:
            pass
        shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
