#!/bin/bash
# PokéModels MEGA fetch loop: retries the full folder every 20 min until
# quota window resets (-9 EOVERQUOTA clears). Logs to _fetch.log.
cd "$(dirname "$0")/../.."
URL="https://mega.nz/folder/elJhVC5D#NU-yzmXuTlsIIzXAMLKVaA"
OUT="downloads/mega-pokemon"
mkdir -p "$OUT"
while true; do
  .venv-arachne/bin/python tools/mega/mega_fetch.py get "$URL" "$OUT" >> "$OUT/_fetch.log" 2>&1
  n=$(find "$OUT" -name "*.zip" | wc -l | tr -d ' ')
  echo "$(date +%H:%M:%S) have $n/81 zips" >> "$OUT/_fetch.log"
  if [ "$n" -ge 81 ]; then echo "$(date +%H:%M:%S) COMPLETE" >> "$OUT/_fetch.log"; break; fi
  sleep 1200
done
