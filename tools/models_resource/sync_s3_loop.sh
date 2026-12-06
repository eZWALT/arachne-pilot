#!/bin/bash
# Continuous S3 sync for models-resource-all downloads.
# Runs every 10 min: local downloads -> s3://speridlabs-raw-datasets/vorago/arachne/models-resource/
set -u
export AWS_PROFILE=ai
export PATH="/Users/ezwalt/homebrew/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
SRC="/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/downloads/models-resource-all"
DST="s3://speridlabs-raw-datasets/vorago/arachne/models-resource"

mkdir -p "$SRC"
echo "$(date -u +%FT%TZ) sync loop start" >> /tmp/tmr_sync.log
while true; do
  n=$(find "$SRC" -type f -name '*.zip' 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -gt 0 ]; then
    aws s3 sync --only-show-errors --size-only "$SRC" "$DST" 2>>/tmp/tmr_sync.log
    echo "$(date -u +%FT%TZ) synced (local zips: $n)" >> /tmp/tmr_sync.log
    # free disk: remove zips already banked to S3 and untouched for 1+ day
    find "$SRC" -type f -name '*.zip' -mtime +1 -delete 2>/dev/null
  fi
  sleep 600
done
