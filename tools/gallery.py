#!/usr/bin/env python3
"""Full gallery: N example renders per source, from the validation pass.

Reads /tmp/validate.json (from tools/validate_all.py) to pick representative
files, renders each, and lays out per-source rows. Sources with failures get
their worst example included so problems are visible, not hidden.

  python tools/gallery.py --out renders/gallery.png --per-source 4
"""
from __future__ import annotations

import argparse, json, os, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from render_sources import load, normalize, raster
from is_real import weld

FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"


def fnt(s, b=False):
    try:
        return ImageFont.truetype(FB if b else FR, s)
    except Exception:
        return ImageFont.load_default()


WELD_TOL = {"11-hyper3d": 3e-3, "12-tripo": 3e-3}


def render_file(path, src, size):
    """Render, welding with the per-source tolerance so the image matches the
    verdict."""
    g = load(path)
    if g is None:
        return None, None
    V, F = g
    try:
        Vw, Fw, _ = weld(F, V, WELD_TOL.get(src, 1e-5))
        if len(Fw):
            V, F = Vw, Fw
    except Exception:
        pass
    return Image.fromarray(raster(normalize(V), F, size)), (len(F), len(V))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--val", default="/tmp/validate.json")
    ap.add_argument("--out", default="renders/gallery.png")
    ap.add_argument("--per-source", type=int, default=4)
    ap.add_argument("--size", type=int, default=250)
    ap.add_argument("--cols", type=int, default=8)
    a = ap.parse_args()

    rows = json.load(open(a.val))
    by_src = {}
    for r in rows:
        src = next((p for p in r["file"].split(os.sep) if p[:1].isdigit()), "?")
        by_src.setdefault(src, []).append(r)

    # order: worst verdict first within each source so problems are visible
    order = {"shredded": 0, "unreadable": 1, "point-cloudequal": 2,
             "fragmented": 3, "real": 4, "nonstandalone": 5}
    tiles = []
    for src in sorted(by_src):
        items = sorted(by_src[src], key=lambda r: order.get(r["verdict"], 9))
        picked = 0
        for r in items:
            if picked >= a.per_source:
                break
            im, st = render_file(r["file"], src, a.size)
            if im is None:
                continue
            col = {"real": "#2f9e64", "fragmented": "#c9761f",
                   "shredded": "#c0392b", "unreadable": "#7f8c8d",
                   "point-cloudequal": "#c0392b",
                   "nonstandalone": "#5b6b7a"}.get(r["verdict"], "#999")
            faces = r.get("faces", st[0] if st else 0) or 0
            sub = (f"{r['verdict']} · {faces:,}f" if faces else r["verdict"])
            tiles.append((im, src, sub, col))
            picked += 1

    S, pad, top, cap = a.size, 12, 92, 40
    cols = a.cols
    rows_n = (len(tiles) + cols - 1) // cols
    W = cols * (S + pad) + pad
    H = top + rows_n * (S + cap + pad) + pad
    cv = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(cv)
    from collections import Counter
    cnt = Counter(t[2].split(" ·")[0] for t in tiles)
    d.text((pad, 14), "ARACHNE-HACK gallery — multiple meshes per source, "
           "problems first", font=fnt(22, True), fill="#12212e")
    d.text((pad, 48), "sorted worst-first within each source · "
           + " · ".join(f"{k} {v}" for k, v in cnt.most_common()),
           font=fnt(13), fill="#6b7a88")

    # column headers per source block
    for i, (im, src, sub, col) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (S + pad)
        y = top + r * (S + cap + pad)
        cv.paste(im, (x, y))
        d.rectangle([x, y, x + S - 1, y + S - 1], outline="#dde3e9")
        d.rectangle([x, y, x + 5, y + S - 1], fill=col)
        d.text((x + 10, y + S + 4), src, font=fnt(12, True), fill="#12212e")
        d.text((x + 10, y + S + 20), sub, font=fnt(10), fill=col)

    cv.save(a.out)
    print(f"wrote {a.out} ({W}x{H}) · {len(tiles)} tiles")


if __name__ == "__main__":
    main()
