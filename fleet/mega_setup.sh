#!/bin/bash
# EC2 setup: headless Chromium + MEGA webclient automation for Adam's Archive.
# The webclient protocol sails through quota where raw a=g API gets -9.
# This script installs deps; mega_worker.py does the per-folder harvesting.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
cd /opt/arachne/arachne-pilot

# python deps
pip3 install --break-system-packages -q playwright pycryptodome 2>/dev/null || pip3 install -q playwright pycryptodome
python3 -m playwright install chromium --with-deps 2>&1 | tail -1

echo "setup done"
