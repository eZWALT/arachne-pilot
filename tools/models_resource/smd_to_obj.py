#!/usr/bin/env python3
"""Minimal Valve SMD -> OBJ converter (ARACHNE-HACK Pokemon sanity check).

Pokemon rips on The Models Resource are dominated by .smd skeleton-mesh
text files. Format (Valve studiomdl):

    version 1
    nodes ... end
    skeleton ... end          # we ignore animation, take time 0 pose
    triangles
        <material>
        <parent> x y z nx ny ny u v  # 3 lines per triangle, 1-indexed bone

We keep every triangle whose vertices parse, welded by position
(rounded to 5 decimals) to keep the OBJ small, and emit normals+uv so
Blender renders shaded. Good enough for visual sanity checks; not a
faithful skeletal re-rigger.
"""
from __future__ import annotations

import sys


def convert(smd_path: str, obj_path: str) -> int:
    verts: list[tuple[float, float, float]] = []
    vmap: dict[tuple, int] = {}
    faces: list[tuple[int, int, int]] = []
    uvs: list[tuple[float, float]] = []
    normals: list[tuple[float, float, float]] = []
    tmap: list[int] = []
    nmap: list[int] = []

    with open(smd_path, "r", errors="replace") as f:
        lines = f.read().splitlines()

    i = 0
    n = len(lines)
    in_tris = False
    tri: list[tuple] = []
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
                # material name line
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
                    faces.append((tri[0], tri[1], tri[2]))
                    tri = []
            i += 1
            continue
        i += 1

    with open(obj_path, "w") as f:
        f.write("# arachne smd->obj\n")
        for (x, y, z), (nx, ny, nz) in zip(verts, normals):
            f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
            f.write(f"vn {nx:.6f} {ny:.6f} {nz:.6f}\n")
        for (u, v) in uvs:
            f.write(f"vt {u:.6f} {v:.6f}\n")
        for a, b, c in faces:
            f.write(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n")
    return len(faces)


if __name__ == "__main__":
    nf = convert(sys.argv[1], sys.argv[2])
    print(f"{sys.argv[2]}: {nf} faces")
