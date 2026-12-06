# Sketchfab shard 1: q=pokemon (12 models, 2026-12-03)

First production run of the session-parse pipeline (per-session GLSL dequant
constant parsing, SF_SKIN=off, float4 decode). ~24s/model single-threaded on
laptop incl. texture download + GLB build + render gate.

- 12/12 harvested, 11/12 face-gate PASS (|delta| < 1% vs API faceCount)
- 1 gate flag: Mew (4c9dfbb5) delta 0.996 — geometry complete but likely
  double-counted overlay pass; verify before ingestion at scale
- Charizard: 1.05M faces, 1 texture — heaviest
- S3: s3://speridlabs-raw-datasets/vorago/arachne/sketchfab/shard1-pokemon/
  (GLB + OBJ + textures + manifest per model; raw_buffers excluded)
