#!/bin/bash
# OpenGameArt lane: 207 pages of 3D art -> static file zips -> S3.
# Recipe (verified): search page 10=3D type -> item hrefs -> /sites/default/files/*.zip
# Usage: opengameart_lane.sh
set -uo pipefail
DEST="/opt/arachne/data/opengameart"
mkdir -p "$DEST"
cd /opt/arachne/arachne-pilot || exit 1

.venv-arachne/bin/python - "$DEST" <<'EOF'
import json, os, re, sys, time, urllib.request

dest = sys.argv[1]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
state = os.path.join(dest, "_state.jsonl")

def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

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
            try: seen.add(json.loads(line)["url"])
            except Exception: pass

banked = 0
for page in range(0, 210):
    try:
        html = get(f"https://opengameart.org/art-search-advanced?keys=&field_art_type_tid[]=10&page={page}")
        items = set("https://opengameart.org" + m.group(1).decode()
                   for m in re.finditer(rb'href="(/content/[^"#]+)"', html))
        for item in items:
            if item in seen:
                continue
            ihtml = get(item)
            for m in re.finditer(rb'href="(https://opengameart\.org/sites/default/files/[^"]+)"', ihtml):
                furl = m.group(1).decode()
                if furl in seen:
                    continue
                name = furl.rsplit("/", 1)[1]
                out = os.path.join(dest, name)
                if not os.path.exists(out):
                    fetch(furl, out)
                with open(state, "a") as f:
                    f.write(json.dumps({"url": furl, "item": item}) + "\n")
                seen.add(furl)
                banked += 1
                print(f"+ {name[:40]}", flush=True)
                time.sleep(0.4)
    except Exception as e:
        print(f"! p{page}: {str(e)[:60]}", flush=True)
    time.sleep(0.8)
print(f"done {banked}")
EOF

aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/vorago/arachne/opengameart/" || true
find "$DEST" \( -name '*.zip' -o -name '*.blend' \) -mtime +3 -delete 2>/dev/null || true
echo "opengameart lane COMPLETE"
