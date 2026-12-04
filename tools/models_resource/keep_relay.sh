#!/bin/bash
# Keep the Models Resource relay alive while the pokemon harvest runs.
# tools/models_resource/ -> repo root is three levels up.
cd "$(dirname "$0")/../../.." || exit 1
while true; do
  if ! curl -s -m 2 http://127.0.0.1:8978/ >/dev/null 2>&1; then
    echo "$(date +%H:%M:%S) relay down, restarting" >> /tmp/mr_relay.log
    nohup python3 arachne-hack-pilot/tools/models_resource/relay_server.py \
      8978 arachne-hack-pilot/downloads/models-resource-pokemon >> /tmp/mr_relay.log 2>&1 &
  fi
  sleep 15
done
