#!/usr/bin/env python3
"""Renderotica freebie contact sheet, built on the silhouette-fit renderer.

Shows every mesh we actually banked from the Renderotica free hunt, at two
angles, with the vertex/face counts printed so geometric reality is checkable
without trusting the picture.
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIB = os.path.join(ROOT, "lib")
sys.path.insert(0, LIB)

from coherence import read_obj          # noqa: E402
from viewport import render          # noqa: E402

FB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FR = "/System/Library/Fonts/Supplemental/Arial.ttf"

# (display label, path relative to assets/19-renderotica)
ITEMS = [
    ("Glitterati Jacket", "unpacked/clothing/Runtime/Geometries/Glitterati/V4WM/jacketwm.obj"),
    ("Glitterati Pants", "unpacked/clothing/Runtime/Geometries/Glitterati/V4WM/pantswm.obj"),
    ("Glitterati Suit", "unpacked/clothing/Runtime/Geometries/Glitterati/V4WM/suitwm.obj"),
    ("Morph: left breast", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/lBreast.obj"),
    ("Morph: right breast", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/rBreast.obj"),
    ("Morph: left buttock", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/lButtock.obj"),
    ("Morph: right buttock", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/rButtock.obj"),
    ("Morph: left groin", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/lGroin.obj"),
    ("Morph: right groin", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/rGroin.obj"),
    ("Morph: L shoulder fix", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/lShldrFix.obj"),
    ("Morph: R shoulder fix", "meshes/V4WM_update/Runtime/Geometries/DAZPeople/V4-WM/rShldrFix.obj"),
]


def fnt(sz, bold=False):
    try:
        return ImageFont.truetype(FB if bold else FR, sz)
    except Exception:
        return ImageFont.load_default()


def main():
    base = os.path.join(ROOT, "assets/19-renderotica")
    S, pad, head, cap = 300, 10, 132, 46
    cols = 4
    rows = (len(ITEMS) + cols - 1) // cols
    W = pad + cols * (2 * S + 8 + pad)
    H = head + rows * (S + cap + pad) + pad
    cv = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(cv)

    d.text((pad + 4, 12), "RENDEROTICA — banked freebie meshes",
           font=fnt(26, True), fill="#12212e")
    d.text((pad + 4, 48), "Renderotica free sample -> Renderotique storefront age gate "
                          "-> $0 cart; 1 SKU (PoserPlace Victoria-4 WM) is directly "
                          "downloadable anonymous", font=fnt(13), fill="#6b7a88")
    d.text((pad + 4, 68), "two views per mesh · camera fitted to the projected "
                          "silhouette (not the 3-D bbox) so T-pose garments fill the frame",
           font=fnt(13), fill="#6b7a88")
    d.text((pad + 4, 88), "counts are read straight off the OBJ — 26 verts / 48 faces "
                          "on a morph is correct: those are delta patches, not bodies",
           font=fnt(13), fill="#6b7a88")
    d.text((pad + 4, 108), "decoder: plain Wavefront OBJ (quads fan-triangulated)",
           font=fnt(13), fill="#2f6db5")

    for i, (label, rel) in enumerate(ITEMS):
        p = os.path.join(base, rel)
        r_, c_ = divmod(i, cols)
        x = pad + c_ * (2 * S + 8 + pad)
        y = head + r_ * (S + cap + pad)
        if not os.path.exists(p):
            d.text((x + 4, y + 8), f"missing\n{rel}", font=fnt(10), fill="#c0392b")
            continue
        V, F = read_obj(p)
        if V is None or not len(F):
            d.text((x + 4, y + 8), "empty", font=fnt(11), fill="#c0392b")
            continue
        big = len(F) > 300_000
        F = F[:300_000] if big else F
        cv.paste(Image.fromarray(render(V, F, S, yaw=22, pitch=-13)), (x, y))
        cv.paste(Image.fromarray(render(V, F, S, yaw=-64, pitch=-8)), (x + S + 8, y))
        d.rectangle([x, y, x + 2 * S + 7, y + S], outline="#dde3e9")
        d.text((x + 4, y + S + 3), label, font=fnt(12, True), fill="#2f6db5")
        d.text((x + 4, y + S + 20),
               f"{len(V):,} verts · {len(F):,} tris",
               font=fnt(10), fill="#7b8894")

    out = os.path.join(ROOT, "renders/renderotica_showcase.png")
    cv.save(out)
    print("wrote", out, cv.size)


if __name__ == "__main__":
    main()
