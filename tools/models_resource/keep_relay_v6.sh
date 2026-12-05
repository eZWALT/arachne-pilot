#!/bin/bash
# Keep the ARACHNE models-resource relay alive (daemonized, survives shell exit).
# Usage: keep_relay_v6.sh [root_dir]
set -u
ROOT="${1:-/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/downloads/models-resource-all}"
PY="/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/.venv-arachne/bin/python"
SRV="/Users/ezwalt/SPERIDLABS/ludorum-pb-monitor/arachne-hack-pilot/tools/models_resource/relay_server.py"
mkdir -p "$ROOT"

while true; do
  if ! curl -s -m 3 -o /dev/null http://127.0.0.1:8978/; then
    "$PY" "$SRV" 8978 "$ROOT" >> /tmp/relay.log 2>&1 &
    RELAY_PID=$!
    disown $RELAY_PID 2>/dev/null || true
    echo "$(date -u +%FT%TZ) relaunched relay pid=$RELAY_PID" >> /tmp/relay.log
  fi
  sleep 30
done
