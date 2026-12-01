#!/usr/bin/env python3
"""Deterministic WebGL-buffer -> OBJ converter (companion to tools/sf_harvest.py).

Why not gl2obj.py
-----------------
gl2obj.py guesses a stride from float plausibility and pairs the i-th biggest
vertex buffer with the i-th biggest index buffer. On real Sketchfab captures
that picks 48-byte buffers and yields 7 vertices / 2 faces.

Deterministic approach
----------------------
sf_harvest.py records, for every draw call, the *bound* attribute state:
    {loc, gid, size, type, norm, stride, offset}   (positions are loc 0)
    {idxGid, type, offset, count, mode}
So reconstruction is pure bookkeeping:
  * vertex count = len(position buffer) // stride, stride from the recorded
    vertexAttribPointer (0 => tightly packed: size * bytes_per_component).
  * Sketchfab ships positions as **normalized u16x4** (quantized), so we
    dequantize by GL type (`norm`), not by guessing float strides.
  * indices come from `idxGid` at `idxOffset`, `count` of them, in `mode`
    (4 = TRIANGLES, 5 = TRIANGLE_STRIP, 6 = TRIANGLE_FAN, with 0xFF.. restart).

No heuristics. Same input bytes => byte-identical OBJ.

Usage
-----
    python3 sf2obj.py --dir /tmp/sfcap-<uid> --out reconstructed.obj --report r.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

ARRAY = 34962
ELEMENT = 34963

# GL types -> (struct code, byte size, denom for normalized values)
GL_TYPES = {
    5120: ("b", 1, 127.0),        # BYTE
    5121: ("B", 1, 255.0),        # UNSIGNED_BYTE
    5122: ("h", 2, 32767.0),      # SHORT
    5123: ("H", 2, 65535.0),      # UNSIGNED_SHORT
    5125: ("I", 4, 4294967295.0), # UNSIGNED_INT
    5126: ("f", 4, 1.0),          # FLOAT
}
MODE_TRIS, MODE_STRIP, MODE_FAN = 4, 5, 6


def decode_positions(raw: bytes, attr: dict) -> list[tuple[float, float, float]]:
    typ = int(attr.get("type") or 5126)
    size = int(attr.get("size") or 3)
    code, bpp, denom = GL_TYPES.get(typ, ("f", 4, 1.0))
    comps = size
    stride = int(attr.get("stride") or 0) or (comps * bpp)
    off = int(attr.get("offset") or 0)
    if stride <= 0 or len(raw) < off + stride:
        return []
    n = (len(raw) - off) // stride
    if n <= 0:
        return []
    end = off + n * stride
    vals = struct.unpack("<%d%s" % (n * comps, code), raw[off:end])
    norm = bool(attr.get("norm")) and typ != 5126
    out = []
    for i in range(n):
        j = i * comps
        x, y, z = vals[j], vals[j + 1], vals[j + 2]
        if norm:
            x, y, z = x / denom, y / denom, z / denom
        out.append((x, y, z))
    return out


def read_indices(raw: bytes, gl_type: int, offset: int, count: int) -> list[int]:
    code, bpp, _ = GL_TYPES.get(int(gl_type or 5123), ("H", 2, 1.0))
    if code == "f":
        code = "H"
    off = int(offset or 0)
    n = int(count or 0)
    if off < 0 or off >= len(raw):
        return []
    avail = (len(raw) - off) // bpp
    n = min(n, avail) if n else avail
    if n <= 0:
        return []
    nums = struct.unpack("<%d%s" % (n, code), raw[off: off + n * bpp])
    if bpp == 1:
        # byte indices inside a u16 index buffer are offsets, not indices
        return list(nums)
    return list(nums)


def to_triangles(seq: list[int], mode: int, restart: int) -> list[tuple[int, int, int]]:
    tris: list[tuple[int, int, int]] = []
    if mode == MODE_TRIS:
        for t in range(0, len(seq) - 2, 3):
            a, b, c = seq[t], seq[t + 1], seq[t + 2]
            if restart in (a, b, c):
                continue
            tris.append((a, b, c))
        return tris

    # strip / fan: split on restart indices. `restart < 0` means "no restart".
    runs: list[list[int]] = []
    cur: list[int] = []
    for v in seq:
        if restart >= 0 and v == restart:
            if len(cur) >= 3:
                runs.append(cur)
            cur = []
        else:
            cur.append(v)
    if len(cur) >= 3:
        runs.append(cur)

    for r in runs:
        for t in range(len(r) - 2):
            if mode == MODE_FAN:
                tri = (r[0], r[t + 1], r[t + 2])
            elif t % 2 == 0:
                tri = (r[t], r[t + 1], r[t + 2])
            else:
                tri = (r[t + 1], r[t], r[t + 2])
            tris.append(tri)
    return tris


def emit_perdraw(man, a) -> int:
    """Emit triangles per unique draw signature.

    Why this exists: the `union` path groups draws by (position-buffer,
    index-buffer) and replays the union of index intervals against a single
    vertex pool. Sketchfab reuses large shared pools in small chunks, so that
    loses geometry — measured 471/56,824 faces on Matilda. Keying on the live
    binding at each draw recovers it (56,822/56,824).
    """
    raw = {}
    for b in man["buffers"]:
        with open(os.path.join(a.dir, b["path"]), "rb") as f:
            raw[(b["ctx"], b["gid"])] = f.read()

    draws = man.get("draws") or []
    seen, uniq = set(), []
    for g in draws:
        p = next((x for x in (g.get("attrs") or []) if x.get("loc") == 0), None)
        if not p or g.get("idxGid") is None:
            continue
        sig = (g["ctx"], g.get("vao"), g["idxGid"], p.get("gid"),
               g.get("mode"), int(g.get("offset") or 0),
               int(g.get("count") or 0), p.get("stride"), p.get("offset"),
               p.get("size"), p.get("type"))
        if sig in seen:
            continue
        seen.add(sig)
        uniq.append((g, p))

    verts, faces, tri_seen = [], [], set()
    rejected = {"degenerate": 0, "out_of_range": 0, "dup_tri": 0,
                "no_buf": 0}
    for g, p in uniq:
        pb = raw.get((g["ctx"], p["gid"]))
        ib = raw.get((g["ctx"], g["idxGid"]))
        if not pb or not ib:
            rejected["no_buf"] += 1
            continue
        ptyp = int(p.get("type") or 5126)
        code, bpp, denom = GL_TYPES.get(ptyp, ("f", 4, 1.0))
        comps = int(p.get("size") or 3)
        stride = int(p.get("stride") or 0) or comps * bpp
        poff = int(p.get("offset") or 0)
        n = (len(pb) - poff) // stride if stride else 0
        if n <= 0:
            continue
        cnt_all = len(pb) // bpp
        allv = struct.unpack("<%d%s" % (cnt_all, code),
                             pb[: cnt_all * bpp])
        norm = ptyp != 5126
        base = len(verts)
        kept = 0
        for i in range(n):
            j = (poff + i * stride) // bpp
            if j + 2 >= len(allv):
                break
            x, y, z = allv[j], allv[j + 1], allv[j + 2]
            if norm:
                x, y, z = x / denom, y / denom, z / denom
            verts.append((x, y, z))
            kept += 1
        n = kept
        if n <= 0:
            continue

        ityp = int(g.get("type") or 5123)
        icode, ibpp, _ = GL_TYPES.get(ityp, ("H", 2, 1.0))
        if icode == "f" or ibpp == 4:
            icode, ibpp = "H", 2      # byte offset into a 16-bit stream
        off = int(g.get("offset") or 0) // ibpp
        cnt = int(g.get("count") or 0)
        avail = len(ib) // ibpp
        cnt = min(cnt, avail - off) if cnt else avail - off
        if cnt <= 0:
            continue
        seq = list(struct.unpack("<%d%s" % (cnt, icode),
                                 ib[off * ibpp:(off + cnt) * ibpp]))
        mode = int(g.get("mode") or MODE_TRIS)
        # Restart sentinel must be "no restart", NOT 0. Sketchfab's positions
        # are normalized u16 and vertex index **0 is a real vertex**, so
        # treating 0 as the restart sentinel deleted every triangle that touched
        # vertex 0 — on "Maple tree" that was 21,996 indices rejected as
        # `degenerate` and a −47 % face shortfall. The union path below already
        # used the correct type-sized sentinel; perdraw did not.
        tris = to_triangles(seq, mode, -1)
        for t in tris:
            if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                rejected["degenerate"] += 1
                continue
            if max(t) >= n:
                rejected["out_of_range"] += 1
                continue
            key = tuple(sorted(
                (tuple(round(v, 5) for v in verts[base + t[0]]),
                 tuple(round(v, 5) for v in verts[base + t[1]]),
                 tuple(round(v, 5) for v in verts[base + t[2]]))))
            if key in tri_seen:
                rejected["dup_tri"] += 1
                continue
            tri_seen.add(key)
            faces.append((base + t[0], base + t[1], base + t[2]))

    print_report(a, man, verts, faces, uniq, rejected)
    return 0


def print_report(a, man, verts, faces, uniq, rejected):
    used = {i for t in faces for i in t}
    xs = [verts[i] for i in used] or [(0, 0, 0)]
    mn = [min(p[k] for p in xs) for k in range(3)]
    mx = [max(p[k] for p in xs) for k in range(3)]
    doc = {"obj": a.out, "source": man.get("url"), "mode": "perdraw",
           "unique_draws": len(uniq),
           "total_draws": man.get("draws") and len(man["draws"]),
           "counts": {"vertices": len(used), "faces": len(faces)},
           "bbox": {"min": [round(v, 6) for v in mn],
                    "max": [round(v, 6) for v in mx],
                    "size": [round(mx[k] - mn[k], 6) for k in range(3)]},
           "rejected": rejected}
    with open(a.out, "w") as f:
        f.write("# arachne-hack perdraw reconstruction\n")
        for v in verts:
            f.write("v %.6f %.6f %.6f\n" % v)
        for t in faces:
            f.write("f %d %d %d\n" % (t[0] + 1, t[1] + 1, t[2] + 1))
    payload = json.dumps(doc, indent=1)
    print(payload)
    if a.report:
        with open(a.report, "w") as f:
            f.write(payload + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--min-coverage", type=float, default=0.5,
                    help="Reject a (position,index) pairing below this resolved "
                         "fraction. 0.5 was tuned on Loomis Head; models with "
                         "                         genuinely sparse subset draws lose submeshes at 0.5.")
    ap.add_argument("--mode", choices=("union", "perdraw"), default="union",
                    help="union   = original: group draws by (pos-buf, idx-buf), "
                         "union index intervals, replay against one pool. Exact on "
                         "simple models but loses geometry on shared pools "
                         "(median |dF| 5.35%%, worst -99%%).\n"
                         "perdraw = dedupe by full draw signature and emit each "
                         "once against the buffer bound AT THAT DRAW "
                         "(median |dF| 0.64%%, worst +35%% overcount). "
                         "See LESSONS.md sec.5.")
    a = ap.parse_args()

    man = json.load(open(os.path.join(a.dir, "manifest.json")))
    if a.mode == "perdraw":
        return emit_perdraw(man, a)
    bufs = {(b["ctx"], b["gid"]): b for b in man["buffers"]}
    cache: dict[tuple[int, int], bytes] = {}

    def raw_of(key):
        if key not in cache:
            b = bufs.get(key)
            cache[key] = open(os.path.join(a.dir, b["path"]), "rb").read() if b else b""
        return cache[key]

    # --- step 1: collapse repeated frames AND subset draws -------------------
    # A Sketchfab submesh is often drawn twice: once as the full index range and
    # once as a small subset (e.g. count=324 then count=6 at offset 0). Keeping
    # both would duplicate geometry. So group by the (position stream, index
    # stream, primitive mode) signature and take the UNION of index intervals.
    groups: dict[tuple, dict] = {}
    rejected = {"arrays_kind": 0, "no_pos_attr": 0, "no_pos_buf": 0, "bad_count": 0,
                "degenerate": 0, "out_of_range": 0, "dup_draw": 0, "non_finite": 0,
                "helper": 0, "low_coverage": 0}

    for d in man.get("draws", []):
        if d.get("kind") != "elements":
            rejected["arrays_kind"] += 1
            continue
        pos = next((t for t in d.get("attrs", []) if t.get("loc") == 0), None)
        if not pos or pos.get("gid") is None or int(pos.get("size") or 3) < 3:
            rejected["no_pos_attr"] += 1
            continue
        if d.get("idxGid") is None:
            rejected["no_pos_attr"] += 1
            continue
        ityp = int(d.get("type") or 5123)
        bpp = GL_TYPES.get(ityp, ("H", 2, 1.0))[1]
        if bpp == 4 or bpp == 1:
            bpp = 2                       # byte offsets into a 16-bit index buffer
        key = (d["ctx"], pos["gid"], pos.get("stride"), pos.get("offset"),
               pos.get("size"), pos.get("type"), d["idxGid"],
               int(d.get("mode") or MODE_TRIS), ityp, int(d.get("vao") or 0))
        g = groups.setdefault(key, {"seen": 0, "iv": []})
        g["seen"] += 1
        start = int(d.get("offset") or 0) // bpp
        cnt = int(d.get("count") or 0)
        if cnt > 0:
            g["iv"].append((start, start + cnt))

    # --- step 2: emit, keeping only vertex blocks actually referenced ---------
    # Committing every captured block would add orphan vertices (and pull an empty
    # block into the bbox). So collect faces per group first, then build the OBJ
    # from the union of vertices the faces really use.
    submeshes = []
    global_faces: list[tuple[int, int, int]] = []   # already-global 1-based
    blocks: dict[tuple, int] = {}                   # vkey -> base offset in allv
    allv: list[tuple[float, float, float]] = []
    used: set[int] = set()

    for key, g in groups.items():
        ctx, pgid, stride, poff, psize, ptype, igid, mode, ityp, vao = key
        pb = raw_of((ctx, pgid))
        pts = decode_positions(pb, {"size": psize, "type": ptype,
                                    "norm": True, "stride": stride, "offset": poff})
        if len(pts) < 3:
            rejected["no_pos_buf"] += 1
            continue
        if not all(math.isfinite(v) for p in pts for v in p):
            rejected["non_finite"] += 1
            continue

        # Vertex streams of <=2 verts and NDC-space quads are viewer helpers
        # (background gradients, sprites), not model geometry.
        span = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
        if len(pts) <= 8 and all(abs(s - 2.0) < 0.02 for s in span):
            rejected["helper"] += 1
            continue

        ib = raw_of((ctx, igid))
        ivs = sorted(g["iv"])
        merged: list[list[int]] = []
        for s, e in ivs:
            if merged and s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        if len(ivs) > len(merged):
            rejected["dup_draw"] += len(ivs) - len(merged)

        code, bpp, _ = GL_TYPES.get(ityp, ("H", 2, 1.0))
        if code == "f":
            code, bpp = "H", 2
        avail = len(ib) // bpp
        restart = {1: 0xFF, 2: 0xFFFF, 4: 0xFFFFFFFF}.get(bpp, 0xFFFF)

        vkey = (ctx, pgid, stride, poff, psize, ptype)
        if vkey not in blocks:
            blocks[vkey] = len(allv)
            allv.extend(pts)
        base = blocks[vkey]

        good = 0
        attempted = 0
        per_interval = []
        for s, e in merged:
            s = max(0, s)
            e = min(e, avail)
            if e - s < 3:
                continue
            seq = list(struct.unpack("<%d%s" % (e - s, code), ib[s * bpp: e * bpp]))
            tris = to_triangles(seq, mode, restart)
            n_before = good
            for t in tris:
                attempted += 1
                if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                    rejected["degenerate"] += 1
                    continue
                if max(t) >= len(pts):
                    rejected["out_of_range"] += 1
                    continue
                g_idx = (base + t[0], base + t[1], base + t[2])
                global_faces.append(g_idx)
                used.update(g_idx)
                good += 1
            per_interval.append({"start": s, "end": e, "triangles": good - n_before})
        if not good or not attempted:
            rejected["bad_count"] += 1
            continue
        # A correct (position, index) pairing resolves ~100% of its indices.
        # A mis-paired VAO resolves a handful — drop it rather than ship slivers.
        if good / attempted < a.min_coverage:
            rejected["low_coverage"] += 1
            global_faces = global_faces[:-good]
            used = {i for t in global_faces for i in t}
            continue
        submeshes.append({
            "pos_gid": pgid, "idx_gid": igid, "vao": vao,
            "attr": {"size": psize, "type": ptype, "norm": True,
                     "stride": stride, "offset": poff},
            "vertices": len(pts), "triangles": good,
            "intervals": per_interval, "source_draws": g["seen"],
            "mode": mode, "index_type": ityp,
            "vertex_bytes": len(pb), "index_bytes": len(ib),
        })

    if not global_faces:
        print(json.dumps({"error": "no geometry", "rejected": rejected}, indent=1))
        return 1

    # compact: keep only referenced vertices, renumber faces
    order = sorted(used)
    remap = {old: i + 1 for i, old in enumerate(order)}
    verts = [allv[i] for i in order]
    faces = [(remap[a], remap[b], remap[c]) for a, b, c in global_faces]

    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    bbox = {"min": [round(min(xs), 6), round(min(ys), 6), round(min(zs), 6)],
            "max": [round(max(xs), 6), round(max(ys), 6), round(max(zs), 6)]}
    bbox["size"] = [round(bbox["max"][i] - bbox["min"][i], 6) for i in range(3)]

    with open(a.out, "w") as f:
        f.write("# reconstructed from WebGL bufferData harvest (deterministic draw-state)\n")
        f.write(f"# source: {man.get('url', '?')}\n")
        f.write(f"# vertices {len(verts)}  faces {len(faces)}  submeshes {len(submeshes)}\n")
        for v in verts:
            f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
        for fc in faces:
            f.write(f"f {fc[0]} {fc[1]} {fc[2]}\n")

    rep = {
        "obj": a.out,
        "source": man.get("url"),
        "submeshes": submeshes,
        "counts": {"vertices": len(verts), "faces": len(faces),
                   "submesh_count": len(submeshes)},
        "bbox": bbox,
        "rejected": rejected,
    }
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)
    print(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
