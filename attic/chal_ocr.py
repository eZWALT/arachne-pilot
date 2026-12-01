#!/usr/bin/env python3
"""MTCaptcha challenge reader (Tesseract 5 based).

The widget auto-solves once the typed length reaches
`challenge.textChlg.textlen`, so the caller supplies the exact length.

Preprocessing: the challenge is a 350x100 GIF/PIL image with a busy
background and one colour of text. We generate many ink renderings (colour
distance to the frame colour, per-channel, saturation, luminance), normalize,
upscale, and run Tesseract with a strict alnum whitelist and single-word PSM.
Answers are then reconciled by vote under the known length.

Usage: chal_ocr.py IMG OUTDIR [LEN]
"""
import os
import re
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageFilter
import tesserocr


def frame_bg(rgb):
    h, w, _ = rgb.shape
    frame = np.concatenate([
        rgb[:2].reshape(-1, 3), rgb[-2:].reshape(-1, 3),
        rgb[:, :2].reshape(-1, 3), rgb[:, -2:].reshape(-1, 3)])
    c = Counter(map(tuple, frame.astype(np.uint8)))
    return np.array(c.most_common(1)[0][0], float)


def variants(im):
    rgb = np.array(im.convert("RGB")).astype(float)
    bg = frame_bg(rgb)
    out = {"dist": np.sqrt(((rgb - bg) ** 2).sum(2))}
    for i, nm in enumerate("RGB"):
        ch = rgb[:, :, i]
        out["ch" + nm] = ch
    mx, mn = rgb.max(2), rgb.min(2)
    out["sat"] = mx - mn
    out["lum"] = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    return out


def norm(a):
    lo, hi = np.percentile(a, 2), np.percentile(a, 98)
    if hi - lo < 1e-6:
        return None
    return np.clip((a - lo) / (hi - lo) * 255, 0, 255).astype("uint8")


def ink_box(arr, thr=110):
    m = arr < thr
    if m.sum() < 30:
        m = arr > 255 - thr
    ys, xs = np.where(m)
    if len(xs) < 30:
        return None
    return max(xs.min() - 3, 0), max(ys.min() - 3, 0), \
        min(xs.max() + 4, arr.shape[1]), min(ys.max() + 4, arr.shape[0])


OCR_VARS = {"tessedit_char_whitelist":
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            "0123456789",
            "classify_bln_numeric_mode": "0"}


def make_api():
    return tesserocr.PyTessBaseAPI(path="/tmp/tessdata", lang="eng",
                                   oem=tesserocr.OEM.LSTM_ONLY,
                                   psm=tesserocr.PSM.SINGLE_WORD)


def ocr(api, arr):
    try:
        api.SetImage(Image.fromarray(arr))
        txt = api.GetUTF8Text() or ""
    except Exception:
        return "", 0.0
    txt = re.sub(r"[^A-Za-z0-9]", "", txt).strip()
    return txt, (1.0 if txt else 0.0)


def main():
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else "/tmp/chal_out"
    want = None
    if len(sys.argv) > 3:
        try:
            want = int(sys.argv[3])
        except ValueError:
            want = None
    os.makedirs(outdir, exist_ok=True)
    im = Image.open(src)

    api = make_api()
    for k, v in OCR_VARS.items():
        api.SetVariable(k, v)

    results = []
    for name, arr in variants(im).items():
        n = norm(arr)
        if n is None:
            continue
        for pol, a in (("pos", n), ("neg", 255 - n)):
            for blur in (0, 1):
                b = Image.fromarray(a)
                if blur:
                    b = b.filter(ImageFilter.MedianFilter(3))
                box = ink_box(np.array(b))
                if not box:
                    continue
                c = b.crop(box)
                for scale in (3, 5, 7):
                    g = c.resize((c.width * scale, c.height * scale),
                                 Image.LANCZOS)
                    txt, conf = ocr(api, np.array(g))
                    if txt:
                        results.append((conf, txt, f"{name}_{pol}_{blur}_{scale}"))

    if not results:
        print("NO RESULT")
        return 1
    for conf, txt, tag in sorted(results, key=lambda r: -len(r[1]))[:15]:
        print(f"  {txt:14s} {tag}")
    if want:
        pool = [r for r in results if len(r[1]) == want]
        if not pool:
            pool = [r for r in results if len(r[1]) >= want]
        votes = Counter(r[1] for r in pool)
        if not votes:
            votes = Counter(r[1][:want] for r in pool)
        best = votes.most_common(1)[0][0]
        print("votes:", dict(votes.most_common(6)))
        print(f"\nANSWER: {best} (len {want})")
    else:
        lens = Counter(len(r[1]) for r in results)
        w2 = lens.most_common(1)[0][0]
        pool = [r for r in results if len(r[1]) == w2]
        votes = Counter(r[1] for r in pool)
        best = votes.most_common(1)[0][0]
        print(f"len votes: {dict(lens)}")
        print(f"\nANSWER: {best}")
    with open(os.path.join(outdir, "answer.txt"), "w") as f:
        f.write(best)
    return 0


if __name__ == "__main__":
    sys.exit(main())
