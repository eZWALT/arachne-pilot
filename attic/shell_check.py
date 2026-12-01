#!/usr/bin/env python3
"""Detect environment-box captures: is the mesh only a hollow shell?

Sketchfab's default environment is a camera-locked box. When the WebGL hook
fires on the environment pass instead of the model, every captured vertex sits
on the surface of the bounding box and every face is axis-aligned. Face counts
can still match the API, so counts prove nothing.

  shell_frac = share of vertices within 0.2% of the bbox diagonal from any of
               the six bbox planes
  axis_frac  = share of face normals within 3 deg of an axis

  env box      shell_frac ~1.00, axis_frac ~0.6-1.0
  real object  shell_frac ~0.2-0.7, axis_frac ~0.05-0.3
"""
from __future__ import annotations

import argparse, glob, json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coherence import read_obj

AXES = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0],
                 [0, 0, 1], [0, 0, -1]], dtype=np.float64)


def metrics(V, F, sample=120_000):
    lo, hi = V.min(0), V.max(0)
    diag = float(np.linalg.norm(hi - lo))
    if diag <= 0:
        return None
    eps = 0.002 * diag
    # distance of every vertex to the nearest bbox face
    d = np.minimum(V - lo, hi - V)          # >=0 inside the box
    on_shell = (d <= eps).any(1)
    shell = float(on_shell.mean())

    if len(F) > sample:
        F = F[np.random.default_rng(0).choice(len(F), sample, replace=False)]
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-14
    if keep.any():
        nn = n[keep] / ln[keep, None]
        cos = np.clip(nn @ AXES.T, -1, 1)
        axis = float((cos.max(1) > np.cos(np.radians(3))).mean())
    else:
        axis = 0.0
    return shell, axis, diag


def classify(shell, axis):
    if shell > 0.97 and axis > 0.55:
        return "ENV-BOX"
    if shell > 0.97:
        return "shell?"
    if axis > 0.6:
        return "axis-heavy"
    return "object"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    rows = []
    for p in sorted(glob.glob(os.path.join(a.dir, "*.obj"))):
        try:
            V, F = read_obj(p)
            if not len(F):
                continue
            m = metrics(V, F)
            if not m:
                continue
            shell, axis, diag = m
        except Exception as e:
            print(f"  !! {os.path.basename(p)} {e}")
            continue
        rows.append({"file": os.path.basename(p), "faces": int(len(F)),
                     "shell_frac": round(shell, 3), "axis_frac": round(axis, 3),
                     "kind": classify(shell, axis)})
    rows.sort(key=lambda r: (-r["shell_frac"], -r["axis_frac"]))
    print(f"{'file':32} {'faces':>9} {'shell':>6} {'axis':>6}  kind")
    for r in rows:
        print(f"{r['file'][:32]:32} {r['faces']:>9,} {r['shell_frac']:>6.3f} "
              f"{r['axis_frac']:>6.3f}  {r['kind']}")
    n = sum(1 for r in rows if r["kind"] == "ENV-BOX")
    print(f"\n{len(rows)} meshes | {n} ENV-BOX ({100 * n / max(len(rows), 1):.0f}%)")
    if a.json:
        json.dump(rows, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
