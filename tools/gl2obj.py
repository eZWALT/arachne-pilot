#!/usr/bin/env python3
"""Reconstruct an OBJ from WebGL bufferData captures (see harvest_gl.py).

How it works
------------
The viewer uploads, per submesh:
    ARRAY_BUFFER (target 34962)   -> interleaved vertex attributes, usually
                                      POSITION f32x3 [+ NORMAL f32x3] [+ UV f32x2]
    ELEMENT_ARRAY_BUFFER (34963)  -> index buffer, u16 (or u32 if > 65535 verts)

We do not know the exact stride, so we infer it:
  * try the candidate strides (12, 24, 32, 36, 40, 44, 48) and keep the one whose
    float triples look like plausible geometry (finite, bounded, non-degenerate).
  * index buffers: decide u16 vs u32 by whether max index fits the vertex count.

Then emit one OBJ with sequential vertex offsets per submesh.

Usage:
    python3 gl2obj.py --dir /tmp/sfcap2 --out mesh.obj
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

ARRAY = 34962
ELEMENT = 34963
STRIDES = (12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56, 64)


def floats(raw: bytes) -> list[float]:
    n = len(raw) // 4
    return list(struct.unpack("<%df" % n, raw[: n * 4]))


def score_positions(vals: list[float], stride_floats: int) -> float:
    """Higher is better:bias toward bounded, finite, varied coordinates."""
    if len(vals) < stride_floats:
        return -1e9
    xs, ys, zs = [], [], []
    for i in range(0, len(vals) - stride_floats + 1, stride_floats):
        x, y, z = vals[i], vals[i + 1], vals[i + 2]
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            return -1e9
        if max(abs(x), abs(y), abs(z)) > 1e6:
            return -1e9
        xs.append(x); ys.append(y); zs.append(z)
    if len(xs) < 3:
        return -1e9
    spread = (max(xs) - min(xs)) + (max(ys) - min(ys)) + (max(zs) - min(zs))
    if spread <= 1e-6:
        return -1e9
    # penalise positions that are nearly all identical (degenerate upload)
    uniq = len({(round(a, 4), round(b, 4), round(c, 4)) for a, b, c in zip(xs, ys, zs)})
    return spread * (uniq / len(xs))


def best_stride(raw: bytes) -> tuple[int, float]:
    vals = floats(raw)
    if not vals:
        return 0, -1e9
    best, best_score = 0, -1e9
    for st in STRIDES:
        sf = st // 4
        if len(vals) < sf * 3:
            continue
        s = score_positions(vals, sf)
        if s > best_score:
            best, best_score = st, s
    return best, best_score


def indices(raw: bytes, nverts: int) -> list[int]:
    """Decide u16 vs u32 by fit."""
    if nverts <= 0:
        return []
    as16 = list(struct.unpack("<%dH" % (len(raw) // 2), raw[: (len(raw) // 2) * 2]))
    if as16 and max(as16) < nverts:
        # a real index buffer normally touches most of the range
        if max(as16) > nverts * 0.5 or len(as16) < 3:
            return as16
    as32 = list(struct.unpack("<%dI" % (len(raw) // 4), raw[: (len(raw) // 4) * 4]))
    if as32 and max(as32) < nverts:
        return as32
    return as16 if as16 else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    man = json.load(open(os.path.join(a.dir, "manifest.json")))
    bufs = {b["idx"]: b for b in man["buffers"]}

    arrays = [b for b in man["buffers"] if b["target"] == ARRAY and b["bytes"] >= 36]
    elems = [b for b in man["buffers"] if b["target"] == ELEMENT and b["bytes"] >= 6]

    # sort so biggest vertex buffers pair with biggest index buffers
    arrays.sort(key=lambda b: -b["bytes"])
    elems.sort(key=lambda b: -b["bytes"])

    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    used = 0

    for i, ab in enumerate(arrays):
        raw = open(os.path.join(a.dir, ab["path"]), "rb").read()
        stride, sc = best_stride(raw)
        if stride == 0 or sc <= 0:
            continue
        # a stride > 12 means interleaved; positions are the first 3 floats
        vals = floats(raw)
        sf = stride // 4
        pos = [(vals[j], vals[j + 1], vals[j + 2]) for j in range(0, len(vals) - sf + 1, sf)]
        if len(pos) < 3:
            continue

        eb = elems[i] if i < len(elems) else None
        idx: list[int] = []
        if eb:
            iraw = open(os.path.join(a.dir, eb["path"]), "rb").read()
            idx = indices(iraw, len(pos))
        if len(idx) < 3:
            # no usable index buffer -> triangle soup
            idx = list(range(len(pos)))

        base = len(verts)
        verts.extend(pos)
        for t in range(0, len(idx) - 2, 3):
            a0, b0, c0 = idx[t], idx[t + 1], idx[t + 2]
            if a0 == b0 or b0 == c0 or a0 == c0:
                continue
            faces.append((base + a0 + 1, base + b0 + 1, base + c0 + 1))
        used += 1

    with open(a.out, "w") as f:
        f.write("# reconstructed from WebGL bufferData harvest\n")
        f.write(f"# source: {man.get('url','?')}\n")
        for v in verts:
            f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
        for fc in faces:
            f.write(f"f {fc[0]} {fc[1]} {fc[2]}\n")

    print(json.dumps({
        "submeshes": used, "vertices": len(verts), "faces": len(faces), "out": a.out,
    }, indent=1))
    return 0 if faces else 1


if __name__ == "__main__":
    sys.exit(main())
