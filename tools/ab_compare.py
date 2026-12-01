#!/usr/bin/env python3
"""A/B sheet: our reconstruction beside Sketchfab's own thumbnail (PIL)."""
import json, os, sys, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_sources import load, normalize, raster

UA = {"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/131.0"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"


def fnt(sz, bold=False):
    try:
        return ImageFont.truetype(FB if bold else FR, sz)
    except Exception:
        return ImageFont.load_default()


def get_thumb(uid):
    p = f"/tmp/gt_{uid[:8]}.jpg"
    if os.path.exists(p) and os.path.getsize(p) > 5000:
        return p
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(
            f"https://sketchfab.com/i/models/{uid}", headers=UA), timeout=30))
        imgs = sorted((d.get("thumbnails") or {}).get("images") or [],
                      key=lambda x: -x["width"])
        if not imgs:
            return None
        with open(p, "wb") as f:
            f.write(urllib.request.urlopen(
                urllib.request.Request(imgs[0]["url"], headers=UA),
                timeout=60).read())
        return p
    except Exception:
        return None


def main():
    cases = json.load(open(sys.argv[1]))
    W = 1680
    col = W // 2 - 30
    rowh = 360
    H = 70 + len(cases) * (rowh + 34)
    cv = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(cv)
    d.text((22, 20), "Sketchfab — our reconstruction (left) vs the site's own "
                     "render (right)", font=fnt(20, True), fill="#12212e")

    for i, (uid, objp) in enumerate(cases):
        y = 70 + i * (rowh + 34)
        p = objp if os.path.isabs(objp) else os.path.join(ROOT, objp)
        try:
            meta = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://sketchfab.com/i/models/{uid}", headers=UA),
                timeout=30))
            nm, af = meta.get("name"), meta.get("faceCount")
        except Exception:
            nm, af = uid[:8], None

        g = load(p)
        if g:
            V, F = g
            Vn = normalize(V)
            # Two square views side-by-side (3/4 + rotated side) — NO horizontal stretching!
            s = min(rowh, (col - 6) // 2)
            im1 = Image.fromarray(raster(Vn, F, s, yaw=32, pitch=-18))
            im2 = Image.fromarray(raster(Vn, F, s, yaw=-58, pitch=-12))
            a = Image.new("RGB", (col, rowh), "#f6f6f6")
            xoff = (col - (2 * s + 6)) // 2
            yoff = (rowh - s) // 2
            a.paste(im1, (xoff, yoff))
            a.paste(im2, (xoff + s + 6, yoff))
            span = float(np.max(V.max(0) - V.min(0)))
            lab = f"ours · {len(F):,} tris · bbox span {span:.2f}"
        else:
            a = Image.new("RGB", (col, rowh), "#f4f6f8")
            lab = "ours · load failed"
        cv.paste(a, (20, y))
        d.rectangle([20, y, 20 + col, y + rowh], outline="#dde3e9")

        tp = get_thumb(uid)
        if tp:
            im = Image.open(tp).convert("RGB")
            s = min(col / im.width, rowh / im.height)
            im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
            cv.paste(im, (W - 20 - col + (col - im.width) // 2,
                          y + (rowh - im.height) // 2))
        d.rectangle([W - 20 - col, y, W - 20, y + rowh], outline="#dde3e9")
        d.text((22, y + rowh + 7), f"{nm}", font=fnt(14, True), fill="#12212e")
        d.text((22 + 330, y + rowh + 8),
               f"{lab}   |   api {af:,} faces" if af else lab,
               font=fnt(12), fill="#5b6b7a")

    cv.save("/tmp/ab.png")
    print("wrote /tmp/ab.png", cv.size)


if __name__ == "__main__":
    main()
