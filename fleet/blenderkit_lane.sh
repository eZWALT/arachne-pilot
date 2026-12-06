#!/bin/bash
# BlenderKit lane: query-sharded search (beats 10k cap) -> .blend files -> S3.
# Recipe from LESSONS-waveAB.md (verified 27 Nov):
#   search: /api/v1/search/?query=<q>&asset_type=model&page_size=100&page=<N>
#   download: GET <downloadUrl>?scene_uuid=<any-uuid> -> {filePath} (3 CDN urls, try in order)
#   sniff: zstd / gzip / raw BLENDER magic
# Usage: blenderkit_lane.sh
set -uo pipefail
DEST="/opt/arachne/data/blenderkit"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" <<'EOF'
import json, os, sys, time, urllib.request, uuid

dest = sys.argv[1]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
SCENE = "00000000-0000-0000-0000-000000000001"  # any well-formed uuid works
QUERIES = [
    "chair", "table", "tree", "car", "house", "sword", "gun", "character",
    "animal", "furniture", "building", "plant", "vehicle", "weapon", "door",
    "window", "lamp", "food", "rock", "stairs", "fence", "curtain", "boat",
    "plane", "train", "bridge", "castle", "robot", "monster", "creature",
    "clothes", "shoes", "hat", "bag", "tool", "machine", "engine", "pipe",
    "barrel", "crate", "box", "bottle", "cup", "plate", "flower", "grass",
    "mushroom", "couch", "sofa", "bed", "shelf", "cabinet", "desk", "chair",
]

def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def fetch(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(path + ".part", "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c: break
            f.write(c)
    os.replace(path + ".part", path)

state = os.path.join(dest, "_state.jsonl")
seen = set()
if os.path.exists(state):
    with open(state) as f:
        for line in f:
            try: seen.add(json.loads(line)["id"])
            except Exception: pass

banked = 0
for q in QUERIES:
    page = 1
    while True:
        try:
            d = get_json(f"https://www.blenderkit.com/api/v1/search/?query={q}&asset_type=model&page_size=100&page={page}")
        except Exception as e:
            print(f"! {q} p{page}: {e}", flush=True)
            break
        results = d.get("results", [])
        if not results or not d.get("next"):
            break
        for r in results:
            if not r.get("isFree"):
                continue
            rid = r.get("assetBaseId") or r.get("id")
            if rid in seen:
                continue
            # find download url
            dl = None
            for fi in r.get("files", []):
                if fi.get("downloadUrl"):
                    dl = fi["downloadUrl"]; break
            if not dl:
                continue
            try:
                dd = get_json(f"{dl}?scene_uuid={SCENE}")
                fp = dd.get("filePath") or (dd.get("filePaths") or [None])[0]
                if not fp:
                    continue
                name = f"bk_{rid}.blend"
                out = os.path.join(dest, name)
                if not os.path.exists(out):
                    fetch(fp, out)
                    # sniff: zstd/gzip/raw handled at ingest; bank as-is
                with open(state, "a") as f:
                    f.write(json.dumps({"id": rid, "file": name, "q": q}) + "\n")
                seen.add(rid)
                banked += 1
                print(f"+ {q}/{rid}", flush=True)
                time.sleep(0.4)
            except Exception as e:
                print(f"! {rid}: {str(e)[:60]}", flush=True)
        page += 1
        if page > 120:
            break
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/vorago/arachne/blenderkit/" || true
find "$DEST" -name '*.blend' -mtime +3 -delete 2>/dev/null || true
echo "blenderkit lane COMPLETE"
