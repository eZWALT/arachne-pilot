# ARACHNE-HACK — Sunday Fleet Launch List (v1, 5 Dec 2026)

**Rule:** only sources where the FULL pipeline (enumerate → download → extract → textured render sanity-check) has been proven in the pilot. Game-ripping repositories first (they're pre-extracted community rips — no hacking/decompiling needed on our side), then marketplace lanes.

**Total banked so far (local):** 7,873 Pokemon zips (10 GB) · 784 GMod items (128k files) · 35+ marketplace/rip sources sampled. S3: `s3://speridlabs-raw-datasets/vorago/arachne/` mirrors both Pokemon + GMod lanes (12,295+ objects and climbing).

---

## TIER 1 — GAME-RIP REPOSITORIES (launch first, easiest, highest volume)

| # | Source | Est. volume | Recipe status | How it works | Fleet notes |
|---|--------|-------------|---------------|--------------|-------------|
| 1 | **The Models Resource** (models.spriters-resource.com) | ~540k models, all consoles | ✅ **PROVEN — 7,873 banked tonight** | CF-relay via blessed browser tab; in-page worker downloads zips → localhost relay → disk → S3 | 2× m7g.xlarge + residential VPN. ~500 models/h/tab; 3 tabs/instance. **Textures Resource (sibling site) = same recipe, ~100k sheets** |
| 2 | **Steam Workshop — GMod** (app 4000) | ~600k items | ✅ **PROVEN — 784 banked, LZMA+GMA parser battle-tested** | Unauthenticated browse HTML → GetPublishedFileDetails → CDN `.gma` (LZMA1) → extract | No VPN needed (Steam CDN is datacenter-friendly). ~250 items/h/instance. **SFM (app 1840), L4D2, Garry's Mod 13 = same recipe, just change appid** |
| 3 | **MEGA folder archives** (Adam's Archive: 1,824 games; PokéModels: 81 zips/14.6 GB; VG-Resource threads) | Adam's Archive alone ≈ TBs | ✅ **crypto solved, 81/81 names decrypted** (PokéModels); quota = only blocker | Pure-Python MEGA protocol (`tools/mega/mega_fetch.py`): folder key unwrap, AES-CBC attr decrypt, CTR payload | Anonymous IP quota (-9) resets ~6h rolling. Rotating VPN/proxy egress or patience loops. **Biggest single add for game rips** |
| 4 | **GameBanana** | 573k+ submissions | ✅ **PROVEN — ~30 banked** | apiv11 JSON API + direct `/dl/` zips, no auth | 1× instance, no VPN. ~1k/h API-capped |
| 5 | **Google Drive game-rip folders** (Marvel Rivals drive ✅ 15 banked; FortnitePorting drives; bu33y roundups) | curated, high quality | ✅ **PROVEN recipe** (`drive.google.com/uc?export=download`) | Direct download URL pattern | Great ROI per item; discovery is manual (Discord/Reddit threads) |
| 6 | **VG-Resource forums** (archive.vg-resource.com) | hundreds of MEGA/GDrive roundups | ✅ recipe (HTML + known thread format) | Parse threads → extract MEGA/GDrive links → feed #3/#5 | Discovery lane feeding the MEGA engine |

## TIER 2 — MARKETPLACE / COMMUNITY (proven, launch in parallel)

| # | Source | Volume | Recipe status | Notes |
|---|--------|--------|---------------|-------|
| 7 | **Sketchfab** (downloadable) | 1.49M models | ✅ **PROVEN — full assets w/ PBR textures** (WebGL intercept + texture HTTP) | ~157 models/h/instance. Biggest volume of all. Headless Chrome |
| 8 | **Fab (Epic)** | large free tier | ✅ recipe — 24 GB/h, no auth | Direct CDN |
| 9 | **CGTrader** | large | ✅ recipe (free-downloads flow) | |
| 10 | **TurboSquid / DAZ / RenderHub** | large | ✅ recipes (auth-based) | Account farming on EC2 |
| 11 | **itch.io / BlenderKit / cadnav / archive3d / p3dm / Free3D / GrabCAD / OpenGameArt** | medium | ✅ all banked in pilot | Zero-auth direct files |
| 12 | **smutba.se / SFMLab / Open3DLab / render-state.to / Renderotica / DeviantArt / BlendSwap** | medium | ✅ all banked | See LESSONS.md per-source recipes |
| 13 | **DesireFX / stl-anime / hot4share** | small | ✅ where free path exists | Verify per-asset |

## TIER 3 — ASIAN / MMD (proven approach, needs JP/CN egress)

| # | Source | Volume | Status |
|---|--------|--------|--------|
| 14 | **Aplaybox** | ~100k+ MMD models | 🆕 recipe designed (HTML + MEGA/bowlroll mirrors), needs JP/CN VPN lane |
| 15 | **BowlRoll** | ~200k MMD | 🆕 direct DL links, needs account |
| 16 | **ニコニ立体 (3d.nicovideo.jp)** | ~100k | 🆕 public JSON API confirmed |
| 17 | **BOOTH 3D** | ~300k listings | 🆕 per-item DL, some free |

## HOLD (hostile or already on S3)

- **Nexus Mods / ModDB** — Cloudflare + API keys; browser fleet only, P2.
- **Renderosity** — 429 wall, retired after 2 days of trying.
- ☁️ **Already on S3 (Vorago crawls — DO NOT re-ingest):** NASA, Smithsonian, NIH, MorphoSource, ambientCG, Polyhaven, Poly Pizza, Objaverse, Archive.org 3D, Thingiverse, Printables, Kenney, thunderstore, Roblox, ycb-objects, ikea3d, thingi10k, 150+ HF datasets, github-mesh shards, cc0-github...

## Fleet architecture (from ARCHITECTURE.md)

- **Lane 1** (2× m7g.xlarge + residential VPN): Models Resource full-site + Textures Resource — CF-relay pattern
- **Lane 2** (2× m7g.xlarge, no VPN): Steam Workshop GMod + SFM + other Source games — GMA pipeline
- **Lane 3** (1× + rotating VPN): MEGA engine — Adam's Archive (1,824 games) + PokéModels tail
- **Lane 4** (1× + JP/CN VPN): Aplaybox / BowlRoll / nico / BOOTH
- **Lane 5** (1×): GameBanana + GDrive roundups
- **Lane 6** (2× headless Chrome): Sketchfab WebGL capture
- All lanes: `MANIFEST.sha256`, write-once S3, tag `project=eidos owner=walter@speridlabs.com`, €400 ceiling

## What's still running tonight

- MEGA PokéModels retry loop (every 20 min until quota clears → auto-downloads all 81)
- Pokemon + GMod S3 sync loops (5/10-min cycles)
