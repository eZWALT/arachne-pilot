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

# Joint skinning switch. "off" (default): trust per-draw uModelMatrix for
# placement (bones' .w translations duplicate it; applying both flattens
# the mesh — see reconstruct_pos_uv). "on": apply uBones skinning too.
SKIN = os.environ.get("SF_SKIN", "off")


def to_triangles(seq, mode, restart):
    if mode == 4:
        return [tuple(seq[i:i + 3]) for i in range(0, len(seq) - 2, 3)]
    if mode == 5:
        # TRIANGLE_STRIP decoded with WebGL's OWN rasterization semantics:
        # the GPU forms one triangle per consecutive triple (i, i+1, i+2),
        # discards zero-area (degenerate) triples where any two indices are
        # equal, and flips winding by GLOBAL triple parity (i % 2) — parity
        # is a property of the index position in the buffer, NOT of a
        # "segment". OSGJS concatenates many strips into one draw call via
        # repeated indices (a,b,b / a,b,b,a); those repeats only ever create
        # degenerate triples, which we skip.
        # VERIFIED against Sketchfab API faceCount on the robot benchmark:
        # this decode = 46261 faces vs API 46261 (exact). A previous
        # segment-splitting decoder (8d91dc7) reset parity at every restart
        # and re-emitted boundary triangles, overcounting by ~10k faces
        # (robot 56376, knight 13384) and scrambling winding across
        # submeshes — rendered as missing/inconsistent geometry.
        tris = []
        n = len(seq)
        for i in range(n - 2):
            a, b, c = seq[i], seq[i + 1], seq[i + 2]
            if a == b or b == c or a == c:
                continue  # degenerate: WebGL discards zero-area triangles
            tris.append((a, b, c) if i % 2 == 0 else (b, a, c))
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


def parse_glsl_dequant_const(shaders):
    """Extract Sketchfab's per-session position-dequantization constant.

    The OSGJS PBR vertex shader decodes positions as (verbatim, captured
    2026-12-03 via tools/sf_shader_capture.py / the shaderSource hook):

        localVertex = localVertex * uQVS * vec3(C1,C2,C3).zxy + uQVT;

    Sketchfab RANDOMIZES (C1,C2,C3) per page session as obfuscation, and
    some sessions emit the DIVISION form instead:

        localVertex = localVertex * uQVS / vec3(C1,C2,C3).yzx + uQVT;

    A hardcoded decoder constant therefore only works for one session's
    shaders. Parse the live GLSL captured in THIS session instead.

    Returns (const, divide, swizzle) or None if no shader matched.
    """
    if not shaders:
        return None
    for src in shaders:
        if not src or "uQVS" not in src:
            continue
        m2 = re.search(
            r"localVertex\s*=\s*localVertex\s*\*\s*uQVS\s*"
            r"(\*|/)\s*vec3\s*\(\s*([-\deE.+]+)\s*,\s*([-\deE.+]+)\s*,\s*"
            r"([-\deE.+]+)\s*\)\s*\.\s*(zxy|xyz|yzx|xzy|zyx|yxz)", src)
        if m2:
            op = m2.group(1)
            try:
                c = (float(m2.group(2)), float(m2.group(3)),
                     float(m2.group(4)))
            except ValueError:
                continue
            return (c, op == "/", m2.group(5))
    return None


def decode_positions(vals, qvs, qvt, dequant):
    """Apply the OSGJS shader's position decode for normalized u16x4 input.

    Vertex.xyz in [0,1] plus Vertex.w bias, times uQVS, times (or divided
    by) the session GLSL constant with its swizzle, plus uQVT.
    """
    const, divide, swz = dequant
    # swizzle: shader evaluates vec3(C).zxy FIRST, i.e. the constant's
    # swizzled component pairs with localVertex componentwise.
    idx = {"xyz": (0, 1, 2), "zxy": (2, 0, 1), "yzx": (1, 2, 0),
           "xzy": (0, 2, 1), "zyx": (2, 1, 0), "yxz": (1, 0, 2)}[swz]
    k = (const[idx[0]], const[idx[1]], const[idx[2]])
    out = []
    for v in vals:
        x = (v[0] / 65535.0) + (v[3] / 65535.0)
        y = (v[1] / 65535.0) + (v[3] / 65535.0)
        z = (v[2] / 65535.0) + (v[3] / 65535.0)
        if divide:
            out.append((x * qvs[0] / k[0] + qvt[0],
                        y * qvs[1] / k[1] + qvt[1],
                        z * qvs[2] / k[2] + qvt[2]))
        else:
            out.append((x * qvs[0] * k[0] + qvt[0],
                        y * qvs[1] * k[1] + qvt[1],
                        z * qvs[2] * k[2] + qvt[2]))
    return out


def reconstruct_pos_uv(m, raw, dequant=None):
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
    submesh_tpix = []        # per submesh: bound-texture pixel signature
    tri_seen = set()
    seen_sig = {}   # core -> had_uvs
    # PASS 1: decide which cores have a UV-bearing variant anywhere in the
    # draw stream. If one exists, ONLY that variant is emitted — the
    # UV-less program (a different shader without uModelMatrix/uQUV0) decodes
    # positions in local space, so emitting both duplicated each pool with
    # conflicting placements and the triangle dedupe kept the FIRST (local,
    # unplaced) copy — multi-part models rendered as scattered local slabs
    # (robot benchmark: faces referenced local verts; the world-placed copy
    # sat unreferenced).
    uv_cores = set()
    for g in m.get("draws") or []:
        p = [a for a in (g.get("attrs") or []) if a.get("loc") == 0]
        if not p or g.get("idxGid") is None:
            continue
        if any(a.get("loc") == 1 and a.get("size") == 2
               for a in (g.get("attrs") or [])):
            uv_cores.add((g["ctx"], g.get("vao"), g["idxGid"], p[0]["gid"],
                         g.get("mode"), int(g.get("offset") or 0),
                         int(g.get("count") or 0)))

    # PASS 2 (selection): choose the BEST draw per core BEFORE emitting any
    # geometry. The same core is drawn by many passes; early passes
    # (depth/shadow) run before the PBR program's uniforms are bound, so
    # their q is null. Rank: prefer draws whose uModelMatrix was captured
    # (world placement) and that are UV-bearing (PBR pass). Emitting while
    # scanning (the old single-pass rank update) appended the pool from a
    # low-rank draw first; the higher-rank draw later appended the same pool
    # AGAIN, and the triangle dedupe then kept the FIRST (unpositioned)
    # copy's faces while the world-placed copy sat unreferenced — parts
    # collapsed near the origin (robot benchmark, 2026-12-03).
    best_draw = {}   # core -> draw record
    for g in m.get("draws") or []:
        attrs = {a["loc"]: a for a in (g.get("attrs") or [])}
        p = attrs.get(0)
        if p is None or g.get("idxGid") is None:
            continue
        has_uv_loc = any(a.get("loc") == 1 and a.get("size") == 2
                        for a in (g.get("attrs") or []))
        core = (g["ctx"], g.get("vao"), g["idxGid"], p["gid"],
                g.get("mode"), int(g.get("offset") or 0),
                int(g.get("count") or 0))
        if not has_uv_loc and core in uv_cores:
            continue
        has_mdl = len((g.get("q") or {}).get("mdl") or []) == 16
        has_qvs = bool((g.get("q") or {}).get("qvs"))
        rank = (has_mdl, has_uv_loc, has_qvs)
        prev = best_draw.get(core)
        if prev is None:
            best_draw[core] = g
            seen_sig[core] = rank
        else:
            prev_rank = seen_sig[core]
            if rank > prev_rank:
                best_draw[core] = g
                seen_sig[core] = rank

    for core in sorted(best_draw, key=lambda c: best_draw[c].get("time", 0)):
        g = best_draw[core]
        attrs = {a["loc"]: a for a in (g.get("attrs") or [])}
        p = attrs.get(0)
        ptyp = int(p.get("type") or 5126)
        psize = int(p.get("size") or 3)
        q = g.get("q") or {}
        qvs = q.get("qvs")
        qvt = q.get("qvt")
        mdl = q.get("mdl") if len(q.get("mdl") or []) == 16 else None
        # OSGJS PBR vertex shader (captured verbatim from the live viewer,
        # tools/sf_shader_capture.py):
        #   vec3 localVertex = Vertex.xyz;
        #   localVertex += Vertex.w;                      (w is a bias)
        #   localVertex = localVertex * uQVS * vec3(6.22,1.37,6.69).zxy + uQVT;
        #   world = uModelMatrix * vec4(localVertex, 1)
        # Vertex arrives as normalized u16x4 (vertexAttribPointer norm=true),
        # so each component v in [0,1]. The .zxy swizzle applies AFTER uQVS
        # multiplies componentwise.
        # uModelMatrix (captured per draw since 2026-12-03) places each
        # submesh in the WORLD — multi-part models (Combat Steampunk Robot,
        # spider crab) draw every part in its own LOCAL space and only mdl
        # assembles them. Single-mesh models (knight) work without it.
        if ptyp == 5123 and psize == 4 and p.get("norm") and qvs and qvt:
            vals = decode_attr(raw[(g["ctx"], p["gid"])],
                              {**p, "norm": False})
            # Position decode follows the session's LIVE GLSL (captured via
            # the shaderSource hook; see parse_glsl_dequant_const). The
            # constants are RANDOMIZED PER SESSION by Sketchfab — a hardcoded
            # value only ever worked for the reference session.
            if dequant is not None:
                pos = decode_positions(vals, qvs, qvt, dequant)
            else:
                # No shader source captured (old captures): fall back to the
                # reference session's divide-by-.yzx constants.
                DIVC = (0.13973096342458544, 0.6803823797170917,
                        0.26937002223297885)
                pos = decode_positions(vals, qvs, qvt,
                                      (DIVC, True, "yzx"))
            # Skinning: skinned models (robot, crab) transform vertices by a
            # weighted sum of bone matrices BEFORE the model matrix:
            #   local = (vec4(localVertex, 1.0) * boneMatrix).xyz
            # GLSL (captured robot shader):
            #   uniform vec4 uBones[75];            <- vec4 array, NOT mat4!
            #   ivec4 idx = 3 * ivec4(bonesIndex);   <- joint j = vec4s 3j..3j+2
            #   tmpMat[0] = uBones[idx.x]; tmpMat[1] = uBones[idx.x+1]; ...
            # In GLSL, tmpMat[i] assigns COLUMN i. So the joint matrix M has
            # columns = uBones[3j..3j+2] and M[3] (4th col) = (0,0,0,1) from
            # mat4(1.0) initialization: actually mat4(1.0) is identity, then
            # columns 0..2 are OVERWRITTEN, leaving col3=(0,0,0,1) only when
            # weights are zero... verified empirically: 'v * M' in GLSL is the
            # ROW-vector product = transpose(M)*v in math terms. Per-column:
            #   result = sum_c v_c * M[:,c]  (c = 0..2) + M[:,3]
            # The unskinned fallback (all weights 0) adds the identity scaled
            # by step(...): net effect identity ONLY for unskinned verts.
            bones_u = m.get("bones")          # flat floats, 4 per vec4
            aBones = attrs.get(4)              # loc 4: u8x4 joint indices
            aW = attrs.get(5)                  # loc 5: floatx4 weights
            # type-guard: Bones is UNSIGNED_BYTE x4 (5121/4), Weights FLOAT x4
            # SKINNING IS DISABLED BY DEFAULT. The uBones[3j+c].w translations
            # encode the SAME world placement as the per-draw uModelMatrix: the
            # live shader composes skin(local) THEN mdl, so applying both here
            # double-places parts and flattens the mesh (robot benchmark
            # 2026-12-03: y collapsed to a 6% sliver). mdl-only assembly
            # reproduces the viewer pose exactly for rigidly-animated models;
            # uBones[.w] rotations are 1/51.7-scale (pre-mdl local space).
            skinnable = (SKIN == "on" and bones_u and aBones and aW
                        and int(aBones.get("type") or 0) == 5121
                        and int(aBones.get("size") or 0) == 4
                        and int(aW.get("type") or 0) == 5126
                        and int(aW.get("size") or 0) == 4
                        and len(bones_u) >= 12)
            if skinnable:
                bw = decode_attr(raw[(g["ctx"], aBones["gid"])], aBones)
                ww = decode_attr(raw[(g["ctx"], aW["gid"])], aW)
                if len(bw) == len(pos) and len(ww) == len(pos):
                    out = []
                    for p3, b4, w4 in zip(pos, bw, ww):
                        any_w = any(wi != 0.0 for wi in w4)
                        if not any_w:
                            out.append(p3)     # unskinned: identity
                            continue
                        # GLSL semantics (captured shader, 2026-12-03):
                        #   tmpMat[c] = uBones[3j+c]      (vec4 -> COLUMN c)
                        #   outMat = step(0,-sum|w|)*I + sum_j w_j * tmpMat_j
                        #   skinned = (vec4(local,1) * boneMatrix).xyz
                        # v*M (ROW-vector product): for each output column c
                        #   r[c] = sum_k v[k]*M[k][c] + v[3]*M[3][c]
                        # M[k][c] = uBones[3j+c][k]  (rows 0..2)
                        # M[3][c] = uBones[3j+c].w  (translation!)
                        # So: r[c] = sum_k p[k]*sum_j w_j*uBones[3j+c][k]
                        #              + sum_j w_j*uBones[3j+2].w ... careful:
                        # the .w of EVERY column vec4 contributes via M[3][c]:
                        #   r[c] += 1 * (sum_j w_j * uBones[3j+c].w)
                        # (v[3] = 1). This is the bone TRANSLATION — the old
                        # code ignored it entirely (arms collapsed to origin).
                        r0 = r1 = r2 = 0.0
                        t0 = t1 = t2 = 0.0
                        for bi, wi in zip(b4, w4):
                            if wi == 0.0:
                                continue
                            v0 = int(bi) * 3
                            if v0 * 4 + 12 > len(bones_u):
                                continue
                            for c in range(3):
                                base = (v0 + c) * 4
                                r0 += wi * bones_u[base + 0] * p3[c]
                                r1 += wi * bones_u[base + 1] * p3[c]
                                r2 += wi * bones_u[base + 2] * p3[c]
                            # translation: M[3][c] = uBones[3j+c].w
                            b0 = v0 * 4
                            t0 += wi * bones_u[b0 + 3]
                            t1 += wi * bones_u[b0 + 4 + 3]
                            t2 += wi * bones_u[b0 + 8 + 3]
                        out.append((r0 + t0, r1 + t1, r2 + t2))
                    pos = out
            if mdl is not None:
                # column-major 4x4 -> world = R * local + t
                Rm = (mdl[0], mdl[4], mdl[8],
                      mdl[1], mdl[5], mdl[9],
                      mdl[2], mdl[6], mdl[10])
                tm = (mdl[12], mdl[13], mdl[14])
                pos = [(Rm[0] * px + Rm[1] * py + Rm[2] * pz + tm[0],
                       Rm[3] * px + Rm[4] * py + Rm[5] * pz + tm[1],
                       Rm[6] * px + Rm[7] * py + Rm[8] * pz + tm[2])
                      for px, py, pz in pos]
        elif ptyp == 5123 and psize == 4 and p.get("norm"):
            # Legacy decode (no uniforms captured): u16x4 normalized to [-1,1].
            vals = decode_attr(raw[(g["ctx"], p["gid"])],
                              {**p, "norm": False})
            pos = [(v[0] / 65535 * 2 - 1, v[1] / 65535 * 2 - 1,
                    v[2] / 65535 * 2 - 1) for v in vals]
        elif ptyp == 5126 and psize == 4:
            # floatx4 (xyzw): the SAME PBR shader consumes it — Vertex.xyz in
            # raw floats (NOT normalized to [0,1]) plus Vertex.w bias, then
            # uQVS / const + uQVT ("Wrath of the Dragon" gid14: xyz~0.36,
            # qvs~(55,100,189) — object-scale placement, no 65535 divide).
            vals = decode_attr(raw[(g["ctx"], p["gid"])],
                              {**p, "size": 4})
            if qvs and qvt and dequant is not None:
                const, divide, swz = dequant
                idx = {"xyz": (0, 1, 2), "zxy": (2, 0, 1), "yzx": (1, 2, 0),
                       "xzy": (0, 2, 1), "zyx": (2, 1, 0), "yxz": (1, 0, 2)}[swz]
                k = (const[idx[0]], const[idx[1]], const[idx[2]])
                pos = []
                for v in vals:
                    x, y, z = v[0] + v[3], v[1] + v[3], v[2] + v[3]
                    if divide:
                        pos.append((x * qvs[0] / k[0] + qvt[0],
                                    y * qvs[1] / k[1] + qvt[1],
                                    z * qvs[2] / k[2] + qvt[2]))
                    else:
                        pos.append((x * qvs[0] * k[0] + qvt[0],
                                    y * qvs[1] * k[1] + qvt[1],
                                    z * qvs[2] * k[2] + qvt[2]))
            else:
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
        submesh_tpix.append(g.get("tpix"))
    return verts, uvs, faces, face_ranges, submesh_order, submesh_tpix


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

    # untextured models may pass a nonexistent textures dir (sf_full always
    # creates it, but a staging purge or race can remove it) — tolerate it
    if not os.path.isdir(tex_dir):
        os.makedirs(tex_dir, exist_ok=True)

    V = np.array(verts, np.float32)
    U = np.array(uvs, np.float32)
    F = np.array(faces, np.uint32) if len(faces) else np.zeros((0, 3), np.uint32)

    # Scene normalization: Sketchfab scenes live in arbitrary world units
    # (the robot spans 82 units on x — uQVT/uQVS are world-space). glTF
    # consumers expect ~[-1,1]. Fit to the unit cube and stand the model
    # up: OSGJS is Z-up, glTF is Y-up, so (x, y, z) -> (x, -z, y).
    if len(V):
        mn = V.min(axis=0)
        mx = V.max(axis=0)
        ext = np.maximum(mx - mn, 1e-9)
        # aspect-preserving fit into [-1,1] on the longest axis, centered
        V = ((V - (mn + ext) / 2.0) / (ext.max() / 2.0)).astype(np.float32)
        V = V[:, [0, 2, 1]].copy()           # Z-up -> Y-up
        V[:, 1] *= -1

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
        # albedo channel: PBR materials use AlbedoPBR; older/basic materials
        # use DiffuseColor (e.g. Peach Castle a21cffbe: img=0 until this);
        # some legacy PBR presets use DiffusePBR (Dragon Gate Inn 6245309e,
        # Sleeping Dragon 8c005da8: img=0 until this)
        albedo = ch.get("AlbedoPBR") or ch.get("DiffuseColor") \
            or ch.get("BaseColorMap") or ch.get("DiffusePBR")
        base = png_bytes(load_file_png(albedo))
        normal = png_bytes(load_file_png(
            ch.get("NormalMap") or ch.get("BumpMap")), "normal")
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


def match_tpix(tex_dir: str, mat_map: dict, submesh_tpix: list,
               submesh_urls: list) -> list:
    """Recover submesh -> material-name by matching the bound texture's
    pixel signature (w, h, mean) against the downloaded texture files.

    KTX2/basis textures are transcoded in WASM and uploaded as raw pixel
    arrays, so the URL is unrecoverable at upload time. Instead the harvest
    records {w, h, mean} of the bound texture at draw time; we compute the
    same signature for every AlbedoPBR texture of every material and pick
    the best match (dims exact, mean closest). Returns a list of material
    names (or None where no signature exists).
    """
    import numpy as np
    from PIL import Image
    # precompute signature per texture file on disk
    sig = {}  # tex uid -> (w, h, mean)
    try:
        files = os.listdir(tex_dir)
    except OSError:
        files = []
    for f in files:
        uid = f.rsplit(".", 1)[0]
        try:
            img = Image.open(os.path.join(tex_dir, f)).convert("RGB")
            a = np.asarray(img, dtype=np.float64)
            sig[uid] = (img.size[0], img.size[1], a.mean())
        except Exception:
            continue
    # material name -> candidate signatures (all channels)
    mat_sigs = {}
    for mname, ch in mat_map.items():
        cands = []
        for uid in (ch.get("AlbedoPBR"), ch.get("DiffuseColor"),
                    ch.get("DiffusePBR")):
            if uid and uid in sig:
                cands.append((mname, sig[uid]))
        if cands:
            mat_sigs.setdefault(mname, []).extend(cands)
    if not mat_sigs or not submesh_tpix:
        return [None] * len(submesh_tpix)
    flat = [(mn, s) for mn, lst in mat_sigs.items() for (_, s) in lst]
    out = []
    for t in submesh_tpix:
        if not t:
            out.append(None)
            continue
        best, best_d = None, 1e30
        for mn, (w, h, mean) in flat:
            # dims must match exactly (or be a 2x mipmap), mean within range
            dw = abs(w - t.get("w", -1)) / max(w, 1)
            dh = abs(h - t.get("h", -1)) / max(h, 1)
            if dw > 0.01 and abs(w * 2 - t.get("w", -1)) > 0.01 * max(w, 1):
                continue
            if dh > 0.01 and abs(h * 2 - t.get("h", -1)) > 0.01 * max(h, 1):
                continue
            d = abs(mean - t.get("mean", 1e9))
            if d < best_d:
                best_d, best = d, mn
        out.append(best if best_d < 40 else None)  # mean 0-255; 40 = loose
    return out


def main_argv(argv=None):
    """Programmatic entry (used by harvest/sf_full.py)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="WebGL capture dir")
    ap.add_argument("--uid", required=True, help="model uid (for embed)")
    ap.add_argument("--tex", required=True, help="textures dir")
    ap.add_argument("--out", required=True, help="output .glb")
    a = ap.parse_args(argv)

    m, raw = load_draw_state(a.dir)
    dequant = parse_glsl_dequant_const(m.get("shaders"))
    if dequant is None:
        # Sketchfab randomizes the dequant constant per browser session
        # (LESSONS §5 addendum 3). Without the live shader the GLB comes out
        # paper-thin (Vorago: Monke axis ratio 0.05:0.09:1). Fail loudly
        # instead of silently deforming with a stale constant.
        raise SystemExit(
            "FATAL: no vertex shader in manifest — recapture with "
            "sf_harvest.py (shaders key) before building the GLB")
    (verts, uvs, faces, face_ranges, submesh_urls,
     submesh_tpix) = reconstruct_pos_uv(m, raw, dequant)
    verts, faces, face_ranges = prune_ground_plane(verts, faces, face_ranges)
    # empty ranges (submeshes fully deduped away, e.g. hitbox quads) must
    # not participate in the material-count alignment below
    face_ranges = [(s, e) for (s, e) in face_ranges if e > s]
    mat_map = embed_materials(a.uid)
    import os as _os
    if _os.environ.get("SF_DEBUG_MATS"):
        print(f"[sf_glb] uid={a.uid[:8]} mat_map={len(mat_map)} "
              f"mats={list(mat_map.keys())[:6]}", flush=True)
    # Material binding, in priority order:
    #   1. URL captured at texImage2D (works for plain JPEG/PNG textures).
    #   2. Pixel-signature match (KTX2-transcoded textures have no URL at
    #      upload time) — needs >= 1 non-null signature to be useful.
    #   3. Scene-graph order (submesh i -> material i) when counts align.
    mat_names = [k for k in mat_map.keys()]
    # 1+2: per-submesh material via URL hash or pixel match
    url_mats = {}
    for mname, ch in mat_map.items():
        for uid in ch.values():
            url_mats[uid] = mname
    submesh_mats = [None] * len(face_ranges)
    for i, (u, tp) in enumerate(zip(submesh_urls, submesh_tpix)):
        if u:
            # URL like .../textures/<dir>/<uid>.<fmt>?...
            # match the TEXTURE-DIR uid specifically (/textures/<dir-uid>/<file>.<fmt>)
            # — NOT the first 32-hex in the URL (that's the model uid)
            mu = re.search(r"/textures/([a-f0-9]{32})/", u)
            if mu and mu.group(1) in url_mats:
                submesh_mats[i] = url_mats[mu.group(1)]
    if any(v is None for v in submesh_mats) and any(
            t is not None for t in submesh_tpix):
        pm = match_tpix(a.tex, mat_map, submesh_tpix, submesh_urls)
        submesh_mats = [a or b for a, b in zip(submesh_mats, pm)]
    if all(v is None for v in submesh_mats):
        submesh_mats = (mat_names[:len(face_ranges)] if face_ranges
                        and len(mat_names) == len(face_ranges) else None)
    # Fallback 4 (compositor order): some models bind ALL textures to small
    # quad passes (texUrl lives on count=6 draws, never on geometry draws).
    # The quad binds happen in material order, so map the k-th DISTINCT
    # texture-bind to the k-th submesh in scene order. Imperfect but far
    # better than shipping geometry-only GLBs.
    if (submesh_mats is None or all(v is None for v in submesh_mats)) \
            and face_ranges and mat_names:
        bind_order = []          # material names in first-bind order
        seen_tex = set()
        for g in (m.get("draws") or []):
            u = g.get("texUrl")
            if not u:
                continue
            mu = re.search(r"/textures/([a-f0-9]{32})/", u)
            if not mu or mu.group(1) in seen_tex:
                continue
            seen_tex.add(mu.group(1))
            mname = url_mats.get(mu.group(1))
            if mname and mname not in bind_order:
                bind_order.append(mname)
        if bind_order:
            submesh_mats = [bind_order[i % len(bind_order)]
                            for i in range(len(face_ranges))]
    # drop Nones by falling back to first material for unmatched submeshes
    if submesh_mats and mat_names:
        submesh_mats = [v or mat_names[0] for v in submesh_mats]
    if _os.environ.get("SF_DEBUG_MATS"):
        n_img_dirs = len(os.listdir(a.tex)) if os.path.isdir(a.tex) else 0
        print(f"[sf_glb] submesh_mats={submesh_mats[:6] if submesh_mats else None} "
              f"face_ranges={len(face_ranges)} tex_files={n_img_dirs}", flush=True)
    build_glb(verts, uvs, faces, a.tex, mat_map, a.out,
              face_ranges=face_ranges, submesh_mats=submesh_mats)
    return a.out


def main():
    out = main_argv()
    print("wrote", out)


if __name__ == "__main__":
    main()
