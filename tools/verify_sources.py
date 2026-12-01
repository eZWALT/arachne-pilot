#!/usr/bin/env python3
"""Verify per-source asset proofs for the ARACHNE-HACK pilot.

Counts real 3D mesh payloads, including those still inside .zip/.rar/.7z
archives (inspected without extracting). Prints a per-source verdict.

Usage: python3 verify_sources.py [--assets DIR] [--sources TSV]
"""
import argparse, os, re, subprocess, sys
from collections import Counter

MESH_EXT = {
    ".obj", ".fbx", ".glb", ".gltf", ".blend", ".stl", ".duf", ".dsf",
    ".3ds", ".c4d", ".max", ".lwo", ".ma", ".mb", ".dae", ".ply",
    ".mdl", ".smd", ".dmx", ".usd", ".usda", ".usdc", ".usdz",
    ".gsm", ".prisma", ".skp", ".vrm", ".xps", ".zmd", ".lxl",
}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def listing(path):
    """Member names inside an archive, or None if unreadable."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".zip":
            out = subprocess.run(["unzip", "-Z1", path], capture_output=True,
                                 text=True, timeout=180).stdout
            return out.splitlines()
        if ext in (".rar", ".7z", ".tar", ".gz", ".tgz"):
            exe = "bsdtar" if ext != ".7z" else "7z"
            cmd = ([exe, "-tf", path] if exe == "bsdtar"
                   else ["7z", "l", "-ba", path])
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=300).stdout
            return out.splitlines()
    except Exception:
        return None
    return None


def count_source(path, depth=0, seen=None):
    """Return (mesh_files, archive_members_checked, bytes)."""
    meshes, members, size = [], 0, 0
    if seen is None:
        seen = set()
    for root, dirs, files in os.walk(path):
        for f in files:
            p = os.path.join(root, f)
            if os.path.islink(p):
                continue
            try:
                size += os.path.getsize(p)
            except OSError:
                continue
            ext = os.path.splitext(f)[1].lower()
            if ext in MESH_EXT:
                meshes.append(p)
            elif ext in ARCHIVE_EXT and depth < 5 and p not in seen:
                seen.add(p)
                names = listing(p)
                if names is None:
                    continue
                members += len(names)
                inner = [n for n in names
                         if os.path.splitext(n)[1].lower() in MESH_EXT]
                meshes.extend(f"{p}::{n}" for n in inner)
    return meshes, members, size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", default="assets")
    ap.add_argument("--sources", default="SOURCES.tsv")
    a = ap.parse_args()

    rows = []
    with open(a.sources) as fh:
        for line in fh.read().splitlines()[1:]:
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) >= 2:
                rows.append((parts[0], parts[1]))

    dirs = [d for d in os.listdir(a.assets)
            if os.path.isdir(os.path.join(a.assets, d))]
    by_norm = {norm(d.lstrip("0123456789-")): d for d in dirs}

    print(f"{'#':<3} {'source':<21}{'dir':<20}{'meshes':>7}{'arch':>6}"
          f"{'size':>10}  verdict")
    print("-" * 78)
    banked, missing = 0, []
    for sid, name in rows:
        key = norm(name)
        d = by_norm.get(key)
        if d is None:  # fuzzy fallback: prefer the longest matching dir key
            best = ""
            for k, v in by_norm.items():
                if key and k and (key in k or k in key) and len(k) > len(best):
                    best, d = k, v
        if d is None:
            print(f"{sid:<3} {name:<21}{'-':<20}{0:>7}{0:>6}{0:>10}  NO DIR")
            missing.append((sid, name, "no directory"))
            continue
        meshes, members, size = count_source(os.path.join(a.assets, d))
        # A proof needs a mesh AND at least one non-image payload or an
        # archive that actually carried the mesh.
        verdict = "BANKED" if meshes else "no mesh"
        if meshes:
            banked += 1
        else:
            missing.append((sid, name, "empty"))
        print(f"{sid:<3} {name:<21}{d:<20}{len(meshes):>7}{members:>6}"
              f"{size/1e6:>9.1f}M  {verdict}")

    print("-" * 78)
    print(f"BANKED {banked}/{len(rows)}")
    if missing:
        print("MISSING: " + ", ".join(f"{s}:{n} ({w})" for s, n, w in missing))
    return 0 if banked == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
