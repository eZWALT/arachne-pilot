#!/usr/bin/env python3
"""Contact sheet for Models Resource zips (ARACHNE-HACK sanity check).

Renders every zip's largest mesh member through the deterministic Blender
studio rig (native import: obj/fbx/dae/glb/stl/ply/3ds; .smd converted
first via smd_to_obj) and tiles the results with labels.

Usage: contact_sheet.py <out.png> <zip...> [--size N]
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # smd_to_obj

from viewport import render  # noqa: E402

# Blender-importable mesh formats; .smd handled via our converter first.
MESH_EXT = (".obj", ".glb", ".gltf", ".fbx", ".stl", ".ply", ".dae", ".3ds",
            ".smd")


def first_mesh(zip_path: str, cache: str) -> str | None:
    """Extract meshes AND textures to cache; return the primary mesh path.

    Textures are extracted next to the mesh so .mtl map_Kd paths resolve
    (SMD converter writes texture references into the .mtl).
    """
    try:
        with zipfile.ZipFile(zip_path) as z:
            infos = z.infolist()
            members = [i for i in infos
                       if i.filename.lower().endswith(MESH_EXT)
                       and not i.filename.startswith("__MACOSX")
                       and not i.is_dir()]
            if not members:
                return None
            # extract textures AND .mtl sidecars (any depth) so material
            # bindings resolve; a native OBJ without its .mtl renders grey
            for i in infos:
                if (i.filename.lower().endswith((".png", ".tga", ".jpg",
                                                 ".jpeg", ".bmp", ".mtl"))
                        and not i.is_dir()):
                    dest = os.path.join(cache, os.path.basename(i.filename))
                    if not os.path.exists(dest):
                        with z.open(i) as fsrc, open(dest, "wb") as fdst:
                            fdst.write(fsrc.read())
            images = [os.path.basename(i.filename) for i in infos
                      if i.filename.lower().endswith((".png", ".tga", ".jpg",
                                                      ".jpeg", ".bmp"))
                      and not i.is_dir()]
            # prefer formats with reliable texture binding:
            # OBJ (ships its own .mtl) > SMD (we generate .mtl) > DAE.
            # DAE rips often use file:/// absolute texture refs that break
            # when extracted out of their zip directory.
            order = {".obj": 0, ".smd": 1, ".fbx": 2, ".glb": 3, ".gltf": 4,
                     ".dae": 5, ".3ds": 6, ".stl": 7, ".ply": 8}
            members.sort(key=lambda i: (order.get(
                os.path.splitext(i.filename.lower())[1], 9), -i.file_size))
            m = members[0]
            dest = os.path.join(cache, os.path.basename(m.filename))
            with z.open(m) as fsrc, open(dest, "wb") as fdst:
                fdst.write(fsrc.read())
            if dest.lower().endswith(".smd"):
                import smd_to_obj
                obj = dest[:-4] + ".obj"
                smd_to_obj.convert(dest, obj, image_files=images)
                dest = obj
            elif dest.lower().endswith(".dae"):
                # DAE rips reference textures via file:/// absolute paths
                # that break once extracted. Rewrite them to bare filenames
                # (textures sit next to the .dae in the cache).
                with open(dest, "r", errors="replace") as f:
                    dae = f.read()
                if "file:///" in dae:
                    dae = dae.replace("file:///", "").replace("file://", "")
                    with open(dest, "w") as f:
                        f.write(dae)
            return dest
    except zipfile.BadZipFile:
        return None


def render_file(mesh_file: str, size: int):
    """Render a Blender-importable file through the studio rig.

    viewport.render() ignores (V, F) when path+keep_mats are set; the file
    goes straight to Blender so real materials/textures survive.
    """
    return render([[0, 0, 0]], [[0, 0, 1]], size=size, yaw=25, pitch=-14,
                  tri_cap=120_000, path=mesh_file, keep_mats=True)


def count_faces(mesh_file: str) -> str:
    """Best-effort face count for the label (OBJ: count f lines)."""
    if mesh_file.lower().endswith(".obj"):
        try:
            with open(mesh_file, "r", errors="replace") as f:
                return f"{sum(1 for l in f if l.startswith('f ')):,}f"
        except OSError:
            pass
    return f"{os.path.getsize(mesh_file) // 1024:,}KB"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("zips", nargs="+")
    ap.add_argument("--size", type=int, default=260)
    args = ap.parse_args()

    from PIL import Image, ImageDraw

    tiles = []
    labels = []
    with tempfile.TemporaryDirectory(prefix="mr_sheet_") as cache:
        for zp in args.zips:
            label = os.path.basename(zp)[:28]
            try:
                mesh_file = first_mesh(zp, cache)
                if not mesh_file:
                    tiles.append(None)
                    labels.append(label + " [no mesh]")
                    continue
                img = render_file(mesh_file, args.size)
                tiles.append(Image.fromarray(img))
                labels.append(f"{label} | {count_faces(mesh_file)}")
            except Exception as e:  # noqa: BLE001
                tiles.append(None)
                labels.append(label + f" [err {str(e)[:28]}]")
    n = len(tiles)
    cols = min(4, n)
    rows = (n + cols - 1) // cols
    W = cols * (args.size + 8) + 8
    H = rows * (args.size + 26) + 8
    sheet = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for i, (t, lab) in enumerate(zip(tiles, labels)):
        x = 8 + (i % cols) * (args.size + 8)
        y = 8 + (i // cols) * (args.size + 26)
        if t is None:
            d.rectangle([x, y, x + args.size, y + args.size],
                        outline=(120, 40, 40), width=2)
        else:
            sheet.paste(t, (x, y))
        d.text((x + 2, y + args.size + 4), lab, fill=(210, 210, 210))
    sheet.save(args.out)
    ok = sum(1 for t in tiles if t is not None)
    print(f"sheet {args.out}: {ok}/{n} tiles rendered")


if __name__ == "__main__":
    main()
