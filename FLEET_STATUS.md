# FLEET STATUS — 5 Dec 2026 (post-launch audit)

## Running spot nodes (c7i.xlarge, us-east-2, project=eidos)

| Node | Lane | State | Finding |
|------|------|-------|---------|
| arachne-ws-gmod (i-0da254ac9561ca7a4) | Steam Workshop 4000 | ✅ **BANKING** ~218 items | GMA pipeline proven at scale |
| arachne-ws-sfm (i-0cf41089787debe50) | Steam Workshop 1840 | ✅ **BANKING** ~283 items | ZIP-container sniff working |
| arachne-gamebanana (i-06b61665aa1d51a68) | GameBanana models | ✅ **BANKING** ~99 zips | apiv11 recipe clean |
| arachne-mega-3/4/5 | PokéModels MEGA | ⏸ quota `-9` on all 3 fresh IPs | MEGA rate-classes AWS/datacenter IPs (or folder pool drained) → **needs residential VPN** |
| arachne-cadnav (i-06f239beeca00b5d1) | cadnav sweep | ⏸ "Request Error!" hop1 from AWS; works from residential IP | **Geo/IP block → needs VPN** |
| arachne-archive3d (i-097ba92e0350d35dc) | free3d.io | ⏸ pages OK, downloads → CF "Just a moment" 403 | **Cloudflare on download hop → needs VPN** |

## Verified today (from Mac / residential IP)

- **cadnav full recipe works**: model page → `download.php?open=0` (Referer=model URL) → `open=2&uhash` (Referer=hop1 URL) → RAR. Got `model-1000` (243 KB) + `model-55238` (1.9 MB).
- **free3d.io new endpoint**: `https://free3d.io/?a=download&do=get&id=<8-hex>` → 302 → `thingbaker.com/storage/...zip`. Old `archive3d.net?id=<decimal>` form is dead (404).
- **cadnav dead zones**: IDs 380–539 are 404; 540+ live (density ~1 dead per 100). Sequential sweep from 540 is correct.
- **MEGA**: folder crypto + API fine; `-9 EOVERQUOTA` is purely IP-class. Residential or VPN egress solves it.

## Conclusions → Sunday architecture

1. **AWS-native lanes (no VPN needed)**: Steam Workshop (GMod/SFM/all Source games — 600k+ items), GameBanana (3,224 model submissions now; 573k mod bucket later), Sketchfab (WebGL capture, headless Chrome).
2. **VPN lanes (residential egress)**: MEGA (Adam's Archive ~1,824 games, PokéModels tail), cadnav (55k), free3d.io/archive3d (100k+). One m7g/c7i + a residential proxy pool covers all three.
3. **AWS IPs are fine for**: Steam CDN, GameBanana (volunteer site — keep ~2 req/s), most marketplaces.

## Repro

- Launch: `fleet/launch_node.sh <name> <lane> [args]` (SSM-managed, no SSH SG needed).
- Lanes restart-safe via `_state.jsonl` + `--size-only` S3 sync (write-once).
- Repo: public mirror `github.com/eZWALT/arachne-pilot` (main), private `speridlabs/arachne` (branch `arachne-hack-pilot`).
