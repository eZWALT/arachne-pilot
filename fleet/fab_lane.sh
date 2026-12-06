#!/bin/bash
# Fab lane: search -> listing -> formats -> download-info -> Epic CDN -> S3.
# Recipe (LESSONS.md): /i/listings/search?q=<term> -> filter isFree client-side
#   -> /i/listings/<uid> (enumerate assetFormats)
#   -> /i/listings/<uid>/asset-formats/<fmt> (file list)
#   -> /i/listings/<uid>/asset-formats/<fmt>/files/<fileId>/download-info
#   -> downloadInfo[0].downloadUrl (no auth)
# Usage: fab_lane.sh [query terms csv]
set -uo pipefail
DEST="/opt/arachne/data/fab"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" "${1:-sword,car,tree,house,character,weapon,furniture,animal,robot,castle,bridge,vehicle,dragon,monster,spaceship,gun,sword,armor,food,plant}" <<'EOF'
import json, os, sys, time, urllib.request

dest = sys.argv[1]
queries = sys.argv[2].split(",")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
FMTS = ["glb", "fbx", "blender", "obj", "gltf", "usdz", "unreal-engine"]

def get_json(url, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))

def fetch(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=600) as r, open(path + ".part", "wb") as f:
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
            try: seen.add(json.loads(line)["uid"])
            except Exception: pass

banked = 0
for q in queries:
    cursor = None
    pages = 0
    while pages < 12:  # cursor depth 12 ~ 8x listings
        url = f"https://www.fab.com/i/listings/search?q={q}&limit=24"
        if cursor:
            url += f"&cursor={cursor}"
        try:
            d = get_json(url)
        except Exception as e:
            print(f"! {q} search: {str(e)[:60]}", flush=True)
            break
        results = d.get("results", [])
        if not results:
            break
        for r in results:
            if not r.get("isFree"):
                continue
            uid = r.get("uid")
            if not uid or uid in seen:
                continue
            try:
                det = get_json(f"https://www.fab.com/i/listings/{uid}")
                fmts = det.get("assetFormats") or []
                for fmt in fmts:
                    fcode = (fmt.get("assetFormatType") or {}).get("code") or fmt.get("format")
                    if not fcode or fcode not in FMTS + ["converted-files"]:
                        continue
                    try:
                        fl = get_json(f"https://www.fab.com/i/listings/{uid}/asset-formats/{fcode}")
                    except Exception:
                        continue
                    for fi in (fl.get("files") or []):
                        fid = fi.get("id") or fi.get("uid")
                        if not fid:
                            continue
                        try:
                            di = get_json(f"https://www.fab.com/i/listings/{uid}/asset-formats/{fcode}/files/{fid}/download-info")
                            dl = (di.get("downloadInfo") or [{}])[0].get("downloadUrl")
                            if not dl:
                                continue
                            fname = fi.get("filename") or f"fab_{uid}_{fcode}_{fid}"
                            out = os.path.join(dest, fname)
                            if not os.path.exists(out):
                                fetch(dl, out)
                            with open(state, "a") as f:
                                f.write(json.dumps({"uid": uid, "file": fname, "q": q}) + "\n")
                            seen.add(uid)
                            banked += 1
                            print(f"+ {q}/{fname[:40]}", flush=True)
                            break  # one file per listing is enough
                        except Exception:
                            continue
                    if uid in seen:
                        break
            except Exception as e:
                print(f"! {uid}: {str(e)[:60]}", flush=True)
            time.sleep(0.15)
        cursor = d.get("cursor") or d.get("nextCursor")
        if not cursor:
            break
        pages += 1
    print(f"~ {q} done ({banked} total)", flush=True)
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/vorago/arachne/fab/" || true
find "$DEST" -type f -not -name '_state.jsonl' -mtime +3 -delete 2>/dev/null || true
echo "fab lane COMPLETE"
