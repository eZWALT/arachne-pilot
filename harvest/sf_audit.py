#!/usr/bin/env python3
"""Audit + requeue sketchfab harvests in S3.

Census every vorago/arachne/sketchfab/<uid>/textured.glb (ranged GET, JSON
chunk only) and split results:
  - img>0          : good (banked with textures)
  - img=0 tex=0    : legitimately untextured model (flat-color)
  - img=0 tex>0    : broken bind -> requeue (delete .done in S3)

Usage:
  python harvest/sf_audit.py            # audit only
  python harvest/sf_audit.py --requeue  # also delete .done of broken models
"""
import argparse
import json
import subprocess
import sys
import urllib.request

BUCKET = "speridlabs-raw-datasets"
PREFIX = "vorago/arachne/sketchfab/"


def list_all(prefix):
    keys, token = [], None
    while True:
        cmd = ["aws", "s3api", "list-objects-v2", "--bucket", BUCKET,
               "--prefix", prefix, "--profile", "ai", "--region", "us-east-2",
               "--max-keys", "1000", "--output", "json"]
        if token:
            cmd += ["--continuation-token", token]
        d = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
        keys += [(o["Key"], str(o["LastModified"])) for o in d.get("Contents", [])]
        token = d.get("NextContinuationToken")
        if not token:
            return keys


def census_glb(key):
    """Ranged GET on a GLB: return (images, materials) from the JSON chunk."""
    url = subprocess.run(
        ["aws", "s3", "presign", f"s3://{BUCKET}/{key}",
         "--profile", "ai", "--region", "us-east-2", "--expires-in", "3600"],
        capture_output=True, text=True).stdout.strip()
    req = urllib.request.Request(url, headers={"Range": "bytes=0-262143"})
    with urllib.request.urlopen(req, timeout=30) as r:
        head = r.read(262144)
    if head[:4] != b"glTF":
        raise ValueError("not a GLB")
    js_len = int.from_bytes(head[12:16], "little")
    if 20 + js_len > len(head):
        req2 = urllib.request.Request(url, headers={"Range": f"bytes=20-{19+js_len}"})
        with urllib.request.urlopen(req2, timeout=30) as r2:
            blob = r2.read()
    else:
        blob = head
    js = json.loads(blob[20:20 + js_len].decode("utf-8", "replace"))
    return len(js.get("images", [])), len(js.get("materials", []))


def census_manifest_tex(objs, glb_keys):
    """uid -> downloaded texture count, read from manifest.json objects (small)."""
    out = {}
    glb_dirs = {k.rsplit("/", 1)[0] for k in glb_keys}
    for k, ts in objs:
        if k.endswith("/manifest.json") and k.rsplit("/", 1)[0] in glb_dirs:
            uid = k.split("/")[-2]
            try:
                url = subprocess.run(
                    ["aws", "s3", "presign", f"s3://{BUCKET}/{k}",
                     "--profile", "ai", "--region", "us-east-2",
                     "--expires-in", "3600"],
                    capture_output=True, text=True).stdout.strip()
                with urllib.request.urlopen(url, timeout=30) as r:
                    m = json.loads(r.read())
                out[uid] = len(m.get("textures") or {})
            except Exception:
                out[uid] = 0
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--requeue", action="store_true",
                    help="delete S3 .done markers of broken (img=0 tex>0) models")
    a = ap.parse_args()

    objs = list_all(PREFIX)
    glbs = [(k, ts) for k, ts in objs if k.endswith("textured.glb")
            and ".staging" not in k]
    tex_count_local_cache = census_manifest_tex(objs, [k for k, _ in glbs])
    print(f"GLBs to census: {len(glbs)}", flush=True)
    good, flat, broken = [], [], []
    for i, (k, ts) in enumerate(glbs):
        uid = k.split("/")[-2]
        try:
            imgs, mats = census_glb(k)
        except Exception as e:
            print(f"  ERR {uid[:8]}: {e}", flush=True)
            continue
        tex_n = tex_count_local_cache.get(uid)
        if imgs > 0:
            good.append(uid)
        elif tex_n and tex_n > 0:
            broken.append(uid)
        else:
            flat.append(uid)
        print(f"  [{i+1}/{len(glbs)}] {uid[:8]} img={imgs} mat={mats}", flush=True)
    print(f"good(img>0): {len(good)}  flat-color: {len(flat)}  broken: {len(broken)}")
    if a.requeue and broken:
        for uid in broken:
            subprocess.run(["aws", "s3", "rm",
                           f"s3://{BUCKET}/{PREFIX}{uid}/.done",
                           "--profile", "ai", "--region", "us-east-2",
                           "--only-show-errors"], check=False)
        print(f"requeued {len(broken)} broken models (.done deleted)")
    return good


if __name__ == "__main__":
    main()
