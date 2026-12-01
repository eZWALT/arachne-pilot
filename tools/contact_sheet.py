#!/usr/bin/env python3
"""PIL contact sheets — no matplotlib, so layout is deterministic.

Two outputs:
  1. per-source sheet: one rendered mesh from every source directory
  2. A/B sheet: our reconstruction beside Sketchfab's own thumbnail

  python tools/contact_sheet.py --out /tmp/sources.png
"""
from __future__ import annotations

import argparse, glob, json, os, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_sources import (ASSETS, ARCH_EXT, extract_from, load, normalize,
                            raster, walk)

FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONTB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def font(sz, bold=False):
    try:
        return ImageFont.truetype(FONTB if bold else FONT, sz)
    except Exception:
        return ImageFont.load_default()


def fit(img: Image.Image, box: int) -> Image.Image:
    """Letterbox into a box x box tile on white."""
    t = Image.new("RGB", (box, box), "white")
    w, h = img.size
    s = min(box / w, box / h)
    r = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
    t.paste(r, ((box - r.size[0]) // 2, (box - r.size[1]) // 2))
    return t


def sheet(tiles, cols, out, title, tile=300, cap=54):
    rows = (len(tiles) + cols - 1) // cols
    pad, top = 18, 62
    W = cols * (tile + pad) + pad
    H = top + rows * (tile + cap + pad) + pad
    canvas = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(canvas)
    d.text((pad, 20), title, font=font(21, True), fill="#12212e")
    for i, (img, head, sub) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (tile + pad)
        y = top + r * (tile + cap + pad)
        canvas.paste(fit(img, tile), (x, y))
        d.rectangle([x, y, x + tile - 1, y + tile - 1], outline="#dde3e9")
        d.text((x + 2, y + tile + 5), head, font=font(13, True), fill="#12212e")
        if sub:
            d.text((x + 2, y + tile + 23), sub, font=font(11), fill="#5b6b7a")
    canvas.save(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/sources.png")
    ap.add_argument("--size", type=int, default=300)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--min-faces", type=int, default=1)
    a = ap.parse_args()
    cache = os.path.join(tempfile.gettempdir(), "render_cache")

    dirs = sorted(x for x in os.listdir(ASSETS)
                  if os.path.isdir(os.path.join(ASSETS, x)))
    tiles, meta = [], []
    for d in dirs:
        dp = os.path.join(ASSETS, d)
        cand = walk(dp)
        if not cand:
            for arch in glob.glob(os.path.join(dp, "**", "*"), recursive=True):
                if arch.lower().endswith(ARCH_EXT):
                    cand += extract_from(arch, os.path.join(cache, d))
        cand = [c for c in cand if os.path.getsize(c) > 2000]
        cand.sort(key=lambda p: -os.path.getsize(p))
        got = False
        note = ""
        for p in cand[:6]:
            g = load(p)
            if g is None:
                note = note or "unloadable"
                continue
            V, F = g
            if len(F) < a.min_faces:
                continue
            # a single point (or a zero-size bbox) means the file decoded to
            # placeholder geometry, not a real mesh
            span = float(np.max(V.max(0) - V.min(0)))
            if not np.isfinite(span) or span < 1e-9:
                note = "decoded to a single point"
                continue
            tiles.append((Image.fromarray(raster(normalize(V), F, a.size)),
                          d, f"{len(F):,} tris · {os.path.basename(p)[:26]}"))
            meta.append({"src": d, "file": os.path.basename(p),
                         "faces": int(len(F)), "verts": int(len(V))})
            print(f"  {d:22} {os.path.basename(p)[:30]:30} {len(F):>9,} tris",
                  flush=True)
            got = True
            break
        if not got:
            tiles.append((Image.new("RGB", (a.size, a.size), "#f4f6f8"),
                          d, note or "no loadable mesh"))
            print(f"  {d:22} -- {note or 'none'} --", flush=True)

    out = sheet(tiles, a.cols, a.out,
                f"ARACHNE-HACK — one rendered mesh per source "
                f"({len(tiles)} sources, orthographic z-buffer)")
    print("\nwrote", out)
    json.dump(meta, open(out.replace(".png", ".json"), "w"), indent=1)


if __name__ == "__main__":
    main()
