#!/bin/bash
# Steam Workshop lane: harvests appid pages with the GMA/ZIP pipeline.
# Usage: workshop_lane.sh <appid> <s3_prefix> [max_items]
set -uo pipefail
APPID="$1"; PREFIX="$2"; MAX="${3:-2000}"
DEST="/opt/arachne/data/workshop_${APPID}"
mkdir -p "$DEST"
cd /opt/arachne/ludorum-pb-monitor/arachne-hack-pilot || cd /opt/arachne

while true; do
  timeout 21600 .venv-arachne/bin/python tools/steam_workshop/harvest.py "$APPID" "$DEST" --pages 100 --max "$MAX" || true
  n=$(wc -l < "$DEST/_state.jsonl" 2>/dev/null || echo 0)
  if [ "$n" -ge "$MAX" ]; then
    echo "$(date -u +%H:%M:%S) workshop lane $APPID: target reached ($n)"
    break
  fi
  # push to S3
  aws s3 sync --only-show-errors --size-only "$DEST/extracted/" "s3://speridlabs-raw-datasets/arachne/${PREFIX}/" || true
  # prune synced local files (S3 is the store of record)
  find "$DEST/extracted" -type f -mtime +1 -delete 2>/dev/null || true
  find "$DEST/extracted" -type d -empty -delete 2>/dev/null || true
  sleep 300
done
aws s3 sync --only-show-errors --size-only "$DEST/extracted/" "s3://speridlabs-raw-datasets/arachne/${PREFIX}/" || true
echo "$(date -u +%H:%M:%S) workshop lane $APPID COMPLETE"
