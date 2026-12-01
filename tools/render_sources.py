#!/usr/bin/env python3
"""Render one representative mesh per source into a contact sheet.

Why a hand-rolled rasterizer: trimesh's viewers need a GL context (pyglet/
OSMesa), which is exactly the thing that has been flaky here. A numpy z-buffer
is deterministic, headless, and fast enough for 512px previews.

  python tools/render_sources.py --out /tmp/contact.png
"""
from __future__ import annotations

import argparse, glob, json, os, re, sys, tarfile, tempfile, zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

MESH_EXT = (".obj", ".glb", ".gltf", ".stl", ".ply", ".dae", ".3ds", ".off")
ARCH_EXT = (".zip", ".rar", ".7z", ".tar", ".gz")


# ----------------------------------------------------------------- hierarchy
def walk(dirpath, maxdepth=3, depth=0):
    """Loose mesh files, following one level of nesting if needed."""
    out = []
    if depth > maxdepth or not os.path.isdir(dirpath):
        return out
    for e in os.scandir(dirpath):
        if e.is_file() and e.name.lower().endswith(MESH_EXT):
            out.append(e.path)
        elif e.is_dir():
            out.extend(walk(e.path, maxdepth, depth + 1))
    return out


def extract_from(arch, cache, limit=40):
    """Pull mesh members out of an archive into `cache`. Best-effort."""
    got = []
    os.makedirs(cache, exist_ok=True)
    low = arch.lower()
    try:
        if low.endswith(".zip"):
            with zipfile.ZipFile(arch) as z:
                names = [n for n in z.namelist() if n.lower().endswith(MESH_EXT)]
                names.sort(key=lambda n: -z.getinfo(n).file_size)
                for n in names[:limit]:
                    dst = os.path.join(cache, re.sub(r"[^\w.\-]", "_", n))
                    if not os.path.exists(dst):
                        with z.open(n) as f, open(dst, "wb") as o:
                            o.write(f.read())
                    got.append(dst)
        elif low.endswith((".rar", ".7z")):
            if low.endswith(".rar"):
                import rarfile
                rf = rarfile.RarFile(arch)
            else:
                import py7zr
                rf = py7zr.SevenZipFile(arch)
            names = [n for n in rf.namelist() if n.lower().endswith(MESH_EXT)]
            for n in names[:limit]:
                dst = os.path.join(cache, re.sub(r"[^\w.\-]", "_", n))
                if not os.path.exists(dst):
                    try:
                        if low.endswith(".rar"):
                            with rf.open(n) as f, open(dst, "wb") as o:
                                o.write(f.read())
                        else:
                            rf.extract(path=cache, targets=[n])
                            src = os.path.join(cache, n)
                            if os.path.exists(src):
                                os.replace(src, dst)
                    except Exception:
                        continue
                if os.path.exists(dst):
                    got.append(dst)
    except Exception:
        pass
    return got


# ------------------------------------------------------------------ geometry
def _gltf_transform_copy(path):
    """Decode meshopt/draco GLB to a temp plain GLB. Returns path or None."""
    try:
        import subprocess, tempfile as _tf, os as _os, hashlib
        h = hashlib.sha1(f"{path}:{_os.path.getmtime(path)}".encode()).hexdigest()[:12]
        out = _os.path.join(_tf.gettempdir(), f"gtt_{h}.glb")
        if _os.path.exists(out) and _os.path.getsize(out) > 1024:
            return out
        subprocess.run(["npx", "--yes", "@gltf-transform/cli", "copy",
                        path, out], check=True, capture_output=True, timeout=900)
        return out if _os.path.exists(out) else None
    except Exception:
        return None


def load(path, tri_cap=250_000):
    """Return (verts Nx3 float, faces Mx3 int) from any trimesh-loadable file.

    Also returns a quality flag: `degenerate` is True when every vertex is the
    same point, which is what a Draco-compressed GLB looks like when DracoPy is
    missing (trimesh substitutes placeholder zeros and still reports faces).
    """
    import trimesh
    sc = None
    for kwargs in ({"force": "scene", "process": False}, {"process": False},
                   {"force": "mesh", "process": False}):
        try:
            sc = trimesh.load(path, **kwargs)
            break
        except Exception:
            continue
    if sc is None and path.lower().endswith(".glb"):
        # EXT_meshopt_compression GLBs fail trimesh with "list index out of
        # range" (validate_all.py handles them via gltf-transform copy, but the
        # render/gallery path had no such fallback). Decode to a temp GLB.
        try:
            import subprocess, tempfile, os as _os
            tmp = tempfile.mkdtemp(prefix="meshopt_")
            out = _os.path.join(tmp, "decoded.glb")
            subprocess.run(["npx", "--yes", "@gltf-transform/cli", "copy",
                           path, out], check=True, capture_output=True,
                          timeout=600)
            for kwargs in ({"force": "scene", "process": False},
                           {"process": False}):
                try:
                    sc = trimesh.load(out, **kwargs)
                    break
                except Exception:
                    continue
        except Exception:
            pass
    if sc is None:
        return None
    if isinstance(sc, trimesh.Trimesh):
        geoms = [(np.eye(4), sc)]
    elif hasattr(sc, "geometry"):
        geoms = []
        for name, g in sc.geometry.items():
            # scene graphs in exported files are frequently inconsistent
            # ("No path from world->Cube.001"); identity beats dying.
            M = np.eye(4)
            try:
                m = sc.graph[name][0]
                if np.asarray(m).shape == (4, 4):
                    M = np.asarray(m, dtype=np.float64)
            except Exception:
                pass
            geoms.append((M, g))
    else:
        return None
    V, F, off = [], [], 0
    for M, g in geoms:
        try:
            v = np.asarray(g.vertices, dtype=np.float64)
            f = np.asarray(g.faces, dtype=np.int64)
            if len(v) == 0 or len(f) == 0:
                continue
            v = v @ M[:3, :3].T + M[:3, 3]
        except Exception:
            continue
        V.append(v)
        F.append(f + off)
        off += len(v)
    if not V:
        return None
    V = np.vstack(V)
    F = np.vstack(F)
    if not np.isfinite(V).all():
        V = np.nan_to_num(V)

    # A meshopt/draco GLB whose accessor still points at the *compressed* byte
    # stream loads without raising and hands back plausible-looking arrays.
    # Tripo's 4.9M-tri GLB did exactly this: values like -1.47e20 and 2.36e-38
    # against an accessor that declares 119 MB inside a 34 MB BIN chunk. The
    # signature is a bounding box wildly out of scale for any real model, so
    # treat |v| > 1e6 as "decoder lied" rather than quietly rendering speckle.
    if len(V):
        span = float(np.max(V.max(0) - V.min(0)))
        mag = float(np.max(np.abs(V)))
        if not np.isfinite(span) or span <= 0 or mag > 1e6 or mag < 1e-9:
            if path.lower().endswith((".glb", ".gltf")):
                dec = _gltf_transform_copy(path)
                if dec is not None:
                    got = load(dec, tri_cap)
                    if got is not None and len(got[1]):
                        return got
            return None
    if len(F) > tri_cap:                      # preview only: decimate
        try:
            import fast_simplification
            reduction = max(0.0, min(0.999, 1.0 - (tri_cap / len(F))))
            Vs, Fs = fast_simplification.simplify(V.astype(np.float32),
                                                  F.astype(np.int32),
                                                  target_reduction=reduction)
            if len(Fs) > 0 and len(Vs) > 0:
                V = np.asarray(Vs, dtype=np.float64)
                F = np.asarray(Fs, dtype=np.int64)
        except Exception:                     # fall back to random subsample
            idx = np.random.default_rng(0).choice(len(F), tri_cap,
                                                    replace=False)
            F = F[idx]
    return V, F


def normalize(V):
    lo, hi = V.min(0), V.max(0)
    c = (lo + hi) / 2
    s = np.max(hi - lo)
    return (V - c) / (s if s > 0 else 1.0)


def rot(yaw, pitch):
    cy, sy = np.cos(yaw), np.sin(yaw)
    cp, sp = np.cos(pitch), np.sin(pitch)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return Rx @ Ry


def raster(V, F, S=512, yaw=32.0, pitch=-18.0):
    """Orthographic z-buffer with 3-light shading. Returns uint8 RGB."""
    img = np.full((S, S, 3), 246, np.float64) / 255.0
    zbuf = np.full((S, S), np.inf)

    P = V @ rot(np.radians(yaw), np.radians(pitch)).T
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    n = n[ok] / ln[ok, None]
    F = F[ok]
    if len(F) == 0:
        return (img * 255).astype(np.uint8)

    lights = [np.array([0.45, 0.75, 0.55]), np.array([-0.6, 0.25, 0.35]),
              np.array([0.1, -0.5, -0.7])]
    lights = [l / np.linalg.norm(l) for l in lights]
    # two-sided shading: raw WebGL captures have mixed triangle winding
    # (11-43% outward), which under one-sided lighting renders half the
    # surface black. abs() makes winding irrelevant.
    shade = (0.26 + 0.72 * np.clip(np.abs(n @ lights[0]), 0, 1)
             + 0.16 * np.clip(np.abs(n @ lights[1]), 0, 1)
             + 0.07 * np.clip(np.abs(n @ lights[2]), 0, 1))
    shade = np.clip(shade, 0, 1)

    # slight blue-grey material tint so silhouettes read against the bg
    base = np.array([0.62, 0.70, 0.80])
    col = np.clip(shade[:, None] * base[None, :] * 1.28, 0, 1)

    x = (P[:, 0] * 0.46 + 0.5) * (S - 1)
    y = (0.5 - P[:, 1] * 0.46) * (S - 1)
    z = P[:, 2]

    for fi in range(len(F)):
        a, b, c = F[fi]
        x0, y0, x1, y1, x2, y2 = x[a], y[a], x[b], y[b], x[c], y[c]
        minx = max(int(np.floor(min(x0, x1, x2))), 0)
        maxx = min(int(np.ceil(max(x0, x1, x2))), S - 1)
        miny = max(int(np.floor(min(y0, y1, y2))), 0)
        maxy = min(int(np.ceil(max(y0, y1, y2))), S - 1)
        if minx > maxx or miny > maxy:
            continue
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        xs = np.arange(minx, maxx + 1)
        ys = np.arange(miny, maxy + 1)
        XX, YY = np.meshgrid(xs, ys)
        w0 = ((y1 - y2) * (XX - x2) + (x2 - x1) * (YY - y2)) / den
        w1 = ((y2 - y0) * (XX - x2) + (x0 - x2) * (YY - y2)) / den
        w2 = 1.0 - w0 - w1
        m = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not m.any():
            continue
        zz = w0 * z[a] + w1 * z[b] + w2 * z[c]
        sub = zbuf[miny:maxy + 1, minx:maxx + 1]
        hit = m & (zz < sub)
        if not hit.any():
            continue
        sub[hit] = zz[hit]
        rgb = np.broadcast_to(col[fi], (hit.shape[0], hit.shape[1], 3))
        img[miny:maxy + 1, minx:maxx + 1][hit] = rgb[hit]

    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


# --------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/contact.png")
    ap.add_argument("--cache", default=os.path.join(tempfile.gettempdir(),
                                                    "render_cache"))
    ap.add_argument("--per-source", type=int, default=1)
    ap.add_argument("--size", type=int, default=460)
    ap.add_argument("--cols", type=int, default=5)
    ap.add_argument("--only", default="")
    a = ap.parse_args()

    dirs = sorted(d for d in os.listdir(ASSETS)
                  if os.path.isdir(os.path.join(ASSETS, d)))
    if a.only:
        keep = set(a.only.split(","))
        dirs = [d for d in dirs if d in keep]

    rows = []
    for d in dirs:
        dp = os.path.join(ASSETS, d)
        cand = walk(dp)
        if len(cand) < a.per_source:
            for arch in glob.glob(os.path.join(dp, "**", "*"), recursive=True):
                if arch.lower().endswith(ARCH_EXT):
                    cand += extract_from(arch, os.path.join(a.cache, d))
                    if len(cand) >= a.per_source:
                        break
        # prefer the largest-looking file, they tend to be the real payload
        cand = [c for c in cand if os.path.getsize(c) > 2000]
        cand.sort(key=lambda p: -os.path.getsize(p))
        picked = cand[:a.per_source]
        print(f"[{d}] {len(cand)} candidate(s), rendering {len(picked)}",
              flush=True)
        for p in picked:
            g = load(p)
            if g is None:
                print(f"   !! could not load {os.path.basename(p)}", flush=True)
                continue
            V, F = g
            img = raster(normalize(V), F, a.size)
            rows.append({"src": d, "file": os.path.basename(p),
                         "faces": int(len(F)), "verts": int(len(V)),
                         "img": img})
            print(f"   ok {os.path.basename(p)[:44]} "
                  f"{len(F):,}f {len(V):,}v", flush=True)

    if not rows:
        print("nothing rendered")
        return 1

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = len(rows)
    cols = a.cols
    rws = (n + cols - 1) // cols
    fig, axes = plt.subplots(rws, cols, figsize=(cols * 3.0, rws * 3.3))
    axes = np.atleast_1d(axes).ravel()
    for ax, r in zip(axes, rows):
        ax.imshow(r["img"])
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color("#d5dbe2")
        ax.set_title(f"{r['src']}\n{r['faces']:,} tris · {r['verts']:,} v",
                     fontsize=8.6, color="#20303f", linespacing=1.35)
    for ax in axes[n:]:
        ax.axis("off")
    plt.suptitle("ARACHNE-HACK — one rendered mesh per source "
                 "(orthographic, z-buffered)", fontsize=13, y=0.995)
    plt.tight_layout()
    plt.savefig(a.out, dpi=125, facecolor="white")
    print(f"\nwrote {a.out}  ({n} tiles)")
    json.dump([{k: v for k, v in r.items() if k != "img"} for r in rows],
              open(a.out.replace(".png", ".json"), "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
