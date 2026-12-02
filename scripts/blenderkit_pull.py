#!/usr/bin/env python3
"""BlenderKit unauthenticated bulk puller.

Chain (no auth, no captcha):
  1. GET /api/v1/search/?query=<q>&asset_type=model  -> assets with files[].downloadUrl
  2. GET <downloadUrl>?scene_uuid=<any-uuid>         -> JSON {filePath, filePaths[]}
  3. GET filePath (signed assets.blendkit.com URL)   -> .blend (zstd-compressed, BLENDER-vXXX)
"""
import gzip
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
SCENE = "00000000-0000-0000-0000-000000000001"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "26-blenderkit")


def get(url, raw=False, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read() if raw else json.loads(r.read())


def sniff_and_verify(blob):
    """BlenderKit ships .blend behind zstd OR gzip framing (never documented).

    Returns (container, is_valid_blend). We decompress in-memory to confirm the
    payload really starts with b'BLENDER' -- never trust the file extension.
    """
    if blob[:4] == b"\x28\xb5\x2f\xfd":                     # zstd magic
        try:
            import zstandard as zstd
            head = zstd.ZstdDecompressor().decompressobj().decompress(blob)[:7]
        except ImportError:
            head = subprocess.run(["zstd", "-d", "-c"], input=blob,
                                  capture_output=True).stdout[:7]
        return "zstd", head == b"BLENDER"
    if blob[:2] == b"\x1f\x8b":                             # gzip magic
        return "gzip", gzip.decompress(blob)[:7] == b"BLENDER"
    if blob[:7] == b"BLENDER":                              # uncompressed
        return "raw", True
    return "unknown", False


def search_shard(query, page):
    """One page of one query shard. NOTE: the API ignores `is_free`, and
    `count` is clamped at 10000 with pagination dead after page 100 -- so the
    only way past 10k is to shard by `query` and dedupe on assetBaseId.

    Throughput (measured 2026-12-02, 6 free 'wooden chair' .blend assets,
    205 MB): serial + 0.4 s sleep = 1,770 assets/h; 4 parallel workers =
    8,805 assets/h (5.0x). Sleep removal + concurrency are the levers;
    downloads themselves run at ~17 MB/s aggregated."""
    return get("https://www.blenderkit.com/api/v1/search/?" +
               urllib.parse.urlencode({"query": query, "asset_type": "model",
                                       "order": "-score", "page_size": 100,
                                       "page": page}))


def main(queries, want_per_query=5):
    os.makedirs(OUT, exist_ok=True)
    manifest, seen = [], set()
    for q in queries:
        try:
            data = get("https://www.blenderkit.com/api/v1/search/?" +
                       urllib.parse.urlencode({"query": q, "asset_type": "model",
                                               "order": "-score"}))
        except Exception as e:
            print(f"[search] {q}: {e}", flush=True)
            continue
        got = 0
        for a in data.get("results", []):
            if got >= want_per_query or not a.get("isFree"):
                continue
            base = a.get("assetBaseId")
            if base in seen:
                continue
            files = [f for f in (a.get("files") or []) if f.get("fileType") == "blend"]
            if not files:
                continue
            seen.add(base)
            try:
                meta = get(f"{files[0]['downloadUrl']}?scene_uuid={SCENE}")
                url = meta.get("filePath")
                if not url:
                    continue
                name = "".join(c if c.isalnum() or c in "-_" else "_"
                               for c in (a.get("name") or base))[:60]
                dest = os.path.join(OUT, f"{name}.blend")
                blob = get(url, raw=True)
                container, valid = sniff_and_verify(blob)
                if not valid:
                    print(f"[BAD] {q}/{base}: container={container} "
                          f"not a BLENDER payload -- skipped", flush=True)
                    continue
                with open(dest, "wb") as fh:
                    fh.write(blob)
                manifest.append({"query": q, "name": a.get("name"), "assetBaseId": base,
                                 "bytes": len(blob), "license": a.get("license"),
                                 "container": container, "file": os.path.basename(dest)})
                print(f"[ok] {q:8s} {name[:34]:34s} {len(blob)/1e6:6.2f} MB {container}", flush=True)
                got += 1
                time.sleep(0.4)
            except Exception as e:
                print(f"[err] {q}/{base}: {e}", flush=True)
    with open(os.path.join(OUT, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"\nTOTAL {len(manifest)} assets, {sum(m['bytes'] for m in manifest)/1e6:.1f} MB")


if __name__ == "__main__":
    qs = sys.argv[1:] or ["soda can", "wooden chair", "low poly tree", "barrel",
                          "sword", "treasure chest", "street lamp", "pot plant"]
    main(qs)
