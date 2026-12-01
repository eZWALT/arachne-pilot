#!/usr/bin/env python3
"""Exact Sketchfab world-space mesh harvester (shader uniform + quantization decode).

Why this replaces the old buffer-only sf_harvest.py + sf2obj.py:
Sketchfab's WebGL viewer encodes every submesh's positions in two layers:
  1. 4-component non-negative encoding: Vertex = vec4(x-w, y-w, z-w, w) where w = min(x,y,z),
     so reading only Vertex.xyz crushes the mesh onto the x=0, y=0, z=0 planes.
  2. Per-submesh quantization + scene transform baked into the vertex shader:
       vec3 local = (Vertex.xyz + Vertex.w) * uQVS / CONST_VEC3.swizzle + uQVT;
       vec4 view  = uModelViewMatrix * vec4(local, 1.0);
     Without uQVS, uQVT, the shader's randomized CONST_VEC3.swizzle, and the
     per-draw uModelViewMatrix / uModelMatrix, every submesh sits stretched to
     [0,1]^3 and stacked on top of every other submesh.

Hooking shaderSource + attachShader + getUniformLocation + uniform3f/3fv/Matrix4fv
alongside bufferData + drawElements recovers bit-exact world-space geometry for
single- and multi-submesh Sketchfab models in ~3-8s per model.

Usage:
  /tmp/venv3d/bin/python tools/sf_exact.py --uids 1ab9bf84... 28c2c726... --out assets/05-sketchfab/exact
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

import numpy as np
import websocket

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sf2obj import GL_TYPES, to_triangles

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

HOOK = r"""
(() => {
  if (window.__SFEX) return;
  const E = window.__SFEX = {draws: [], states: [], viewMat: null, seen: {}};
  const CTX = new WeakMap();
  const stOf = (ctx) => {
    let s = CTX.get(ctx);
    if (!s) {
      s = {bound:{}, defaultSet:{}, vaoSet:new WeakMap(), curVao:null,
           vaoElt:new WeakMap(), defaultElt:null, gidOf:new WeakMap(), nextGid:0,
           bytes:{}, target:{}, shaderSrc:new WeakMap(), progShaders:new WeakMap(),
           curProg:null, locInfo:new WeakMap(), progUnis:new WeakMap()};
      CTX.set(ctx, s); E.states.push(s);
    }
    return s;
  };
  const attrSet = (s) => {
    if (!s.curVao) return s.defaultSet;
    let m = s.vaoSet.get(s.curVao);
    if (!m) { m = {}; s.vaoSet.set(s.curVao, m); }
    return m;
  };
  const gidOf = (s, b) => {
    if (!b) return null;
    let g = s.gidOf.get(b);
    if (g === undefined) { g = s.nextGid++; s.gidOf.set(b, g); }
    return g;
  };
  const keep = (s, gid, tgt, data) => {
    if (gid === null || !data) return;
    try {
      let u8;
      if (data instanceof ArrayBuffer) u8 = new Uint8Array(data.slice(0));
      else if (data.buffer) u8 = new Uint8Array(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength));
      else return;
      if (u8.length) { s.bytes[gid] = u8; s.target[gid] = tgt; }
    } catch(e) {}
  };
  const wrap = (proto) => {
    if (!proto || proto.__sfexw) return;
    proto.__sfexw = true;
    const ob = proto.bindBuffer;
    proto.bindBuffer = function(t, b) {
      try {
        const s = stOf(this); s.bound[t] = b;
        if (t === 34963) {
          if (s.curVao) s.vaoElt.set(s.curVao, b || null);
          else s.defaultElt = b || null;
        }
        if (b) gidOf(s, b);
      } catch(e) {}
      return ob.apply(this, arguments);
    };
    if (proto.bindVertexArray) {
      const bva = proto.bindVertexArray;
      proto.bindVertexArray = function(v) {
        try {
          const s = stOf(this); s.curVao = v || null;
          s.bound[34963] = v ? (s.vaoElt.get(v) || null) : s.defaultElt;
        } catch(e) {}
        return bva.apply(this, arguments);
      };
    }
    const bd = proto.bufferData;
    proto.bufferData = function(t, d) {
      try { const s = stOf(this); if (t === 34962 || t === 34963) keep(s, gidOf(s, s.bound[t]), t, d); } catch(e) {}
      return bd.apply(this, arguments);
    };
    const bsd = proto.bufferSubData;
    if (bsd) proto.bufferSubData = function(t, off, d) {
      try { const s = stOf(this); if (t === 34962 || t === 34963) keep(s, gidOf(s, s.bound[t]), t, d); } catch(e) {}
      return bsd.apply(this, arguments);
    };
    const vp = proto.vertexAttribPointer;
    proto.vertexAttribPointer = function(i, sz, ty, nm, st, off) {
      try {
        const s = stOf(this);
        attrSet(s)[i] = {gid: gidOf(s, s.bound[34962]), size: sz, type: ty, norm: !!nm, stride: st, offset: off};
      } catch(e) {}
      return vp.apply(this, arguments);
    };
    const ss = proto.shaderSource;
    proto.shaderSource = function(sh, src) {
      try { stOf(this).shaderSrc.set(sh, src); } catch(e) {}
      return ss.apply(this, arguments);
    };
    const as = proto.attachShader;
    proto.attachShader = function(p, sh) {
      try {
        const s = stOf(this);
        let arr = s.progShaders.get(p);
        if (!arr) { arr = []; s.progShaders.set(p, arr); }
        arr.push(sh);
      } catch(e) {}
      return as.apply(this, arguments);
    };
    const up = proto.useProgram;
    proto.useProgram = function(p) {
      try { stOf(this).curProg = p; } catch(e) {}
      return up.apply(this, arguments);
    };
    const gul = proto.getUniformLocation;
    proto.getUniformLocation = function(p, name) {
      const loc = gul.apply(this, arguments);
      try { if (loc) stOf(this).locInfo.set(loc, {p, name}); } catch(e) {}
      return loc;
    };
    const setUni = (ctx, loc, val) => {
      try {
        const s = stOf(ctx); const info = loc && s.locInfo.get(loc);
        if (!info) return;
        let m = s.progUnis.get(info.p);
        if (!m) { m = {}; s.progUnis.set(info.p, m); }
        m[info.name] = Array.from(val);
        if (info.name === 'uViewMatrix' && val.length === 16) E.viewMat = Array.from(val);
      } catch(e) {}
    };
    const u3f = proto.uniform3f;
    proto.uniform3f = function(l, a, b, c) { setUni(this, l, [a, b, c]); return u3f.apply(this, arguments); };
    const u3fv = proto.uniform3fv;
    proto.uniform3fv = function(l, v) { if (v && v.length <= 16) setUni(this, l, v); return u3fv.apply(this, arguments); };
    const u4f = proto.uniform4f;
    proto.uniform4f = function(l, a, b, c, d) { setUni(this, l, [a, b, c, d]); return u4f.apply(this, arguments); };
    const u4fv = proto.uniform4fv;
    proto.uniform4fv = function(l, v) { if (v && v.length <= 16) setUni(this, l, v); return u4fv.apply(this, arguments); };
    const um4 = proto.uniformMatrix4fv;
    proto.uniformMatrix4fv = function(l, tr, v) { if (v && v.length === 16) setUni(this, l, v); return um4.apply(this, arguments); };

    const recordDraw = (ctx, mode, count, type, offset) => {
      try {
        const s = stOf(ctx);
        const set = s.curVao ? (s.vaoSet.get(s.curVao) || {}) : s.defaultSet;
        const p0 = set[0];
        if (!p0 || p0.size < 3 || count < 9) return;
        const idxGid = gidOf(s, s.bound[34963]);
        if (idxGid === null) return;
        const unis = s.curProg ? (s.progUnis.get(s.curProg) || {}) : {};
        const shs = s.curProg ? (s.progShaders.get(s.curProg) || []) : [];
        let vsrc = '';
        for (const sh of shs) {
          const t = s.shaderSrc.get(sh) || '';
          if (t.includes('gl_Position')) { vsrc = t; break; }
        }
        // Only capture real model geometry passes (have uModelMatrix or uModelViewMatrix and NOT fullscreen quad)
        const hasQ = vsrc.includes('uQVS') && unis.uQVS && unis.uQVT;
        const mat = unis.uModelMatrix || unis.uModelViewMatrix;
        if (!mat) return;
        // Skip shadow-map / depth-only passes if we already have or prefer main pass:
        // Wait: shadow pass has uShadowDepthRange AND uses light-space uModelViewMatrix!
        // Main pass has uViewMatrix or uModelMatrix OR no uShadowDepthRange.
        // Better: tag isShadow so Python prefers non-shadow draws (all in the SAME camera frame!).
        const isShadow = ('uShadowDepthRange' in unis) && !('uModelMatrix' in unis);
        const key = (isShadow ? 'S:' : 'M:') + p0.gid + ':' + idxGid + ':' + mode + ':' + offset + ':' + count + ':' + p0.offset;
        if (E.seen[key]) return;
        E.seen[key] = 1;
        const m = vsrc.match(/uQVS\s*\/\s*vec3\(([^)]+)\)\.([xyz]{3})/);
        const hasPlusW = vsrc.includes('Vertex.w');
        E.draws.push({
          p0, idxGid, mode, count, type, offset, isShadow, hasQ, hasPlusW,
          uQVS: unis.uQVS || null,
          uQVT: unis.uQVT || null,
          uModelMatrix: unis.uModelMatrix || null,
          uModelViewMatrix: unis.uModelViewMatrix || null,
          uViewMatrix: unis.uViewMatrix || E.viewMat || null,
          qdiv: m ? [m[1], m[2]] : null,
          sidx: E.states.indexOf(s),
        });
      } catch(e) {}
    };
    const de = proto.drawElements;
    proto.drawElements = function(mode, count, type, offset) {
      recordDraw(this, mode, count, type, offset);
      return de.apply(this, arguments);
    };
    const dei = proto.drawElementsInstanced;
    if (dei) proto.drawElementsInstanced = function(mode, count, type, offset, n) {
      recordDraw(this, mode, count, type, offset);
      return dei.apply(this, arguments);
    };
  };
  wrap(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
  wrap(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
})();
"""


def harvest_one(uid: str, out_obj: str, max_wait: int = 30) -> dict:
    port = random.randint(19300, 19900)
    prof = tempfile.mkdtemp(prefix=f"sfex_{uid[:8]}_")
    cmd = [
        CHROME, f"--remote-debugging-port={port}", f"--user-data-dir={prof}",
        "--no-first-run", "--no-default-browser-check", "--disable-gpu-sandbox",
        "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--window-size=1280,800", "about:blank",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    ws = None
    try:
        page = None
        for _ in range(40):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2))
                page = next((t for t in tabs if t.get("type") == "page"), None)
                if page:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not page:
            return {"uid": uid, "ok": False, "err": "no-page"}
        ws_url = page["webSocketDebuggerUrl"].replace("ws://localhost/", f"ws://127.0.0.1:{port}/").replace("ws://localhost:", "ws://127.0.0.1:")
        ws = websocket.create_connection(ws_url, timeout=60)
        cid = [0]

        def cdp(m, p=None):
            cid[0] += 1
            i = cid[0]
            ws.send(json.dumps({"id": i, "method": m, "params": p or {}}))
            while True:
                r = json.loads(ws.recv())
                if r.get("id") == i:
                    return r.get("result") or {}

        cdp("Page.enable")
        cdp("Emulation.setFocusEmulationEnabled", {"enabled": True})
        cdp("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
        cdp("Page.navigate", {"url": f"https://sketchfab.com/models/{uid}/embed?autostart=1&autospin=0&ui_theme=dark"})

        last_n, stable = 0, 0
        for _ in range(max_wait):
            time.sleep(1.0)
            res = cdp("Runtime.evaluate", {
                "expression": "JSON.stringify({m: (window.__SFEX?.draws||[]).filter(d=>!d.isShadow).length, t: (window.__SFEX?.draws||[]).length})",
                "returnByValue": True,
            })
            st = json.loads((res.get("result") or {}).get("value") or "{}")
            n = st.get("m", 0) or st.get("t", 0)
            if n > 0 and n == last_n:
                stable += 1
                if stable >= 2:
                    break
            else:
                last_n, stable = n, 0

        # Pull draws + buffers
        expr = r"""
        (() => {
          const E = window.__SFEX;
          let draws = E.draws.filter(d => !d.isShadow);
          if (!draws.length) draws = E.draws;
          const need = new Set();
          for (const d of draws) { need.add(d.sidx + ':' + d.p0.gid); need.add(d.sidx + ':' + d.idxGid); }
          const bufs = {};
          for (const k of need) {
            const [si, gid] = k.split(':').map(Number);
            const u8 = E.states[si]?.bytes[gid];
            if (!u8) continue;
            let bin = '';
            for (let i = 0; i < u8.length; i += 8192) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 8192));
            bufs[k] = btoa(bin);
          }
          return JSON.stringify({draws, bufs, viewMat: E.viewMat});
        })()
        """
        res = cdp("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        data = json.loads((res.get("result") or {}).get("value") or "{}")
        draws = data.get("draws") or []
        bufs = data.get("bufs") or {}
        if not draws:
            return {"uid": uid, "ok": False, "err": "no-draws"}

        V_all, F_all, off = [], [], 0
        # Dedupe identical (p0.gid, idxGid, mode, offset, count)
        seen_sub = set()
        for d in draws:
            key = (d["p0"]["gid"], d["idxGid"], d["mode"], d["offset"], d["count"], d["p0"]["offset"])
            if key in seen_sub:
                continue
            seen_sub.add(key)
            pb_b64 = bufs.get(f"{d['sidx']}:{d['p0']['gid']}")
            ib_b64 = bufs.get(f"{d['sidx']}:{d['idxGid']}")
            if not pb_b64 or not ib_b64:
                continue
            pb = base64.b64decode(pb_b64)
            ib = base64.b64decode(ib_b64)
            if len(pb) <= 64:
                continue
            p = d["p0"]
            ptyp = int(p.get("type") or 5126)
            code, bpp, denom = GL_TYPES.get(ptyp, ("f", 4, 1.0))
            comps = int(p.get("size") or 3)
            stride = int(p.get("stride") or 0) or comps * bpp
            poff = int(p.get("offset") or 0)
            n = (len(pb) - poff) // stride if stride else 0
            if n < 3:
                continue
            dt = "<" + {"b": "i1", "B": "u1", "h": "i2", "H": "u2", "I": "u4", "f": "f4"}[code]
            arr = np.frombuffer(pb[poff:poff + n * stride], dtype=dt).reshape(n, stride // bpp).astype(np.float64)
            if ptyp != 5126:
                arr = arr / denom
            if comps == 4 and d.get("hasPlusW", True):
                V = arr[:, :3] + arr[:, 3:4]
            else:
                V = arr[:, :3]

            if d.get("hasQ") and d.get("uQVS") and d.get("uQVT"):
                uQVS = np.array(d["uQVS"], dtype=np.float64)
                uQVT = np.array(d["uQVT"], dtype=np.float64)
                if d.get("qdiv"):
                    nums = [float(x) for x in d["qdiv"][0].split(",")]
                    sw = [{"x": 0, "y": 1, "z": 2}[c] for c in d["qdiv"][1]]
                    qdiv = np.array([nums[i] for i in sw], dtype=np.float64)
                else:
                    qdiv = np.ones(3)
                V = V * (uQVS / qdiv) + uQVT

            # Transform to world space (preferred) or consistent camera space
            if d.get("uModelMatrix"):
                M = np.array(d["uModelMatrix"], dtype=np.float64).reshape(4, 4).T
            elif d.get("uModelViewMatrix") and (d.get("uViewMatrix") or data.get("viewMat")):
                MV = np.array(d["uModelViewMatrix"], dtype=np.float64).reshape(4, 4).T
                VM = np.array(d.get("uViewMatrix") or data["viewMat"], dtype=np.float64).reshape(4, 4).T
                try:
                    M = np.linalg.inv(VM) @ MV
                except Exception:
                    M = MV
            else:
                M = np.array(d["uModelViewMatrix"], dtype=np.float64).reshape(4, 4).T
            Vh = np.c_[V, np.ones(len(V))]
            V = (Vh @ M.T)[:, :3]

            ityp = int(d.get("type") or 5123)
            icode, ibpp, _ = GL_TYPES.get(ityp, ("H", 2, 1.0))
            if icode == "f":
                icode, ibpp = "H", 2
            ioff = int(d.get("offset") or 0) // ibpp
            cnt = int(d.get("count") or 0)
            avail = len(ib) // ibpp
            cnt = min(cnt, avail - ioff) if cnt else avail - ioff
            if cnt < 3:
                continue
            seq = list(struct.unpack(f"<{cnt}{icode}", ib[ioff * ibpp:(ioff + cnt) * ibpp]))
            tris = to_triangles(seq, int(d.get("mode") or 4), -1)
            F = np.array([t for t in tris if t[0] != t[1] and t[1] != t[2] and t[0] != t[2] and max(t) < n], dtype=np.int64)
            if len(F):
                V_all.append(V)
                F_all.append(F + off)
                off += len(V)

        if not V_all:
            return {"uid": uid, "ok": False, "err": "no-faces"}
        V = np.vstack(V_all)
        F = np.vstack(F_all)
        os.makedirs(os.path.dirname(os.path.abspath(out_obj)), exist_ok=True)
        with open(out_obj, "w") as f:
            f.write(f"# sketchfab exact world-space reconstruction uid={uid}\n")
            np.savetxt(f, V, fmt="v %.6f %.6f %.6f")
            np.savetxt(f, F + 1, fmt="f %d %d %d")
        return {
            "uid": uid, "ok": True, "obj": out_obj,
            "submeshes": len(V_all), "verts": len(V), "faces": len(F),
            "used_world": any(d.get("uModelMatrix") or d.get("uViewMatrix") for d in draws) or bool(data.get("viewMat")),
        }
    finally:
        if ws:
            try:
                ws.close()
            except Exception:
                pass
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
        shutil.rmtree(prof, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uids", nargs="+", required=True)
    ap.add_argument("--out", default="assets/05-sketchfab/exact")
    ap.add_argument("--max-wait", type=int, default=30)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res = []
    for uid in a.uids:
        dst = os.path.join(a.out, f"{uid[:8]}.obj")
        t0 = time.time()
        r = harvest_one(uid, dst, a.max_wait)
        r["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(r), flush=True)
        res.append(r)
    json.dump(res, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
