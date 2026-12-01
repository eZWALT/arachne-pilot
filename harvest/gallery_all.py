#!/usr/bin/env python3
"""Per-source sample gallery: N real renders from every banked source.

Decode ladder per file (first that works wins):
  1. direct trimesh (obj/stl/ply/glb/gltf)
  2. DracoPy / gltf-transform copy for Draco + meshopt GLBs
  3. headless Blender for .blend / .fbx / .dae
  4. assimp for ASCII fbx / .3ds / .lwo
Non-standalone containers (.duf / .dsf / .cr2 / .mdl / .pp2) are labelled and
rendered from their sibling OBJ when one exists in the same source tree.

Usage:
  python tools/gallery_all.py --per-source 4 --out renders/sources_all.png
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIB = os.path.join(ROOT, "lib")
sys.path.insert(0, LIB)

from render_sources import load, normalize  # noqa: E402
from viewport import render  # noqa: E402
import validate_all as va  # noqa: E402

FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"

MESH_EXT = (".obj", ".stl", ".ply", ".glb", ".gltf", ".fbx", ".blend",
            ".dae", ".3ds", ".lwo")
# containers we can decode natively vs. ones we can only label
DSF_EXT = (".dsf",)
MDL_EXT = (".mdl",)
NONSTD_EXT = (".duf", ".cr2", ".pp2", ".pz2", ".hr2") + DSF_EXT + MDL_EXT
IMG_EXT = (".png", ".jpg", ".jpeg")
SKIP_DIRS = ("__MACOSX", "/raw/", "/volume", "/unpacked/", "/clean/",
             "/exact/", "/meshes/", "/textures/", "/Textures/")


def fnt(sz, bold=False):
    try:
        return ImageFont.truetype(FB if bold else FR, sz)
    except Exception:
        return ImageFont.load_default()


def direct_or_decode(path, cache):
    """Return (V, F, how) using the full decoder ladder."""
    g = load(path, tri_cap=10 ** 9)          # no truncation: we decimate below
    if g and len(g[1]) > 0:
        return g[0], g[1], "direct"
    low = path.lower()

    if low.endswith(DSF_EXT):
        try:
            from dsf_obj import load_dsf
            g = load_dsf(path)
            if g:
                V = np.vstack([b[1] for b in g])
                off = 0
                Fs = []
                for _, Vb, Fb in g:
                    Fs.append(Fb + off)
                    off += len(Vb)
                return V, np.vstack(Fs), "dsf"
        except Exception:
            pass

    if low.endswith(MDL_EXT):
        try:
            from mdl_obj import load_mdl
            V, F = load_mdl(path)
            if len(F):
                return V, F, "source-mdl"
        except Exception:
            pass

    def from_cache(q, how):
        if not q or q == "TOOBIG" or not os.path.exists(q):
            return None
        g = va.read_obj(q)
        if g and len(g[1]):
            return g[0], g[1], how
        return None

    if low.endswith((".glb", ".gltf")):
        r = from_cache(va.meshopt_decode(path, cache), "meshopt")
        if r:
            return r
    if low.endswith((".blend", ".fbx", ".dae")):
        r = from_cache(va.via_blender(path, cache), "blender")
        if r:
            return r
    r = from_cache(va.via_assimp(path, cache), "assimp")
    if r:
        return r
    return None, None, "fail"


def decimate(V, F, cap=120_000):
    if len(F) <= cap:
        return V, F
    try:
        import fast_simplification
        red = max(0.0, min(0.999, 1.0 - cap / len(F)))
        Vs, Fs = fast_simplification.simplify(V.astype(np.float32),
                                              F.astype(np.int32),
                                              target_reduction=red)
        if len(Fs) and len(Vs):
            return np.asarray(Vs, np.float64), np.asarray(Fs, np.int64)
    except Exception:
        pass
    idx = np.random.default_rng(0).choice(len(F), cap, replace=False)
    return V, F[idx]


def collect(root):
    """source -> [(path, ext)] for real mesh files, de-duplicated."""
    by = defaultdict(list)
    for dirpath, dirnames, filenames in os.walk(root):
        if any(s.strip("/") in dirpath for s in SKIP_DIRS):
            pass
        src = next((p for p in os.path.relpath(dirpath, root).split(os.sep)
                    if p[:2].isdigit()), None)
        if not src:
            continue
        for f in filenames:
            low = f.lower()
            ext = os.path.splitext(low)[1]
            if ext in MESH_EXT or ext in NONSTD_EXT:
                by[src].append((os.path.join(dirpath, f), ext))
    return by


def pick(items, n):
    """Choose the most representative files for a source.

    Biggest-first, because in every one of these archives the hero asset is
    the heavy file and the small ones are props/textures with stray meshes.
    One extra pick is taken from mid-distribution so a source with several
    genuinely different assets shows variety instead of three LODs.
    """
    meshes = [p for p, e in items if e in MESH_EXT]
    native = [p for p, e in items if e in (DSF_EXT + MDL_EXT)]
    nonstd = [p for p, e in items if e in NONSTD_EXT]
    pool = meshes or native or nonstd
    if not pool:
        return []
    pool = sorted(set(pool), key=lambda p: -os.path.getsize(p))
    if len(pool) <= n:
        return pool
    top = pool[:max(1, n - 1)]
    mid = pool[len(pool) // 2]
    out = top + ([mid] if mid not in top else [])
    return out[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(ROOT, "assets"))
    ap.add_argument("--out", default=os.path.join(ROOT, "renders/sources_all.png"))
    ap.add_argument("--per-source", type=int, default=4)
    ap.add_argument("--size", type=int, default=230)
    ap.add_argument("--cols", type=int, default=8)
    a = ap.parse_args()

    cache = os.path.join(tempfile.gettempdir(), "render_cache")
    os.makedirs(cache, exist_ok=True)

    by = collect(a.root)
    tiles, report = [], []
    for src in sorted(by):
        picks = pick(by[src], a.per_source)
        got = 0
        for p in picks:
            V, F, how = direct_or_decode(p, cache)
            if V is None or not len(F):
                report.append({"source": src, "file": p, "how": "fail"})
                continue
            V, F = decimate(V, F)
            Vn = normalize(V)
            # native formats: pass the original file so real materials render
            native = p.lower().endswith((".glb", ".gltf", ".fbx", ".blend",
                                          ".obj", ".dae"))
            im = Image.fromarray(render(Vn, F, a.size - 8, yaw=22,
                                        pitch=-13, path=p if native else None))
            name = os.path.basename(p)
            tiles.append((im, src, name[:34], how))
            report.append({"source": src, "file": p, "how": how,
                           "faces_rendered": int(len(F))})
            got += 1
        print(f"{src:22s} {got}/{len(picks)} rendered", flush=True)

    S, pad, top, cap = a.size, 8, 96, 34
    cols = a.cols
    nrows = (len(tiles) + cols - 1) // cols
    W = cols * (S + pad) + pad
    H = top + nrows * (S + cap + pad) + pad
    cv = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(cv)
    srcs = sorted({t[1] for t in tiles})
    d.text((pad, 12), f"ARACHNE-HACK — {len(tiles)} renders across "
                      f"{len(srcs)} sources", font=fnt(24, True), fill="#12212e")
    d.text((pad, 46), "one tile per sampled file · decoded via trimesh / "
                      "Blender / assimp / gltf-transform, then decimated to 120k tris",
           font=fnt(13), fill="#6b7a88")
    d.text((pad, 66), "colour bar = source · grey label = decoder used",
           font=fnt(13), fill="#6b7a88")

    palette = ["#2f6db5", "#2f9e64", "#c9761f", "#8e44ad", "#c0392b",
               "#16a085", "#d35400", "#2c3e50"]
    src_col = {s: palette[i % len(palette)] for i, s in enumerate(srcs)}

    for i, (im, src, name, how) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (S + pad)
        y = top + r * (S + cap + pad)
        cv.paste(im, (x, y))
        d.rectangle([x, y, x + S - 1, y + S - 1], outline="#dde3e9")
        d.rectangle([x, y, x + 4, y + S - 1], fill=src_col[src])
        d.text((x + 8, y + S + 3), src[:20], font=fnt(10, True),
               fill=src_col[src])
        d.text((x + 8, y + S + 15), f"{name[:26]} · {how}", font=fnt(9),
               fill="#8a97a3")

    cv.save(a.out)
    print(f"\nwrote {a.out} ({W}x{H}) · {len(tiles)} tiles · {len(srcs)} sources")
    import json
    json.dump(report, open(os.path.join(ROOT, "renders/sources_all.json"), "w"),
              indent=1)


if __name__ == "__main__":
    main()
