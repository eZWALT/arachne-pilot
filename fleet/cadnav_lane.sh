#!/bin/bash
# cadnav lane: sequential-ID sweep, 2-hop download (referer required) -> S3.
# Verified recipe: model page -> download.php?open=0 (hop1) -> open=2&uhash (hop2, needs Referer=hop1 URL).
# Usage: cadnav_lane.sh <start_id> <end_id>
set -uo pipefail
START="${1:-1}"; END="${2:-55207}"
DEST="/opt/arachne/data/cadnav"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" "$START" "$END" <<'EOF'
import json, os, re, sys, time, urllib.request

dest, start, end = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
state = os.path.join(dest, "_state.jsonl")
seen = set()
if os.path.exists(state):
    with open(state) as f:
        for line in f:
            try: seen.add(str(json.loads(line)["id"]))
            except Exception: pass

def get(url, referer=None, timeout=60):
    h = dict(UA)
    if referer: h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

banked = 0
for i in range(start, end + 1):
    sid = str(i)
    if sid in seen or os.path.exists(os.path.join(dest, f"cadnav_{sid}.zip")):
        continue
    try:
        page_url = f"https://www.cadnav.com/3d-models/model-{sid}.html"
        html = get(page_url)
        m = re.search(rb'download\.php\?open=0&(?:amp;)?aid=(\d+)&(?:amp;)?cid=(\d+)', html)
        if not m:
            continue  # 404s / dead ids are skipped silently
        aid, cid = m.group(1).decode(), m.group(2).decode()
        hop1_url = f"https://www.cadnav.com/plus/download.php?open=0&aid={aid}&cid={cid}"
        hop1 = get(hop1_url, referer=page_url)
        m2 = re.search(rb'id=(\d+)&(?:amp;)?uhash=([a-f0-9]+)', hop1)
        if not m2:
            continue
        hop2_url = (f"https://www.cadnav.com/plus/download.php?open=2"
                    f"&id={m2.group(1).decode()}&uhash={m2.group(2).decode()}")
        data = get(hop2_url, referer=hop1_url, timeout=300)
        if len(data) < 50000 or not data.startswith(b"PK"):
            continue
        out = os.path.join(dest, f"cadnav_{sid}.zip")
        with open(out + ".part", "wb") as f: f.write(data)
        os.replace(out + ".part", out)
        with open(state, "a") as f:
            f.write(json.dumps({"id": sid, "file": out}) + "\n")
        banked += 1
        print(f"+ {sid}", flush=True)
        time.sleep(1.5)
    except Exception as e:
        print(f"! {sid}: {e}", flush=True)
    time.sleep(0.8)
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/vorago/arachne/cadnav/" || true
find "$DEST" -name '*.zip' -mtime +3 -delete 2>/dev/null || true
echo "cadnav lane COMPLETE"
