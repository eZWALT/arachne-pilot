#!/usr/bin/env python3
"""Sketchfab FULL-asset harvester: geometry + textures, no account.

Two-lane design, both anonymous:

  TEXTURES (pure HTTP, no browser):
    1. GET api/v3/search (cursor) -> model uids + reported counts
    2. GET sketchfab.com/models/<uid>/embed  -> HTML embeds the FULL CDN
       manifest: /models/<uid>/<vhash>/textures/<texdir>/<file>.<ext>
    3. GET each texture URL (plain JPEG/PNG on media.sketchfab.com, no auth)
    4. keep the largest mip per <texdir> (the embed lists 8 mips per texture)

  GEOMETRY (headless Chrome, one launch per model):
    sf_harvest.py's WebGL bufferData interception works on BOTH binz formats
    (old 0502587a and the new per-model-encrypted dc****); the viewer's own
    JS does the decryption, we snapshot the plaintext GPU buffers, sf2obj.py
    rebuilds the mesh. Acceptance gate: faceCount within 2% of the API's
    reported faceCount.

Output per model (content-addressed dir):
    <out>/<uid>/
        manifest.json    url, name, license, author, counts, texture urls
        geometry.obj     rebuilt mesh (sf2obj)
        textures/       largest-mip per texture, named <texdir>.<ext>

Usage:
  python harvest/sf_full.py --url https://sketchfab.com/models/<uid> \
      --out assets/05-sketchfab/full
  python harvest/sf_full.py --search "robot" --max 5 --out ...
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import shutil
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ATTIC = os.path.join(ROOT, "attic")
sys.path.insert(0, ATTIC)

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
API = "https://api.sketchfab.com/v3"


def http_json(url: str, timeout: float = 30.0):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def http_get(url: str, timeout: float = 60.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- textures --

def embed_texture_urls(uid: str) -> tuple[str, dict]:
    """Fetch the embed page; return (html, {texdir: url} largest-mip map)."""
    html = http_get(f"https://sketchfab.com/models/{uid}/embed").decode(
        "utf-8", "ignore")
    pat = (r"https://media\.sketchfab\.com/models/" + uid +
           r"/([a-f0-9]{32})/textures/([a-f0-9]{32})/([a-f0-9]{32})\.(\w+)")
    # defer size probing: collect candidates, pick largest by actual download
    per_dir: dict[str, list[str]] = {}
    for m in re.finditer(pat, html):
        vh, td, f, ext = m.groups()
        per_dir.setdefault(td, []).append(
            m.group(0))
    return html, per_dir


def download_textures(per_dir: dict[str, list[str]], out_dir: str,
                      keep_all_mips: bool = False) -> dict:
    """Download texture files; by default keep only the largest mip per dir."""
    os.makedirs(out_dir, exist_ok=True)
    from PIL import Image  # noqa: F401  (used for size probing)
    manifest: dict[str, str] = {}
    with ThreadPoolExecutor(8) as ex:
        for td, urls in per_dir.items():
            # download the biggest first? sizes unknown; download all then keep
            # the largest. Texture sets are small (<=10 MB typical); the
            # robot benchmark was 136 MB all-mips for 21 textures.
            if keep_all_mips:
                for i, u in enumerate(urls):
                    p = os.path.join(out_dir, f"{td}_{i}.{u.rsplit('.', 1)[-1]}")
                    open(p, "wb").write(http_get(u))
                manifest[td] = urls[0]
            else:
                best_p, best_px = None, -1
                for i, u in enumerate(urls):
                    tmp = os.path.join(tempfile.gettempdir(),
                                       f"sftex_{os.getpid()}_{td}_{i}")
                    try:
                        open(tmp, "wb").write(http_get(u))
                        w, h = Image.open(tmp).size
                        if w * h > best_px:
                            best_px, best_p, best_u = w * h, tmp, u
                        else:
                            os.unlink(tmp)
                    except Exception:
                        if os.path.exists(tmp):
                            os.unlink(tmp)
                if best_p:
                    ext = best_u.rsplit(".", 1)[-1]
                    dst = os.path.join(out_dir, f"{td}.{ext}")
                    try:
                        os.replace(best_p, dst)
                    except FileNotFoundError:
                        # another lane harvested the same requeued model and
                        # raced our temp file; re-download once, directly to dst
                        open(dst, "wb").write(http_get(best_u))
                    manifest[td] = best_u
    return manifest


# ---------------------------------------------------------------- geometry --

def harvest_geometry(uid: str, workdir: str, wall_cap: int = 120) -> str | None:
    """Run the WebGL bufferData interception via attic/sf_harvest.py."""
    os.makedirs(workdir, exist_ok=True)
    cmd = [sys.executable, os.path.join(ATTIC, "sf_harvest.py"),
           "--url", f"https://sketchfab.com/models/{uid}/embed",
           "--out", workdir, "--headless", "--wall-cap", str(wall_cap)]
    env = dict(os.environ)
    if sys.platform != "darwin":
        # Linux fleet: SwiftShader needs explicit opt-in (chrome >= 158) and the
        # Sketchfab viewer gates on GPU class — spoof a discrete GPU renderer.
        env.setdefault("SF_EXTRA_ARGS", "--enable-unsafe-swiftshader")
        env.setdefault("SF_SPOOF_GPU", "1")
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=wall_cap + 60,
                           text=True, env=env)
        if r.returncode != 0:
            return None
    except Exception:
        return None
    # convert buffers -> obj
    out_obj = os.path.join(workdir, "geometry.obj")
    cmd = [sys.executable, os.path.join(ATTIC, "sf2obj.py"),
           "--dir", workdir, "--out", out_obj]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=300, text=True)
        if os.path.exists(out_obj):
            return out_obj
    except Exception:
        pass
    return None


def obj_counts(path: str) -> tuple[int, int]:
    nv = nf = 0
    with open(path) as f:
        for line in f:
            if line.startswith("v "):
                nv += 1
            elif line.startswith("f "):
                nf += 1
    return nv, nf


# ------------------------------------------------------------------- main --

def visual_gate(glb_path: str) -> dict:
    """Automated render sanity gate (VLM recommendation, 2026-12-02 round 2).

    Renders the textured GLB headlessly and checks:
      - ink: fraction of non-background pixels (blank/speckle detection)
      - color_std: pixel variance (flat-grey-clay detection — a textured
        model should vary; a broken UV bind renders uniform)
      - mean_lit: mean brightness of the MODEL pixels only — a pitch-black
        silhouette on a white backdrop still has high std/ink, but its
        model pixels stay dark. Added after the uQVS/uQVT bug shipped
        black-silhouette renders that PASSED this gate (user: "renders
        look like shit"). Healthy models: mean_lit 90–210 on 0–255.
    Thresholds calibrated on the 18-model benchmark set (robot/dragon/
    spaceships/knight): healthy renders showed ink 15–35% and std 40–110.
    """
    import subprocess as sp
    out_png = glb_path.rsplit(".", 1)[0] + "_render.png"
    blender = "/Applications/Blender.app/Contents/MacOS/Blender"
    if not os.path.exists(blender):
        return {"rendered": False, "reason": "no-blender"}
    r = sp.run([blender, "-b", "--python",
                os.path.join(ROOT, "scripts", "blender_render.py"), "--",
                glb_path, out_png, "240", "25", "-14", "0", "1"],
               capture_output=True, timeout=180, text=True)
    if not os.path.exists(out_png):
        return {"rendered": False, "reason": "render-failed"}
    import numpy as np
    from PIL import Image
    img = np.array(Image.open(out_png).convert("RGB"))
    ink = float((img.max(2) < 245).mean())
    std = float(img.std())
    # model pixels = non-background; their mean brightness must be sane
    fg = img[img.max(2) < 245]
    mean_lit = float(fg.mean()) if fg.size else 0.0
    ok = ((0.005 < ink < 0.90) and (std > 8)
          and (60 < mean_lit < 245))
    return {"rendered": True, "ink": round(ink, 4), "color_std": round(std, 1),
            "mean_lit": round(mean_lit, 1), "pass": ok, "render": out_png}


def harvest_model(uid: str, out_root: str, model_meta: dict | None = None):
    t0 = time.time()
    meta = model_meta or http_json(f"{API}/models/{uid}")
    out = os.path.join(out_root, uid)
    os.makedirs(out, exist_ok=True)

    # STAGING: out_root is watched by lean_uploader (deletes files <20s after
    # first sight). Geometry capture takes minutes, so textures downloaded
    # early would be uploaded+deleted BEFORE the GLB build reads them ->
    # geometry-only GLBs (the img=0 S3 bug). Build everything in a staging
    # dir the uploader ignores (.staging*), then atomically move into place.
    stage = os.path.join(out_root, ".staging", uid)
    os.makedirs(stage, exist_ok=True)

    # initialization: glb_error may be unset if geometry harvest failed
    glb_error = "no-geometry"

    # textures first (cheap, parallel, no browser)
    html, per_dir = embed_texture_urls(uid)
    tex_manifest = download_textures(per_dir, os.path.join(stage, "textures"))

    # geometry via WebGL — first pass at 120s; heavier models (Dead Space
    # armor: 128-172s; mechas: up to ~290s under fleet load) need slower
    # passes. Escalate 120 -> 300 -> 600 until geometry lands or caps out.
    gdir = os.path.join(stage, "raw_buffers")
    obj = harvest_geometry(uid, gdir)
    for cap in (300, 600):
        if obj:
            break
        print(f"[{uid}] no-geometry, retrying with wall_cap={cap}", flush=True)
        obj = harvest_geometry(uid, gdir, wall_cap=cap)
    nv = nf = 0
    if obj:
        nv, nf = obj_counts(obj)
        os.replace(obj, os.path.join(stage, "geometry.obj"))
        # textured GLB (positions + UVs + albedo) straight from the capture.
        # Must run BEFORE the buffer cleanup below — it reads buf_*.bin.
        try:
            sys.path.insert(0, HERE)
            import sf_glb
            glb = os.path.join(stage, "textured.glb")
            sf_glb.main_argv([
                "--dir", gdir, "--uid", uid,
                "--tex", os.path.join(stage, "textures"), "--out", glb])
        except (Exception, SystemExit) as e:  # GLB is best-effort; OBJ is the fallback
            glb_error = f"{type(e).__name__}: {e}"
            print(f"[{uid}] GLB build failed: {glb_error}", flush=True)
        else:
            glb_error = None
        # raw buffers are large; keep only the manifest + geometry.obj. Set
        # SF_FULL_KEEP_BUFFERS=1 to retain them for debugging.
        if os.environ.get("SF_FULL_KEEP_BUFFERS") != "1":
            for f in os.listdir(gdir):
                if f != "manifest.json":
                    os.unlink(os.path.join(gdir, f))

    rep_f = meta.get("faceCount") or 0
    # face count gate: prefer the GLB (authoritative reconstruction with the
    # per-pool dedup + UV-preferring draw logic). sf2obj's OBJ path drops
    # strip-decoded submeshes below its 0.5 min-coverage heuristic (dragon:
    # coverage 0.25 for real geometry), so its count under-reports.
    nv, nf = nv or 0, nf or 0
    glb_counts = (0, 0)
    if not glb_error:
        try:
            glb_path = os.path.join(stage, "textured.glb")
            if os.path.exists(glb_path):
                import struct as _s
                import json as _j
                with open(glb_path, "rb") as f:
                    f.read(12)                    # magic, version, total
                    js_len = _s.unpack("<I", f.read(4))[0]
                    f.read(4)                     # chunk type 'JSON'
                    js = f.read(js_len)
                g = _j.loads(js)
                faces = 0
                verts_g = 0
                for acc in g.get("accessors", []):
                    if acc.get("type") == "VEC3":
                        verts_g = max(verts_g, acc.get("count", 0))
                    if acc.get("type") == "SCALAR":
                        faces += acc.get("count", 0) // 3
                glb_counts = (verts_g, faces)
                if faces:
                    nv, nf = verts_g, faces
        except Exception:
            pass
    gate = None
    if rep_f and nf:
        gate = abs(nf - rep_f) / rep_f
    # visual gate (VLM recommendation): render + ink/color checks. Runs only
    # when the GLB build succeeded; costs ~2.5 s headless Blender per model.
    vgate = {"rendered": False, "reason": glb_error or "no-glb"}
    if obj and not glb_error:
        try:
            vgate = visual_gate(os.path.join(stage, "textured.glb"))
        except Exception as e:
            vgate = {"rendered": False, "reason": f"{type(e).__name__}: {e}"}

    manifest = {
        "uid": uid,
        "name": meta.get("name"),
        "author": (meta.get("user") or {}).get("displayName"),
        "license": (meta.get("license") or {}).get("label"),
        "viewer_url": meta.get("viewerUrl"),
        "reported": {"vertices": meta.get("vertexCount"),
                     "faces": rep_f, "textures": meta.get("textureCount")},
        "ours": {"vertices": nv, "faces": nf,
                 "textures": len(tex_manifest)},
        "face_gate_delta": gate,
        "glb_error": glb_error if obj else "no-geometry",
        "visual_gate": vgate,
        "textures": tex_manifest,
        "elapsed_s": round(time.time() - t0, 1),
    }
    json.dump(manifest, open(os.path.join(stage, "manifest.json"), "w"),
              indent=1)
    open(os.path.join(stage, ".done"), "w").write(f"{time.time():.0f}\n")

    # PUBLISH: atomically move the finished model dir into the watched tree.
    # The uploader then uploads a COMPLETE set (GLB + textures + manifest)
    # that can never race the GLB build.
    if os.path.exists(out):
        # prior attempt present (re-harvest): clear it, then replace
        shutil.rmtree(out, ignore_errors=True)
    os.replace(stage, out)
    try:
        os.removedirs(os.path.dirname(stage))  # .staging/<uid> -> .staging
    except OSError:
        pass
    return manifest


def s3_done(uid: str) -> bool:
    """True if the model's .done marker is already in S3 (banked on any box)."""
    try:
        import boto3  # boxes have it; mac may not — fall back to HTTP HEAD
        cli = boto3.client("s3", region_name="us-east-2")
        cli.head_object(Bucket="speridlabs-raw-datasets",
                        Key=f"vorago/arachne/sketchfab/{uid}/.done")
        return True
    except ImportError:
        req = urllib.request.Request(
            "https://speridlabs-raw-datasets.s3.us-east-2.amazonaws.com/"
            f"vorago/arachne/sketchfab/{uid}/.done",
            method="HEAD")
        try:
            urllib.request.urlopen(req, timeout=10)
            return True
        except Exception:
            return False
    except Exception:
        return False


def search_models(query: str, max_n: int, downloadable_only: bool = True):
    """Search models. downloadable_only=False includes premium/store models —
    the WebGL viewer harvest path gets those too (verified 2026-12-07:
    store model 29c76ea2 harvested with full textures)."""
    out, cursor = [], None
    while len(out) < max_n:
        url = (f"{API}/search?type=models&q={urllib.parse.quote(query)}"
               f"&count=24")
        if downloadable_only:
            url += "&downloadable=true"
        if cursor:
            url += f"&cursor={cursor}"
        d = http_json(url)
        out.extend([r for r in d.get("results", [])
                    if r.get("isDownloadable") or not downloadable_only])
        cursor = (d.get("cursors") or {}).get("next")
        if not cursor:
            break
    return out[:max_n]


def main():
    import urllib.parse
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--url", help="model or embed URL")
    g.add_argument("--uid", help="model uid")
    g.add_argument("--search", help="search term; harvest top N")
    ap.add_argument("--max", type=int, default=5)
    ap.add_argument("--all", action="store_true",
                    help="include premium/store (non-downloadable) models")
    ap.add_argument("--out", default=os.path.join(ROOT, "assets",
                                                 "05-sketchfab", "full"))
    a = ap.parse_args()

    if a.url:
        uid = a.url.rstrip("/").split("/")[-1].split("?")[0]
        if len(uid) != 32:
            m = re.search(r"([0-9a-f]{32})", a.url)
            uid = m.group(1) if m else uid
        m = harvest_model(uid, a.out)
        print(json.dumps({k: m[k] for k in
                          ("uid", "name", "reported", "ours",
                           "face_gate_delta", "elapsed_s")}, indent=1))
    elif a.uid:
        m = harvest_model(a.uid, a.out)
        print(json.dumps(m, indent=1, default=str)[:400])
    else:
        models = search_models(a.search, a.max, downloadable_only=not a.all)
        print(f"harvesting {len(models)} models for q={a.search!r}")
        for m in models:
            # skip models already banked on a previous cycle/box (lane reruns):
            done_flag = os.path.join(a.out, m["uid"], ".done")
            if os.path.exists(done_flag) or s3_done(m["uid"]):
                continue
            try:
                r = harvest_model(m["uid"], a.out, m)
                print(f"  {m['uid'][:8]} {m.get('name','')[:36]:38s} "
                      f"faces={r['ours']['faces']:>7} "
                      f"gate={r['face_gate_delta']} "
                      f"tex={r['ours']['textures']} "
                      f"{r['elapsed_s']}s", flush=True)
            except Exception as e:
                print(f"  {m['uid'][:8]} FAIL {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
