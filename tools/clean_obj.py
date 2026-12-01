#!/usr/bin/env python3
"""Repair a shredded Sketchfab capture: weld, dedupe, drop loose debris.

The captures replay raw WebGL draw calls, so a mesh that the viewer rendered
correctly arrives as a triangle soup plus duplicated draw fragments. Welding
positions by tolerance and dropping duplicate/debris triangles recovers it:

    statue   537,808 islands -> 5   (positions were right all along)
    house  1,091,331 islands -> 24,348

  python tools/clean_obj.py in.obj out.obj [--tol 1e-5] [--min-island 20]
"""
from __future__ import annotations

import argparse, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coherence import read_obj


def weld(F, V, tol):
    """Quantise positions to a grid of `tol` so coincident vertices merge."""
    if tol <= 0:
        return V, F
    q = np.round(V / tol).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    return V[np.unique(inv)][inv], F


def dedupe_faces(F):
    """Drop triangles that repeat the same vertex triple (in any winding)."""
    s = np.sort(F, axis=1)
    _, keep = np.unique(s, axis=0, return_index=True)
    return F[np.sort(keep)]


def island_split(F, off):
    """Label faces by connected component of their vertices."""
    nv = int(F.max()) + 1 if len(F) else 0
    parent = np.arange(nv, dtype=np.int64)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b, c in F:
        ra, rb, rc = find(a), find(b), find(c)
        if rb != ra:
            parent[rb] = ra
        if rc != ra:
            parent[rc] = ra
    roots = np.fromiter((find(int(i)) for i in F[:, 0]), dtype=np.int64,
                        count=len(F))
    _, lab = np.unique(roots, return_inverse=True)
    return lab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--tol", type=float, default=1e-5,
                    help="weld tolerance as a fraction of bbox diagonal")
    ap.add_argument("--min-island-frac", type=float, default=0.002,
                    help="drop islands with fewer than this share of faces")
    a = ap.parse_args()

    V, F = read_obj(a.src)
    n0, v0 = len(F), len(V)
    diag = float(np.linalg.norm(V.max(0) - V.min(0)))
    V2, F2 = weld(F, V, a.tol * diag)
    # after welding, indices still point at old ids; remap through inv
    q = np.round(V / (a.tol * diag)).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    F2 = inv[F]
    V2 = V[np.unique(inv)]
    n1 = len(F2)

    F3 = dedupe_faces(F2)
    n2 = len(F3)

    lab = island_split(F3, 0)
    sizes = np.bincount(lab)
    keep_ids = np.where(sizes >= max(2, a.min_island_frac * len(F3)))[0]
    keep = np.isin(lab, keep_ids)
    F4 = F3[keep]
    n3 = len(F4)

    used = np.unique(F4)
    remap = np.full(len(V2), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    V4 = V2[used]
    F4 = remap[F4]

    with open(a.dst, "w") as f:
        f.write(f"# cleaned from {os.path.basename(a.src)}\n")
        np.savetxt(f, V4, fmt="v %.6f %.6f %.6f")
        np.savetxt(f, F4 + 1, fmt="f %d %d %d")

    print(f"{os.path.basename(a.src)}")
    print(f"  faces  {n0:>9,} -> dedupe {n1:>9,} -> drop debris {n3:>9,}")
    print(f"  verts  {v0:>9,} -> welded {len(V2):>9,} -> {len(V4):>9,}")
    print(f"  islands {len(sizes):>8,} -> kept {len(keep_ids):>6,}")
    print(f"  f/island {n3 / max(len(keep_ids), 1):>8.1f}")


if __name__ == "__main__":
    main()
