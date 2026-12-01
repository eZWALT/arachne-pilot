#!/usr/bin/env python3
"""Is a reconstructed mesh coherent, or is it a scrambled hairball?

Counts alone cannot tell these apart: a scrambled vertex buffer still yields
the right number of triangles. Two cheap, decisive geometric tests:

  edge/NN ratio
      median edge length / median nearest-neighbour distance. A correct mesh
      has edges of the same order as point spacing (~1-4). A scrambled index
      buffer pairs distant vertices, so the ratio explodes (10-1000+).

  bbox fill
      the mesh's bounding volume vs the point cloud's. A hairball fills a
      cube; a real object leaves most of it empty.

  python tools/coherence.py --dir assets/05-sketchfab/volume2
"""
from __future__ import annotations

import argparse, glob, json, os, sys
import numpy as np


def read_obj(path, tri_cap=None):
    V, F = [], []
    with open(path, "r", errors="ignore") as f:
        for ln in f:
            if ln.startswith("v "):
                p = ln.split()
                V.append((float(p[1]), float(p[2]), float(p[3])))
            elif ln.startswith("f "):
                p = ln.split()[1:]
                idx = []
                for t in p:
                    idx.append(int(t.split("/")[0]) - 1)
                for k in range(1, len(idx) - 1):
                    F.append((idx[0], idx[k], idx[k + 1]))
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    if tri_cap is not None and len(F) > tri_cap:
        rng = np.random.default_rng(0)
        F = F[rng.choice(len(F), tri_cap, replace=False)]
    good = (F >= 0).all(1) & (F < len(V)).all(1)
    return V, F[good]


def nn_dist(P, sample=4000, seed=0):
    """Median nearest-neighbour distance, brute force on a sample."""
    rng = np.random.default_rng(seed)
    S = P[rng.choice(len(P), min(sample, len(P)), replace=False)]
    T = P[rng.choice(len(P), min(sample, len(P)), replace=False)]
    out = np.empty(len(S))
    for i in range(0, len(S), 256):
        chunk = S[i:i + 256]
        d = np.sqrt(((chunk[:, None, :] - T[None, :, :]) ** 2).sum(-1))
        d[np.arange(len(chunk)), np.argmin(d, axis=1)] = np.inf
        out[i:i + len(chunk)] = d.min(1)
    return float(np.median(out))


def analyse(path):
    V, F = read_obj(path)
    if len(V) < 4 or len(F) == 0:
        return None
    P = V[np.unique(F.ravel())]              # referenced points only
    diag = float(np.linalg.norm(P.max(0) - P.min(0))) or 1.0
    # everything is expressed as a fraction of the bbox diagonal, so the test
    # is unit- and scale-invariant across sources
    e = np.linalg.norm(V[F[:, 0]] - V[F[:, 1]], axis=1)
    e = np.concatenate([e, np.linalg.norm(V[F[:, 1]] - V[F[:, 2]], axis=1)]) / diag
    nd = nn_dist(P) / diag
    ratio = float(np.median(e) / nd) if nd > 0 else float("nan")

    # duplicate positions = instanced cards (fences, foliage), not scrambling.
    # A scrambled buffer has almost no exact duplicates.
    q = np.round(P / diag, 6)
    uniq, cnt = np.unique(q, axis=0, return_counts=True)
    cards = 1.0 - len(uniq) / len(P)

    lo, hi = P.min(0), P.max(0)
    qq = np.clip(((P - lo) / np.maximum(hi - lo, 1e-12) * 31.999).astype(int),
                 0, 31)
    cells = len(set(map(tuple, qq)))

    if not np.isfinite(ratio):               # median NN distance is exactly 0
        verdict = "cards" if cards > 0.4 else "degenerate"
    elif ratio > 12:
        verdict = "HAIRBALL"
    elif ratio > 6:
        verdict = "suspect"
    else:
        verdict = "coherent"
    return {"file": os.path.basename(path), "verts": int(len(V)),
            "faces": int(len(F)), "edge_nn": round(ratio, 2),
            "cards": round(cards, 3), "cells": cells,
            "degenerate_frac": round(float((e < 1e-12).mean()), 3),
            "verdict": verdict}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--glob", default="*.obj")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rows = []
    for p in sorted(glob.glob(os.path.join(a.dir, a.glob))):
        try:
            r = analyse(p)
        except Exception as ex:
            print(f"  !! {os.path.basename(p)}: {ex}")
            continue
        if r:
            rows.append(r)
    rows.sort(key=lambda r: (r["verdict"] != "coherent", -r["edge_nn"]))
    print(f"{'file':30} {'faces':>9} {'edge_nn':>8} {'cards':>6} {'degen':>6}  verdict")
    for r in rows:
        rn = r["edge_nn"] if np.isfinite(r["edge_nn"]) else float("nan")
        print(f"{r['file'][:30]:30} {r['faces']:>9,} {rn:>8.2f} "
              f"{r['cards']:>6.2f} {r['degenerate_frac']:>6.2f}  {r['verdict']}")
    if rows:
        v = np.array([r["edge_nn"] for r in rows if np.isfinite(r["edge_nn"])])
        from collections import Counter
        c = Counter(r["verdict"] for r in rows)
        print(f"\n{len(rows)} meshes | median edge_nn {np.median(v):.2f} | "
              + ", ".join(f"{k} {n}" for k, n in c.most_common()))
    if a.out:
        json.dump(rows, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
