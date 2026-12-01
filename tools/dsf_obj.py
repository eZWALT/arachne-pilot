#!/usr/bin/env python3
"""DAZ Studio .dsf -> vertices/triangles.

The DSF polylist is a flat list of polygons stored as
    [nv, material_index, v0, v1, ... vN]
where the true vertex count is ``len(entry) - 2`` (DAZ counts quad corners
in pairs, so nv=2 means a 4-gon). Everything is fan-triangulated on the way
out so downstream code only ever sees triangles.

Geometry lives under ``geometry_library[*]`` (a list, one entry per geometry)
a) ``vertices.values``  -> [[x, y, z], ...]
b) ``polylist.values`` -> polygons as above
c) ``polygon_groups``  -> optional per-polygon group ids

Usage:
  python tools/dsf_obj.py in.dsf out.obj
  python tools/dsf_obj.py --scan assets/16-daz          # report which DSFs carry geometry
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import numpy as np


def load_dsf(path):
    """Return list of (name, V, F) for every geometry block in the file."""
    with open(path, "r", errors="ignore") as f:
        d = json.load(f)
    gl = d.get("geometry_library") or []
    if isinstance(gl, dict):
        gl = [gl]
    out = []
    for g in gl:
        verts = (g.get("vertices") or {}).get("values") or []
        polys = (g.get("polylist") or {}).get("values") or []
        if not verts or not polys:
            continue
        V = np.asarray(verts, dtype=np.float64)
        tris = []
        for e in polys:
            n = len(e) - 2
            if n < 3:
                continue
            idx = e[2:2 + n]
            for k in range(1, n - 1):          # fan
                tris.append((idx[0], idx[k], idx[k + 1]))
        if not tris:
            continue
        F = np.asarray(tris, dtype=np.int64)
        # clamp any stray out-of-range index instead of crashing
        F = np.clip(F, 0, len(V) - 1)
        out.append((g.get("name") or g.get("id") or "geometry", V, F))
    return out


def write_obj(path, geoms, scale=1.0):
    """Write one OBJ containing all geometry blocks (offset, not overwritten)."""
    with open(path, "w") as f:
        base = 1
        for name, V, F in geoms:
            f.write(f"o {name.replace(chr(32), chr(95))}\n")
            for p in V * scale:
                f.write(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
            for t in F + base - 1:
                f.write(f"f {t[0] + 1} {t[1] + 1} {t[2] + 1}\n")
            base += len(V)
    return path


def harvest(root):
    """All DSFs under root that actually carry vertices, biggest first."""
    hits = []
    for p in glob.glob(os.path.join(root, "**", "*.dsf"), recursive=True):
        try:
            if os.path.getsize(p) < 50_000:      # UV/morph-only stubs
                continue
            with open(p, "r", errors="ignore") as f:
                head = f.read(4096)
            if '"vertices"' not in head and "geometry_library" not in head:
                continue
            hits.append((os.path.getsize(p), p))
        except Exception:
            continue
    return [p for _, p in sorted(hits, reverse=True)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--scan", action="store_true")
    a = ap.parse_args()

    if a.scan:
        hits = harvest(a.src)
        print(f"{len(hits)} DSF files with geometry under {a.src}")
        for p in hits[:20]:
            g = load_dsf(p)
            tv = sum(len(F) for _, _, F in g)
            vv = sum(len(V) for _, V, _ in g)
            print(f"  {os.path.getsize(p) / 1e6:8.1f} MB  V={vv:8,d} F={tv:8,d}  "
                  f"{os.path.relpath(p, a.src)[:90]}")
        return

    d = load_dsf(a.src)
    if not d:
        sys.exit(f"no geometry in {a.src}")
    os.makedirs(os.path.dirname(os.path.abspath(a.dst)), exist_ok=True)
    write_obj(a.dst, d)
    tv = sum(len(F) for _, _, F in d)
    print(f"{a.dst}: {len(d)} block(s) {tv:,} tris")


if __name__ == "__main__":
    main()
