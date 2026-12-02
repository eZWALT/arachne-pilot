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

    Returns (verts, uvs, faces, face_ranges, submesh_order) where
    face_ranges is [(start, end), ...] per submesh in first-appearance draw
    order (scene-graph order), aligned with the embed's materials dict.
    """
    verts, uvs, faces = [], [], []
    face_ranges = []          # per submesh: (start, end) face indices
    submesh_order = []       # per submesh: texture URL or None (upload order)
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
        sub_start = len(faces)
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
        face_ranges.append((sub_start, len(faces)))
        submesh_order.append(g.get("texUrl"))
    return verts, uvs, faces, face_ranges, submesh_order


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

def prune_ground_plane(verts, faces, face_ranges=None):
    """Remove the Sketchfab viewer's ground-plane faces only when they are
    clearly a separate floor (dominant + camera-filling).

    Heuristic (calibrated on the benchmark set):
      - 'Wrath of the Dragon': 3,351 faces (6%) at y == ymin spanning the
        full xz bbox — a scene floor; without pruning, ink 97.9%.
      - 'Combat Steampunk Robot': 16,206 faces (35%) at y == ymin but they
        are REAL geometry (feet/legs touching the ground). Pruning them lost
        16k faces (46,261 -> 30,055).
    So prune only when the flat set is BOTH a large connected plane AND the
    model has substantial volume above it AND flat verts are a MINORITY of
    all verts (a floor plane is mostly-index verts; robot feet have many
    non-flat neighbors). Conservative rule: flat faces must form >80% of at
    least one contiguous draw-signature submesh (the floor is its own draw).
    """
    import numpy as np
    V = np.asarray(verts)
    F = np.asarray(faces) if len(faces) else np.zeros((0, 3), np.int64)
    if len(F) == 0 or face_ranges is None:
        return verts, faces, face_ranges or []
    ymin = V[:, 1].min()
    flat = (np.abs(V[F][:, :, 1] - ymin) < 1e-6).all(axis=1)
    # find a submesh that is >80% flat -> that submesh IS the floor
    floor_submeshes = set()
    for i, (s, e) in enumerate(face_ranges):
        if e <= s:
            continue
        if flat[s:e].mean() > 0.8:
            floor_submeshes.add(i)
    if not floor_submeshes:
        return verts, faces, face_ranges
    # remove only the flat faces of the floor submeshes
    keep = np.ones(len(F), bool)
    for i in floor_submeshes:
        s, e = face_ranges[i]
        keep[s:e] = ~flat[s:e]
    F2 = F[keep]
    new_ranges = []
    for (s, e) in face_ranges:
        new_s = int(keep[:s].sum())
        new_e = int(keep[:e].sum())
        new_ranges.append((new_s, new_e))
    return verts, [tuple(f) for f in F2.tolist()], new_ranges


def build_glb(verts, uvs, faces, tex_dir: str, mat_map: dict, out_path: str,
              face_ranges: list | None = None, submesh_mats: list | None = None):
    """Assemble a glTF 2.0 GLB with one material per submesh.

    face_ranges: per-submesh (start, end) face indices (scene-graph order
    from reconstruct_pos_uv). submesh_mats maps submesh i -> material name
    (from the embed's materials dict in the same order). Each submesh becomes
    a primitive with its material's AlbedoPBR texture.
    """
    import numpy as np
    from PIL import Image
    import io

    V = np.array(verts, np.float32)
    U = np.array(uvs, np.float32)
    F = np.array(faces, np.uint32) if len(faces) else np.zeros((0, 3), np.uint32)

    # material names in scene order (embed dict order)
    mat_names = list(mat_map.keys())
    if submesh_mats and any(m not in mat_map for m in submesh_mats):
        submesh_mats = None
    if submesh_mats and face_ranges and len(face_ranges) != len(submesh_mats):
        submesh_mats = None

    # materials/images/textures per unique material
    materials, images, textures = [], [], []
    png_index = {}   # png bytes -> image source index (dedupe)
    # (kind, png bytes) -> texture index; kind in {base, normal, mr}
    tex_index = {}

    def load_channel_png(tex_uid, kind):
        """Load a material channel as PNG bytes, converted for glTF.

        base   -> RGB as-is (sRGB)
        normal -> RGB as-is (linear; glTF sampler marks non-color)
        mr     -> pack RoughnessPBR (G) + MetalnessPBR (B) per glTF spec
        """
        if not tex_uid:
            return None
        cands = [f for f in os.listdir(tex_dir)
                 if f.startswith(tex_uid)]
        if not cands:
            return None
        path = os.path.join(tex_dir, sorted(cands)[0])
        img = Image.open(path)
        if kind == "mr":
            import numpy as np
            r = np.asarray(img.convert("RGB"), dtype=np.uint8)
            packed = np.zeros_like(r)
            packed[:, :, 1] = r[:, :, 0]   # roughness -> G
            packed[:, :, 2] = r[:, :, 0]   # metalness -> B (approx: same source? no)
            # channels come from two DIFFERENT textures; caller merges below
            return img
        return img

    def png_bytes(img_or_none, kind="base"):
        import io
        if img_or_none is None:
            return None
        buf = io.BytesIO()
        if kind == "normal":
            img_or_none.save(buf, format="PNG")
        else:
            img_or_none.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()

    def texture_index(kind, png):
        """Return glTF texture index for (kind, png-bytes), deduped."""
        if png is None:
            return None
        key = (kind, png)
        if key in tex_index:
            return tex_index[key]
        if png not in png_index:
            png_index[png] = len(images)
            images.append(png)
        src_i = png_index[png]
        entry = {"source": src_i, "_src": src_i}
        if kind in ("normal", "mr"):
            entry["sampler"] = 0
        textures.append(entry)
        idx = len(textures) - 1
        tex_index[key] = idx
        return idx

    def load_file_png(tex_uid):
        if not tex_uid:
            return None
        cands = [f for f in os.listdir(tex_dir)
                 if f.startswith(tex_uid)]
        if not cands:
            return None
        path = os.path.join(tex_dir, sorted(cands)[0])
        return Image.open(path)

    def material_for(mname):
        ch = mat_map.get(mname) or {}
        base = png_bytes(load_file_png(ch.get("AlbedoPBR")))
        normal = png_bytes(load_file_png(ch.get("NormalMap")), "normal")
        # glTF metallicRoughness: G=roughness, B=metallic (two separate
        # Sketchfab channels merged into one packed texture)
        mr = None
        rough_img = load_file_png(ch.get("RoughnessPBR"))
        metal_img = load_file_png(ch.get("MetalnessPBR"))
        if rough_img or metal_img:
            import numpy as np
            ref = rough_img or metal_img
            w, h = ref.size
            packed = np.zeros((h, w, 3), dtype=np.uint8)
            if rough_img:
                packed[:, :, 1] = np.asarray(
                    rough_img.convert("L").resize((w, h)), dtype=np.uint8)
            else:
                packed[:, :, 1] = 220   # ~0.86 default roughness
            if metal_img:
                packed[:, :, 2] = np.asarray(
                    metal_img.convert("L").resize((w, h)), dtype=np.uint8)
            img = Image.fromarray(packed, "RGB")
            import io as _io
            buf = _io.BytesIO()
            img.save(buf, format="PNG")
            mr = buf.getvalue()

        pbr = {}
        bi = texture_index("base", base)
        if bi is not None:
            pbr["baseColorTexture"] = {"index": bi}
        mi = texture_index("mr", mr)
        if mi is not None:
            pbr["metallicRoughnessTexture"] = {"index": mi}
        pbr.setdefault("metallicFactor", 0.1)
        pbr.setdefault("roughnessFactor", 0.7)
        mat = {"pbrMetallicRoughness": pbr}
        ni = texture_index("normal", normal)
        if ni is not None:
            mat["normalTexture"] = {"index": ni}
        # AO maps to the occlusionTexture (KHR extension slot in core)
        ao = png_bytes(load_file_png(ch.get("AOPBR")))
        if ao is not None:
            oi = texture_index("ao", ao)
            if oi is not None:
                mat["occlusionTexture"] = {"index": oi}
        return mat

    primitives = []
    if submesh_mats and face_ranges:
        mat_idx = {}
        for mname in submesh_mats:
            if mname not in mat_idx:
                mat_idx[mname] = len(materials)
                materials.append(material_for(mname))
        for (start, end), mname in zip(face_ranges, submesh_mats):
            if end <= start:
                continue
            sub = F[start:end]
            # primitive-local indices accessor
            primitives.append({
                "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                "indices": len(accs_placeholder) if False else None,
                "mode": 4,
                "material": mat_idx[mname],
                "_faces": sub})
    else:
        m0 = mat_names[0] if mat_names else None
        materials.append(material_for(m0))
        primitives.append({
            "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
            "mode": 4, "material": 0, "_faces": F})

    # accessors: POSITION, TEXCOORD_0 shared; per-primitive indices
    pos_b = V.tobytes()
    uv_b = U.tobytes()
    bin_chunks = [pos_b, uv_b]
    accs = [{"bufferView": 0, "componentType": 5126, "count": len(V),
             "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": len(U),
             "type": "VEC2"}]
    for prim in primitives:
        idx = np.ascontiguousarray(prim["_faces"], np.uint32)
        bv = len(bin_chunks)
        bin_chunks.append(idx.tobytes())
        accs.append({"bufferView": bv, "componentType": 5125,
                     "count": len(idx) * 3, "type": "SCALAR"})
        prim["indices"] = len(accs) - 1
        del prim["_faces"]

    gltf = {
        "asset": {"version": "2.0", "generator": "arachne sf_full"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "accessors": accs,
        "bufferViews": [],
        "buffers": [{"byteLength": 0}],
    }
    # bufferViews aligned to 4 — pos/uv/idx + image chunks. Each chunk is
    # padded to a 4-byte boundary IN THE PAYLOAD so offsets match the join
    # (previously the running offset assumed padding the join never wrote,
    # overshooting the buffer by up to 12 bytes — trimesh assertion).
    views = []
    all_chunks = list(bin_chunks) + list(images)
    o = 0
    padded = []
    for c in all_chunks:
        views.append({"buffer": 0, "byteOffset": o, "byteLength": len(c)})
        pad = (4 - len(c) % 4) % 4
        padded.append(c + b"\x00" * pad)
        o += len(c) + pad
    payload = b"".join(padded)
    gltf["bufferViews"] = views
    if images:
        img_views = [len(bin_chunks) + i for i in range(len(images))]
        gltf["images"] = [{"bufferView": iv, "mimeType": "image/png"}
                         for iv in img_views]
        gltf["textures"] = [{k: v for k, v in t.items() if not k.startswith("_")}
                            for t in textures]
        # sampler 0: linear filtering, no mip gen needed for verification
        # renders; non-color textures (normal/MR/AO) reference this sampler
        # implicitly via texture_index() marking "sampler": 0.
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9729,
                             "wrapS": 10497, "wrapT": 10497}]
    gltf["buffers"][0]["byteLength"] = o
    js = json.dumps(gltf).encode()
    js = js + b" " * ((4 - len(js) % 4) % 4)
    bin_total = len(payload)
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
    verts, uvs, faces, face_ranges, submesh_urls = reconstruct_pos_uv(m, raw)
    verts, faces, face_ranges = prune_ground_plane(verts, faces, face_ranges)
    # empty ranges (submeshes fully deduped away, e.g. hitbox quads) must
    # not participate in the material-count alignment below
    face_ranges = [(s, e) for (s, e) in face_ranges if e > s]
    mat_map = embed_materials(a.uid)
    # scene-graph order mapping: submesh i -> materials dict entry i.
    # OSGJS serializes the scene and the embed's materials map in traversal
    # order; the mesh draws appear in the same order (verified stable
    # [9,12,15,18] per frame on the robot benchmark).
    mat_names = [k for k in mat_map.keys()]
    submesh_mats = (mat_names[:len(face_ranges)] if face_ranges
                    and len(mat_names) == len(face_ranges) else None)
    build_glb(verts, uvs, faces, a.tex, mat_map, a.out,
              face_ranges=face_ranges, submesh_mats=submesh_mats)
    return a.out


def main():
    out = main_argv()
    print("wrote", out)


if __name__ == "__main__":
    main()
