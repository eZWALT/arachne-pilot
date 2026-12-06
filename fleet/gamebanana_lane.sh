#!/bin/bash
# GameBanana lane: enumerate apiv11 index → ProfilePage → /dl/ zips → S3.
# Zero auth, ~2 req/s polite. Usage: gamebanana_lane.sh [max_items]
set -uo pipefail
MAX="${1:-3000}"
DEST="/opt/arachne/data/gamebanana"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" "$MAX" <<'EOF'
import json, os, sys, time, urllib.request, hashlib

dest, max_items = sys.argv[1], int(sys.argv[2])
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) arachne/1.0"}
state = os.path.join(dest, "_state.jsonl")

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

seen = set()
if os.path.exists(state):
    with open(state) as f:
        for line in f:
            try: seen.add(json.loads(line)["id"])
            except Exception: pass

banked = 0
page = 1
while banked < max_items:
    idx = get_json(f"https://gamebanana.com/apiv11/Model/Index?_nPage={page}&_nPerpage=50")
    recs = idx.get("_aRecords", [])
    if not recs: break
    for rec in recs:
        rid = str(rec["_idRow"])
        if rid in seen: continue
        try:
            prof = get_json(f"https://gamebanana.com/apiv11/Model/{rid}/ProfilePage")
            for fi in prof.get("_aFiles", []):
                dl = fi.get("_sDownloadUrl")
                if not dl: continue
                name = fi.get("_sFile") or f"gb_{rid}.zip"
                out = os.path.join(dest, name)
                fetch(dl, out)
                with open(state, "a") as f:
                    f.write(json.dumps({"id": rid, "file": name, "md5": fi.get("_sMd5Checksum")}) + "\n")
                banked += 1
                print(f"+ {name}", flush=True)
                time.sleep(0.6)
                break
        except Exception as e:
            print(f"! {rid}: {e}", flush=True)
        time.sleep(0.5)
    page += 1
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/vorago/arachne/gamebanana/" || true
find "$DEST" -name '*.zip' -mtime +3 -delete 2>/dev/null || true
echo "gamebanana lane COMPLETE"
