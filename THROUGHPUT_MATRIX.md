# THROUGHPUT MATRIX — per-source ingestion speed

Measured and projected assets-per-hour for every ARACHNE source, with the
engineering levers to reach the projected rate. All numbers from live
benchmarks on this machine (2026-12-02, branch `research/sketchfab-full-assets`)
or from pilot measurements cited in `MATRIX.md` / `LESSONS.md`.

Legend: **measured** = live benchmark today; *pilot* = earlier pilot
measurement; proj = projected after levers. Rates are per worker process
unless noted.

## Lane A — pure HTTP (no browser)

| # | Source | Current rate | After levers (proj) | Levers | Bottleneck |
|---|--------|-------------|--------------------|--------|-----------|
| 28 | archive3d | **measured** 2,099/h (serial + 0.8 s sleep) | **measured** 17,122/h @ 8 workers | kill sleep; 8-way parallel (8.2×) | bandwidth |
| 26 | BlenderKit | **measured** 1,770/h (serial + 0.4 s sleep, 205 MB) | **measured** 8,805/h @ 4 workers | kill sleep; 4-way parallel (5.0×); query-shard past 10k page cap (24-q bag = 60,812 models) | bandwidth (~17 MB/s agg) |
| 09 | Fab | *pilot* 24–29 GB/h/process (~29 GB/h) | 290 GB/h @ 10 processes | process fan-out; cursor depth 6→12 pages (~8× listings); kill 0.15/0.2 s sleeps | cursor depth first, then bandwidth |
| 25 | itch.io | *pilot* (browser) | 3–5× via pure-HTTP chain | batch presigned URLs in 60 s TTL; parallel mint+fetch | presign TTL; politeness |
| 30 | GameBanana | *pilot* 12 zips/60 s | 3–5× | kill 0.6 s sleep; parallel 2-hop; category filter (3,224 of 573,904 subs are models) | bandwidth |
| 27 | cadnav | ~3,100/h implied | 5–10× | kill 0.8 s sleep (~50% of cycle); 8–16 workers; sequential-ID sweep | bandwidth |
| 29 | p3dm | ~4,300/h implied | 5–8× | kill 0.8 s sleep; ≤8 workers (Russian host) | politeness |
| 22 | free3d | *pilot* 1-hop guest rar | 3–5× | parallel downloads; select free items up front | account-gated subset |
| 24 | OpenGameArt | "trivial curl loop" | 5–10× | parallel workers; 207-page pre-walk (5,175 items) | bandwidth only |
| 21 | BlendSwap | *pilot* 2-GET preview GLB | 5–10× | parallel anonymous GLB fetch; pre-scan for baked previews | preview availability |

## Lane B — session-bound (browser once, amortize)

| # | Source | Current rate | After levers (proj) | Levers | Bottleneck |
|---|--------|-------------|--------------------|--------|-----------|
| 01 | CGTrader | *pilot* 1 browser/item | 5–10× | one long-lived Chrome driving many in-page fetch()es; session reuse (12 s launch → amortized) | WAF; browser launches |
| 10 | TurboSquid | *pilot* 1 asset | 10×+ | export DataDome cookies → pure HTTP loop | DataDome captcha; then bandwidth |
| 16 | RenderHub | 4 free DL/day/account | linear in accounts | N accounts (reCAPTCHA v3 passes silently; Gmail MCP automates signup) | **account quota** |
| 16d | DAZ | *pilot* 106 meshes/864 MB | 2–4× | parallel $0-cart sessions; rotate free catalogue | checkout latency |
| 20 | DeviantArt | *pilot* mirror-follow | 3–5× | filter live mirrors first; parallel per-artist | mirror availability |
| 19 | renderotica | *pilot* 229 SKUs/14 min (~16/min) | 3–5× | kill 0.4 s sleeps (11%); parallel SKU fetch; HTTP/1.1 already solves WAF | cart latency (payload lane) |

## Lane C — token/PoW chains

| # | Source | Current rate | After levers (proj) | Levers | Bottleneck |
|---|--------|-------------|--------------------|--------|-----------|
| 13 | SFMLab | *pilot* PoW ~12 s/item | 3–5× | shared Anubis jar (one PoW/session); parallel signed GETs | PoW amortization |
| 14 | open3dlab | *pilot* 550 KB/s/mirror (~12 min/400 MB) | 4–8× | parallel mirrors; shared jar; Range resume | per-mirror bandwidth |
| 15 | smutbase | *pilot* 103–188 MB | 3–5× | same shared-jar recipe | PoW + bandwidth |
| 18 | render-state | *pilot* 80.9 MB/5.6 s final hop | 3–6× | pipeline ouo-token minting (60 s expiry) with parallel MediaFire GETs | token mint latency |
| 11 | hyper3d | ~8–12 s/task browser mint (300–450/h) | 4–8× | parallel mints; cut 26 s wait → poll; URLs valid 7 days | Chrome launches |

## Lane D — reconstruction (Sketchfab full assets)

| # | Source | Current rate | After levers (proj) | Levers | Bottleneck |
|---|--------|-------------|--------------------|--------|-----------|
| 05 | Sketchfab (full: geo+UV+textures+GLB) | **measured** 157 models/h/lane (median 14.9 s, mean 22.9 s/model, 18 models today; face-gate ≤2% on all) | 4–8×/machine via N Chrome processes on disjoint `q=` shards; linear across machines | process-count scaling (never tabs); exit-rule tuning below 12 s floor; skip 24% retry overhead | CPU + one Chrome launch per model |

**Full-corpus sizing (Sketchfab):** 1.49 M downloadable-free ÷ 157/h/lane ≈
9,490 lane-hours ÷ 8 parallel lanes/machine ≈ **1,186 machine-hours** (~50
machine-days, or ~2 days on 25 spot machines).

## Benchmarks run today (2026-12-02)

1. **archive3d** — 12 real hex ids from JSON-LD listing: serial+sleep
   2,099/h → serial 3,911/h → 8 workers 17,122/h (129.6 MB / 12 files).
2. **BlenderKit** — 8 free .blend assets (243.9 MB): serial+sleep 1,770/h →
   4 workers 8,805/h. Note: `downloads/<uuid>` endpoint requires
   `?scene_uuid=<any-uuid>` or it 403s.
3. **Sketchfab full pipeline** — 18 models across queries (robot, dragon×2,
   car×3, knight×2, spaceship×2, +8 earlier): median 14.9 s/model all-in
   (embed+textures+WebGL capture+OBJ+GLB), face gate ≤ 2% every model,
   VLM-verified renders (see `renders/sf_verify/`).

## Cross-cutting

- `time.sleep()` removal is the cheapest lever in the repo (0.15–0.8 s per
  item across Lane A pullers).
- Cursor sharding beats machine scaling for Fab/BlenderKit/Sketchfab (all
  have hard caps: Fab listing depth, BlenderKit 10k pages, Sketchfab
  ~1.49 M cursor clamp).
- Browser-launch amortization converts Lane B → Lane A (CGTrader, TurboSquid).
- Hard walls engineering can't beat: RenderHub 4-free-DL/day/account (account
  count is the only lever) and cyberlocker 60-s countdowns (≤60/h/worker).
- Concurrency safety per lane (from ARCHITECTURE.md §2): 32–64/IP Lane A;
  sticky IP per account Lane B; residential Lane C; process-count Lane D.
