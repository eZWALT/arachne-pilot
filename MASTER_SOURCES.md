# ARACHNE-HACK — MASTER 3D Asset Source List (v4, 4 Dec 2026)

**For:** EC2+VPN rip fleet planning. Every source below cross-checked against `s3://speridlabs-raw-datasets/vorago/` (365 data dirs + v1/internet 89 + v1/games 1,585), arachne pilot banks, MATRIX.md (30 sources), GAME_RIP_SOURCES.md.
**Legend:** ✅ = banked/proven recipe · 🆕 = new this wave · 🔄 = in progress now · ☁️ = already on S3 (don't re-ingest)

## A. Game-rip repositories (P0 — the fleet's bread and butter)

| # | Source | Volume | Status | Recipe |
|---|---|---|---|---|
| 1 | **The Models Resource** | ~540k models, 19 Pokemon games (5,692) | 🔄 4,753 zips banked, finishing now | CF-relay via blessed tab ✅ |
| 2 | **Adam's Archive** (GSheet 1N860qHH...) | 1,824 games ripped (Mega) | 🆕 **P0 — biggest add** | MEGA crypto (solved) + per-game folders |
| 3 | **GMod Workshop** (app 4000) | ~600k items | 🆕 P0 | Steam Web API + GMA parser |
| 4 | **SFM Workshop** (app 1840) | ~200k items | 🆕 P0 | same + DMX/mdl (mdl_obj.py exists) |
| 5 | **MEGA PokéModels** (RTB) | 81 archives / 14.6 GB | 🔄 catalogued ✅, fetch loop retrying quota | tools/mega/mega_fetch.py ✅ |
| 6 | **GameBanana** | 573,904 subs | ✅ recipe, ~30 banked | apiv11 JSON + /dl/ zips ✅ |
| 7 | **Nexus Mods** | very large | HOSTILE (CF+key) | P2, browser fleet only |
| 8 | **ModDB** | large | HOSTILE (CF) | P2 |
| 9 | **Thunderstore** | mod packs | ☁️ vorago/thunderstore* | done |
| 10 | **VRC Mods** | ~10k avatars | 🆕 P2 | direct files |
| 11 | **GameModels.ru** | ~50k | 🆕 P2 | crawl |
| 12 | **ModHub Studio** | 5,343 | 🆕 P2 | API (also Sketchfab ripper) |
| 13 | **Asset Ovi** | 2M+ claimed | 🆕 P2 verify | browser relay |
| 14 | **skowt.cc** | gacha chars (Genshin/HSR/ZZZ/WW) | 🆕 P1 anime quality | per-char DL |
| 15 | **free3d.xyz** | AAA DB | 🆕 P2 | crawl |
| 16 | **Textures Resource** | ~100k sheets | 🆕 P1 | same CF-relay recipe as #1 |
| 17 | **Marvel Rivals GDrive** (Walt's) | 15 files banked | ✅ done | drive.google uc?export ✅ |
| 18 | **Ckang backup drive / bu33y roundup** | curated | 🆕 P2 | GDrive recipe ✅ |

## B. Asian / MMD ecosystems (P1 — anime quality)

| # | Source | Volume | Status |
|---|---|---|---|
| 19 | **Aplaybox** | ~100k+ MMD | 🆕 P1 |
| 20 | **BowlRoll** | ~200k MMD | 🆕 P1 |
| 21 | **ニコニ立体 (3d.nicovideo.jp)** | ~100k | 🆕 P1 (public JSON API) |
| 22 | **BOOTH 3D** | ~300k listings | 🆕 P1 |
| 23 | **DeviantArt XPS heavy-hitters** (KittyInHiding, Flvck0, Crazy31139, Kanbara914) | ~10k | 🆕 P1 (gallery recipe exists ✅) |
| 24 | **Baidu Tieba 模型提取吧 / Bilibili** | community | background discovery |
| 25 | **DCinside Unity gallery** | Korean | background |

## C. Marketplaces & community hubs (proven in pilot)

| # | Source | Volume | Status |
|---|---|---|---|
| 26 | **Sketchfab** | 1.49M downloadable | ✅ WebGL lane (fixed, v2 banked) |
| 27 | **Fab (Epic)** | large free tier | ✅ recipe (24 GB/h, no auth) |
| 28 | **CGTrader** | large | ✅ recipe (React props free-downloads) |
| 29 | **TurboSquid** | large | ✅ recipe (email auth) |
| 30 | **DAZ 3D** | large | ✅ recipe ($0 cart) |
| 31 | **RenderHub** | large | ✅ recipe (account farming) |
| 32 | **Renderosity** | large | retired (429 wall 2 days) |
| 33 | **render-state.to / Renderotica / smutba.se / SFMLab / Open3DLab / desirefx / stl-anime / hot4share / DeviantArt / BlendSwap / BlenderKit / Free3D / cadnav / archive3d / p3dm / GrabCAD / 3D Warehouse / P3D.in / itch.io / OpenGameArt / Tripo / Hyper3D** | see MATRIX.md | ✅ all proven, recipes in LESSONS.md |

## D. Already on S3 — skip (Vorago's prior crawls)

☁️ ambientCG, Polyhaven, Poly Pizza, NASA 3D, NIH 3D, Smithsonian, MorphoSource, Archive.org 3D, Thingiverse, Printables, BlenderKit-free, BlendSwap, OpenGameArt, Kenney, Sketchfab-2023, GameBanana (pilot), Roblox hi/lo, TabletopSim, GMod/SFM (not yet — only TTS), aoe4/iw7 extracted, gamerealm, omniworld, CGShare, torrent3d, dtfmodels, printables, overte-bazaar, physag3d, hf-* (150+ HF datasets), zenodo/figshare/dataverse/osf meshes, github-mesh* (8 shards), cc0-github props, thunderstore, ycb-objects, ikea3d, thingi10k...

## E. Knowledge bases (discovery, not ingestion)

ReShax, XeNTaX (richwhitehouse), ZenHAX archive, Gildor forums, VG Resource forums + Discord, r/GameRipping pinned, Awesome Game File Format Reversing, RTB scripts thread, cs.rin.ru AES keys, Marvel Mods catalog, Implying Rigged wiki, GBAtemp, Live2DHub, CG-in-Games, Knockout/Facepunch.

## Fleet assignment proposal (EC2 spot + VPN)

- **Lane 1 (2× m7g.xlarge)**: Models Resource full site (~540k, relay pattern) + Textures Resource
- **Lane 2 (2× m7g.xlarge)**: Steam Workshop GMod+SFM+L4D2+XCOM2 (GMA parser + CDN, no VPN needed — Steam CDN is datacenter-friendly)
- **Lane 3 (1× + residential proxy)**: Adam's Archive MEGA pulls (quota juggling)
- **Lane 4 (1× + VPN)**: Aplaybox/BowlRoll/nico/BOOTH (JP/CN sources)
- **Lane 5 (1×)**: MEGA PokéModels + GameBanana scale-out
- **Lane 6 (2× headless Chrome)**: Asset Ovi, GameModels, ModHub, free3d.xyz verification probes
- All lanes: MANIFEST.sha256 per folder, write-once, tag project=eidos owner=walter@speridlabs.com, €400 ceiling
