#!/usr/bin/env python3
"""Minimal 3D Studio .3ds -> .obj converter (Blender 5.3 dropped the 3ds
importer; only needed for archive3d's occasional .3ds alongside .obj twins).

3DS is a chunked binary: EDIT3DS -> EDIT_OBJECT -> (OBJ_TRIMESH ->
(TRI_VERTEXL, TRI_FACEL1, ...)). We emit one OBJ group per object.
Usage: python3 tools/convert_3ds.py in.3ds out.obj
"""
import struct
import sys

EDIT_OBJECT = 0x4000
OBJ_TRIMESH = 0x4100
TRI_VERTEXL = 0x4110
TRI_FACEL1 = 0x4120


def chunks(buf, start, end):
    o = start
    while o + 6 <= end:
        cid, ln = struct.unpack_from("<HI", buf, o)
        body = o + 6
        yield cid, body, body + ln - 6
        o = body + ln - 6


def read_3ds(path):
    buf = open(path, "rb").read()
    objs = []  # (name, verts, faces)
    def scan_edit(b, e):
        for cid, b2, e2 in chunks(buf, b, e):
            if cid != EDIT_OBJECT:
                continue
            # object name: NUL-terminated at chunk body start
            nul = buf.index(b"\x00", b2)
            name = buf[b2:nul].decode("latin1", "ignore") or "obj"
            verts, faces = [], []
            for cid2, b3, e3 in chunks(buf, nul + 1, e2):
                if cid2 != OBJ_TRIMESH:
                    continue
                for cid3, b4, e4 in chunks(buf, b3, e3):
                    if cid3 == TRI_VERTEXL:
                        cnt = struct.unpack_from("<H", buf, b4)[0]
                        vals = struct.unpack_from(
                            "<%df" % (cnt * 3), buf, b4 + 2)
                        verts = [vals[i * 3:i * 3 + 3] for i in range(cnt)]
                    elif cid3 == TRI_FACEL1:
                        cnt = struct.unpack_from("<H", buf, b4)[0]
                        off = b4 + 2
                        for _ in range(cnt):
                            a, c, d, _fl = struct.unpack_from("<HHHH",
                                                              buf, off)
                            faces.append((a, c, d))
                            off += 8
            if verts:
                objs.append((name, verts, faces))
    # the root 0x4D4D chunk spans the whole file; EDIT3DS is its child
    for cid, b, e in chunks(buf, 0, len(buf)):
        if cid == 0x4D4D:
            for cid2, b2, e2 in chunks(buf, b, e):
                if cid2 == 0x3D3D:  # EDIT3DS
                    scan_edit(b2, e2)
        elif cid == 0x3D3D:
            scan_edit(b, e)
    return objs


def write_obj(objs, path):
    with open(path, "w") as f:
        base = 1
        for name, verts, faces in objs:
            f.write(f"o {name}\n")
            for v in verts:
                f.write(f"v {v[0]} {v[1]} {v[2]}\n")
            for t in faces:
                # 3ds is Z-up right-handed; OBJ consumers (Blender) treat
                # OBJ as Y-up, so flip like the glTF convention (x, -z, y)?
                # Blender's OBJ importer auto-detects axes; keep raw coords.
                f.write(f"f {t[0]+base} {t[1]+base} {t[2]+base}\n")
            base += len(verts)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    objs = read_3ds(src)
    if not objs:
        raise SystemExit("no meshes in .3ds")
    write_obj(objs, dst)
    nv = sum(len(v) for _, v, _ in objs)
    nf = sum(len(fc) for _, _, fc in objs)
    print(f"converted {len(objs)} objects, {nv} verts, {nf} faces -> {dst}")


if __name__ == "__main__":
    main()
