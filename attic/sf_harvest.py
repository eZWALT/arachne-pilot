#!/usr/bin/env python3
"""Deterministic Sketchfab geometry harvester (WebGL bufferData interception).

Why this exists
---------------
Sketchfab only ever exposes geometry as an encrypted `.binz` (magic 05 02 58 7a,
8.000 bits/byte entropy -> private entropy coder, NOT zstd/lz4/brotli). The real
mesh exists only as GPU buffers. So we run a real Chrome, hook
WebGLRenderingContext/WebGL2RenderingContext.bufferData, wait for the viewer to
actually start, then snapshot every ARRAY_BUFFER (34962) / ELEMENT_ARRAY_BUFFER
(34963) upload.

Determinism recipe (the point of this file)
------------------------------------------
1. The embed page renders a **landing overlay with a `.play-button`**. Until it is
   clicked, nothing loads and the progress bar sits at 0%. In a CDP-driven tab
   the button is often never "seen", so the viewer waits forever. => drive the
   start explicitly (real mouse events via Input.dispatchMouseEvent + .click()).
2. requestAnimationFrame is throttled when document.visibilityState == 'hidden'
   (occluded/background tab) => Emulation.setFocusEmulationEnabled(true),
   Page.setWebLifecycleState('active'), Page.bringToFront(),
   Emulation.setDeviceMetricsOverride(1600x1000), and headful
   (--start-maximized on macOS: an on-screen window keeps rAF running).
3. `ws://localhost/devtools/page/<ID>` (sometimes with NO port!) must be
   rewritten to `ws://127.0.0.1:<PORT>/devtools/page/<ID>` before connecting.

Usage
-----
    /tmp/venv3d/bin/python tools/sf_harvest.py \
        --url 'https://sketchfab.com/models/<UID>/embed?autospin=0&ui_theme=dark' \
        --out /tmp/sfcap-<UID> [--max-wait 60] [--headless]

Exit code 0 iff >=1 vertex and >=1 index buffer were captured.
Always kills its own process group + temp profile (the user's Chrome is untouched).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

# Chrome binary: env override > platform default (auto-detect common Linux paths
# so fleet workers don't need SF_CHROME set).
if sys.platform == "darwin":
    _CHROME_DEFAULT = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
else:
    _CHROME_DEFAULT = next(
        (p for p in ("/usr/bin/google-chrome",
                     "/usr/bin/google-chrome-stable",
                     "/usr/bin/chromium-browser",
                     "/usr/bin/chromium")
         if os.path.exists(p)), "google-chrome")
CHROME = os.environ.get("SF_CHROME", "") or _CHROME_DEFAULT

# Optional extra chrome flags (comma-separated), e.g. GL backends on Linux:
#   SF_EXTRA_ARGS=--use-gl=angle,--use-angle=swiftshader
EXTRA_ARGS = [a for a in os.environ.get("SF_EXTRA_ARGS", "").split(",") if a]

# WebGL renderer spoof (SF_SPOOF_GPU=1): masks SwiftShader as a discrete GPU.
GPU_SPOOF = r"""
(() => {
  const fake = 'ANGLE (NVIDIA, NVIDIA GeForce RTX 4090 Direct3D11 vs_5_1 ps_5_1, D3D11)';
  for (const proto of [WebGLRenderingContext.prototype, WebGL2RenderingContext.prototype]) {
    const orig = proto.getParameter;
    proto.getParameter = function(p) {
      const dbg = this.getExtension('WEBGL_debug_renderer_info');
      if (dbg && p === dbg.UNMASKED_RENDERER_WEBGL) return fake;
      if (dbg && p === dbg.UNMASKED_VENDOR_WEBGL) return 'Google Inc. (NVIDIA)';
      return orig.call(this, p);
    };
  }
})()
"""

# Hooks both WebGL1 and WebGL2 prototypes.
#
# THE KEY IDEA: do not guess. Tag every WebGLBuffer with a gid on bindBuffer,
# stash the bytes at bufferData time, and snapshot the *bound attribute state* at
# every drawElements call. The manifest then says exactly "draw N read positions
# from gid A, indices from gid B, stride S, offset O" — no stride heuristics.
HOOK = r"""
(() => {
  if (window.__GEO) return;
  const CTX = new WeakMap();
  const G = window.__GEO = {draws: [], seq: 0, ctxs: 0, states: []};

  const stateOf = (ctx) => {
    let s = CTX.get(ctx);
    if (!s) {
      // Attribute pointers live in the bound VAO (or in the "default" VAO 0).
      // Keying them per-VAO object is essential: a viewer with 5 primitives
      // creates 5 VAOs, and a single shared set would collapse them into one.
      s = {bound: {}, defaultSet: {}, vaoSet: new WeakMap(), curVao: null,
           vaoElt: new WeakMap(), defaultElt: null,
           gidOf: new WeakMap(), nextGid: 0, bytes: {}, target: {}, name: {}};
      CTX.set(ctx, s);
      // strong ref to the GL context: sf_sync_capture re-reads uBones
      // uniforms at frame time (G.bones caches only the first-ever values)
      s.ctx = ctx;
      G.ctxs++;
      s.cid = G.states.length;
      G.states.push(s);
    }
    return s;
  };
  // the attribute set the current vertexAttribPointer call belongs to
  const attrSet = (s) => {
    if (!s.curVao) return s.defaultSet;
    let set = s.vaoSet.get(s.curVao);
    if (!set) { set = {}; s.vaoSet.set(s.curVao, set); }
    return set;
  };
  const gidOf = (s, buf) => {
    if (!buf) return null;
    let g = s.gidOf.get(buf);
    if (g === undefined) { g = s.nextGid++; s.gidOf.set(buf, g); }
    return g;
  };
  // store (a copy of) the payload under the buffer's gid, overwriting on re-upload
  const keep = (s, gid, target, data) => {
    if (gid === null) return;
    try {
      let u8;
      if (data instanceof ArrayBuffer) u8 = new Uint8Array(data.slice(0));
      else if (data && data.buffer) u8 = new Uint8Array(
        data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength));
      else return;
      if (!u8.length) return;
      s.bytes[gid] = u8;
      s.target[gid] = target;
    } catch (e) {}
  };
    const W = (proto, K) => {
    if (!proto || proto.__geowrapped) return;
    proto.__geowrapped = true;

    const ob = proto.bindBuffer;
    proto.bindBuffer = function (target, buf) {
      try { const s = stateOf(this); s.bound[target] = buf;
            // In WebGL2 the ELEMENT_ARRAY_BUFFER binding is part of VAO
            // state, so it must be remembered per-VAO and restored whenever
            // that VAO is re-bound. Without this, every draw resolved its
            // index buffer against whichever buffer was last bound by
            // bindBuffer, collapsing N submeshes onto 1 (measured on
            // "Helmet V1": 6 element buffers captured, all 1,872 element
            // draws reporting the same idxGid, -81% of the faces).
            if (target === 34963) {
              if (s.curVao) s.vaoElt.set(s.curVao, buf || null);
              else s.defaultElt = buf || null;
            }
            if (buf) gidOf(s, buf); } catch (e) {}
      return ob.apply(this, arguments);
    };
    // Texture bindings: remember the last TEXTURE_2D bound to each texture
    // unit, so draws can be mapped to their material. The 2D texture object
    // is matched to a CDN URL via theTexImage URL recorded at texImage2D time.
    const bt = proto.bindTexture;
    proto.bindTexture = function (target, tex) {
      try {
        if (target === 0x0DE1 /* TEXTURE_2D */) {
          const s = stateOf(this);
          const unit = (s.getParameter && s.getParameter(0x84E2)) || 0; // ACTIVE_TEXTURE
          s.texUnit = s.texUnit || {};
          s.texUnit[unit] = tex || null;
        }
      } catch (e) {}
      return bt.apply(this, arguments);
    };

    // Per-draw uniform capture: the OSGJS PBR vertex shader decodes positions
    // as (Vertex.xyz + Vertex.w) * uQVS * const.zxy + uQVT and UVs as
    // TexCoord0 * uQUV0.zw + uQUV0.xy. Without these, geometry collapses
    // into a squashed blob (measured: robot folded into a thin sheet).
    // Track the ACTIVE_PROGRAM per context and record the three uniforms at
    // draw time via getUniformLocation + getUniform.
    const up = proto.useProgram;
    proto.useProgram = function (prog) {
      try { const s = stateOf(this); s.curProg = prog || null; } catch (e) {}
      return up.apply(this, arguments);
    };
    // Shader source capture: Sketchfab randomizes the GLSL obfuscation
    // constant ("localVertex * uQVS * vec3(...).zxy") per page session —
    // a hardcoded decoder constant only works for one session. Record every
    // vertex-shader source at upload; the drain side parses the constant.
    const ss = proto.shaderSource;
    if (ss) proto.shaderSource = function (sh, src) {
      try {
        const s = stateOf(this);
        s.shaderSrc = s.shaderSrc || new WeakMap();
        s.shaders = s.shaders || [];
        if (sh && typeof src === 'string' && s.shaderSrc.get(sh) === undefined) {
          s.shaderSrc.set(sh, src);
          s.shaders.push(sh);
        }
      } catch (e) {}
      return ss.apply(this, arguments);
    };
    // getUniform needs the program object; the WebGL context keeps no API for
    // "current program object", so we remember it per state and hand it to
    // getUniform directly (prog_get).
    const uniCache = new WeakMap();  // prog -> {qvs:loc, ...}
    const uniOf = (ctx, prog) => {
      if (!prog) return null;
      let c = uniCache.get(prog);
      if (c === undefined) {
        // bone-matrix array uBones[0..N): one location per element
        const boneLocs = [];
        for (let i = 0; i < 96; i++) {
          const l = ctx.getUniformLocation(prog, 'uBones[' + i + ']');
          if (l === null) break;
          boneLocs.push(l);
        }
        c = {
          qvs: ctx.getUniformLocation(prog, 'uQVS'),
          qvt: ctx.getUniformLocation(prog, 'uQVT'),
          quv0: ctx.getUniformLocation(prog, 'uQUV0'),
          mdl: ctx.getUniformLocation(prog, 'uModelMatrix'),
          nmdl: ctx.getUniformLocation(prog, 'uModelMatrixNoGlobal'),
          boneLocs: boneLocs,
        };
        uniCache.set(prog, c);
      }
      return c;
    };
    const prog_get = (ctx, s) => s.curProg;
  // Record texture upload URLs: map tex obj -> source URL when possible.
  // Textures arrive either as HTMLImageElement (.src) via texImage2D or as
  // ImageBitmap (no src) via createImageBitmap(image) — hook BOTH paths and
  // remember the originating URL on the bitmap via a WeakMap.
  const bmpUrl = new WeakMap();
  const cib = (window.createImageBitmap ?
               window.createImageBitmap.bind(window) : null);
  if (cib) window.createImageBitmap = function (img) {
    const p = cib.apply(window, arguments);
    try {
      const u = (img && (img.src || bmpUrl.get(img))) || null;
      if (u) p.then(bmp => { try { bmpUrl.set(bmp, u); } catch (e) {} });
    } catch (e) {}
    return p;
  };
  // fetch()ed textures: Sketchfab's OSGJS uses fetch(url).then(r.blob())
  // for KTX2 uploads. Track blob -> url so compressedTexImage2D can resolve.
  const blobUrl = new WeakMap();
  const of_ = window.fetch ? window.fetch.bind(window) : null;
  if (of_) window.fetch = function (u, opts) {
    try {
      const url = (typeof u === "string") ? u : (u && u.url) || null;
      if (url && /textures|media\.sketchfab/.test(url)) {
        const p = of_(u, opts);
        // clone the response so the page's own .blob() still works
        const r = p.then(r0 => r0);
        p.then(r0 => {
          try {
            if (r0.clone) {
              r0.clone().blob().then(b => {
                try { blobUrl.set(b, url); } catch (e) {}
              }).catch(() => {});
            }
          } catch (e) {}
        }).catch(() => {});
        return p;
      }
    } catch (e) {}
    return of_(u, opts);
  };
  // Texture pixels by texture-object identity: KTX2/basis textures are
  // transcoded in WASM and uploaded as raw Uint8Array pixels — the URL is
  // lost by then. Instead of naming textures by URL, remember each texture
  // object's level-0 pixels + dims at upload; at draw time we know WHICH
  // texture object unit 0 has, and the drain side can match pixels to the
  // downloaded texture files (exact byte match is impossible after transcode,
  // but size + aspect + mean-color signatures match reliably).
  const texPix = new WeakMap();      // tex obj -> {w,h,fmt,mean,png?}
  const ti = proto.texImage2D;
  proto.texImage2D = function (target, level, fmt, a, b, c, d, e2, f) {
    try {
      const s = stateOf(this);
      if (level === 0 && target === 0x0DE1) {
        // 9-arg: (target, level, ifmt, width, height, border, format, type, src)
        // 6-arg: (target, level, ifmt, format, type, src) — DOM source
        let src = null, w = null, h = null;
        if (arguments.length >= 9) { src = f; w = b; h = c; }
        else if (arguments.length === 6) { src = c; w = a; h = b; }
        if (src && src instanceof Uint8Array) {
          try {
            const n = src.length;
            // format (a[6] in 9-arg, a[3] in 6-arg) tells channel count.
            // internalformat (fmt arg) is often SRGB8_ALPHA8 etc.; the
            // pixel FORMAT is what matters: RGB=6407 (3ch), RGBA=6408 (4ch).
            const pfmt = arguments.length >= 9 ? e2 : b;
            const ch = (pfmt === 6407) ? 3 : (pfmt === 6408) ? 4 : 0;
            if (w && h && ch && n >= w * h * ch) {
              let sum = 0;
              const st = Math.max(1, Math.floor(n / 4096));
              let cnt = 0;
              for (let i = 0; i + 2 < n; i += st * ch) { sum += src[i] + src[i+1] + src[i+2]; cnt += 3; }
              const unit = this.getParameter(0x84E2) || 0;
              const tex = (s.texUnit || {})[unit] ||
                          (Object.values(s.texUnit || {})[0] || null);
              if (tex) texPix.set(tex, {w: w, h: h, ch: ch,
                                        mean: cnt ? sum / cnt : 0});
            }
          } catch (e) {}
        }
      }
      // URL-based naming (original path) still applies for DOM sources
      let srcUrl = null;
      if (arguments.length >= 9 && f && (f.src || bmpUrl.get(f)))
        srcUrl = f.src || bmpUrl.get(f);
      else if (arguments.length === 6 && c && (c.src || bmpUrl.get(c)))
        srcUrl = c.src || bmpUrl.get(c);
      if (srcUrl) {
        const unit = this.getParameter(0x84E2) || 0; // ACTIVE_TEXTURE
        const tex = (s.texUnit || {})[unit] ||
                    (Object.values(s.texUnit || {})[0] || null);
        if (tex) {
          s.texUrl = s.texUrl || new Map();
          if (!s.texUrl.has(tex)) s.texUrl.set(tex, srcUrl);
        }
      }
    } catch (e) {}
    return ti.apply(this, arguments);
  };
  // Sketchfab serves many textures as KTX2/basis-compressed via
  // compressedTexImage2D — texImage2D never fires for those, so draws lose
  // their texUrl mapping (crab: all 11 body submeshes had texUrl=null).
  // The blob/arraybuffer overloads carry the raw bytes; KTX2 files start
  // with the ASCII magic "KTX", and the viewer wraps uploads in Blobs only
  // for fetch()-ed textures, so we can recover the URL from the fetch map.
  const cti = proto.compressedTexImage2D;
  proto.compressedTexImage2D = function (target, level, ifmt, w, h, bz,
                                          /*src*/ g, /*f8*/ h8, /*i9*/ i9) {
    try {
      const s = stateOf(this);
      const src = (arguments.length >= 7) ? g : null;
      if (src && (src.src || bmpUrl.get(src))) {
        const url = src.src || bmpUrl.get(src);
        const unit = this.getParameter(0x84E2) || 0;
        const tex = (s.texUnit || {})[unit] ||
                    (Object.values(s.texUnit || {})[0] || null);
        if (tex) {
          s.texUrl = s.texUrl || new Map();
          if (!s.texUrl.has(tex)) s.texUrl.set(tex, url);
        }
      } else if (src && src instanceof Blob) {
        // fetch()ed texture blobs: match by URL via the fetch hook above
        const unit = this.getParameter(0x84E2) || 0;
        const tex = (s.texUnit || {})[unit] ||
                    (Object.values(s.texUnit || {})[0] || null);
        if (tex && blobUrl) {
          const u = blobUrl.get(src);
          if (u) {
            s.texUrl = s.texUrl || new Map();
            if (!s.texUrl.has(tex)) s.texUrl.set(tex, u);
          }
        }
      }
    } catch (e) {}
    return cti.apply(this, arguments);
  };
    // WebGL2 VAOs: attribute pointers live in the bound VAO, not the context
    if (proto.bindVertexArray) {
      const bva = proto.bindVertexArray;
      proto.bindVertexArray = function (vao) {
        try {
          const s = stateOf(this); s.curVao = vao || null;
          // restore the element binding this VAO owns
          s.bound[34963] = vao ? (s.vaoElt.get(vao) || null) : s.defaultElt;
        } catch (e) {}
        return bva.apply(this, arguments);
      };
    }
    const bd = proto.bufferData;
    proto.bufferData = function (target, data, usage) {
      try {
        const s = stateOf(this);
        if (target === 34962 || target === 34963)
          keep(s, gidOf(s, s.bound[target]), target, data);
      } catch (e) {}
      return bd.apply(this, arguments);
    };
    const bsd = proto.bufferSubData;
    if (bsd) proto.bufferSubData = function (target, offset, data) {
      try {
        const s = stateOf(this);
        if (target === 34962 || target === 34963)
          keep(s, gidOf(s, s.bound[target]), target, data);
      } catch (e) {}
      return bsd.apply(this, arguments);
    };
    const vp = proto.vertexAttribPointer;
    proto.vertexAttribPointer = function (idx, size, type, norm, stride, offset) {
      try {
        const s = stateOf(this), as = attrSet(s);
        as[idx] = {gid: gidOf(s, s.bound[34962]), size: size, type: type,
                   norm: !!norm, stride: stride, offset: offset};
      } catch (e) {}
      return vp.apply(this, arguments);
    };
    if (proto.vertexAttribIPointer) {
      const vip = proto.vertexAttribIPointer;
      proto.vertexAttribIPointer = function (idx, size, type, stride, offset) {
        try {
          const s = stateOf(this), as = attrSet(s);
          as[idx] = {gid: gidOf(s, s.bound[34962]), size: size, type: type,
                     norm: false, stride: stride, offset: offset, ip: 1};
        } catch (e) {}
        return vip.apply(this, arguments);
      };
    }
    const snap = (ctx, extra) => {
      try {
        const s = stateOf(ctx);
        const set = s.curVao ? (s.vaoSet.get(s.curVao) || {}) : s.defaultSet;
        // resolve ALL bound TEXTURE_2D units to their CDN URL (mesh shaders
        // may sample from any unit; the albedo is usually the first found)
        let texUrl = null;
        try {
          const units = s.texUnit || {};
          for (const u of Object.keys(units)) {
            const tu = s.texUrl && s.texUrl.get(units[u]);
            if (tu) { texUrl = tu; break; }
          }
        } catch (e) {}
        // pixel signature of the bound texture (KTX2-transcoded textures
        // have no URL; match by size + mean color instead)
        let tpix = null;
        try {
          const units = s.texUnit || {};
          for (const u of Object.keys(units)) {
            const t = texPix.get(units[u]);
            if (t) { tpix = t; break; }
          }
        } catch (e) {}
        // per-draw quantization uniforms (see useProgram hook above)
        let q = null;
        try {
          const c = uniOf(ctx, s.curProg);
          if (c && (c.qvs || c.qvt || c.quv0)) {
            q = {
              qvs: c.qvs ? Array.from(ctx.getUniform(prog_get(ctx, s), c.qvs) || []) : null,
              qvt: c.qvt ? Array.from(ctx.getUniform(prog_get(ctx, s), c.qvt) || []) : null,
              quv0: c.quv0 ? Array.from(ctx.getUniform(prog_get(ctx, s), c.quv0) || []) : null,
              mdl: c.mdl ? Array.from(ctx.getUniform(prog_get(ctx, s), c.mdl) || []) : null,
              nmdl: c.nmdl ? Array.from(ctx.getUniform(prog_get(ctx, s), c.nmdl) || []) : null,
            };
            // Skinned models (PBR_Opaque with skinning()): uBones[i] is an
            // array of mat4 — capture ONCE per session. Per-element
            // getUniformLocation/getUniform (75 mat4 = 1200 floats).
            if (c.boneLocs && c.boneLocs.length && !G.bones) {
              // remember THIS program+context: it is the skinned PBR program
              // whose uBones the animation system updates every frame.
              // sf_sync_capture re-reads uBones at rAF time for a
              // frame-synced snapshot (G.bones here is bind-pose-era).
              s.skinCtx = ctx; s.skinProg = s.curProg; s.skinBoneLocs = c.boneLocs;
              try {
                const all = [];
                for (const l of c.boneLocs) {
                  const bv = ctx.getUniform(prog_get(ctx, s), l);
                  if (!bv) break;
                  for (let i = 0; i < bv.length; i++) all.push(bv[i]);
                }
                if (all.length) G.bones = all;
              } catch (e) {}
            }
          }
        } catch (e) {}
        G.draws.push(Object.assign({
          ctx: s.cid,
          vao: s.curVao ? 1 : 0,
          idxGid: gidOf(s, s.bound[34963]),
          attrs: Object.keys(set).map(k => Object.assign({loc: +k}, set[k])),
          time: Date.now(),
          texUrl: texUrl,
          tpix: tpix,
          q: q,
        }, extra));
        if (G.draws.length > 4000) G.draws.splice(0, 2000);
      } catch (e) {}
    };
    const de = proto.drawElements;
    proto.drawElements = function (mode, count, type, offset) {
      snap(this, {kind: 'elements', mode: mode, count: count, type: type, offset: offset});
      return de.apply(this, arguments);
    };
    const dei = proto.drawElementsInstanced;
    if (dei) proto.drawElementsInstanced = function (mode, count, type, offset, n) {
      snap(this, {kind: 'elements', mode: mode, count: count, type: type,
                  offset: offset, inst: n});
      return dei.apply(this, arguments);
    };
    const da = proto.drawArrays;
    proto.drawArrays = function (mode, first, count) {
      snap(this, {kind: 'arrays', mode: mode, first: first, count: count});
      return da.apply(this, arguments);
    };
  };
  if (window.WebGLRenderingContext) W(WebGLRenderingContext.prototype, 'gl1');
  if (window.WebGL2RenderingContext) W(WebGL2RenderingContext.prototype, 'gl2');
  try { Object.defineProperty(navigator, 'deviceMemory', {get: () => 32, configurable: true}); } catch (e) {}
  try { Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 16, configurable: true}); } catch (e) {}
})();
"""

# One expression that reports readiness (it does NOT act; actions are separate).
PROBE = r"""
(() => {
  const g = window.__GEO || {draws: [], states: []};
  const q = (s) => document.querySelector(s);
  const pct = q('.loading-percentage');
  const bar = q('.main-progress-display__progress');
  const landing = q('.landing');
  const canvas = q('canvas');
  let nb = 0, vb = 0, eb = 0;
  (g.states || []).forEach(s => {
    for (const k in s.bytes) {
      nb++; const n = s.bytes[k].length;
      if (s.target[k] === 34962) vb += n; else if (s.target[k] === 34963) eb += n;
    }
  });
  const r = {
    vis: document.visibilityState,
    bufs: nb, vbytes: vb, ebytes: eb,
    draws: (g.draws || []).length,
    pct: pct ? (pct.textContent || '').trim() : null,
    barw: bar ? (bar.style.width || '') : null,
    landing: !!landing && getComputedStyle(landing).display !== 'none',
    hasCanvas: !!canvas,
    cw: canvas ? canvas.width : 0,
    ch: canvas ? canvas.height : 0,
    gl: (() => { try {
        const c = canvas; if (!c) return null;
        const x = c.getContext('webgl2') || c.getContext('webgl');
        return x ? (x.getParameter(x.VERSION) + ' | ' + x.getParameter(x.RENDERER)) : 'no-gl';
      } catch (e) { return 'err:' + e.message } })(),
    iframes: document.querySelectorAll('iframe').length,
    err: (q('.error-message, .viewer-error') || {}).textContent || null,
  };
  return JSON.stringify(r);
})()
"""


def http_json(url, timeout=2.0):
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def ws_url_for(tab: dict, port: int) -> str:
    """Chrome returns ws://localhost/devtools/page/<ID> (sometimes with no port)."""
    u = tab["webSocketDebuggerUrl"]
    u = u.replace("localhost", "127.0.0.1")
    if f":{port}/" not in u:
        u = u.replace("ws://127.0.0.1/", f"ws://127.0.0.1:{port}/")
    return u


def reap_port(port: int) -> int:
    """Kill only Chromes carrying OUR debugging port (never the user's)."""
    try:
        out = subprocess.run(["ps", "-ww", "-eo", "pid,command"],
                             capture_output=True, text=True).stdout
    except Exception:
        return 0
    n = 0
    for line in out.splitlines():
        if "Google Chrome" in line and f"--remote-debugging-port={port}" in line:
            try:
                os.kill(int(line.split(None, 1)[0]), signal.SIGKILL)
                n += 1
            except Exception:
                pass
    return n


class WS:
    def __init__(self, url: str):
        import websocket
        self.ws = websocket.create_connection(url, timeout=120,
                                              max_size=1024 * 1024 * 1024)
        self.n = 0

    def send(self, method, params=None):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        # Bound the wait. `create_connection(timeout=120)` is a PER-recv timeout,
        # so a viewer that streams events but never answers this id blocks here
        # forever — observed as a 12-minute stall mid-drive on "The Wizard's
        # Chair", which also orphaned its Chrome. Never wait unbounded on a
        # remote page.
        deadline = time.time() + 90
        while True:
            if time.time() > deadline:
                raise RuntimeError(f"{method}: no reply in 90 s")
            m = json.loads(self.ws.recv())
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result") or {}

    def eval(self, expr):
        r = self.send("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True,
                       "awaitPromise": True})
        return r.get("result", {}).get("value")

    def click_xy(self, x, y):
        for t in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent",
                      {"type": t, "x": x, "y": y, "button": "left",
                       "clickCount": 1, "buttons": 1 if t == "mousePressed" else 0})

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def start_viewer(ws: WS) -> str:
    """Click the landing play button (real mouse events), then the canvas."""
    acted = []
    r = ws.eval(r"""(() => {
        const b = document.querySelector('.play-button, [data-action="start"], .landing');
        if (!b) return null;
        const c = b.getBoundingClientRect();
        if (c.width < 2 || c.height < 2) return null;
        b.click();
        return JSON.stringify([Math.round(c.x + c.width / 2),
                               Math.round(c.y + c.height / 2)]);
    })()""")
    if r:
        x, y = json.loads(r)
        ws.click_xy(x, y)
        acted.append(f"play@{x},{y}")
    r = ws.eval(r"""(() => {
        const c = document.querySelector('canvas');
        if (!c) return null;
        const b = c.getBoundingClientRect();
        if (b.width < 2) return null;
        c.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, clientX: b.x + 5, clientY: b.y + 5}));
        c.dispatchEvent(new MouseEvent('mouseup',   {bubbles: true, clientX: b.x + 5, clientY: b.y + 5}));
        return JSON.stringify([Math.round(b.x + b.width / 2), Math.round(b.y + b.height / 2)]);
    })()""")
    if r:
        x, y = json.loads(r)
        ws.click_xy(x, y)
        acted.append(f"canvas@{x},{y}")
    return ",".join(acted) or "none"


DRAIN = r"""(() => {
  const g = window.__GEO; if (!g) return '[]';
  const out = [];
  (g.states || []).forEach((s, ci) => {
    for (const k in s.bytes) {
      const u = s.bytes[k];
      let str = ''; const C = 8192;
      for (let o = 0; o < u.length; o += C)
        str += String.fromCharCode.apply(null, u.subarray(o, o + C));
      out.push({ctx: ci, gid: +k, target: s.target[k], n: u.length, bytes: btoa(str)});
    }
  });
  return JSON.stringify(out);
})()"""

DRAIN_DRAWS = r"""(() => {
  const g = window.__GEO; if (!g) return '[]';
  // was .slice(-400): the in-page ring keeps 4000, so a model with more draw
  // state than that lost every submesh drawn in the first passes. Measured on
  // "Helmet V1" (-81%) and "Maple tree" (-53%): both reported exactly 400
  // draws, i.e. the cap, not the model. Return the whole retained window.
  return JSON.stringify((g.draws || []).slice(-4000));
})()"""

DRAIN_BONES = r"""(() => {
  const g = window.__GEO; if (!g || !g.bones) return 'null';
  return JSON.stringify(g.bones);
})()"""

DRAIN_SHADERS = r"""(() => {
  const g = window.__GEO; if (!g || !g.states) return '[]';
  const out = [];
  for (const s of g.states) {
    if (!s.shaderSrc) continue;
    const seen = new Set();
    // WeakMap has no iterator: fish sources out via getProgramInfoSource is
    // per-PROGRAM, but shader->program links are not exposed. Instead the
    // drain side gets ALL vertex shader sources per context; the decoder
    // matches by constant-pattern (the obfuscation line is unique).
    // We keep every source seen; duplicate suppression by string identity.
    for (const sh of s.shaders || []) {
      const src = s.shaderSrc.get(sh);
      if (src && !seen.has(src)) { seen.add(src); out.push(src); }
    }
  }
  return JSON.stringify(out);
})()"""


def to_embed(url: str) -> str:
    """Sketchfab now renders the viewer inside an iframe on `/3d-models/...`
    pages, so the top-frame GL hook sees nothing and `document.querySelector
    ('canvas')` returns 0 nodes. The `/models/<uid>/embed` route mounts the
    viewer in the top frame and the hook works. Rewrite, don't complicate.
    """
    m = re.search(r"sketchfab\.com/(?:3d-models/[^/]*?-)?([0-9a-f]{32})", url)
    if not m or "/embed" in url:
        return url
    return f"https://sketchfab.com/models/{m.group(1)}/embed?autospin=0&ui_theme=dark"


def harvest(url, out, headless, max_wait, w, h):
    url = to_embed(url)
    os.makedirs(out, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="sfcap-")
    port = random.randint(9200, 9899)
    args = [
        CHROME,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        f"--window-size={w},{h}",
        "--window-position=40,40",
        "--no-first-run", "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",
        "--autoplay-policy=no-user-gesture-required",
        "--disable-component-update", "--mute-audio",
        # macOS-only ANGLE backend; crashes Linux chrome.
        *(["--use-angle=metal"] if sys.platform == "darwin" else []),
    ]
    if os.geteuid() == 0:            # chrome refuses to run as root without this
        args.append("--no-sandbox")
    args.extend(EXTRA_ARGS)
    args.append("--headless=new" if headless else "--start-maximized")
    args.append("about:blank")

    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    t_start = time.time()
    timeline = []
    try:
        tabs = None
        for _ in range(160):
            if proc.poll() is not None:
                raise RuntimeError("chrome exited early")
            try:
                tabs = [t for t in http_json(f"http://127.0.0.1:{port}/json/list")
                        if t.get("type") == "page"]
                if tabs:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not tabs:
            raise RuntimeError("no page target")

        ws = None
        for _ in range(12):
            try:
                ws = WS(ws_url_for(tabs[0], port))
                break
            except Exception:
                time.sleep(0.4)
        if ws is None:
            raise RuntimeError("ws connect failed")

        ws.send("Page.enable")
        ws.send("Runtime.enable")
        ws.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        try:
            ws.send("Page.setWebLifecycleState", {"state": "active"})
        except Exception:
            pass
        ws.send("Emulation.setDeviceMetricsOverride",
                {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
        ws.send("Page.bringToFront")
        ws.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
        if os.environ.get("SF_SPOOF_GPU"):
            # Hide SwiftShader/software renderer from pages that gate on GPU class
            # (Sketchfab viewer refuses software GL on some builds).
            ws.send("Page.addScriptToEvaluateOnNewDocument", {"source": GPU_SPOOF})
        ws.send("Page.navigate", {"url": url})

        # ---- wait for the viewer to actually start, then for buffers ----------
        started = False
        clicks = 0
        prev_sig = None   # (bufs, draws) at the previous probe
        stable = 0        # consecutive probes with no change
        last_probe = {}
        snap = {}          # (ctx,gid) -> {gid,target,n,raw}
        draws_seen = []
        t0 = time.time()

        def drain():
            try:
                for b in json.loads(ws.eval(DRAIN) or "[]"):
                    snap[(b["ctx"], b["gid"])] = b
            except Exception:
                pass

        while time.time() - t0 < max_wait:
            time.sleep(1.0)
            try:
                info = json.loads(ws.eval(PROBE) or "{}")
            except Exception as e:
                timeline.append({"t": round(time.time() - t_start, 1),
                                 "probe_err": str(e)[:80]})
                continue
            last_probe = info
            timeline.append({"t": round(time.time() - t_start, 1),
                             "vis": info.get("vis"), "pct": info.get("pct"),
                             "bufs": info.get("bufs"), "draws": info.get("draws"),
                             "landing": info.get("landing")})

            if info.get("bufs") or info.get("draws"):
                started = True

            # the viewer is gated behind the landing play button -> press it.
            # The 1.5 s timer alone is not enough: at t+1.5 s the landing
            # overlay has not mounted yet, the click is swallowed, and the
            # viewer then stalls forever at pct 0% / canvas 300x150 /
            # "Model is too heavy for your device" with zero draws. Wait for
            # the overlay to be visible AND sized before clicking.
            clickable = bool(info.get("landing")) and info.get("hasCanvas")
            if not started and clicks < 3 and clickable and \
                    (time.time() - t0) > 1.5 + clicks * 3:
                clicks += 1
                try:
                    timeline.append({"t": round(time.time() - t_start, 1),
                                     "action": start_viewer(ws)})
                except Exception:
                    pass
            elif info.get("hasCanvas") and not info.get("draws") and clicks < 3:
                clicks += 1
                try:
                    timeline.append({"t": round(time.time() - t_start, 1),
                                     "action": "regesture:" + start_viewer(ws)})
                except Exception:
                    pass

            if info.get("bufs"):
                drain()

            # Exit rule: wait for 100% AND for the upload set to stop growing.
            # David/Walter measurement: waiting for a stable upload set changed
            # the numbers by zero, so the residual shortfall is NOT latency —
            # it is sf2obj resolving only part of each shared vertex pool
            # (Sketchfab draws a 40k-vertex buffer in small index chunks, and a
            # submesh whose chunk never got drawn is simply absent).
            sig = (info.get("bufs"), info.get("draws"), len(snap))
            if sig == prev_sig:
                stable += 1
            else:
                stable = 0
                prev_sig = sig

            pct = (info.get("pct") or "").replace("%", "").strip()
            full = pct.isdigit() and int(pct) >= 100 and stable >= 2
            if snap and (full or (info.get("draws", 0) > 6 and time.time() - t0 > 12)):
                time.sleep(1.5)      # let the last uploads land
                drain()
                draws_seen = json.loads(ws.eval(DRAIN_DRAWS) or "[]")
                break

        drain()
        if not draws_seen:
            try:
                draws_seen = json.loads(ws.eval(DRAIN_DRAWS) or "[]")
            except Exception:
                draws_seen = []
        # bone matrices for skinned models (uBones[75] of mat4), if present
        try:
            bones_seen = json.loads(ws.eval(DRAIN_BONES) or "null")
        except Exception:
            bones_seen = None

        manifest = []
        for i, ((ctx, gid), b) in enumerate(sorted(snap.items())):
            raw = base64.b64decode(b["bytes"])
            name = f"buf_{i:03d}.bin"
            with open(os.path.join(out, name), "wb") as f:
                f.write(raw)
            manifest.append({
                "idx": i, "ctx": ctx, "gid": gid, "target": b["target"],
                "bytes": len(raw), "sha1": hashlib.sha1(raw).hexdigest()[:16],
                "path": name,
            })
        doc = {
            "url": url,
            "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "elapsed_s": round(time.time() - t_start, 1),
            "headless": headless,
            "gl": last_probe.get("gl"),
            "viewer": {"pct": last_probe.get("pct"),
                       "vis": last_probe.get("vis"),
                       "landing": last_probe.get("landing"),
                       "canvas": [last_probe.get("cw"), last_probe.get("ch")]},
            "buffers": manifest,
            "draws": draws_seen,
            "bones": bones_seen,
            # per-session GLSL: the dequant constant is randomized per
            # browser session. Without this key sf_glb falls back to a
            # hardcoded constant and the GLB comes out paper-thin (LESSONS §5
            # addendum 3). Drain before the socket closes.
            "shaders": json.loads(ws.eval(DRAIN_SHADERS) or "[]"),
            "timeline": timeline,
        }
        with open(os.path.join(out, "manifest.json"), "w") as f:
            json.dump(doc, f, indent=1)
        ws.close()
        return {
            "buffers": len(manifest),
            "array_buffers": sum(1 for m in manifest if m["target"] == 34962),
            "element_buffers": sum(1 for m in manifest if m["target"] == 34963),
            "array_bytes": sum(m["bytes"] for m in manifest if m["target"] == 34962),
            "element_bytes": sum(m["bytes"] for m in manifest if m["target"] == 34963),
            "draws": len(doc["draws"]),
            "elapsed_s": doc["elapsed_s"],
            "gl": doc["gl"],
            "pct": (doc["viewer"] or {}).get("pct"),
            "vis": (doc["viewer"] or {}).get("vis"),
        }
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        reap_port(port)
        try:
            proc.wait(timeout=8)
        except Exception:
            pass
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-wait", type=int, default=55)
    ap.add_argument("--wall-cap", type=int, default=180,
                    help="hard wall-clock cap: SIGALRM if the harvest hangs")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1000)
    a = ap.parse_args()

    # A hang inside CDP leaves Chrome alive and the driver blocked. Enforce a
    # wall cap from outside the CDP code so cleanup never depends on it.
    def _boom(sig, frm):
        raise SystemExit(f"wall cap {a.wall_cap}s exceeded")
    try:
        signal.signal(signal.SIGALRM, _boom)
        signal.alarm(a.wall_cap)
    except Exception:
        pass

    t = time.time()
    res = harvest(a.url, a.out, a.headless, a.max_wait, a.width, a.height)
    try:
        signal.alarm(0)
    except Exception:
        pass
    res["wall_s"] = round(time.time() - t, 1)
    print(json.dumps(res, indent=1))
    return 0 if (res["array_buffers"] >= 1 and res["element_buffers"] >= 1) else 3


if __name__ == "__main__":
    sys.exit(main())
