# LAUNCH PLAN — ARACHNE continuous ingestion on Spot Instances

**Goal:** the Ludorum-TPB pattern, but for 3D assets: a swarm of cheap spot
workers that continuously pull source assets, verify them, and land them in
`s3://speridlabs-raw-datasets/vorago/arachne/` — surviving spot kills, restarts, and
node churn with zero lost work.

**Design principle stolen from Ludorum:** jobs are idempotent, state lives in
S3 (not on nodes), and any worker can die at any moment. Like torrent peers
taking pieces, each spot node claims a deterministic **shard** and grinds it.
No orchestrator, no database, no babysitting.

---

## 0. Provenance status (what "native" means, per source)

| class | sources | fidelity |
|---|---|---|
| **Byte-native** (28 banked dirs) | Fab, BlenderKit, itch.io, GameBanana, cadnav, archive3d, p3dm, free3d, CGTrader, TurboSquid, RenderHub, sfmlab, open3dlab, smutbase, DAZ, render-state, renderotica, deviantart, blendswap, opengameart, hyper3d, tripo, grabcad, warehouse, desirefx, stlanime, hot4share, render-state | files are byte-identical to what the site serves; per-source provenance manifests |
| **Geometry-exact reconstruction** (1) | Sketchfab | V/F counts match site-reported exactly (8/8 verified); **textures not captured yet** — needs texture-unit interception |
| **Excluded** | Renderosity | user decision (2 days of 429s, no banked files) |

**So: yes — everything except Sketchfab is byte-native.** Sketchfab is the one
lane that needs the texture-capture upgrade before it feeds the dataset.

---

## 1. Architecture: shard-manifest swarm (why not SQS on day 1)

The pilot measured everything we need to size a *stateless* swarm:

- Every Lane-A source is a **deterministic walk**: term list (Fab ~190 seeds),
  sequential IDs (cadnav, free3d, archive3d), or cursor pages (BlenderKit,
  GameBanana, itch.io tags).
- Writes are **content-addressed** (`sha256` keys, write-once), so overlapping
  shards are harmless — dedupe falls out of the storage layout for free.
- Spot interruptions are handled by **S3 as the ledger**: a node marks progress
  by uploading per-shard manifests; a relaunched node reads its shard's
  manifest and skips what's done.

That means **no SQS, no orchestrator, no fleet manager** for phase 1. A node
is:

```
boot → attach instance profile → read shard table in S3 → claim free shard
     → run puller loop (existing pilot code) → extract archives (depth 5)
     → verify mesh (faceCount gate + range check) → sha256 → S3 write
     → append manifest line → repeat → die happily when spot reclaims it
```

When we add Lane B/C (sessions, captchas), *then* an SQS queue per lane earns
its keep. Lane A never needs it.

### Shard table

`s3://speridlabs-raw-datasets/vorago/arachne/_shards/lane-a.json` — generated once
from the pilot's proven term lists:

```json
{"shards": [
  {"id": "fab-000", "source": "fab", "seeds": ["sword", "chair", ...], "claim": null},
  {"id": "cadnav-000", "source": "cadnav", "id_range": [1, 5000], "claim": null},
  ...
]}
```

A node claims by conditional PUT (claim = instance-id + heartbeat). Stale
claims (>1h, no heartbeat) are re-claimable. This is ~100 lines of Python,
not a framework.

---

## 2. Storage layout (Vorago-compatible)

Follows the existing bucket conventions (`MANIFEST.sha256`, write-once, size
verify — as used by `2k2k/` and Ludorum's `_fleet/` prefixes):

```
s3://speridlabs-raw-datasets/vorago/arachne/<source>/<sha256[:2]>/<sha256>.<ext>   # raw payload
s3://speridlabs-raw-datasets/vorago/arachne/<source>/<sha256[:2]>/<sha256>.json   # provenance:
    # source url, license, author, vertexCount/faceCount (verified), acquired_at
s3://speridlabs-raw-datasets/vorago/arachne/_manifests/<shard-id>.jsonl          # progress ledger
```

Raw-first, convert-later: GLB conversion (like `2k2k/converted_glb/`) is a
separate offline pass over banked raws — spot nodes shouldn't burn CPU on
Blender when the job is bandwidth.

---

## 3. Fleet & cost (all measured, no guesses)

| lane | instances (spot) | role | measured basis | est. cost |
|---|---|---|---|---|
| **A** — pure HTTP | 6× `c7g.xlarge` (or `m7i.xlarge`) | Fab 24–29 GB/h/process; cadnav/archive3d/free3d/p3dm/GameBanana/itch.io/BlenderKit walkers | pilot measured per-process rates | ~$0.30–0.50/h ≈ **$10/day** |
| **D** — Sketchfab | 4–8× `c7g.xlarge` | 250–300 models/h/machine, 76% pass gate | pilot measured | 1.49M models ≈ 5,400 machine-h ≈ **$350 total** (but **wait for texture capture**) |
| **B** — session | 2× `m7g.large` | CGTrader/RenderHub/DAZ/TurboSquid warm jars | pilot recipes | ~$5/day |
| **C** — adversarial | 1× `m7g.large` trickle | hot4share/syncs, renderotique cart | pilot measured 60s walls | ~$3/day |

**The real cost is storage, not compute:** at Lane-A full tilt (~30 TB/day) S3
Standard is ~$690/day/month-of-retention; lifecycle to Glacier after 30 days
or dedupe-first (write-once sha256 keys make re-crawls free).

**Networking (the NAT trap):** public subnets + S3 Gateway Endpoint, per
`ARCHITECTURE.md` §4. Zero NAT gateway bytes.

**Credentials:** instance profile role with write access to
`speridlabs-raw-datasets/vorago/arachne/*` only. No keys on disk, nothing to leak
from a reclaimed spot node.

---

## 4. Launch procedure (one command per lane)

```bash
# 0. one-time: generate shard table + IAM role (runbook in repo)
python harvest/gen_shards.py --lane a --out s3://.../arachne/_shards/lane-a.json

# 1. launch Lane A — spot fleet, 6 nodes, 24h max, 5% max price
bash scripts/launch_lane_a.sh
#    (aws ec2 request-spot-fleet ... user-data runs scripts/node_bootstrap.sh)

# node_bootstrap.sh: attach → venv → pip install -r requirements.lock
#   → claim shard → exec harvest/swarm_pull.py --shard $claimed
#   → tmux supervise loop (never nohup — pilot lesson) → upload manifests
```

Kill/resize anytime: `aws ec2 modify-spot-fleet-request`. Lost nodes cost
nothing; their shard goes stale and gets re-claimed.

**Definition of done (phase 1):** 7 days, Lane A only, target **5–10 TB
banked** with ≥95% shard completion, dedupe rate measured, zero >1h gaps in
shard heartbeats. Then decide Lane B/D scale-up on data.

---

## 5. Sequencing

1. **Now → day 1:** build `harvest/swarm_pull.py` (generalize
   `fab_supervise.sh` + per-source pullers to the shard contract), IAM role,
   `launch_lane_a.sh`, `gen_shards.py`. Test on 1 on-demand node, 1 shard,
   100 GB.
2. **Day 2–8:** Lane A fleet at 6 spot nodes. Watch shard heartbeat + S3
   write rate + 429 rate per host (add per-host throttle/proxy only if 429s
   appear — pilot says they mostly don't on Lane A).
3. **Parallel, cheap:** Sketchfab texture-unit interception (extends the
   existing `bufferData` hook to TEXTURE_2D uploads). Only after that does
   Lane D mass-run make sense (else we bank 1.5M grey meshes).
4. **Day 9+:** Lane B warm-session workers (CGTrader/RenderHub/DAZ), Lane C
   trickle.

---

## 6. Risks & guards

| risk | guard |
|---|---|
| site rate-limits a fleet IP | per-host token-bucket in swarm_pull; sticky-IP proxy pool only when 429 rate >1% (measure first) |
| spot reclaims mid-write | S3 multipart + write-once keys; a truncated upload never gets a manifest line |
| nested archives hide meshes (pilot lesson) | mandatory depth-5 extraction + faceCount gate before marking done — the verifier exists (`verify_sources.py` logic) |
| same asset from 2 shards | sha256 key → second write is a no-op; dedupe measured for free |
| Fab listing depth was the real cap (not bandwidth) | shard table pre-expands cursor pages (12+/term, pilot-measured 8× lift) |
| worker dies on shell teardown | tmux everywhere (pilot lesson, `nohup` bug) |
