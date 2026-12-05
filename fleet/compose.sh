#!/bin/bash
# ARACHNE fleet compose — launch the Sunday lanes on c7i.xlarge spot.
# Usage: [bash] compose.sh [mega_shards]
#   mega_shards: how many MEGA nodes (default 3; more IPs = more quota)
set -euo pipefail
cd "$(dirname "$0")"

MEGA_SHARDS="${1:-3}"

# Lane 2: Steam Workshop GMod + SFM continuation (already proven, 3.2k items banked)
bash launch_node.sh arachne-ws-gmod workshop 4000
bash launch_node.sh arachne-ws-sfm workshop 1840

# Lane 5: GameBanana 3D Models (3,224 items, zero auth)
bash launch_node.sh arachne-gamebanana gamebanana 3000

# Lane A: cadnav + archive3d direct-download walkers
bash launch_node.sh arachne-cadnav cadnav 1 28000
bash launch_node.sh arachne-archive3d archive3d 1 30000

# Lane 3: MEGA engine — PokéModels (81 zips, ~15 GB) sharded across nodes
POKEMODELS="https://mega.nz/folder/elJhVC5D#NU-yzmXuTlsIIzXAMLKVaA"
for i in $(seq 1 "$MEGA_SHARDS"); do
  bash launch_node.sh arachne-mega-$i mega "pokemodels" "$POKEMODELS"
done

echo "=== FLEET COMPOSED ==="
