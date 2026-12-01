#!/usr/bin/env python3
"""Contact-sheet rendering: headless Blender Cycles first (official, high
quality), matplotlib mplot3d as a no-Blender fallback.

API (stable contract for all callers):
    render(V, F, size=300, yaw=25.0, pitch=-14.0) -> HxWx3 uint8
    multi_view(V, F, views, size)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
SCRIPT = os.path.join(ROOT, "scripts", "blender_render.py")

DEFAULT_VIEWS = ((25.0, -14.0), (-60.0, -8.0))


def render(V, F, size=300, yaw=25.0, pitch=-14.0, tri_cap=250_000,
           bg="#fcfcfd", path=None, keep_mats=True):
    """Render (V, F) from (yaw, pitch). Returns HxWx3 uint8.

    path/keep_mats: if Blender imports `path` natively, pass the original
    file through so its real materials/textures render. Otherwise (V, F)
    are written to a temp OBJ in validation grey.
    """
    if (V is None or len(V) == 0) or (F is None or len(F) == 0):
        if path is None:
            return np.full((size, size, 3), 252, np.uint8)
    if os.path.exists(BLENDER):
        try:
            return _render_blender(V, F, size, yaw, pitch, tri_cap,
                                   path=path, keep_mats=keep_mats)
        except Exception:
            pass  # fall through to matplotlib on any Blender hiccup
    return _render_mpl(V, F, size, yaw, pitch, tri_cap, bg)


def _render_blender(V, F, size, yaw, pitch, tri_cap, path=None,
                    keep_mats=False):
    """path: original asset file. If Blender imports it natively, pass it
    straight through so real materials/textures survive. keep_mats=False
    (validation grey) only applies to our custom (V, F) decodings."""
    with tempfile.TemporaryDirectory(prefix="arachne_vp_") as td:
        src = path if (path and keep_mats) else None
        if src is None:
            obj = os.path.join(td, "m.obj")
            with open(obj, "w") as f:
                f.write("# arachne viewport temp\n")
                for v in V:
                    f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
                for a, b, c in F:
                    f.write(f"f {a + 1} {b + 1} {c + 1}\n")
            src = obj
        out = os.path.join(td, "out.png")
        cmd = [BLENDER, "-b", "--python", SCRIPT, "--",
               src, out, str(size), f"{yaw}", f"{pitch}", str(tri_cap),
               "1" if keep_mats else "0"]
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
    sys.path.insert(0, HERE)
    import viewport_mpl
    return viewport_mpl.render(V, F, size=size, yaw=yaw, pitch=pitch,
                               tri_cap=tri_cap, bg=bg)


def multi_view(V, F, views=DEFAULT_VIEWS, size=300, path=None):
    return [render(V, F, size, y, p, path=path) for y, p in views]
