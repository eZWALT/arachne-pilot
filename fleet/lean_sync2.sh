#!/bin/bash
# Arachne lean guard v2: prefix-aware, prune synced raw data aggressively.
declare -A PREFIX=(
  [adams-archive]=adams-archive
  [workshop_4000]=gmod-workshop
  [workshop_1840]=sfm-workshop
)
while true; do
  for D in /opt/arachne/data/*/; do
    N=$(basename "$D")
    P=${PREFIX[$N]:-$N}
    aws s3 sync --only-show-errors --size-only --exclude ".staging/*" "$D" "s3://speridlabs-raw-datasets/vorago/arachne/${P}/" 2>/dev/null
  done
  # prune .done games (raw zips already in S3 via worker + sync above)
  for G in /opt/arachne/data/adams-archive/*/; do
    [ -f "$G/.done" ] || continue
    find "$G" -type f ! -name ".*" -mmin +10 -delete 2>/dev/null
  done
  find /opt/arachne/data/adams-archive -mindepth 1 -type d -empty -delete 2>/dev/null
  # prune workshop raws + extracts older than 30 min (synced by pass above or old ws_sync)
  for W in /opt/arachne/data/workshop_*/; do
    [ -d "$W" ] || continue
    find "$W" -type f -mmin +30 -delete 2>/dev/null
    find "$W" -mindepth 1 -type d -empty -delete 2>/dev/null
  done
  find /opt/arachne/unpack-a /opt/arachne/unpack-b -type f -mmin +120 -delete 2>/dev/null
  sleep 300
done
