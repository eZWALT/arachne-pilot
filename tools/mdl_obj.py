#!/usr/bin/env python3
"""Source-engine (Valve) MDL -> vertices/triangles, no VPK or engine needed.

An MDL is only half the model. Three files cooperate:

  <name>.mdl   studio header + hardware index buffers (verts are only ids)
  <name>.vtx   strip groups: index buffers + origMeshVertID remap
  <name>.vvd   the actual positions (48-byte verts on this vintage)

The MDL gives us ``numvertices`` per mesh and an index buffer of
``origMeshVertID`` values; the VTX gives us, per strip group, the vertex ids
in a local order; and the VVD gives positions indexed by the *global* vertex
id. So the glue is:

    index_buffer[i]  --VTX vert table-->  origMeshVertID  -->  VVD position

This is exactly what HLMV does, minus bones. SFM models carry no LOD 0
change here, so we read LOD 0 of body part 0..N across every strip group.

Usage:
  python tools/mdl_obj.py model.mdl out.obj
  python tools/mdl_obj.py --info model.mdl
"""
from __future__ import annotations

import os
import struct
import sys

import numpy as np


def _i32(d, o):
    return struct.unpack_from("<i", d, o)[0]


def _f32(d, o):
    return struct.unpack_from("<f", d, o)[0]


def read_vvd(path):
    """Return (positions[N,3], normals[N,3]) from a .vvd."""
    d = open(path, "rb").read()
    if d[:4] != b"IDSV":
        raise ValueError(f"{path}: not a VVD (id {d[:4]!r})")
    ver = _i32(d, 4)
    # vertexFileHeader_t:
    #   id, version, checksum, numLODs, numLODVertexes[8] (16..47),
    #   numFixups(48), fixupTableStart(52), vertexDataStart(56),
    #   tangentDataStart(60)
    n = _i32(d, 16)                            # numLODVertexes[0]
    vstart = _i32(d, 56) if ver >= 4 else _i32(d, 48)
    stride = 48                                # dx90 v4 vertex_t
    avail = (len(d) - vstart) // stride
    if n <= 0 or n > avail:
        n = avail
    raw = np.frombuffer(d, dtype=np.float32, count=n * stride // 4,
                        offset=vstart).reshape(n, stride // 4)
    return raw[:, 0:3].astype(np.float64), raw[:, 3:6].astype(np.float64)


def read_vtx(path):
    """Return ordered list of (origMeshVertID list, index list) per strip group.

    Byte layouts that matter (verified by walking a real SFM model):

      VTX v7 header      numBodyParts @28, bodyPartOffset @32
      BodyPartHeader_t   @bodyPartOffset + 8*b: numModels, modelOffset
      ModelHeader_t      numLODs, lodOffset            (offsets from header)
      ModelLODHeader_t   numMeshes, meshOffset
      MeshHeader_t       numStripGroups i32 @0, stripGroupHeaderOffset i32 @4
      StripGroupHeader_t @sg + 27*s: numVerts @0, vertOffset @4,
                         numIndices @8, indexOffset @12
      Vertex_t           9 bytes: boneWeightIndex[3], numBones,
                         origMeshVertID u16 @4, boneID[3]

    Every offset is relative to the *containing* header, which is why plain
    absolute reads produce garbage.
    """
    d = open(path, "rb").read()
    i = _i32
    num_bodyparts = i(d, 28)
    bodypart_off = i(d, 32)

    groups = []
    for b in range(num_bodyparts):
        bo = bodypart_off + 8 * b
        num_models = i(d, bo)
        model_off = i(d, bo + 4)
        if not (0 < num_models < 512) or model_off <= 0:
            continue
        for m in range(num_models):
            mo = bo + model_off + 8 * m
            num_lods = i(d, mo)
            lod_off = i(d, mo + 4)
            if not (0 < num_lods < 16) or lod_off <= 0:
                continue
            lo = mo + lod_off                     # LOD 0
            num_meshes = i(d, lo)
            mesh_off = i(d, lo + 4)
            if not (0 < num_meshes < 512) or mesh_off <= 0:
                continue
            for k in range(num_meshes):
                mh = lo + mesh_off + 9 * k
                num_sg = i(d, mh)
                sg_off = i(d, mh + 4)
                if not (0 < num_sg < 4096) or sg_off <= 0:
                    continue
                for s in range(num_sg):
                    sg = mh + sg_off + 27 * s
                    if sg + 27 > len(d):
                        continue
                    num_verts = i(d, sg)
                    vert_off = i(d, sg + 4)
                    num_idx = i(d, sg + 8)
                    idx_off = i(d, sg + 12)
                    if not (0 < num_verts < 1 << 22) or vert_off <= 0:
                        continue
                    if sg + vert_off + 9 * num_verts > len(d):
                        continue
                    base = sg + vert_off
                    vraw = np.frombuffer(d, dtype=np.uint8,
                                          count=9 * num_verts, offset=base)
                    vraw = vraw.reshape(num_verts, 9)
                    orig = (vraw[:, 4].astype(np.int64)
                            | (vraw[:, 5].astype(np.int64) << 8))
                    idx = np.zeros(0, dtype=np.int64)
                    if num_idx > 0 and idx_off > 0:
                        if sg + idx_off + 2 * num_idx <= len(d):
                            idx = np.frombuffer(
                                d, dtype="<u2", count=num_idx,
                                offset=sg + idx_off).astype(np.int64)
                    groups.append((orig, idx))
    return groups


def read_mdl_indices(path):
    """Return list of (numverts, index array) for every mesh in the MDL.

    Layout notes (these bit me, so they are spelled out):

      studiohdr_t       numbodyparts @232, bodypartindex @236
      mstudiobodyparts_t  *76 bytes*: szname[64], nummodels @64,
                          base @68, modelindex @72
      mstudiomodel_t      *148 bytes*: szname[64], type @64, bbox @68,
                          nummeshes @92, meshindex @96, numvertices @100,
                          vertexindex @104, tangentsindex @108
      mstudiomesh_t        *116 bytes*: material @0, modelindex @4,
                          numvertices @8, vertexoffset @12
    """
    d = open(path, "rb").read()
    if d[:4] != b"IDST":
        raise ValueError(f"{path}: not an MDL (id {d[:4]!r})")
    num_bodyparts = _i32(d, 232)
    bodypart_idx = _i32(d, 236)
    meshes = []
    for b in range(num_bodyparts):
        o = bodypart_idx + 76 * b
        num_models = _i32(d, o + 64)
        model_idx = _i32(d, o + 72)
        if not (0 < num_models < 512) or model_idx <= 0:
            continue
        for m in range(num_models):
            mo = o + model_idx + 148 * m
            num_meshes = _i32(d, mo + 92)
            mesh_idx = _i32(d, mo + 96)
            if not (0 < num_meshes < 512) or mesh_idx <= 0:
                continue
            for k in range(num_meshes):
                so = mo + mesh_idx + 116 * k
                num_verts = _i32(d, so + 8)
                vert_off = _i32(d, so + 12)
                if num_verts <= 0 or vert_off <= 0:
                    continue
                if so + vert_off + num_verts * 2 > len(d):
                    continue
                idx = np.frombuffer(d, dtype=np.uint16, count=num_verts,
                                    offset=so + vert_off)
                meshes.append((num_verts, idx.astype(np.int64)))
    return meshes


def load_mdl(path):
    """Assemble (V, F) for a Source .mdl (+ sibling .vtx/.vvd)."""
    stem = os.path.splitext(path)[0]
    vvd = stem + ".vvd"
    vtx = next((p for p in (stem + ".vtx", stem + ".dx90.vtx")
                if os.path.exists(p)), None)
    if vtx is None:
        base = stem.rsplit(".", 1)[0]
        for ext in (".dx90.vtx", ".vtx"):
            if os.path.exists(base + ext):
                vtx = base + ext
                break
    if not (os.path.exists(vvd) and vtx):
        raise FileNotFoundError(f"need .vvd and .vtx next to {path}")

    pos, _nor = read_vvd(vvd)
    groups = read_vtx(vtx)
    meshes = read_mdl_indices(path)

    # The MDL index buffers are the authoritative triangle order; the VTX gives
    # the local->global vertex remap for each mesh, in the same order.
    tris = []
    for gi, (orig, idx) in enumerate(groups):
        if gi < len(meshes):
            mdl_idx = meshes[gi][1]
            gidx = orig[mdl_idx] if len(orig) else mdl_idx
        else:
            gidx = orig[idx] if len(idx) else orig
        gidx = np.clip(gidx.astype(np.int64), 0, len(pos) - 1)
        n = (len(gidx) // 3) * 3
        if n >= 3:
            tris.append(gidx[:n].reshape(-1, 3))
    if not tris:
        raise ValueError(f"{path}: no triangles decoded")
    F = np.vstack(tris)
    keep = np.unique(F)
    remap_back = np.full(len(pos), -1, dtype=np.int64)
    remap_back[keep] = np.arange(len(keep))
    V = pos[keep]
    F = remap_back[F]
    return V, F


def main():
    ap = sys.argv[1:]
    if not ap:
        sys.exit(__doc__)
    if ap[0] == "--info":
        d = open(ap[1], "rb").read()
        print(f"{ap[1]}: IDST v{_i32(d,4)} · "
              f"{_i32(d,232)} bodyparts · {_i32(d,236)} bodypart index")
        meshes = read_mdl_indices(ap[1])
        print(f"  {len(meshes)} meshes, "
              f"{sum(n for n, _ in meshes):,} index entries "
              f"({sum(n for n, _ in meshes)//3:,} tris)")
        return
    V, F = load_mdl(ap[0])
    dst = ap[1] if len(ap) > 1 else os.path.splitext(ap[0])[0] + ".obj"
    with open(dst, "w") as f:
        for p in V:
            f.write(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
        for t in F:
            f.write(f"f {t[0]+1} {t[1]+1} {t[2]+1}\n")
    print(f"{dst}: V={len(V):,} F={len(F):,}")


if __name__ == "__main__":
    main()
