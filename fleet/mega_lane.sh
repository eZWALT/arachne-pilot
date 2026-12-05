#!/bin/bash
# MEGA lane: cycles MEGA folder URLs, banking zips to local disk + S3.
# Each distinct EC2 IP gets its own anonymous MEGA quota window, so
# sharding folders across fleet nodes multiplies transfer quota.
# Usage: mega_lane.sh <s3_prefix> <folder_url_1> [folder_url_2 ...]
set -uo pipefail
PREFIX="$1"; shift
DEST="/opt/arachne/data/mega"
mkdir -p "$DEST"
cd /opt/arachne/ludorum-pb-monitor/arachne-hack-pilot || cd /opt/arachne

while true; do
  for URL in "$@"; do
    timeout 3600 .venv-arachne/bin/python tools/mega/mega_fetch.py get "$URL" "$DEST" || true
  done
  # push to S3 via instance role (region pinned)
  aws s3 sync --only-show-errors --size-only "$DEST" "s3://speridlabs-raw-datasets/arachne/${PREFIX}/" || true
  n=$(find "$DEST" -name '*.zip' | wc -l)
  echo "$(date -u +%H:%M:%S) mega lane: $n zips banked"
  # prune synced files weekly-ish: keep last 3 days
  find "$DEST" -name '*.zip' -mtime +3 -delete 2>/dev/null || true
  sleep 1200
done
