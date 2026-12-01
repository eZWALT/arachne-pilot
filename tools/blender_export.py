"""Blender-side: export a scene to a flat OBJ so the main renderer can use it.

Blender's OBJ exporter bakes modifiers and evaluates the depsgraph, which is
what we want for previewing .blend files (many are mesh + modifier stacks or
instanced collections). It also opens .fbx, .dae, .stl, .ply, .mdl-adjacent
formats that trimesh cannot.

  Blender -b --python blender_export.py -- <infile> <outfile.obj>
"""
import sys
import bpy

argv = sys.argv
args = argv[argv.index("--") + 1:] if "--" in argv else []
src, dst = args[0], args[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
ext = src.rsplit(".", 1)[-1].lower()

try:
    if ext == "blend":
        bpy.ops.wm.open_mainfile(filepath=src)
    elif ext == "fbx":
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == "dae":
        bpy.ops.wm.collada_import(filepath=src)
    elif ext == "stl":
        bpy.ops.wm.stl_import(filepath=src)
    elif ext == "ply":
        bpy.ops.wm.ply_import(filepath=src)
    elif ext in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == "obj":
        bpy.ops.wm.obj_import(filepath=src)
    else:
        raise SystemExit(f"unsupported extension: {ext}")
except SystemExit:
    raise
except Exception as e:
    print("IMPORT_FAILED", type(e).__name__, e)
    raise SystemExit(1)

# drop non-mesh objects so the export is pure geometry
for o in [o for o in bpy.data.objects if o.type != "MESH"]:
    try:
        bpy.data.objects.remove(o, do_unlink=True)
    except Exception:
        pass

if not bpy.data.objects:
    print("NO_MESH_OBJECTS")
    raise SystemExit(2)

bpy.ops.object.select_all(action="SELECT")
try:
    bpy.ops.wm.obj_export(filepath=dst, export_materials=False,
                          export_selected_objects=True,
                          apply_modifiers=True)
except TypeError:
    bpy.ops.export_scene.obj(filepath=dst, use_materials=False,
                             use_selection=True, use_mesh_modifiers=True)
print("EXPORTED", dst)
