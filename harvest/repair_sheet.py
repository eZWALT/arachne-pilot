#!/usr/bin/env python3
"""Before/after contact sheet: raw WebGL capture vs welded+repaired mesh.

  python tools/repair_sheet.py --raw assets/05-sketchfab --clean /tmp/clean_sf
"""
from __future__ import annotations

import argparse, glob, json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_sources import load, normalize, raster
from is_real import islands

FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"


def fnt(s, b=False):
    try:
        return ImageFont.truetype(FB if b else FR, s)
    except Exception:
        return ImageFont.load_default()


def stat(p):
    try:
        V, F = load(p)
        if V is None:
            return None
        c = islands(V, F)
        return {"faces": len(F), "islands": c,
                "fpi": len(F) / max(c, 1), "img":
                Image.fromarray(raster(normalize(V), F, 300))}
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="assets/05-sketchfab")
    ap.add_argument("--clean", default="/tmp/clean_sf")
    ap.add_argument("--out", default="/tmp/repair.png")
    ap.add_argument("--n", type=int, default=8)
    a = ap.parse_args()

    picks = ["baaad0f6_bridge", "528a0cb9_statue", "c3634025_house",
             "9aea3b51_chair", "a2eb9626_helmet", "c475323d_ship",
             "857dc72b_table", "294e7965_drone", "3dbfe227_bottle",
             "6bc6e70b_drone"]
    rows = []
    for stem in picks:
        raw = (glob.glob(os.path.join(a.raw, "**", stem + ".obj"),
                          recursive=True) + [None])[0]
        cln = os.path.join(a.clean, stem + ".obj")
        if not raw or not os.path.exists(cln):
            continue
        r, c = stat(raw), stat(cln)
        if not r or not c:
            continue
        rows.append((stem, r, c))
        if len(rows) >= a.n:
            break

    S, pad, top, cap = 300, 14, 74, 40
    W = 2 * S + 3 * pad + 150
    H = top + len(rows) * (S + cap + pad) + pad
    cv = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(cv)
    d.text((pad, 16), "Sketchfab capture: raw WebGL replay  →  welded + repaired",
           font=fnt(20, True), fill="#12212e")
    d.text((pad, 44), "left = as captured (triangle soup) · right = after "
                      "weld/dedupe/debris removal · numbers = connected islands",
           font=fnt(12), fill="#6b7a88")

    for i, (stem, r, c) in enumerate(rows):
        y = top + i * (S + cap + pad)
        for j, (st, lab, col) in enumerate([(r, "raw", "#c0392b"),
                                            (c, "repaired", "#1f7a4d")]):
            x = pad + j * (S + pad)
            cv.paste(st["img"], (x, y))
            d.rectangle([x, y, x + S - 1, y + S - 1], outline="#dde3e9")
            d.text((x + 2, y + S + 6),
                   f"{lab}: {st['faces']:,} f · {st['islands']:,} islands · "
                   f"{st['fpi']:.1f} f/island", font=fnt(11), fill=col)
        d.text((2 * S + 3 * pad - 10, y + S // 2), stem.split("_")[1],
               font=fnt(12, True), fill="#12212e")

    cv.save(a.out)
    print("wrote", a.out, cv.size)
    json.dump([{"stem": s, "raw": {k: v for k, v in r.items() if k != "img"},
                "clean": {k: v for k, v in c.items() if k != "img"}}
               for s, r, c in rows], open(a.out.replace(".png", ".json"), "w"),
              indent=1)


if __name__ == "__main__":
    main()
