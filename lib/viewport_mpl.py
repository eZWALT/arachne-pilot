#!/usr/bin/env python3
"""Contact-sheet rendering via headless Blender (official renderer).

Priority order, all official libraries, zero hand-rolled graphics:
  1. Blender Cycles if the binary exists  -> high quality (this module)
  2. matplotlib mplot3d fallback          -> only if Blender is missing

The matplotlib fallback stays because CI / fresh machines may not have
Blender; quality is worse but it never hard-fails.

API (unchanged from the old silhouette/viewport contract):
    render(V, F, size=300, yaw=25.0, pitch=-14.0) -> HxWx3 uint8
    multi_view(V, F, views, size)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
SCRIPT = os.path.join(ROOT, "scripts", "blender_render.py")

DEFAULT_VIEWS = ((25.0, -14.0), (-60.0, -8.0))


def _have_blender() -> bool:
    return os.path.exists(BLENDER)


def render(V, F, size=300, yaw=25.0, pitch=-14.0, tri_cap=250_000,
           bg="#fcfcfd"):
    """Render (V, F) from (yaw, pitch). Returns HxWx3 uint8."""
    if len(V) == 0 or len(F) == 0:
        return np.full((size, size, 3), 252, np.uint8)

    if _have_blender():
        return _render_blender(V, F, size, yaw, pitch, tri_cap)
    return _render_mpl(V, F, size, yaw, pitch, tri_cap, bg)


def _render_blender(V, F, size, yaw, pitch, tri_cap):
    # hand Blender a plain OBJ (its own importer; no custom binary format)
    with tempfile.TemporaryDirectory(prefix="arachne_vp_") as td:
        obj = os.path.join(td, "m.obj")
        with open(obj, "w") as f:
            f.write("# arachne viewport temp\n")
            for v in V:
                f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
            for a, b, c in F:
                f.write(f"f {a + 1} {b + 1} {c + 1}\n")
        out = os.path.join(td, "out.png")
        cmd = [BLENDER, "-b", "--python", SCRIPT, "--",
               obj, out, str(size), f"{yaw}", f"{pitch}", str(tri_cap)]
        r = subprocess.run(cmd, capture_output=True, timeout=600)
        if r.returncode != 0 or not os.path.exists(out):
            raise RuntimeError(
                f"blender render failed: {r.stderr.decode()[-400:]}")
        from PIL import Image
        img = np.asarray(Image.open(out).convert("RGB"))
        s = min(img.shape[:2])
        y0, x0 = (img.shape[0] - s) // 2, (img.shape[1] - s) // 2
        crop = Image.fromarray(img[y0:y0 + s, x0:x0 + s])
        return np.asarray(crop.resize((size, size)))


def _render_mpl(V, F, size, yaw, pitch, tri_cap, bg):
    # only used when Blender is unavailable; keep import local
    sys.path.insert(0, HERE)
    import viewport_mpl
    return viewport_mpl.render(V, F, size=size, yaw=yaw, pitch=pitch,
                               tri_cap=tri_cap, bg=bg)


def multi_view(V, F, views=DEFAULT_VIEWS, size=300):
    return [render(V, F, size, y, p) for y, p in views]
