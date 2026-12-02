#!/usr/bin/env python3
"""ASCII FBX -> OBJ converter.

Blender only imports BINARY FBX; a handful of harvested files (cadnav,
Fab volume zips) ship ASCII FBX 7.x. The geometry blocks are plain text:

    Vertices: *N { a: x,y,z,... }
    PolygonVertexIndex: *M { a: i,j,~k,... }   (~k = -k-1 marks poly end)

Usage: python3 tools/convert_fbx_ascii.py in.fbx out.obj
"""
import re
import sys


def read_ascii_fbx(path):
    txt = open(path, encoding="latin1", errors="ignore").read()
    mv = re.search(r"Vertices: \*(\d+) \{\s*a: ([^}]+)", txt)
    if not mv:
        raise SystemExit("no Vertices block")
    vals = [float(x) for x in mv.group(2).replace("\n", "").split(",")
            if x.strip()]
    verts = [vals[i:i + 3] for i in range(0, len(vals), 3)]
    mi = re.search(r"PolygonVertexIndex: \*(\d+) \{\s*a: ([^}]+)", txt)
    faces = []
    if mi:
        idx = [int(x) for x in mi.group(2).replace("\n", "").split(",")
               if x.strip()]
        poly = []
        for i in idx:
            if i < 0:  # ~i = -i-1 => last index of polygon
                poly.append(-i - 1)
                if len(poly) >= 3:
                    faces.append(tuple(poly[:3]))  # fan-triangulate
                    for k in range(1, len(poly) - 1):
                        faces.append((poly[0], poly[k], poly[k + 1]))
                poly = []
            else:
                poly.append(i)
    return verts, faces


def main():
    src, dst = sys.argv[1], sys.argv[2]
    verts, faces = read_ascii_fbx(src)
    with open(dst, "w") as f:
        for v in verts:
            f.write(f"v {v[0]} {v[1]} {v[2]}\n")
        for t in faces:
            f.write(f"f {t[0]+1} {t[1]+1} {t[2]+1}\n")
    print(f"converted {len(verts)} verts, {len(faces)} faces -> {dst}")


if __name__ == "__main__":
    main()
