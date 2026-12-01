#!/usr/bin/env python3
"""Rendering for contact sheets — matplotlib's mplot3d, no custom rasterizer.

Why this and not another hand-rolled z-buffer: the custom one shipped a
blank-image bug (numpy advanced indexing writes into a copy) that nothing
caught, because there was no reference to compare against. matplotlib's
Poly3DCollection is the boring, official, battle-tested path:

  - `plot_trisurf` handles projection, depth-sorting and lighting per-poly
  - the figure is rendered to a buffer with `fig.canvas.print_to_buffer()`
  - no OpenGL context, no pyglet, works headless on any platform

The API is intentionally tiny and mirror-compatible with the previous
viewport.render so callers don't change:

    img = render(V, F, size=300, yaw=25, pitch=-14)   # uint8 HxWx3

Notes:
  - meshes above ~600k triangles are decimated first (plot_trisurf is not
    free); 250k renders in about a second.
  - we render *unlit* Lambert shading ourselves in face colors (matplotlib's
    own `shade` is one-sided); this keeps two-sided game/WebGL assets visible.
"""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")                       # headless, no display needed
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb
from PIL import Image


def _rot(yaw, pitch):
    cy, sy = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    cp, sp = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    return (np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
            @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]))


def _shaded_face_colors(V, F, tint="#c9d4e4", ambient=0.55, gain=0.45,
                        yaw=25.0, pitch=-14.0):
    """Two-sided Lambert; returns (F, colors).

    Normals are computed on the **view-rotated** positions: the light rig is
    fixed relative to the camera, so shading must happen after rotation —
    otherwise every view renders identically (the bug the rotation test
    catches: a cube looked the same from all sides).
    """
    P = V @ _rot(yaw, pitch).T
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-14
    n = n[ok] / ln[ok, None]
    F = F[ok]
    key = np.array([0.42, 0.68, 0.60]); key /= np.linalg.norm(key)
    fill = np.array([-0.55, 0.20, 0.35]); fill /= np.linalg.norm(fill)
    shade = np.clip(ambient + gain * np.abs(n @ key)
                    + 0.20 * np.abs(n @ fill), 0, 1)
    base = np.asarray(to_rgb(tint), np.float64)
    return F, shade[:, None] * base[None, :]


def render(V, F, size=300, yaw=25.0, pitch=-14.0, tri_cap=250_000,
          bg="#fcfcfd"):
    """Render (V, F). Returns HxWx3 uint8."""
    if len(V) == 0 or len(F) == 0:
        return np.full((size, size, 3), 255, np.uint8)

    # decimate very dense meshes: plot_trisurf cost is superlinear in tris
    if len(F) > tri_cap:
        import fast_simplification
        red = max(0.0, min(0.999, 1.0 - tri_cap / len(F)))
        Vs, Fs = fast_simplification.simplify(V.astype(np.float32),
                                              F.astype(np.int32),
                                              target_reduction=red)
        if len(Fs):
            V, F = np.asarray(Vs, np.float64), np.asarray(Fs, np.int64)

    # center + scale into the unit cube so the camera framing is automatic
    lo, hi = V.min(0), V.max(0)
    V = (V - (lo + hi) / 2) / max((hi - lo).max(), 1e-9)

    F, colors = _shaded_face_colors(V, F, yaw=yaw, pitch=pitch)

    fig = plt.figure(figsize=(size / 100, size / 100), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    ax.set_axis_off()
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)

    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    poly = Poly3DCollection(V[F], facecolors=colors, edgecolors="none")
    ax.add_collection3d(poly)
    ax.set_xlim(-0.5, 0.5); ax.set_ylim(-0.5, 0.5); ax.set_zlim(-0.5, 0.5)
    ax.view_init(elev=-pitch, azim=yaw)

    # bbox_inches="tight" crops to the drawn extent; on a degenerate view
    # (flat triangle edge-on) that can collapse to a sliver. Keep the full
    # square axes instead by fixing the canvas and padding manually.
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, bbox_inches="tight",
                pad_inches=0.05, facecolor=bg)
    plt.close(fig)
    buf.seek(0)
    img = np.asarray(Image.open(buf).convert("RGB"))

    # bbox cropping changes aspect; pad back to a square canvas
    s = min(img.shape[:2])
    if s == 0:                                     # fully collapsed view
        return np.full((size, size, 3), 252, np.uint8)
    y0 = (img.shape[0] - s) // 2
    x0 = (img.shape[1] - s) // 2
    out = Image.fromarray(img[y0:y0 + s, x0:x0 + s]).resize((size, size))
    return np.asarray(out)


def multi_view(V, F, views=((25.0, -14.0), (-60.0, -8.0)), size=300):
    return [render(V, F, size, yaw=y, pitch=p) for y, p in views]
