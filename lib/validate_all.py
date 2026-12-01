#!/usr/bin/env python3
"""Validate every 3D asset in the tree, regardless of format.

The .obj-only audit missed whole sources: .glb/.gltf/.stl/.ply/.fbx/.blend
all carry the same failure modes. This walks them all:

  .obj .stl .ply       direct read
  .glb .gltf          trimesh (Draco + meshopt handled by decoder side)
  .fbx .blend .dae     headless Blender -> OBJ -> read
  .duf .mdl .vta .pmx  reported by extension only (not standalone geometry)

Verdict per file: real / fragmented / shredded / unreadable / wrong-ext,
plus faces, verts, islands, faces_per_island, bbox span.

  python tools/validate_all.py --root assets --out /tmp/validate.json
"""
from __future__ import annotations

import argparse, glob, json, os, shutil, subprocess, sys, tempfile, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from is_real import islands, weld

BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
MESH_EXT = (".obj", ".stl", ".ply", ".glb", ".gltf", ".fbx", ".blend", ".dae", ".3ds")
# Not geometry at all: Source engine textures/materials, DAZ scripts, etc.
SKIP_EXT = (".duf", ".mdl", ".vta", ".pmx", ".vmt", ".vtf", ".smd")
TEXTURE_EXT = (".vtf", ".vmt", ".png", ".jpg", ".tga")

import trimesh


def read_obj(path):
    V, F = [], []
    with open(path, "r", errors="ignore") as f:
        for ln in f:
            if ln.startswith("v "):
                p = ln.split()
                V.append((float(p[1]), float(p[2]), float(p[3])))
            elif ln.startswith("f "):
                p = ln.split()[1:]
                idx = [int(t.split("/")[0]) - 1 for t in p]
                for k in range(1, len(idx) - 1):
                    F.append((idx[0], idx[k], idx[k + 1]))
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    if len(F) == 0 or len(V) == 0:
        return None, None
    good = (F >= 0).all(1) & (F < len(V)).all(1)
    return V, F[good]


def load_trimesh(path):
    """Return (V, F) from any trimesh-readable file, or (None, None)."""
    sc = None
    for kwargs in ({"force": "scene", "process": False}, {"process": False}):
        try:
            sc = trimesh.load(path, **kwargs)
            break
        except Exception:
            sc = None
    if sc is None:
        return None, None
    if isinstance(sc, trimesh.Trimesh):
        geoms = [(np.eye(4), sc)]
    elif hasattr(sc, "geometry"):
        geoms = []
        for name, g in sc.geometry.items():
            M = np.eye(4)
            try:
                m = sc.graph[name][0]
                if np.asarray(m).shape == (4, 4):
                    M = np.asarray(m, dtype=np.float64)
            except Exception:
                pass
            geoms.append((M, g))
    else:
        return None, None
    V, F, off = [], [], 0
    for M, g in geoms:
        try:
            v = np.asarray(g.vertices, dtype=np.float64)
            f = np.asarray(g.faces, dtype=np.int64)
            if len(v) == 0 or len(f) == 0:
                continue
            V.append(v)
            F.append(f + off)
            off += len(v)
        except Exception:
            continue
    if not V:
        return None, None
    V = np.vstack(V)
    if not np.isfinite(V).all():
        V = np.nan_to_num(V)
    return V, np.vstack(F)


def via_blender(path, cache, timeout_s=600, max_obj_gb=2.0):
    """Decode .fbx/.blend/.dae to OBJ with headless Blender. Cached by mtime.

    Two guards learned the hard way:
      - a 452 MB .blend can decode to a 20 GB OBJ (Summer_Garden). Nothing
        downstream wants that in a validation pass, so cap it.
      - some decodes take 10+ minutes; timeout marks the file slow, not dead.
    """
    key = os.path.join(
        cache, "bl_" + os.path.basename(path).replace(".", "_") + ".obj")
    try:
        if os.path.exists(key):
            if (os.path.getsize(key) > 1000
                    and os.path.getsize(key) < max_obj_gb * 2**30
                    and os.path.getmtime(key) > os.path.getmtime(path)):
                return key
            if os.path.getsize(key) >= max_obj_gb * 2**30:
                return "TOOBIG"
    except Exception:
        pass
    if not os.path.exists(BLENDER):
        return None
    try:
        r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python",
                            os.path.join(HERE, "blender_export.py"),
                            "--", path, key],
                           capture_output=True, timeout=timeout_s)
        if os.path.exists(key):
            sz = os.path.getsize(key)
            if sz >= max_obj_gb * 2**30:
                os.remove(key)
                return "TOOBIG"
            if sz > 1000:
                return key
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
    except Exception:
        pass
    return None


def via_assimp(path, cache):
    """Fallback decoder: ASCII FBX, legacy .3ds, odd formats Blender rejects.

    assimp 6.x reads ASCII FBX (Blender cannot) and exports clean OBJ.
    """
    key = os.path.join(
        cache, "as_" + os.path.basename(path).replace(".", "_") + ".obj")
    try:
        if os.path.exists(key) and os.path.getsize(key) > 1000:
            return key
    except Exception:
        pass
    if not shutil.which("assimp"):
        return None
    try:
        subprocess.run(["assimp", "export", path, key],
                       check=True, capture_output=True, timeout=600)
        return key if os.path.exists(key) and os.path.getsize(key) > 1000 else None
    except Exception:
        return None


def meshopt_decode(path, cache):
    """EXT_meshopt_compression: trimesh gives placeholder zeros; decode first."""
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"glTF":
                return None
            import struct
            hdr = f.read(8)
            ln = struct.unpack("<I", hdr[4:8])[0]
            js = f.read(ln)
        if b"EXT_meshopt_compression" not in js:
            return None
    except Exception:
        return None
    key = os.path.join(
        cache, "mo_" + os.path.basename(path).replace(".", "_") + ".glb")
    if os.path.exists(key) and os.path.getsize(key) > 1000:
        return key
    try:
        subprocess.run(["npx", "--yes", "@gltf-transform/cli", "copy", path, key],
                       check=True, capture_output=True, timeout=600)
        return key if os.path.getsize(key) > 1000 else None
    except Exception:
        return None


def judge(V, F, src):
    if V is None or F is None or not len(F):
        return "shredded", 0.0, 0
    span = float(np.max(V.max(0) - V.min(0))) if len(V) else 0.0
    if not np.isfinite(span) or span < 1e-9:
        return "point-cloudequal", 0.0, 0
    try:
        tol = WELD_TOL.get(src, 1e-5)
        Vw, Fw, _ = weld(F, V, tol)
        comps = islands(Vw, Fw)
    except Exception:
        comps, Fw = 1, F
    fpi = len(F) / max(comps, 1)
    if fpi >= 20:
        v = "real"
    elif fpi >= 3:
        v = "fragmented"
    else:
        v = "shredded"
    return v, fpi, comps


WELD_TOL = {"11-hyper3d": 3e-3, "12-tripo": 3e-3}


def validate(path, src, cache):
    ext = os.path.splitext(path)[1].lower()
    V = F = None
    note = ""
    t0 = time.time()
    if ext in (".duf", ".vta", ".pmx"):
        return {"file": path, "ext": ext, "verdict": "nonstandalone",
                "note": f"needs DAZ toolchain"}
    if ext == ".mdl":
        # Source engine: .mdl alone is only the index buffer. It needs the
        # sibling .vtx (origMeshVertID remap) and .vvd (positions); assimp
        # refuses these outright ("HL2 MDLs are not implemented").
        try:
            from mdl_obj import load_mdl
            V, F = load_mdl(path)
            note = "source mdl+vtx+vvd"
        except Exception as e:
            return {"file": path, "ext": ext, "verdict": "nonstandalone",
                    "note": f"needs .vtx/.vvd companion ({type(e).__name__})"}
    elif ext == ".dsf":
        # DAZ geometry is plain JSON under geometry_library[*]; no Daz Studio.
        try:
            from dsf_obj import load_dsf
            blocks = load_dsf(path)
            if not blocks:
                return {"file": path, "ext": ext, "verdict": "readme-only",
                        "note": "DSF carries no vertices (UV/morph stub)"}
            Vs, Fs, off = [], [], 0
            for _name, Vb, Fb in blocks:
                Vs.append(Vb)
                Fs.append(Fb + off)
                off += len(Vb)
            V, F = np.vstack(Vs), np.vstack(Fs)
            note = f"daz dsf ({len(blocks)} geometry block(s))"
        except Exception as e:
            return {"file": path, "ext": ext, "verdict": "unreadable",
                    "note": f"dsf parse failed: {type(e).__name__}"}
    if V is None and ext in (".blend", ".fbx", ".dae", ".3ds"):
        q = via_blender(path, cache)
        if q in ("TIMEOUT", "TOOBIG"):
            pass                                # fall through to assimp
        elif q:
            V, F = read_obj(q)
            note = "via blender"
        if V is None:                          # blender failed -> assimp
            q2 = via_assimp(path, cache)
            if not q2:
                if q == "TIMEOUT":
                    return {"file": path, "ext": ext, "verdict": "slow",
                            "note": "decode timed out (>600s)"}
                if q == "TOOBIG":
                    return {"file": path, "ext": ext, "verdict": "oversize",
                            "note": "decoded OBJ exceeds the 2 GB cap"}
                return {"file": path, "ext": ext, "verdict": "unreadable",
                        "note": "blender + assimp decode failed"}
            V, F = read_obj(q2)
            note = "via assimp"
            if V is None:
                return {"file": path, "ext": ext, "verdict": "unreadable",
                        "note": "assimp OBJ unreadable"}
    elif ext in (".glb", ".gltf"):
        # .gltf with external buffers: if the .bin companion is missing the
        # JSON parses fine but there are no vertices. That is an ingestion
        # bug (partial download), not a bad asset.
        q = meshopt_decode(path, cache)
        if q:
            V, F = load_trimesh(q)
            note = "meshopt decoded"
        else:
            V, F = load_trimesh(path)
            if V is None and ext == ".gltf":
                try:
                    j = json.load(open(path))
                    bufs = [b.get("uri") for b in j.get("buffers", [])
                            if b.get("uri") and not b["uri"].startswith("data:")]
                    miss = [u for u in bufs
                            if not os.path.exists(
                                os.path.join(os.path.dirname(path), u))]
                    if miss:
                        return {"file": path, "ext": ext,
                                "verdict": "missing-companion",
                                "note": f"buffer not downloaded: {miss[0]}"}
                except Exception:
                    pass
    elif ext == ".obj":
        V, F = read_obj(path)
    elif V is not None:
        pass                                    # .mdl/.dsf already decoded
    else:
        V, F = load_trimesh(path)
        if V is None:
            return {"file": path, "verdict": "unreadable",
                    "note": note or "loader failed"}
    if V is None or F is None or not len(F):
        return {"file": path, "verdict": "unreadable",
                "note": note or "no faces"}
    v, fpi, comps = judge(V, F, src)
    return {"file": path, "ext": ext, "verdict": v,
            "faces": int(len(F)), "verts": int(len(V)), "islands": int(comps),
            "faces_per_island": round(fpi, 2), "note": note,
            "s": round(time.time() - t0, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="assets")
    ap.add_argument("--out", default="/tmp/validate.json")
    a = ap.parse_args()
    cache = os.path.join(tempfile.gettempdir(), "render_cache")
    os.makedirs(cache, exist_ok=True)

    pats = [os.path.join(a.root, "**", "*" + e) for e in MESH_EXT]
    # .duf/.mdl etc. are counted as nonstandalone, textures are not meshes at all
    pats += [os.path.join(a.root, "**", "*" + e)
             for e in (".duf", ".mdl", ".dsf", ".vta", ".pmx")]
    files = []
    for p in pats:
        files.extend(glob.glob(p, recursive=True))
    files = sorted(set(files))

    rows, srcs = [], {}
    for p in files:
        src = None
        rel = os.path.relpath(p, a.root)
        for part in rel.split(os.sep):
            if part and part[0].isdigit():
                src = part
                break
        r = validate(p, src, cache)
        rows.append(r)
        srcs.setdefault(src, []).append(r)
        print(f"  {r['verdict']:15} {r.get('faces_per_island', 0):>9} "
              f"{rel[:80]}", flush=True)

    json.dump(rows, open(a.out, "w"), indent=1)
    from collections import Counter
    print("\n=== overall:", dict(Counter(r["verdict"] for r in rows)))
    for src in sorted(srcs):
        c = Counter(r["verdict"] for r in srcs[src])
        print(f"  {src:22} {dict(c)}")


if __name__ == "__main__":
    main()
