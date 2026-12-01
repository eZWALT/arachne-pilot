#!/usr/bin/env python3
"""Detect 'environment box' captures in the Sketchfab reconstruction lane.

Sketchfab's default environment is a camera-locked box (a 2x2x1 carbox). When
the capture hooks fire on the environment pass instead of the model pass, every
face lands on one of the six axis-aligned planes. That is invisible in
faceCount (the env box is heavily subdivided, so the counts can even match the
API), but it is trivially detectable geometrically:

  axis_frac = share of faces whose normal is within 3 deg of +/-X, +/-Y, +/-Z

  real object  ~0.05 - 0.25
  env box      ~0.60 - 1.00

  python tools/box_check.py --dir assets/05-sketchfab/volume2
"""
from __future__ import annotations

import argparse, glob, json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coherence import read_obj

AXES = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0],
                 [0, 0, 1], [0, 0, -1]], dtype=np.float64)


def axis_frac(V, F, tol_deg=3.0, sample=200_000):
    if len(F) > sample:
        F = F[np.random.default_rng(0).choice(len(F), sample, replace=False)]
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-14
    if not keep.any():
        return 0.0
    n = n[keep] / ln[keep, None]
    cos = np.clip(n @ AXES.T, -1, 1)
    return float((cos.max(1) > np.cos(np.radians(tol_deg))).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    rows = []
    for p in sorted(glob.glob(os.path.join(a.dir, "*.obj"))):
        try:
            V, F = read_obj(p)
            af = axis_frac(V, F)
        except Exception as e:
            print(f"  !! {os.path.basename(p)} {e}")
            continue
        if not len(F):
            continue
        r = {"file": os.path.basename(p), "faces": int(len(F)),
             "axis_frac": round(af, 3),
             "kind": "ENV-BOX" if af > 0.55 else "object"}
        rows.append(r)
    rows.sort(key=lambda r: -r["axis_frac"])
    print(f"{'file':34} {'faces':>10} {'axis_frac':>10}  kind")
    for r in rows:
        print(f"{r['file'][:34]:34} {r['faces']:>10,} {r['axis_frac']:>10.3f}"
              f"  {r['kind']}")
    nbox = sum(1 for r in rows if r["kind"] == "ENV-BOX")
    print(f"\n{len(rows)} meshes | {nbox} environment-box captures "
          f"({100 * nbox / max(len(rows), 1):.0f}%)")
    if a.json:
        json.dump(rows, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
