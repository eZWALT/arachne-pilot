#!/bin/bash
# EC2 test: does sid-authenticated MEGA download work from a fresh datacenter IP?
set -uo pipefail
cd /opt/arachne/arachne-pilot 2>/dev/null || cd /opt/arachne
git fetch -q github || git pull -q origin main || true
git checkout -q research/sketchfab-full-assets 2>/dev/null || true
git pull -q github research/sketchfab-full-assets || true
pip install -q cryptography requests pycryptodome 2>/dev/null || pip3 install -q cryptography requests pycryptodome

SID="__SID__"
python3 - << 'EOF'
import sys, json, time, urllib.request
sys.path.insert(0, "tools/mega")
from mega_fetch import MegaFolder
from mega_account import MegaAccount

sid = json.load(open("/tmp/sid.json"))["sid"]
acct = MegaAccount.__new__(MegaAccount)
acct.sid = sid

# account quota first
print("quota:", json.dumps(acct.quota())[:120])

f = MegaFolder("https://mega.nz/folder/yWBTlSSR#mnPbM5zowdV-MUsAdEXkVw")
files = f.files()
small = [i for i in files if 0 < i["size"] < 100000][0]
print("target:", small["name"], small["size"])

t0 = time.time()
try:
    p = f.download(small, "/tmp/mega_test", sid=sid)
    print(f"AUTH DL OK: {p} in {time.time()-t0:.1f}s")
except Exception as e:
    print("AUTH DL ERR:", str(e)[:120])

# also anonymous test for contrast
try:
    p = f.download(small, "/tmp/mega_test_anon")
    print("ANON DL OK:", p)
except Exception as e:
    print("ANON DL ERR:", str(e)[:100])
EOF
