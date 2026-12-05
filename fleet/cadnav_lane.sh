#!/bin/bash
# cadnav lane: sequential-ID sweep, 2-hop download -> S3.
# Usage: cadnav_lane.sh <start_id> <end_id>
set -uo pipefail
START="${1:-1}"; END="${2:-55207}"
DEST="/opt/arachne/data/cadnav"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" "$START" "$END" <<'EOF'
import os, re, sys, time, urllib.request

dest, start, end = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) arachne/1.0"}
state = os.path.join(dest, "_state.jsonl")
seen = set()
if os.path.exists(state):
    with open(state) as f:
        for line in f:
            try: seen.add(int(json.loads(line)["id"]))
            except Exception: pass

def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.geturl()

import json
banked = 0
for i in range(start, end + 1):
    if i in seen or os.path.exists(os.path.join(dest, f"cadnav_{i}.zip")):
        continue
    try:
        html, _ = get(f"https://www.cadnav.com/3d-models/model-{i}.html")
        m = re.search(rb'download\.php\?open=0&amp;aid=(\d+)&amp;cid=(\d+)', html)
        if not m: continue
        aid, cid = m.group(1).decode(), m.group(2).decode()
        _, hop1url = get(f"https://www.cadnav.com/plus/download.php?open=0&aid={aid}&cid={cid}")
        time.sleep(0.8)
        m2 = re.search(rb'open=2&amp;id=(\d+)&amp;uhash=([a-f0-9]+)', _ if isinstance(_, bytes) else b"")
        blob, _ = get(hop1url)  # follow redirect
        # parse uhash from hop1 page
        m2 = re.search(rb'id=(\d+)&amp;uhash=([a-f0-9]+)', blob)
        if not m2: continue
        dl = f"https://www.cadnav.com/plus/download.php?open=2&id={m2.group(1).decode()}&uhash={m2.group(2).decode()}"
        time.sleep(0.8)
        data, _ = get(dl, timeout=300)
        out = os.path.join(dest, f"cadnav_{i}.zip")
        with open(out + ".part", "wb") as f: f.write(data)
        os.replace(out + ".part", out)
        with open(state, "a") as f: f.write(json.dumps({"id": i, "file": out}) + "\n")
        banked += 1
        print(f"+ {i}", flush=True)
    except Exception as e:
        print(f"! {i}: {e}", flush=True)
    time.sleep(0.8)
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/arachne/cadnav/" || true
find "$DEST" -name '*.zip' -mtime +3 -delete 2>/dev/null || true
echo "cadnav lane COMPLETE"
