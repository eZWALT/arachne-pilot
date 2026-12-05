#!/bin/bash
# archive3d lane: free3d.io mirror, pager sweep -> S3.
# Usage: archive3d_lane.sh <start_page> <end_page>
set -uo pipefail
START="${1:-1}"; END="${2:-30000}"
DEST="/opt/arachne/data/archive3d"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" "$START" "$END" <<'EOF'
import os, re, sys, time, urllib.request

dest, start, end = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) arachne/1.0"}

def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

banked = 0
for page in range(start, end + 1):
    try:
        html = get(f"https://archive3d.net/page/{page}")
        ids = re.findall(rb'\?a=view&do=gallery&id=(\d+)', html) or \
              re.findall(rb'/(\d+)\.html', html)
        if not ids: continue
        for mid in set(x.decode() for x in ids[:30]):
            out = os.path.join(dest, f"a3d_{mid}.zip")
            if os.path.exists(out): continue
            data = get(f"https://archive3d.net/?a=download&do=get&id={mid}", timeout=300)
            if len(data) < 10000: continue
            with open(out + ".part", "wb") as f: f.write(data)
            os.replace(out + ".part", out)
            banked += 1
            print(f"+ {mid}", flush=True)
            time.sleep(0.6)
    except Exception as e:
        print(f"! p{page}: {e}", flush=True)
    time.sleep(0.8)
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/arachne/archive3d/" || true
find "$DEST" -name '*.zip' -mtime +3 -delete 2>/dev/null || true
echo "archive3d lane COMPLETE"
