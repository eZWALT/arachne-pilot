#!/usr/bin/env python3
"""Valve SMD -> OBJ+MTL converter (ARACHNE-HACK Pokemon sanity check).

Pokemon rips on The Models Resource are dominated by .smd skeleton-mesh
text files. Format (Valve studiomdl):

    version 1
    nodes ... end
    skeleton ... end          # ignored; time-0 pose
    triangles
        <material>            # material group line before each triangle
        <bone> x y z nx ny nz u v   # 3 lines per triangle, 1-indexed bone

We keep every triangle whose vertices parse, welded by position (5 decimals),
emit per-material OBJ groups and an .mtl that maps each material to the
matching texture image shipped in the same zip (png/tga/jpg/bmp, fuzzy
name match). Good enough for visual sanity checks; not a faithful
skeletal re-rigger.
"""
from __future__ import annotations

import os
import re
import sys

IMG_EXT = (".png", ".tga", ".jpg", ".jpeg", ".bmp")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def convert(smd_path: str, obj_path: str, image_files: list[str] | None = None) -> int:
    verts: list[tuple[float, float, float]] = []
    vmap: dict[tuple, int] = {}
    faces: list[tuple[int, int, int, str]] = []   # (a, b, c, material)
    uvs: list[tuple[float, float]] = []
    normals: list[tuple[float, float, float]] = []

    with open(smd_path, "r", errors="replace") as f:
        lines = f.read().splitlines()

    # texture lookup: normalized name -> path (relative to the OBJ)
    images = image_files or []
    by_norm: dict[str, str] = {}
    for img in images:
        by_norm.setdefault(_norm(os.path.splitext(os.path.basename(img))[0]),
                           img.replace("\\", "/"))

    def find_tex(mat: str) -> str | None:
        n = _norm(os.path.splitext(os.path.basename(mat))[0])
        if n in by_norm:
            return by_norm[n]
        # fuzzy: material name contained in texture name or vice versa
        for k, v in by_norm.items():
            if n and (n in k or k in n):
                return v
        return None

    i = 0
    n = len(lines)
    in_tris = False
    tri: list[int] = []
    cur_mat = ""
    while i < n:
        line = lines[i].strip()
        if line == "triangles":
            in_tris = True
            i += 1
            continue
        if in_tris:
            if line == "end":
                break
            if not line:
                i += 1
                continue
            if not line[0].isdigit() and not (line[0] == "-" and line[1:].isdigit()):
                cur_mat = line   # material name line
                i += 1
                continue
            parts = line.split()
            if len(parts) >= 9:
                try:
                    x, y, z = float(parts[1]), float(parts[2]), float(parts[3])
                    nx, ny, nz = float(parts[4]), float(parts[5]), float(parts[6])
                    u, v = float(parts[7]), float(parts[8])
                except ValueError:
                    i += 1
                    continue
                key = (round(x, 5), round(y, 5), round(z, 5))
                vi = vmap.get(key)
                if vi is None:
                    vi = len(verts)
                    vmap[key] = vi
                    verts.append((x, y, z))
                    uvs.append((u, v))
                    normals.append((nx, ny, nz))
                else:
                    uvs[vi] = (u, v)
                    normals[vi] = (nx, ny, nz)
                tri.append(vi)
                if len(tri) == 3:
                    faces.append((tri[0], tri[1], tri[2], cur_mat))
                    tri = []
            i += 1
            continue
        i += 1

    mats = sorted({m for *_, m in faces if m})
    mtl_path = obj_path[:-4] + ".mtl"
    with open(mtl_path, "w") as mf:
        mf.write("# arachne smd->obj materials\n")
        for m in mats:
            tex = find_tex(m)
            safe = re.sub(r"\W+", "_", m)[:60] or "mat"
            mf.write(f"newmtl {safe}\nKd 1.0 1.0 1.0\n")
            if tex:
                mf.write(f"map_Kd {tex}\n")
            mf.write("\n")

    with open(obj_path, "w") as f:
        f.write(f"# arachne smd->obj\nmtllib {os.path.basename(mtl_path)}\n")
        for (x, y, z), (nx, ny, nz) in zip(verts, normals):
            f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
            f.write(f"vn {nx:.6f} {ny:.6f} {nz:.6f}\n")
        for (u, v) in uvs:
            f.write(f"vt {u:.6f} {v:.6f}\n")
        last = None
        for a, b, c, mat in faces:
            if mat != last:
                safe = re.sub(r"\W+", "_", mat)[:60] or "mat"
                f.write(f"g {safe}\nusemtl {safe}\n")
                last = mat
            f.write(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n")
    return len(faces)


if __name__ == "__main__":
    nf = convert(sys.argv[1], sys.argv[2])
    print(f"{sys.argv[2]}: {nf} faces")
