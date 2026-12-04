"""Runs INSIDE headless Blender. Invoked by lib/viewport.py as:

    blender -b --python blender_render.py -- <input> <out.png> <size> <yaw> <pitch> <tri_cap>

<input> may be any mesh Blender imports natively (obj/glb/gltf/fbx/stl/ply/dae)
or a temporary OBJ written by the caller. Sets up a deterministic studio rig:

  - Principled BSDF neutral material (no texture dependence)
  - key / fill / rim area lights, camera-relative (shading follows the view)
  - camera auto-framed on the imported bbox via TRACK_TO constraint
  - Cycles + OpenImageDenoise, fixed seed

No hand-written projection or raster math anywhere — that is the point.
"""
import math
import os
import sys

import bpy
from mathutils import Vector


def _call_first(candidates, **kw):
    """Try several operator spellings (they moved across Blender versions)."""
    for fn in candidates:
        try:
            if fn(**kw) == {"FINISHED"}:
                return True
        except Exception:
            continue
    return False


def import_mesh(path):
    ext = os.path.splitext(path)[1].lower()
    ops = bpy.ops
    if ext == ".obj":
        ok = _call_first([ops.wm.obj_import, ops.import_scene.obj],
                         filepath=path)
    elif ext in (".glb", ".gltf"):
        ok = (_call_first([ops.wm.gltf_import], filepath=path)
              or _call_first([ops.import_scene.gltf], filepath=path))
    elif ext == ".fbx":
        ok = _call_first([ops.import_scene.fbx], filepath=path)
    elif ext == ".stl":
        ok = _call_first([ops.wm.stl_import, ops.import_mesh.stl],
                         filepath=path)
    elif ext == ".ply":
        ok = _call_first([ops.wm.ply_import, ops.import_mesh.ply],
                         filepath=path)
    elif ext == ".dae":
        ok = _call_first([ops.wm.collada_import, ops.import_scene.collada],
                         filepath=path)
    elif ext == ".blend":
        # .blend is not "imported" — open it as the main file and pull its
        # objects into a fresh scene. Many harvested .blend files keep meshes
        # at the scene root (no collections), so linking collections alone
        # finds nothing. Instead: open the file, copy every MESH object
        # into a new scene.
        ok = True
        meshes_before = set(m.name for m in bpy.data.meshes)
        try:
            bpy.ops.wm.open_mainfile(filepath=path)
        except Exception:
            raise RuntimeError(f"cannot open {path}")
        # collect mesh objects from the opened file
        found = [o for o in bpy.data.objects if o.type == "MESH"]
        if not found:
            raise RuntimeError(f"no meshes in {path}")
        # move them all into the current (opened) scene — they already are;
        # main() reads bpy.context.scene.objects, so just proceed.
        ok = True
    elif ext in (".3ds",):
        ok = _call_first([ops.wm.import_scene.autodesk_3ds,
                         ops.import_scene.autodesk_3ds], filepath=path)
    else:
        ok = _call_first([ops.wm.obj_import, ops.import_scene.obj],
                         filepath=path)
    if not ok:
        raise RuntimeError(f"Blender could not import {path}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_path, out_png = argv[0], argv[1]
    size, yaw, pitch = int(argv[2]), float(argv[3]), float(argv[4])
    tri_cap = int(argv[5]) if len(argv) > 5 else 0
    # argv[6]: keep original materials (1) vs neutral validation grey (0)
    keep_mats = len(argv) > 6 and argv[6] == "1"

    bpy.ops.wm.read_factory_settings(use_empty=True)
    # factory reset disables user extensions — re-enable the Collada addon
    # (Blender >= 4.5 ships it as an extension, not a builtin)
    try:
        bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.collada_support")
    except Exception:
        pass
    import_mesh(in_path)
    # .blend path: open_mainfile REPLACED the empty factory scene; make sure
    # the target objects are in the CURRENT scene (they are, by construction)
    # and nothing else is needed.
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        # meshes may sit in the file but be unlinked from any scene
        meshes = [o for o in bpy.data.objects if o.type == "MESH"
                  and o.name not in bpy.context.scene.objects]
        for o in meshes:
            bpy.context.scene.collection.objects.link(o)
    if not meshes:
        raise RuntimeError("no mesh objects after import")

    # decimate overly dense meshes with Blender's own modifier (official path)
    if tri_cap and sum(len(o.data.polygons) for o in meshes) > tri_cap:
        for o in meshes:
            n = max(len(o.data.polygons), 1)
            if n < 4:
                continue
            mod = o.modifiers.new("decim", "DECIMATE")
            mod.ratio = max(0.02, tri_cap / len(meshes) / n)
            mod.decimate_type = "COLLAPSE"

    # neutral studio material (validation mode), or keep the file's own
    if not keep_mats:
        mat = bpy.data.materials.new("ValMat")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (0.72, 0.74, 0.78, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        bsdf.inputs["Metallic"].default_value = 0.0
        for o in meshes:
            # Fill EVERY existing slot, then point all polygons at slot 0.
            # Clearing and appending one material leaves slot 0 populated but
            # polygons with material_index 1..N unshaded -> pitch-black faces
            # (Blender 5.3 multi-primitive glTF imports reproduce this).
            n_slots = len(o.data.materials)
            o.data.materials.clear()
            for _ in range(max(n_slots, 1)):
                o.data.materials.append(mat)
            for p in o.data.polygons:
                p.material_index = 0
    else:
        # meshes without any material (STL etc.) still need something visible
        mat = bpy.data.materials.new("ValMat")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (0.72, 0.74, 0.78, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        for o in meshes:
            if not o.data.materials:
                o.data.materials.append(mat)
    smooth = sum(len(o.data.polygons) for o in meshes) >= 5000
    for o in meshes:
        for p in o.data.polygons:
            p.use_smooth = smooth

    # world: clean light-grey backdrop
    world = bpy.data.worlds.new("ValWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.965, 0.965, 0.975, 1.0)
    bg.inputs[1].default_value = 1.0

    # global bbox
    lo = Vector((1e30,) * 3)
    hi = Vector((-1e30,) * 3)
    for o in meshes:
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    center = (lo + hi) / 2
    maxdim = max(hi - lo) or 1.0

    scene = bpy.context.scene

    # camera, auto-framed by constraint (no manual projection math)
    cam_data = bpy.data.cameras.new("ValCam")
    cam_data.lens = 50
    cam_data.sensor_width = 36
    cam_data.clip_start = max(maxdim * 1e-4, 1e-4)
    cam_data.clip_end = maxdim * 100.0
    cam = bpy.data.objects.new("ValCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    target = bpy.data.objects.new("ValTarget", None)
    scene.collection.objects.link(target)
    target.location = center

    az, el = math.radians(yaw), math.radians(-pitch)
    # 1.9x gives comfortable margin on elongated models (arms, wings) that
    # 1.55x clipped. Camera is auto-framed via TRACK_TO, so only distance
    # needs the bump.
    dist = maxdim * 1.9
    cam.location = center + dist * Vector(
        (math.cos(el) * math.sin(az),
         math.cos(el) * math.cos(az),
         math.sin(el)))
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    def studio_light(name, d_az, d_el, energy, size):
        ldata = bpy.data.lights.new(name, "AREA")
        ldata.energy = energy * maxdim * maxdim
        ldata.size = maxdim * size
        ldata.shape = "SQUARE"
        light = bpy.data.objects.new(name, ldata)
        scene.collection.objects.link(light)
        lel = el + math.radians(d_el)
        laz = az + math.radians(d_az)
        light.location = center + dist * 0.9 * Vector(
            (math.cos(lel) * math.sin(laz),
             math.cos(lel) * math.cos(laz),
             math.sin(lel)))
        lc = light.constraints.new("TRACK_TO")
        lc.target = target
        lc.track_axis = "TRACK_NEGATIVE_Z"
        lc.up_axis = "UP_Y"

    studio_light("key", 35, 25, 3.5, 0.9)
    studio_light("fill", -60, 10, 1.6, 1.6)
    studio_light("rim", 175, 35, 2.2, 0.7)

    # ambient fill so textured models don't sink into shadow (official
    # Sketchfab viewer uses bright ambient + env)
    amb = bpy.data.lights.new("amb", "AREA")
    amb.energy = 1.2 * maxdim * maxdim
    amb.size = maxdim * 2.5
    amb.shape = "SQUARE"
    amb_obj = bpy.data.objects.new("amb", amb)
    scene.collection.objects.link(amb_obj)
    amb_obj.location = center + Vector((0, 0, maxdim * 1.2))
    ac = amb_obj.constraints.new("TRACK_TO")
    ac.target = target
    ac.track_axis = "TRACK_NEGATIVE_Z"
    ac.up_axis = "UP_Y"

    # render settings: Cycles + denoise, deterministic
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.cycles.seed = 0
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = size
    scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.filepath = out_png
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"

    bpy.ops.render.render(write_still=True)


main()
