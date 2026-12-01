#!/usr/bin/env python3
"""Silhouette-fit rasteriser + multi-view contact sheets.

Two problems this fixes, both of which made good meshes look broken:

1. *Framing.* `normalize()` scales by the largest bbox axis, so a T-pose
   garment (0.56 wide x 0.13 tall) lands as a thin stripe in a square tile.
   Here we project first, then fit the *projected* 2-D extent to the tile.
2. *Flat lighting.* A single 0.26-1.0 ramp turns a hollow garment into a
   silhouette. We use ambient + two-sided key/fill so curvature reads.

Also keeps triangles sorted back-to-front as a cheap painter's fallback and
still z-buffers, so overlapping panels resolve correctly.
"""
from __future__ import annotations

from PIL import Image

import numpy as np


def rot(yaw, pitch):
    cy, sy = np.cos(yaw), np.sin(yaw)
    cp, sp = np.cos(pitch), np.sin(pitch)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return Rx @ Ry


def render(V, F, S=420, yaw=25.0, pitch=-14.0, margin=0.92,
           ambient=0.65, gain=0.40, bg=(252, 252, 253), tint=(0.86, 0.90, 0.96),
           ss=None):
    """Orthographic z-buffered render, auto-framed on the silhouette.

    ``ss`` supersamples: render at S*ss then box-downsample. Dense AI meshes
    (Tripo 4.9M tris) have triangles far below one pixel, so at ss=1 the
    per-face flat shading aliases into visible speckle. ss=2 fixes that at
    ~4x the fill cost.
    """
    if ss is None:
        ss = 2 if len(F) > 800_000 else 1
    if ss > 1:
        big = render(V, F, S * ss, yaw, pitch, margin, ambient, gain, bg, tint, 1)
        im = Image.fromarray(big).resize((S, S), Image.LANCZOS)
        return np.asarray(im)

    img = np.empty((S, S, 3), np.float64)
    img[:] = np.array(bg, np.float64) / 255.0
    if len(V) == 0 or len(F) == 0:
        return (img * 255).astype(np.uint8)

    P = V @ rot(np.radians(yaw), np.radians(pitch)).T

    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-14
    if not ok.any():
        return (img * 255).astype(np.uint8)
    n = n[ok] / ln[ok, None]
    F = F[ok]

    key = np.array([0.42, 0.68, 0.60])
    fill = np.array([-0.55, 0.20, 0.35])
    key = key / np.linalg.norm(key)
    fill = fill / np.linalg.norm(fill)
    two_sided = np.abs(n @ key)
    shade = (ambient + gain * two_sided + 0.20 * np.abs(n @ fill))
    shade = np.clip(shade, 0.0, 1.0)
    tint = np.asarray(tint, np.float64)
    rgb = shade[:, None] * tint[None, :] + (1.0 - shade[:, None]) * 0.06

    # ---- fit the *projected* extent, not the 3-D bbox ----
    lo, hi = P.min(0), P.max(0)
    span = np.maximum(hi - lo, 1e-9)
    xy_span = max(span[0], span[1])
    sc = margin / xy_span
    ctr = (lo + hi) / 2.0
    Q = (P - ctr) * sc
    Q[:, 0] += 0.5
    Q[:, 1] = 0.5 - Q[:, 1]        # screen y down
    Q[:, 2] = (Q[:, 2] - (lo[2] + hi[2]) / 2 * sc)   # keep depth for z-test

    px = np.clip((Q[:, 0] * (S - 1)).astype(np.int64), -4, S + 3)
    py = np.clip((Q[:, 1] * (S - 1)).astype(np.int64), -4, S + 3)
    pz = Q[:, 2]

    zbuf = np.full((S, S), np.inf)
    flat = img.reshape(-1, 3)

    order = np.argsort(pz[F].mean(1))       # far -> near
    for fi in order:
        f = F[fi]
        x0, x1, x2 = px[f]
        y0, y1, y2 = py[f]
        den = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if den == 0:
            continue
        xa, xb = max(0, min(x0, x1, x2)), min(S - 1, max(x0, x1, x2))
        ya, yb = max(0, min(y0, y1, y2)), min(S - 1, max(y0, y1, y2))
        if xa > xb or ya > yb:
            continue
        X, Y = np.meshgrid(np.arange(xa, xb + 1), np.arange(ya, yb + 1))
        w1 = ((x1 - X) * (y2 - Y) - (x2 - X) * (y1 - Y)) / den
        w2 = ((x2 - X) * (y0 - Y) - (x0 - X) * (y2 - Y)) / den
        w0 = 1.0 - w1 - w2
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        z = w0 * pz[f[0]] + w1 * pz[f[1]] + w2 * pz[f[2]]
        sub = zbuf[ya:yb + 1, xa:xb + 1]
        upd = m & (z < sub)
        if not upd.any():
            continue
        sub[upd] = z[upd]
        # NOTE: `flat[idx]` on a reshaped array is advanced indexing -> returns
        # a *copy*, so `region[:] = rgb` silently writes to a throwaway and the
        # image stays blank. Must assign through the index directly.
        rows = (ya + np.arange(upd.shape[0]))[:, None]
        cols = (xa + np.arange(upd.shape[1]))[None, :]
        flat[(rows * S + cols)[upd]] = rgb[fi]

    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


def multi_view(V, F, S=420, views=((25, -14), (-60, -8)), **kw):
    return [render(V, F, S, yaw=y, pitch=p, **kw) for y, p in views]
