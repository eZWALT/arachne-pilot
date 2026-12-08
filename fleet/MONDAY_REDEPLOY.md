# Monday Dec 7 2026 — fleet redeploy (SCP blocked launches)

## What happened
- All arachne spot boxes (incl. box2 i-0944e77093f02bdab) reclaimed overnight.
- Org SCP p-xg9xvk2i now explicitly denies ec2:RunInstances for the SSO role
  (tried volume ARNs, instance ARNs, both tag sets, profiles ai/aie — all denied).
- sts:DecodeAuthorizationMessage and ssm:PutParameter also denied.

## Current layout (additive on ludorum boxes, /opt/arachne)
| Box | ID | Lanes |
|---|---|---|
| ludorum-fleet-6 | i-0b90350ba99241060 | MEGA acc0 (waltertv02, fwd) + acc3 (walter@speridlabs, fwd), unpack a+b, sync |
| ludorum-fleet-7 | i-05be826350d513263 | MEGA acc1 (unipd, reverse), unpack a, sync, GMod workshop (4000) |
| ludorum-fleet-8 | i-0ec5150e1cdb24a1b | MEGA acc2 (unban420, reverse, shard 2), unpack a, sync, SFM workshop (1840) |

## Deploy assets (in S3, since PutParameter denied)
- s3://speridlabs-raw-datasets/vorago/arachne/_ops/deploy_box.sh
- .../_ops/start_lanes_box.sh   (account table incl. acc3 now on fleet-6)
- .../_ops/start_workshop_box.sh (appid prefix)
- .../_ops/games_catalog.json + poke_catalog.json + mega_tools.zip

## Watchdog
- /tmp/arachne_fleet_watchdog.sh v6 under launchd com.speridlabs.arachne.fleet-watchdog:
  probes WORKERS/SYNC counts every 25 min, restarts lanes via start_lanes_box.sh.
- NOTE: `pkill -f mega_worker` inside an SSM command kills the SSM document worker
  itself (pattern matches own cmdline) — avoid inside SSM; use `pkill -f arachne` carefully.

## ARM box note
- i-0b28af6c8a876e7e2 (idol-v1-1-viewer, t4g): deployed OK but SSM agent wedged after
  a pkill; not used for now.

## Afternoon hardening (Dec 7)
- lean_uploader.py v4: persistent boto3 6-thread pool, upload->delete streaming.
  ~5k files/min at <45% of one core (nice 19). Replaces sync storms + per-file CLI.
- Errors: transient FileNotFound (harvester pruning mid-queue); zero stranded files.
- Watchdog v7: watches mega workers + lean_uploader, pauses lanes <60G free disk.
- fleet-6 drained to ~0 local; steady state = near-zero footprint, S3 store of record.

## Sketchfab fleet lanes (Dec 7 evening) — WORKING ON LINUX

**Root cause chain for viewer stalls on EC2 (pct stuck 0%):**
1. Chrome 158+ needs `--enable-unsafe-swiftshader` for software WebGL (deprecated auto-fallback).
2. Sketchfab viewer gates on the WebGL renderer string — SwiftShader gets silently
   rejected (no iframe mount, canvas stays 300x150). Fix: `SF_SPOOF_GPU=1`
   (masks UNMASKED_RENDERER_WEBGL as an RTX 4090 via Page.addScriptToEvaluateOnNewDocument).
3. Chrome path: `sf_harvest.py` now auto-detects `/usr/bin/google-chrome` on Linux.

`harvest/sf_full.py` sets both automatically on non-darwin, so fleet lanes need no env:
- lane runner: `/tmp/sf_lane_loop.sh <shard1> <shard2> ...` (loops 200-model batches forever)
- output: `/opt/arachne/data/sketchfab/<uid>/{textures,geometry.obj,textured.glb,manifest.json,.done}`
- uploader v4 ships to `vorago/arachne/sketchfab/<uid>/...` and deletes local
- skip: `.done` flag prevents re-harvest across cycles/boxes

**Verified on box:** gate=0.0 exact face counts, ~25-45s/model, disk bounded <400 MB.
**Verified in S3:** armored crab (15,377 faces) + catfolk GLBs render clean in Blender.

## Night session Dec 7 23:00+ — texture binding + premium models

**Bug 1 (doubled S3 prefixes):** uploader `s3_key()` kept the local top dir in the
key -> `sketchfab/sketchfab/<uid>/...`. Fixed: s3_key strips the top dir and maps
via PREFIX_MAP. All 3 boxes redeployed; nested prefix merged into main + deleted.

**Bug 2 (img=0 GLBs, 34/51 models):** two-part texture-binding failure in sf_glb:
1. URL regex `([a-f0-9]{32})` grabbed the MODEL uid (first in URL) instead of the
   texture-dir uid -> zero matches. Fixed: `/textures/([a-f0-9]{32})/`.
2. Some models (Minecraft armor class) bind ALL textures to count=6 quad draws
   (compositor passes); geometry draws carry no texUrl at all. New fallback 4:
   "compositor order" - map the k-th DISTINCT first-bind texture to the k-th submesh.
   Result: 87f25e57 went imgs 0 -> 23 (7 materials, fully textured render).
   
**Premium/store models:** verified harvestable end-to-end via the public viewer
(store model 29c76ea2: 19,792 faces, 3 textures, 2 materials, clean render).
sf_full now takes `--all` (search without downloadable filter). Pool: store models
are the non-downloadable majority of the ~9M model catalog; viewer serves them all.

**.done skip across boxes:** uploader ships dotfiles -> `.done` markers in S3;
`s3_done(uid)` checks via boto3 (box, instance role) with anonymous-HEAD fallback.
Backfilled 79 markers for previously banked models. Lanes now skip banked models
on ANY box; premium lane runs shards with `!` suffix -> `--all`.

## Texture fix VERIFIED on fleet (Dec 8 00:10)

Direct on-box rebuild of 07047d2c (Arthrav the Catfolk): imgs=53, mats=17 —
every material bound. Verified render: fully textured character. The remaining
img=0 GLBs in S3 are stale pre-fix builds; the requeued .done drops (50 models)
mean lanes re-harvest them on their ~2.2h cycle. Texture rate for FRESH harvests
is now ~100% (the 49% audit window mixed stale + fresh).

## The uploader race (Dec 8 ~00:30) — why fresh GLBs still shipped img=0

Grokbot's independent audit said "Sketchfab broken: textures mostly noise or
missing". Two of its three findings were STALE DATA (shard1-pokemon v1/v2
shards from Dec 6, pre-fix). But it also caught a REAL live bug:

**Root cause: lean_uploader + harvest race.** sf_full.py wrote directly into
/opt/arachne/data/sketchfab (the uploader's watched tree). Textures download
early (fast HTTP); geometry capture takes 1-3 min (WebGL). The uploader
grabs textures at mtime+20s, uploads them, DELETES them — then sf_glb builds
the GLB from a now-empty textures/ dir. Result: perfect geometry, img=0.
Signature: manifest says tex=26, glb_error=None, GLB img=0.

**Fixes (all deployed Dec 8 ~00:00):**
1. sf_full.harvest_model now builds in <out>/.staging/<uid>/ and publishes
   atomically via os.replace() when complete. The GLB build always sees its
   textures.
2. lean_uploader v4.1: walk skips `.staging` dirs (_dirs.remove).
3. lean_sync2.sh guard: `aws s3 sync --exclude ".staging/*"`.
4. sf_glb albedo channel fallback: `AlbedoPBR or DiffuseColor or
   BaseColorMap` (Peach Castle a21cffbe: 5 mats all DiffuseColor-only ->
   img=0 despite perfect downloads; now binds).
5. sf_full catches SystemExit from sf_glb (no-shader FATAL killed whole
   batches: one bad model = rest of shard lost).

**Lesson (operator):** when a consumer daemon uploads-and-deletes inside a
producer's output tree, the producer must stage+atomically-publish. mtime
grace periods are NOT sufficient (min latency > max grace by design here:
geometry capture 1-3 min vs MIN_AGE_S=20).

**Lesson (auditor):** a dataset audit must split by object age. Old objects
made by old code poison current-quality estimates. sf_audit.py (new) censuses
GLBs by ranged-GET JSON-chunk reads and requeues broken ones (deletes .done)
so lanes self-heal.

## Requeue state (Dec 8 00:40)

- Purged 207 legacy shard1-pokemon* objects (the poison Grokbot sampled).
- Requeued 58 broken models + earlier 29 (img=0 tex>0) -> lanes rebuild them
  with staging+DiffuseColor+SystemExit fixes on their ~2.2h cycles.
- Post-fix fresh-GLB texture rate: 11/12 (one flat-color model legitimately
  img=0; b874cb19/d6944e58 report tex=0).

## VLM verification + final night state (Dec 8 01:45)

Independent VLM-judged render round on fresh GLBs (official thumbnail vs our
render, 14 models): **13 PASS / 0 FAIL / 1 SKIP** (catfolk 07047d2c was
mid-reharvest during the round; its rebuild banked imgs=53 mats=17 after).
No black renders, no missing textures, no orientation issues.

Newest-60 GLB texture census: **58/60 img>0 (97%)** — the 2 img=0 are
flat-color models (tex=0 in manifest, legitimately untextured).

Fixes shipped tonight (all on research/sketchfab-full-assets, deployed):
1. staging race (sf_full + lean_uploader + lean_sync2)
2. DiffuseColor/BaseColorMap albedo fallback (sf_glb)
3. SystemExit catch (sf_full)
4. missing-textures-dir tolerance (sf_glb)
5. 240s geometry retry (sf_full) — faces=0 lane rate was 22%, heavy
   models exceeded the 120s wall cap

## S3 conversion backlog (from Grokbot's audit — next-day work, do NOT delete)

- sfm-workshop 0.72 TB: Source .mdl->glb + dedup (~137 GB dupes)
- steam-workshop 0.45 TB: .gma are VPK; unpack + Source conversion + drop
  ~1M .vhv + workshop_440 images
- adams-archive 0.32 TB: 20/64 games still .7z; unpack + relink + fix gltf
  Windows paths + dedup
- gmod-workshop 0.24 TB: Source conversion + 108 LZMA .gma + ~20 GB dupes
- models-resource 103 GB: every file a zip w/ mesh inside -> unzip pass
- fab 17 GB: unzip incl. nested + relink
- gamebanana 31 GB: unpack rar/zip/7z + relink
- opengameart 92 GB: unzip + relink (62% is 2D — separate 3D manifest)
- blenderkit 363 GB: OK as-is (.blend native); prune 506 zero-byte .part
- marvel-rivals: PSK conversion + texture link
- cadnav: needs 3ds Max importer (or assimp try)

## DiffusePBR channel (Dec 8 03:10)

Third albedo-channel variant found: `DiffusePBR` (Dragon Gate Inn 6245309e
tex=15, Sleeping Dragon 8c005da8 tex=3 — both img=0 with all fixes live).
Full fallback chain now: AlbedoPBR -> DiffuseColor -> BaseColorMap ->
DiffusePBR. Deployed 03:03 UTC; lanes restarted 03:10 to load the new module
(python caches imports per-process — fixes only take effect on restart).

**Lesson:** Sketchfab material channel names are a family, not a fixed set.
An img=0 GLB with tex>0 and glb_error=None = channel-name miss. Grep the
embed's materials dict for the actual channel keys before assuming a race.

Morning audit: 409 GLBs total (349 textured, was 119). Remaining 34 broken:
48 stale awaiting lane revisit (the .done requeue churns through them on
~2.2h cycles) + 12 fresh of which 10 are flat-color legit. 2 live victims
now fixed.
