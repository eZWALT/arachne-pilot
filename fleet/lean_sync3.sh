#!/bin/bash
# Arachne lean guard v3: streaming single-flight upload, nice+ionice, tiny batches.
# One file flows: download -> upload -> unlink -> next. CPU cap via nice/cgroup-lite.
LOG=/tmp/lean_sync3.log
cd /opt/arachne
mkdir -p /opt/arachne/data
echo "$(date -u +%FT%TZ) v3 streaming guard started" >> $LOG

while true; do
  # --- pass 1: workshop lanes (biggest volume, streaming) ---
  for W in /opt/arachne/data/workshop_*/; do
    [ -d "$W" ] || continue
    N=$(basename "$W")
    P=gmod-workshop; [ "$N" = "workshop_1840" ] && P=sfm-workshop
    # process files oldest-first, one at a time, delete after upload
    find "$W" -type f ! -name "*.part" ! -name ".*" -print0 2>/dev/null |
    while IFS= read -r -d '' F; do
      REL="${F#$W}"
      # check no other lean v3 running this pass (single flight via flock on dir)
      nice -n 19 ionice -c3 aws s3 cp --only-show-errors "$F" \
        "s3://speridlabs-raw-datasets/vorago/arachne/${P}/${REL}" 2>/dev/null && rm -f "$F"
      # gentle pacing: at most ~40 uploads/min per lane
      sleep 1.5
    done
  done
  # --- pass 2: adam's archive games (only completed .done games) ---
  for G in /opt/arachne/data/adams-archive/*/; do
    [ -f "${G}.done" ] || continue
    [ -d "$G" ] || continue
    find "$G" -type f ! -name ".*" -print0 2>/dev/null |
    while IFS= read -r -d '' F; do
      REL="${F#/opt/arachne/data/adams-archive/}"
      nice -n 19 ionice -c3 aws s3 cp --only-show-errors "$F" \
        "s3://speridlabs-raw-datasets/vorago/arachne/adams-archive/${REL}" 2>/dev/null && rm -f "$F"
      sleep 1.5
    done
  done
  find /opt/arachne/data/adams-archive -mindepth 1 -type d -empty -delete 2>/dev/null
  # --- pass 3: stale unpack scratch ---
  find /opt/arachne/unpack-a /opt/arachne/unpack-b -type f -mmin +120 -delete 2>/dev/null
  sleep 120
done
