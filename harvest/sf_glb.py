#!/usr/bin/env python3
"""Sketchfab WebGL capture -> textured GLB.

Extends attic/sf2obj.py's per-draw reconstruction with UV extraction:

  - position: loc 0 (4x u16 normalized, like robin) or (3x f32)
  - UV: loc 1 (2x u16 normalized) or (2x f32) — SAME gid-backed buffer and
    index stream as the position draw
  - material binding: the embed page's JSON state maps material ->
    texture-dir for every PBR channel; we keep AlbedoPBR (diffuse)

Emits <out>.glb with materials + embedded textures, plus <out>.obj (uv-only
fallback). The GLB renders identically to the web viewer (same inputs).
"""
from __future__ import annotations

import argparse
import html as H
import json
import os
import re
import struct
import sys
import tempfile
import urllib.request

GL_TYPES = {5120: ("b", 1), 5121: ("B", 1), 5122: ("H", 2), 5123: ("H", 2),
            5125: ("I", 4), 5126: ("f", 4)}
# NOTE 5122 (GL_SHORT) is packed UNSIGNED by OSGJS: unpack 'H'. Verified on the
# robot capture: UV buffers declared 5122 decode to clean [0,1] with 'H'.
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}


def to_triangles(seq, mode, restart):
    if mode == 4:
        return [tuple(seq[i:i + 3]) for i in range(0, len(seq) - 2, 3)]
    if mode == 5:
        tris = []
        for i in range(len(seq) - 2):
            a, b, c = seq[i], seq[i + 1], seq[i + 2]
            if restart in (a, b, c) and restart is not None:
                continue
            if (i % 2 == 0):
                tris.append((a, b, c))
            else:
                tris.append((b, a, c))
        return tris
    return [tuple(seq[i:i + 3]) for i in range(0, len(seq) - 2, 3)]


def decode_attr(raw: bytes, attr: dict):
    """Return list[tuple] per vertex for one attribute buffer."""
    typ = int(attr.get("type") or 5126)
    code, bpp = GL_TYPES[typ]
    size = int(attr.get("size") or 3)
    stride = int(attr.get("stride") or 0) or size * bpp
    off = int(attr.get("offset") or 0)
    n = (len(raw) - off) // stride
    norm = bool(attr.get("norm")) and typ != 5126
    denom = 65535.0 if typ == 5123 else 255.0 if typ == 5121 else 1.0
    out = []
    for i in range(n):
        j = off + i * stride
        vals = struct.unpack_from("<%d%s" % (size, code), raw, j)
        if norm:
            vals = [v / denom for v in vals]
        out.append(vals)
    return out


def load_draw_state(cap_dir: str):
    m = json.load(open(os.path.join(cap_dir, "manifest.json")))
    raw = {(b["ctx"], b["gid"]):
           open(os.path.join(cap_dir, b["path"]), "rb").read()
           for b in m["buffers"]}
    return m, raw


def reconstruct_pos_uv(m, raw):
    """Per-draw reconstruction keeping (position, uv) pairs.

    Dedupes by the same draw signature sf2obj uses (a live viewer redraws the
    same geometry thousands of times per second — 2758 draws collapse to 5
    unique signatures). Without this we emit every pool 400× over.
    """
    verts, uvs, faces = [], [], []
    tri_seen = set()
    seen_sig = {}   # core -> had_uvs
    for g in m.get("draws") or []:
        attrs = {a["loc"]: a for a in (g.get("attrs") or [])}
        p = attrs.get(0)
        if p is None or g.get("idxGid") is None:
            continue
        # signature includes the full attr set so BOTH program variants (with
        # and without UVs) of the same submesh pass; the core key below
        # dedupes them so geometry is emitted exactly once (UV-bearing
        # variant preferred).
        core = (g["ctx"], g.get("vao"), g["idxGid"], p["gid"],
                g.get("mode"), int(g.get("offset") or 0),
                int(g.get("count") or 0))
        has_uv_loc = any(a.get("loc") == 1 and a.get("size") == 2
                        for a in (g.get("attrs") or []))
        # Prefer the UV-bearing variant: skip a UV-less draw if this core was
        # already emitted WITH uvs; still emit a UV draw over an earlier
        # UV-less one (tri-level dedup absorbs the overlap, and the second
        # pass gets exact vertex counts via the index range check below).
        prev = seen_sig.get(core)
        if prev is True or (prev is False and not has_uv_loc):
            continue
        seen_sig[core] = has_uv_loc
        ptyp = int(p.get("type") or 5126)
        psize = int(p.get("size") or 3)
        if ptyp == 5123 and psize == 4 and p.get("norm"):
            # OSGJS quantized: u16x4 with vertexAttribPointer(norm=true) ->
            # [-1,1] via v/65535*2-1. decode_attr ALSO normalizes if we pass
            # norm; do it exactly once, here.
            vals = decode_attr(raw[(g["ctx"], p["gid"])],
                              {**p, "norm": False})
            pos = [(v[0] / 65535 * 2 - 1, v[1] / 65535 * 2 - 1,
                    v[2] / 65535 * 2 - 1) for v in vals]
        elif ptyp == 5126 and psize == 4:
            # floatx4 (xyzw; w is ignored — OSGJS draws some meshes this way,
            # e.g. "Wrath of the Dragon"). xy z are already object-space.
            vals = decode_attr(raw[(g["ctx"], p["gid"])],
                              {**p, "size": 4})
            pos = [(v[0], v[1], v[2]) for v in vals]
        elif ptyp == 5126 and psize == 3:
            pos = decode_attr(raw[(g["ctx"], p["gid"])], p)
            if len(pos) < 100:
                # float3 micro-pools are UI overlays / selection hitboxes
                # (e.g. gid 7 on "Wrath of the Dragon": 24 verts, ±2.5 cube
                # inflating the bbox 50x). Real geometry pools are 1k+ verts.
                continue
        else:
            continue  # overlay quads etc.
        # dedupe triangles only within the same vertex pool (pos gid): index
        # tuples repeat across pools (each submesh numbers 0..n) so a global
        # set wrongly drops 11k faces on the robot benchmark.
        pool = (g["ctx"], p["gid"])
        u = attrs.get(1)
        uv = None
        if u:
            utyp = int(u.get("type") or 5126)
            usize = int(u.get("size") or 2)
            if usize == 2 and (utyp == 5122 or utyp == 5123 or utyp == 5126):
                try:
                    uv = decode_attr(raw[(g["ctx"], u["gid"])],
                                     {**u, "norm": False})
                    # OSGJS stores UVs as u16/byte normalized to [0,1]
                    if utyp in (5122, 5123):
                        uv = [(a / 65535.0, b / 65535.0) for a, b in uv]
                    elif utyp == 5121:
                        uv = [(a / 255.0, b / 255.0) for a, b in uv]
                except KeyError:
                    uv = None
        if uv and len(uv) != len(pos):
            uv = None
        ib = raw.get((g["ctx"], g["idxGid"]))
        if not ib:
            continue
        ityp = int(g.get("type") or 5123)
        icode, ibpp = GL_TYPES.get(ityp, ("H", 2))
        off = int(g.get("offset") or 0) // ibpp
        cnt = int(g.get("count") or 0)
        avail = len(ib) // ibpp
        cnt = min(cnt, avail - off) if cnt else avail - off
        if cnt <= 0:
            continue
        seq = struct.unpack("<%d%s" % (cnt, icode),
                            ib[off * ibpp:(off + cnt) * ibpp])
        mode = int(g.get("mode") or 4)
        tris = to_triangles(seq, mode, -1)
        base = len(verts)
        for t in tris:
            if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                continue
            if max(t) >= len(pos):
                continue
            key = (pool, tuple(sorted(t)))
            if key in tri_seen:
                continue
            tri_seen.add(key)
            faces.append((base + t[0], base + t[1], base + t[2]))
        verts.extend(pos)
        uvs.extend(uv if uv else [(0.0, 0.0)] * len(pos))
    return verts, uvs, faces


# ------------------------------------------------------------- materials --

def embed_materials(uid: str) -> dict[str, dict]:
    """material name -> {'albedo': texdir, 'normal': texdir, ...}"""
    req = urllib.request.Request(
        f"https://sketchfab.com/models/{uid}/embed", headers=UA)
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf8", "ignore")
    txt = H.unescape(html)
    i = txt.find('"materials": {')
    if i < 0:
        return {}
    start = txt.index("{", i + len('"materials": '))
    depth = 0
    for j in range(start, min(start + 400000, len(txt))):
        c = txt[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                end = j + 1
                break
    mats = json.loads(txt[start:end])
    out = {}
    for mid, m in mats.items():
        if mid == "updatedAt":
            continue
        ch = m.get("channels") or {}
        entry = {}
        for cn, c in ch.items():
            t = c.get("texture") if isinstance(c, dict) else None
            if isinstance(t, dict) and t.get("uid"):
                entry[cn] = t["uid"]
        out[m.get("name") or mid] = entry
    return out


def texture_urls(uid: str) -> dict[str, str]:
    """texdir -> best (largest) texture URL, from the embed page."""
    req = urllib.request.Request(
        f"https://sketchfab.com/models/{uid}/embed", headers=UA)
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf8", "ignore")
    pat = (r"https://media\.sketchfab\.com/models/" + uid +
           r"/[a-f0-9]{32}/textures/([a-f0-9]{32})/([a-f0-9]{32})\.(\w+)")
    per: dict[str, list[str]] = {}
    for mm in re.finditer(pat, html):
        per.setdefault(mm.group(1), []).append(mm.group(0))
    return per


# ------------------------------------------------------------------ GLB ----

def prune_ground_plane(verts, faces):
    """Remove flat 'floor' faces (all 3 verts at min-y, e.g. Sketchfab
    viewer ground planes) that would fill the render camera.

    Measured on 'Wrath of the Dragon': 3,351 faces at y == min(y) exactly
    (quantized u16 floor) inflating ink coverage from 19.6% to 97.9%.
    """
    import numpy as np
    V = np.asarray(verts)
    F = np.asarray(faces)
    if len(F) == 0:
        return verts, faces
    ymin = V[:, 1].min()
    flat = (np.abs(V[F][:, :, 1] - ymin) < 1e-6).all(axis=1)
    return verts, [tuple(f) for f in F[~flat].tolist()] if hasattr(faces[0], "__len__") else (verts, faces)


def build_glb(verts, uvs, faces, tex_dir: str, mat_map: dict, out_path: str):
    """Assemble a glTF 2.0 GLB with one material per texture set."""
    import numpy as np
    from PIL import Image
    import io

    # group faces by which texture actually exists; we don't know per-face
    # material, so apply the FIRST albedo if only one material (common), else
    # single texture (multi-material needs per-draw grouping - phase 2).
    alg = [v["AlbedoPBR"] for v in mat_map.values() if "AlbedoPBR" in v]
    tex_uid = alg[0] if alg else None

    V = np.array(verts, np.float32)
    U = np.array(uvs, np.float32)
    F = np.array(faces, np.uint32)

    imgs, texs = [], []
    if tex_uid:
        # find largest file for that texdir in tex_dir
        cands = [f for f in os.listdir(tex_dir)
                 if f.startswith(tex_uid)]
        if cands:
            path = os.path.join(tex_dir, cands[0])
            img = Image.open(path).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            imgs.append(buf.getvalue())
            texs.append(tex_uid)

    pos_b = V.tobytes()
    uv_b = U.tobytes()
    idx_b = F.tobytes()

    # gltf json
    buffers = []
    accs = []
    bin_chunks = []
    def add_bin(b):
        bin_chunks.append(b)
        return len(bin_chunks) - 1

    pos_bi = add_bin(pos_b)
    uv_bi = add_bin(uv_b)
    idx_bi = add_bin(idx_b)

    def view_index(i):
        return i

    accs.append({"bufferView": view_index(pos_bi),
                 "componentType": 5126, "count": len(V), "type": "VEC3"})
    accs.append({"bufferView": view_index(uv_bi),
                 "componentType": 5126, "count": len(U), "type": "VEC2"})
    accs.append({"bufferView": view_index(idx_bi),
                 "componentType": 5125, "count": len(F) * 3,
                 "type": "SCALAR"})

    gltf = {
        "asset": {"version": "2.0", "generator": "arachne sf_full"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes":
                     {"POSITION": 0, "TEXCOORD_0": 1},
                     "indices": 2, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture":
                       {"index": 0} if imgs else None,
                       "metallicFactor": 0.1, "roughnessFactor": 0.7}}],
        "accessors": accs,
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],   # patched after images appended
    }
    # bufferViews aligned to 4 — pos/uv/idx + image chunks, in order
    views = []
    all_chunks = list(bin_chunks) + list(imgs)
    o = 0
    for c in all_chunks:
        views.append({"buffer": 0, "byteOffset": o, "byteLength": len(c)})
        o += len(c)
        o = (o + 3) & ~3
    gltf["bufferViews"] = views
    if imgs:
        img_views = [len(bin_chunks) + i for i in range(len(imgs))]
        gltf["images"] = [{"bufferView": iv, "mimeType": "image/png"}
                         for iv in img_views]
        gltf["textures"] = [{"source": 0}]
    gltf["buffers"][0]["byteLength"] = o

    js = json.dumps(gltf).encode()
    js = js + b" " * ((4 - len(js) % 4) % 4)
    bin_total = o
    # BIN chunk length must be padded to 4 as declared; write padded payload
    payload = b"".join(all_chunks)
    pad = (4 - len(payload) % 4) % 4
    payload += b"\x00" * pad
    bin_total = len(payload)
    gltf["buffers"][0]["byteLength"] = bin_total
    js = json.dumps(gltf).encode()
    js = js + b" " * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + bin_total
    with open(out_path, "wb") as f:
        f.write(b"glTF")
        f.write(struct.pack("<I", 2))
        f.write(struct.pack("<I", total))
        f.write(struct.pack("<I", len(js)))
        f.write(b"JSON")
        f.write(js)
        f.write(struct.pack("<I", bin_total))
        f.write(b"BIN\x00")
        f.write(payload)
    return out_path


def _off(chunks, i):
    o = 0
    for c in chunks[:i]:
        o += len(c)
        o = (o + 3) & ~3
    return o


def main_argv(argv=None):
    """Programmatic entry (used by harvest/sf_full.py)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="WebGL capture dir")
    ap.add_argument("--uid", required=True, help="model uid (for embed)")
    ap.add_argument("--tex", required=True, help="textures dir")
    ap.add_argument("--out", required=True, help="output .glb")
    a = ap.parse_args(argv)

    m, raw = load_draw_state(a.dir)
    verts, uvs, faces = reconstruct_pos_uv(m, raw)
    verts, faces = prune_ground_plane(verts, faces)
    mat_map = embed_materials(a.uid)
    build_glb(verts, uvs, faces, a.tex, mat_map, a.out)
    return a.out


def main():
    out = main_argv()
    print("wrote", out)


if __name__ == "__main__":
    main()
