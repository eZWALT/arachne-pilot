"""Synchronized capture of Sketchfab viewer: bones + pixels in the same rAF frame.

The skinning matrices (uBones) are per-frame animation state. Capturing them
in a different instant than the on-screen frame yields a pose mismatch when we
re-assemble the mesh offline. This tool wraps requestAnimationFrame so that the
NEXT frame after arming stores g.bones AND canvas.toDataURL() from the same
animation frame, then fetches both atomically.

Usage:
  python sf_sync_capture.py <model_uid_or_url> <out_prefix> [--wait N]

Outputs:
  <out_prefix>.png        screenshot of the live viewer frame
  <out_prefix>_bones.json bone matrices captured in that same frame
  <out_prefix>_probe.json viewer state at capture time
"""
import sys, os, time, json, random, signal, base64, subprocess, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sf_harvest  # noqa: E402

# Wrap rAF: the viewer calls requestAnimationFrame once per frame; its callback
# runs BEFORE the GL draw calls of that frame. So uniforms (bones) pushed by
# the app for this frame are already in window.__GEO when the callback fires...
# not quite: the app's update code runs inside that same callback, before the
# draw. To be exact we snapshot at the END of the callback (after cb ran) but
# before the next frame's update. We do both and keep the post-cb one.
ARM = r"""
(function(){
  if (window.__rafWrapped) return; window.__rafWrapped = true;
  window.__snapPre = null; window.__snapPost = null;
  // Re-read uBones from the live GL context NOW. The base HOOK caches
  // G.bones once per session (first skinned draw = bind-pose-era value);
  // for a true frame-synced snapshot we must query uniforms at frame time.
  const readBones = () => {
    const g = window.__GEO;
    if (!g || !g.states) return null;
    const out = [];
    for (const s of g.states){
      // prefer the skinned program remembered by the HOOK (skinCtx/skinProg);
      // fall back to the context's current program
      const ctx = s.skinCtx || s.ctx, prog = s.skinProg || s.curProg;
      if (!ctx || !prog) continue;
      try {
        if (!s.__boneLocs2){
          const locs = s.skinBoneLocs && s.skinBoneLocs.length
            ? s.skinBoneLocs
            : [];
          if (!locs.length){
            for (let i = 0; i < 96; i++){
              const l = ctx.getUniformLocation(prog, 'uBones[' + i + ']');
              if (l === null) break;
              locs.push(l);
            }
          }
          s.__boneLocs2 = locs;
        }
        for (const l of s.__boneLocs2){
          const bv = ctx.getUniform(prog, l);
          if (!bv) break;
          for (let i = 0; i < bv.length; i++) out.push(bv[i]);
        }
      } catch(e){}
    }
    return out.length ? out : null;
  };
  const orig = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = function(cb){
    return orig(function(ts){
      if (window.__armed){
        if (!window.__snapPre){
          try {
            window.__snapPre = { bones: readBones(), ts: ts };
          } catch(e){ window.__snapPre = {err: String(e)}; }
        }
        const r = cb(ts);
        if (!window.__snapPost){
          try {
            const cs = [...document.querySelectorAll('canvas')];
            const c = cs[1] || cs[0];
            let img = null;
            if (c){ try { img = c.toDataURL('image/jpeg', 0.9); } catch(e){} }
            window.__snapPost = {
              bones: readBones(), img: img, ncanvases: cs.length,
              gdraws: window.__GEO ? (window.__GEO.draws||[]).length : 0,
              ts: ts
            };
          } catch(e){ window.__snapPost = {err: String(e)}; }
        }
        return r;
      }
      return cb(ts);
    });
  };
})();
"""

# preserveDrawingBuffer so toDataURL sees the freshly drawn frame.
PRESERVE = r"""
(function(){
  if (window.__ctxWrapped) return; window.__ctxWrapped = true;
  const orig = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(type, opts){
    if (type==='webgl' || type==='webgl2' || type==='experimental-webgl'){
      opts = Object.assign({}, opts || {}, {preserveDrawingBuffer: true});
    }
    return orig.call(this, type, opts);
  };
})();
"""


def capture(url, prefix, max_wait=90):
    url = sf_harvest.to_embed(url)
    port = random.randint(9200, 9800)
    prof = tempfile.mkdtemp(prefix="sfsync-")
    args = [sf_harvest.CHROME,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={prof}",
            "--window-size=1280,800",
            "--no-first-run", "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling",
            "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-component-update", "--mute-audio",
            "--use-angle=metal", "--headless=new", "about:blank"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        import urllib.request
        tabs = None
        for _ in range(40):
            try:
                tabs = [t for t in json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/list", timeout=5))
                    if t.get("type") == "page"]
                if tabs:
                    break
            except Exception:
                time.sleep(0.5)
        ws = sf_harvest.WS(tabs[0]["webSocketDebuggerUrl"])
        ws.send("Page.enable")
        ws.send("Page.addScriptToEvaluateOnNewDocument",
                {"source": PRESERVE + ARM + sf_harvest.HOOK})
        ws.send("Page.navigate", {"url": url})

        time.sleep(10)
        started = False
        for i in range(max_wait):
            time.sleep(1)
            try:
                info = json.loads(ws.eval(sf_harvest.PROBE) or "{}")
            except Exception:
                continue
            if info.get("bufs") or info.get("draws"):
                started = True
            if not started and i in (12, 20, 30):
                try:
                    sf_harvest.start_viewer(ws)
                except Exception:
                    pass
            if (info.get("draws") or 0) > 500 and info.get("landing") is False:
                break

        time.sleep(4)   # textures/shaders settle
        # arm + collect: two frames to be safe
        ws.eval("window.__armed = true; window.__snapPre = null; window.__snapPost = null")
        time.sleep(1.2)
        snap = json.loads(ws.eval("JSON.stringify(window.__snapPost)") or "null")
        pre = json.loads(ws.eval("JSON.stringify(window.__snapPre)") or "null")
        info = json.loads(ws.eval(sf_harvest.PROBE) or "{}")

        result = {"url": url, "probe": info, "ok": bool(snap)}
        if snap:
            if snap.get("img"):
                open(prefix + ".png", "wb").write(
                    base64.b64decode(snap["img"].split(",", 1)[1]))
                result["png"] = prefix + ".png"
            if snap.get("bones"):
                with open(prefix + "_bones.json", "w") as f:
                    json.dump(snap["bones"], f)
                result["bones"] = len(snap["bones"])
            result["ncanvases"] = snap.get("ncanvases")
            result["gdraws"] = snap.get("gdraws")
        result["pre_bones"] = bool(pre and pre.get("bones"))
        # ---- full manifest: buffers + draws (with q uniforms) ----------
        import hashlib
        cap_dir = prefix + "_cap"
        os.makedirs(cap_dir, exist_ok=True)
        snap_bufs = {}
        try:
            for b in json.loads(ws.eval(sf_harvest.DRAIN) or "[]"):
                snap_bufs[(b["ctx"], b["gid"])] = b
        except Exception:
            pass
        manifest = []
        for i, ((ctx, gid), b) in enumerate(sorted(snap_bufs.items())):
            raw = base64.b64decode(b["bytes"])
            name = f"buf_{i:03d}.bin"
            with open(os.path.join(cap_dir, name), "wb") as f:
                f.write(raw)
            manifest.append({"idx": i, "ctx": ctx, "gid": gid,
                             "target": b["target"], "bytes": len(raw),
                             "sha1": hashlib.sha1(raw).hexdigest()[:16],
                             "path": name})
        draws_seen = []
        try:
            draws_seen = json.loads(ws.eval(sf_harvest.DRAIN_DRAWS) or "[]")
        except Exception:
            pass
        shaders = []
        try:
            shaders = json.loads(ws.eval(sf_harvest.DRAIN_SHADERS) or "[]")
        except Exception:
            pass
        doc = {"url": url, "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "buffers": manifest, "draws": draws_seen,
               "bones": (snap or {}).get("bones"),
               "shaders": shaders,
               "screenshot": prefix + ".png" if snap and snap.get("img") else None}
        with open(os.path.join(cap_dir, "manifest.json"), "w") as f:
            json.dump(doc, f)
        result["cap_dir"] = cap_dir
        result["bufs"] = len(manifest)
        result["draws"] = len(draws_seen)
        ws.close()
        return result
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass


if __name__ == "__main__":
    url = sys.argv[1]
    prefix = sys.argv[2]
    wait = int(sys.argv[3]) if len(sys.argv) > 3 else 90
    out = capture(url, prefix, wait)
    print(json.dumps(out, indent=1))
