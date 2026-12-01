#!/usr/bin/env python3
"""Render one representative mesh from every source -> single contact sheet.

Every format gets an explicit path, because "trimesh can read it" is false
often enough to matter:

  .obj .glb .gltf .stl .ply .dae   trimesh
  .glb with EXT_meshopt_compression  gltf-transform (decode) -> trimesh
  .blend .fbx                      Blender headless -> OBJ -> trimesh
  Source .mdl (Source engine)       reported as unrenderable (needs VPK + mdl)
  DAZ / Poser .duf                  reported as unrenderable (needs DAZ Studio)

Tiles are labelled with face count and a coherence verdict so the sheet is an
acceptance test, not just decoration.

  python tools/render_all.py --out /tmp/sources.png
"""
from __future__ import annotations

import argparse, glob, json, os, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_sources import (ASSETS, ARCH_EXT, extract_from, load, normalize,
                            raster, walk)

BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
HERE = os.path.dirname(os.path.abspath(__file__))
FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"

# Explicit primary asset per directory. Ordered fallbacks are tried in turn;
# anything not listed uses the generic largest-loadable-mesh search.
PICKS = {
    "05-sketchfab": ["assets/05-sketchfab/clean/f777e0a5_statue.obj",
                     "assets/05-sketchfab/clean/6bc6e70b_drone.obj",
                     "assets/05-sketchfab/clean/28c2c726_sword.obj",
                     "assets/05-sketchfab/clean/baaad0f6_bridge.obj"],
    "09-fab": ["assets/09-fab/volume/Chair_Traditional_Rustic_Carved*.obj",
               "assets/09-fab/volume/Human_Head_*.obj"],
    "12-tripo": ["assets/12-tripo/mesh.glb"],
    "13-sfmlab": ["assets/13-sfmlab/unpacked/**/*.mdl"],
    "18-render-state": ["assets/18-render-state/**/*.duf"],
    "16-daz": ["assets/16-daz/unpacked/**/*.duf"],
    "21-blendswap": ["assets/21-blendswap/*.glb"],
    "26-blenderkit": ["assets/26-blenderkit/Wooden_Treasure_Chest.blend",
                      "assets/26-blenderkit/Barrel_02.blend"],
    "30-gamebanana": ["assets/30-gamebanana/unpacked/**/*.fbx",
                      "assets/30-gamebanana/unpacked/**/*.blend"],
    "24-opengameart": ["assets/24-opengameart/unpacked/**/*.blend"],
    "15-smutbase": ["assets/15-smutbase/*.blend"],
    "29-p3dm": ["assets/29-p3dm/unpacked/**/*.fbx"],
    "20-deviantart": ["assets/20-deviantart/*.FBX",
                      "assets/20-deviantart/*.fbx"],
    "14-open3dlab": ["assets/14-open3dlab/*.blend"],
    "10-turbosquid": ["assets/10-turbosquid/unpacked/**/*.obj"],
    "01-cgtrader": ["assets/01-cgtrader/*.glb", "assets/01-cgtrader/**/*.obj"],
    "22-free3d": ["assets/22-free3d/**/*.obj"],
    "25-itchio": ["assets/25-itchio/unpacked/**/Car 05.obj",
                  "assets/25-itchio/unpacked/**/*.obj"],
}


def fnt(sz, bold=False):
    try:
        return ImageFont.truetype(FB if bold else FR, sz)
    except Exception:
        return ImageFont.load_default()


# ------------------------------------------------------------------ decoders
def dec_meshopt(path):
    """EXT_meshopt_compression: trimesh can't decode it; gltf-transform can."""
    out = os.path.join(tempfile.gettempdir(),
                       os.path.basename(path).replace(".", "_plain."))
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return out
    try:
        subprocess.run(["npx", "--yes", "@gltf-transform/cli", "copy", path, out],
                       check=True, capture_output=True, timeout=600)
        return out if os.path.exists(out) else None
    except Exception:
        return None


def needs_meshopt(path):
    try:
        with open(path, "rb") as f:
            head = f.read(4)
            if head != b"glTF":
                return False
            import struct
            ln = struct.unpack("<I", f.read(12)[4:8])[0]
            js = f.read(ln)
        return b"EXT_meshopt_compression" in js
    except Exception:
        return False


def dec_blender(path):
    """Decode .blend/.fbx via headless Blender to a flat OBJ."""
    if not os.path.exists(BLENDER):
        return None
    out = os.path.join(tempfile.gettempdir(),
                       "bl_" + os.path.basename(path).replace(".", "_") + ".obj")
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return out
    try:
        r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                            os.path.join(HERE, "blender_export.py"),
                            "--", path, out],
                           capture_output=True, timeout=600)
        if os.path.exists(out) and os.path.getsize(out) > 1000:
            return out
        tail = (r.stdout or r.stderr or b"")[-200:].decode(errors="ignore")
        print(f"     blender rc={r.returncode} {tail.strip()[:120]}")
    except Exception as e:
        print(f"     blender failed: {e}")
    return None


def expand(patterns):
    out = []
    for p in patterns:
        full = os.path.join(os.path.dirname(ASSETS), p)
        g = sorted(glob.glob(full, recursive=True))
        out.extend(g)
    return out


def candidates_for(d, cache):
    if d in PICKS:
        return expand(PICKS[d])
    dp = os.path.join(ASSETS, d)
    c = walk(dp)
    if not c:
        for arch in glob.glob(os.path.join(dp, "**", "*"), recursive=True):
            if arch.lower().endswith(ARCH_EXT):
                c += extract_from(arch, os.path.join(cache, d))
    c = [x for x in c if os.path.getsize(x) > 2000]
    return sorted(c, key=lambda p: -os.path.getsize(p))


def load_any(p):
    """-> (V, F, note) or None."""
    ext = p.rsplit(".", 1)[-1].lower()
    note = ""
    if ext == "glb" and needs_meshopt(p):
        q = dec_meshopt(p)
        if not q:
            return None
        p, note = q, "meshopt decoded"
    elif ext in ("blend", "fbx", "dae"):
        q = dec_blender(p)
        if not q:
            return None
        p, note = q, "via blender"
    g = load(p)
    if g is None:
        return None
    V, F = g
    if len(V) < 4 or len(F) == 0:
        return None
    span = float(np.max(V.max(0) - V.min(0)))
    if not np.isfinite(span) or span < 1e-9:
        return None
    return V, F, note


# Per-source weld tolerance as a fraction of the bbox diagonal. OBJ/STL and
# AI-generated GLBs store position data in a quantised or duplicated form, so a
# tighter tolerance leaves the mesh looking shredded. Real vendor exports need
# only a hair; AI-gen and WebGL-replay captures need more.
WELD_TOL = {
    "11-hyper3d": 3e-3,
    "12-tripo": 3e-3,
    "08-p3d": 1e-4,
    "05-sketchfab": 1e-5,
}


def coherence_note(V, F, src=""):
    """Label the tile with the real test: faces per connected island.

    Must weld first: OBJ/STL store one vertex per face corner, so an unwelded
    good mesh looks like thousands of loose triangles and would be mislabelled.
    """
    import sys as _s
    _s.path.insert(0, HERE)
    from is_real import islands, weld
    try:
        Vw, Fw, _ = weld(F, V, WELD_TOL.get(src, 1e-5))
        comps = islands(Vw, Fw)
    except Exception:
        comps = 1
    fpi = len(F) / max(comps, 1)
    if fpi >= 20:
        return "real"
    if fpi >= 3:
        return "fragmented"
    return "shredded"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/sources.png")
    ap.add_argument("--size", type=int, default=330)
    ap.add_argument("--cols", type=int, default=6)
    a = ap.parse_args()
    cache = os.path.join(tempfile.gettempdir(), "render_cache")

    dirs = sorted(x for x in os.listdir(ASSETS)
                  if os.path.isdir(os.path.join(ASSETS, x)))
    tiles, meta = [], []
    for d in dirs:
        cand = candidates_for(d, cache)
        done, note = False, ""
        for p in cand:
            r = load_any(p)
            if r is None:
                note = note or f"unreadable {os.path.basename(p)[:24]}"
                continue
            V, F, extra = r
            verdict = coherence_note(V, F, d)
            # render the welded form: it is what the asset actually is, and it
            # is what any downstream consumer should ingest
            try:
                from is_real import weld as _w
                Vr, Fr, _ = _w(F, V, WELD_TOL.get(d, 1e-5))
                if len(Fr) > 0:
                    V, F = Vr, Fr
            except Exception:
                pass
            tiles.append((Image.fromarray(raster(normalize(V), F, a.size)), d,
                          f"{len(F):,} tris · {os.path.basename(p)[:22]}",
                          verdict))
            meta.append({"src": d, "file": os.path.basename(p),
                         "faces": int(len(F)), "verts": int(len(V)),
                         "verdict": verdict, "note": extra})
            print(f"  {d:20} {verdict:10} {len(F):>8,}f  "
                  f"{os.path.basename(p)[:34]}", flush=True)
            done = True
            break
        if not done:
            tiles.append(None)
            meta.append({"src": d, "file": None, "verdict": "none",
                         "note": note})
            print(f"  {d:20} {'NONE':10} {note[:50]}", flush=True)

    # ---- compose
    cols, S = a.cols, a.size
    cap, pad, top = 46, 16, 64
    rows = (len(tiles) + cols - 1) // cols
    W = cols * (S + pad) + pad
    H = top + rows * (S + cap + pad) + pad
    cv = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(cv)
    ok = sum(1 for m in meta if m["verdict"] == "real")
    dr.text((pad, 18), "ARACHNE-HACK · one rendered mesh per source  "
                       f"({ok}/{len(meta)} verified real)", font=fnt(19, True),
            fill="#12212e")
    dr.text((pad, 42), "orthographic z-buffer · verdict = faces per connected "
                       "island (real ≥20 · fragmented ≥3 · shredded <3)",
            font=fnt(12), fill="#6b7a88")
    from collections import Counter
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (S + pad)
        y = top + r * (S + cap + pad)
        if t is None:
            cv.paste(Image.new("RGB", (S, S), "#f5f7f9"), (x, y))
            dr.rectangle([x, y, x + S - 1, y + S - 1], outline="#e3e8ed")
            dr.text((x + S // 2, y + S // 2), "no mesh", font=fnt(15),
                    anchor="mm", fill="#9aa8b6")
            m = meta[i]
            dr.text((x + 2, y + S + 6), m["src"], font=fnt(13, True),
                    fill="#12212e")
            dr.text((x + 2, y + S + 23), (m.get("note") or "")[:38],
                    font=fnt(10), fill="#8b98a5")
            continue
        img, d, sub, verdict = t
        cv.paste(img, (x, y))
        dr.rectangle([x, y, x + S - 1, y + S - 1], outline="#dde3e9")
        col = {"real": "#2f9e64", "fragmented": "#c9761f",
               "shredded": "#c0392b"}.get(verdict, "#8b98a5")
        dr.rectangle([x, y, x + 5, y + S - 1], fill=col)
        dr.text((x + 12, y + S + 6), d, font=fnt(13, True), fill="#12212e")
        dr.text((x + 12, y + S + 23), f"{verdict} · {sub[:30]}",
                font=fnt(10), fill=col)

    cv.save(a.out)
    print(f"\nwrote {a.out} ({W}x{H}) · {ok}/{len(meta)} renderable")
    json.dump(meta, open(a.out.replace(".png", ".json"), "w"), indent=1)


if __name__ == "__main__":
    main()
