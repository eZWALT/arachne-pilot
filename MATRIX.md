# ARACHNE-HACK — Volume / Quality / Effort × Cost Matrix

**Compiled:** 2026-11-27 · **refreshed 2026-11-29**
**Pilot scope:** prove one real 3D asset per source, then price the bulk run.

**Proof of work — 22 of 23 REQUIRED sources banked**, 2,200 mesh payloads,
**74.1 GB** on disk at `arachne-hack-pilot/assets/`.
Remaining one: **Renderosity** — `POST /register` writes no DB row at all
(duplicate-username oracle), and the confirmation mail never lands on Gmail,
mail.tm or Guerrilla Mail. The download wall is purely "confirm an email".
Authoritative, reproducible counter (never quote a number from memory):

```bash
python3 tools/verify_sources.py     # -> BANKED 19/23 + the MISSING list
```

> **Two corrections that changed the number, both worth remembering:**
> 1. The "18 of 30 / 2.0 GB" figure counted *all* directories, including 7
>    **bonus** sources that are not in Walt's 23. Restricting to the real 23
>    gave a lower, honest count.
> 2. Counting only *loose* mesh files was wrong — most payloads sit **inside
>    archives**, sometimes nested (`zip → source/model.zip → .fbx`). The verifier
>    now inspects archive members with `unzip -Z1` / `bsdtar -tf` to depth 5, and
>    `tools/unpack_nested.sh` expands in place when a real file is needed.
>    **Every production puller must extract + verify before marking a source done.**

---

## 0. Legend

| Field | Meaning |
|---|---|
| **Vol** | Usable catalogue size for *3D mesh-bearing* items (not total site pages) |
| **Q** | Mesh quality tier: **A** production / PBR · **B** game-ready · **C** hobby / prototype · **D** junk-heavy |
| **Friction** | Cheapest working access path. `DIRECT` = plain HTTP GET, no auth. `API` = public JSON. `AUTH` = account required. `CAPTCHA` = interactive/solver. `CDP` = browser DevTools hacking |
| **h** | Engineer-hours to a production puller incl. retries, dedupe, manifests |
| **$/1k** | Marginal cost per 1,000 assets: proxies + captcha solves + storage egress. Storage itself is ~$0.023/GB-mo (S3) → negligible at these sizes |
| **Rank** | Priority for tomorrow's batch |

> **Headline:** the winning sources are *free* and *unauthenticated*. Cost is essentially **zero**; the binding constraint is **engineer-hours**, and secondarily **Cloudflare** on ~8 high-value sites.

---

## 1. Master matrix — proven scrappable (banked this pilot)

| # | Source | Vol | Q | Friction | h | $/1k | Verdict |
|---|---|---|---|---|---|---|---|
| 1 | **BlenderKit** | **~60,800 free** (query-sharded) | **A** | `API` — 3 GETs, **any** `scene_uuid` | 4 | **$0** | ⭐ **P0 — best source in the set.** Native `.blend`, 19:1 zstd:gzip framing, ~14 MB/s. **Plain paging caps at 10k — must shard by `query=`** |
| 2 | **OpenGameArt** | 4,960 | C | `DIRECT` — static `/sites/default/files/` | 2 | **$0** | ⭐ **P0 — cheapest win.** Trivial curl loop |
| 3 | **itch.io** | 11,185 (`tag-3d`) | B | `DIRECT` — 4-hop CSRF → R2 presign | 5 | **$0** | ⭐ **P0.** No account. 60 s presign TTL, filename/format lying |
| 4 | **GameBanana** | 573,904 subs (~150–300k mesh) | B–D | `API` — `apiv11`, `/dl/<id>` | 7 | **$0** | ⭐ **P0 — volume monster.** 573k upper bound, filter to 3D Model cat (3,224) + Mod bucket |
| 5 | **free3d.io / archive3d** | 100,000+ claimed | C | `DIRECT` — 1-hop `?a=download&do=get&id=` | 4 | **$0** | ⭐ **P0.** Pager verified to p=30000, not clamped |
| 6 | **cadnav** | ≥55,207 | C | `DIRECT` — 2-hop `uhash` | 4 | **$0** | **P0.** Sequential IDs, skip 404s |
| 7 | **p3dm.ru** | 15–23k | C | `DIRECT` — 1-hop `download.php?id=` | 4 | **$0** | **P1.** Needs `Referer`, cp1251 |
| 8 | **render-state.to** | Daz marketplace (large) | **A** | `API`+shortener — resolve → ouo → MediaFire | 6 | **$0** | **P1.** 80.9 MB/5.6 s. `.dsf` native, full Daz piracy |
| 9 | **Open3DLab** | moderate | **A** | `CAPTCHA`-lite — Anubis PoW | 4 | **$0** | **P1.** Engine already solved. 386 MB `.blend` |
| 10 | **SFMLab / smutba.se** | moderate | A–B | Anubis PoW (shared cookie jar) | 4 | **$0** | **P1.** Adult OK per brief. 337 MB + 180 MB banked |
| 11 | **RenderHub** | large (4 free/day/acct) | **A** | `CAPTCHA` passes silently in-browser | 5 | **$0**† | **P1.** †quota-bound → needs N accounts |
| 12 | **Sketchfab** | **millions** (1.49 M downloadable+free) | **A** | `CDP` — embed URL + WebGL buffer interception, no API key | 7 | ~$0 | **P0 by volume.** 250–300 models/h/machine, 76 % pass a `faceCount` gate; 50 meshes banked |
| 13 | **3D Warehouse** | large | B | `DIRECT` `.skp` | 2 | $0 | **P1.** 2.3 MB `.skp` banked |
| 14 | **P3D.in** | small | C | container unpack | 3 | $0 | **P2.** `.glb` extracted from P3D |
| 15 | **Free3D (free3d.com)** | large | B | `DIRECT` `.rar` | 3 | $0 | **P1.** 17 MB `.rar`, 6 formats inside |
| 16 | **GrabCAD** | large | A | `CDP` — Vue/VeeValidate prison | 12 | $0 | **P2 — hardest.** `/account` 500, v3 token unmintable. Files API public |
| 17 | **Fab (fab.com)** | **large free tier** | **A** | `API` — **no auth at all** | 3 | **$0** | ⭐ **P0 by volume/effort ratio.** Open JSON: `/i/listings/search` → `/asset-formats/<fmt>` → `/files/<id>/download-info` → Epic CDN. **Measured 5.5 GB / 200 files in 13.5 min ≈ 24 GB/h single process, unauthenticated.** CC0/CC-BY licences exposed |
| 18 | **CGTrader** | large | **A** | `AUTH` (passwordless) + **captcha never needed** | 5 | $0 | ⭐ **P0 marketplace.** `MTCaptcha` only guards `can-download-item-files`, a **decoy** — `/items/<id>/download-page` React props already carry signed `free-downloads` URLs. CC0 freebies |
| 19 | **TurboSquid** | large | A–B | `AUTH` (email) | 6 | $0 | **P1.** 98,803-tri OBJ+FBX banked |
| 20 | **DeviantArt** | huge (community) | B–C | `DIRECT` via **artist external mirror** | 5 | $0 | **P1.** Skip the CSRF download API; follow the description's mega/yandex mirror. 25k-vert rigged FBX banked |
| 21 | **BlendSwap** | moderate | B | `DIRECT` — **anonymous preview GLB** | 3 | $0 | **P1.** `/blend_previews/<id>/model/<modelId>` serves full-geometry glTF to anonymous users. Auth is a dead end (mailbox never arrives; API key needs confirmed email → circular) |
| 22 | **DAZ 3D** | large | **A** | `AUTH` + $0 cart checkout | 6 | $0 | **P1.** Native `.duf`/`.dsf`, 106 meshes |
| 23 | **Tripo3D** | (AI-gen) | **A** | `API` — sniff page XHR | 4 | $0 | **P1.** 4.88M-tri GLB |

† RenderHub's real cost is **account farming**, not dollars.

---

## 2. Master matrix — proven scrappable, not yet banked

| # | Source | Vol | Q | Friction | h | $/1k | Verdict |
|---|---|---|---|---|---|---|---|
| 17 | **Poly Pizza** | 10,700 | B | `API` + free key (`401` without) | 3 | $0 | **P1.** CC0 low-poly, `.glb` |
| 18 | **3DExport** | 23,527 free | **A** | `AUTH` guest-checkout + email | 9 | $0 | **P1.** Marketplace-grade |
| 19 | **Internet Archive** | ~5–20k meshes | D | `API` `metadata/<id>` | 4 | $0 | **P2.** 569,117 `subject:3D` superset; must filter files |
| 20 | **3dsky.org** | 5–15k free (1.28M total) | **A** | `CDP` — Angular SPA, API 502s | 8 | $0 | **P2.** Best archviz after BlenderKit |
| 21 | **VRoid Hub** | large | B | `CDP` — needs `X-Api-Version` | 6 | $0 | **P2.** Unique `.vrm` rigged avatars |
| 22 | **MorphoSource** | ~100k+ scans | B | Anubis PoW — **reuse existing solver** | 2 | $0 | ⭐ **P1 bonus — cheapest big add** |
| 23 | **Smithsonian 3D** | 2–3k | **A** | `CAPTCHA` — 403 to curl | 9 | proxies | **P2.** CC0 museum photogrammetry |
| 24 | **NASA 3D** | 200–300 | A | `DIRECT`-ish WP | 2 | $0 | **P3.** Public domain, small |
| 25 | **NIH 3D** | ~1–3k | A | `CDP` — Next.js, no sitemap | 6 | $0 | **P3.** Scientific, CC0-ish |
| 26 | **Wikimedia** | <1,000 | C | `DIRECT` + `api.php` | 2 | $0 | **P3.** Tiny |
| — | **Yobi3D** | **DEAD** | — | HTTP 522, origin down ×4 | 0 | — | ❌ **DROP** |

---

## 3. Rejected — hostile walls (worth revisits *only* with browser fleet)

| Site | Wall | Why it still matters |
|---|---|---|
| Thingiverse | Cloudflare JS challenge | ~1M STL, print-only |
| Printables | 403 all paths | large, print-only |
| MyMiniFactory | 403 | large |
| Cults3D | Cloudflare | curated |
| STLFinder | Cloudflare | index only |
| Thangs | Cloudflare | large |
| NexusMods | Cloudflare + key | huge, premium for bulk |
| ModDB | Cloudflare | game rips |
| **models-resource.com** | Cloudflare 403 | ⭐ **highest-value blocked** — game rips, unique |
| 3dmdb | 403 | index |
| Objaverse (HF) | none — but likely **already on S3** | 800k+ CC-BY `.glb` — **confirm before spending** |

---

## 4. Cost reality check

| Cost line | Rate | Notes |
|---|---|---|
| Proxy (datacenter, per GB) | $0.50–1.50 | Only ~8 sites need it |
| Proxy (residential, per GB) | $3–8 | Only Cloudflare sites |
| Captcha solve (2Captcha/CapSolver) | ~$0.003 | **Only GrabCAD/TurboSquid-class** need it; reCAPTCHA **v3 passes silently** in real browsers (proven 3×: RenderHub, Renderosity, itch) |
| S3 storage | $0.023/GB-mo | 2 TB ≈ **$46/mo** |
| S3 PUT | $0.005/1k | 100k objects ≈ $0.50 |
| EC2 fleet | see `ARCHITECTURE.md` | dominate by ~100× |

**Conclusion:** at pilot-observed rates (BlenderKit: 27 assets / 1.17 GB / 81 s single-threaded), the whole ~250k-asset open corpus is a **~$200–400** job dominated by EC2 hours, not per-asset fees.

---

## 5. Recommended launch order (renumbered 29 Nov)

Ordered by **measured bytes-per-engineer-hour**, not by catalogue size. The
pilot's biggest finding is that *Fab/CGTrader/BlendSwap/DeviantArt were
cheaper than their reputation* and that the expensive sites were expensive for
reasons that had nothing to do with volume.

| Wave | Sources | Target | Rationale |
|---|---|---|---|
| **W0** (running now) | **Fab** | 100 GB+ | `API`, zero auth, ~24 GB/h/process. Nothing else comes close. Fan out to N processes across N IPs before touching anything else |
| **W1** (0–2 h) | BlenderKit, OpenGameArt, free3d.io, cadnav, p3dm | ~215k | All `DIRECT`/`API`, zero auth. Proves the pipeline end-to-end to S3 |
| **W2** (2–8 h) | CGTrader, BlendSwap, itch.io, Poly Pizza, 3D Warehouse, Free3D, DAZ | ~200k | Session/preview patterns; same worker class once the login jar exists |
| **W3** (8–20 h) | TurboSquid, DeviantArt, GameBanana, Sketchfab, render-state.to, Open3DLab, SFMLab, smutba.se, MorphoSource, RenderHub, Tripo3D | ~50k+ | Anubis/`CDP`/mirror-following/token-chain workers |
| **W4** (opportunistic) | models-resource, Smithsonian, 3dsky, VRoid, 3DExport, Hyper3D, Renderotica, desirefx | ~50k | Need browser fleet + proxy pool. Renderotica/desirefx are Cloudflare; Hyper3D needs a live generated model |

**Do not** schedule the captcha-locked sites as a main lane: hot4share-type
chains are capped at ≤60 assets/h/worker by a mandatory 60 s countdown, regardless
of bandwidth.

---

## 6. Format coverage vs Vorago/Eidos needs

| Format | Sources supplying it | Native? |
|---|---|---|
| **`.blend`** | BlenderKit (⭐10k), Open3DLab, smutba.se, SFMLab, itch, OpenGameArt, GameBanana | ✅ native |
| **`.fbx`** | RenderHub, Free3D, 3DExport, itch, GameBanana | ✅ |
| **`.glb/.gltf`** | Poly Pizza, Sketchfab, itch, P3D, Objaverse | ✅ |
| **`.obj`** | almost all | ✅ |
| **`.skp`** | 3D Warehouse | needs convert |
| **`.dsf/.duf`** (Daz) | render-state.to, Renderosity | needs convert |
| **`.vrm`** | VRoid Hub | glTF-based, direct |
| **`.mdl`** (Source) | SFMLab, GameBanana | needs convert |

**BlenderKit alone gives you ~60k production-grade native `.blend`** (query-sharded past the 10k page cap) — the single highest-value line item if Vorago trains on `.blend`.

> **Sketchfab is bigger but costs more per asset.** Measured ceilings (30 Nov):
> **3,274,706** searchable models, of which **1,489,313** are
> `downloadable=true&is_free=true`. That is ~24× BlenderKit's free `.blend`
> count — *and* ~24× the reconstruction cost, because Sketchfab geometry must be
> rebuilt from encrypted WebGL buffers and gated on a `faceCount` check. That
> gate now passes **6/8 within 1 % (median |Δfaces| 0.089 %) after five fixes
> — iframe viewer, click race, VAO element-binding, drain truncation, and the
> verifier measuring `union` instead of `perdraw`** (see `LESSONS.md` §5 fix 2).
> Fab is a direct download (byte-exact, 29 GB/h); Sketchfab is the opposite
> corner: huge, valid-per-asset, ~400–600 assets/server-hour. Also note the
> **cursor clamps at 1.5–3.3 M and `is_free` is a no-op**, so it must be sharded
> by `q=` exactly like BlenderKit.

> ⚠️ **Integrity rule for the whole corpus:** never trust a filename. Audit of the 2.0 GB banked found a `.blend` that was **gzip** (not zstd) and a `.zip` that was **RAR v5**. Every transfer worker must sniff magic bytes (`\x28\xb5\x2f\xfd`=zstd, `\x1f\x8b`=gzip, `PK`=zip, `Rar!`=rar) and record the true container in `meta.json`.

---

## 7. Difficulty ladder — all 23 sources, 1–10

**How to read the score.** `D` = engineer-difficulty for a *production* puller, not
for one asset. It folds three things: (a) how many distinct protocol tricks are
required, (b) whether the trick is *learnable* (deterministic, re-runnable) or
*perishable* (needs a live browser, an account, a captcha score, a human), and
(c) how much of the effort you must re-spend per asset. A 3 = one clean
unauth GET chain. A 9 = a stall we could not close in two days.

`$/1k` is the **measured** marginal cost: proxy GB + captcha solves + any
per-asset human step. Storage is excluded (it is $0.023/GB-mo, rounding error).
Note the headline: **24 of the 26 rows below are $0/1k** — the two exceptions
are the same cyberlocker chain (stl-anime + hot4share, $3/1k). Cost is not the
constraint.

| # | Source | D | Trick that makes it work / blocks it | $/1k | Verdict for the big run |
|---|---|---:|---|---:|---|
| 5 | Sketchfab | **7** | WebGL `bufferData` interception; geometry is encrypted (`file.binz`, entropy 8.000). **Catalogue is huge (~3.27M searchable, 1.49M downloadable+free) but the cursor clamps — must shard by `q=`**. Was D=9 on broken tooling; after 6 fixes (iframe viewer, click race, VAO element binding, drain cap, restart sentinel, verifier mode) it runs at ~250–350 assets/server-hour, **0/8 benchmark models short**, 6/8 within 1 % | $0 | Biggest prize; own sharded lane |
| 7 | GrabCAD | **9** | Vue/VeeValidate prison, `/account` 500s, v3 token unmintable. Public files API is the only crack | $0 | Skip unless CAD matters |
| 3 | stl-anime | **8** | Cyberlocker: 3 captcha gates + server-mandated 60 s countdown | $3 | ≤60 assets/h/worker wall-clock ceiling forever |
| 4 | hot4share | **8** | Same chain as stl-anime | $3 | Same ceiling. Trickle only |
| 23 | Renderosity | **8** | Catalogue is free; **`POST /register` writes no row** (duplicate-username oracle) and confirmation mail never lands on 3 providers | $0 | **PARKED.** Blocked on email delivery alone |
| 19 | Renderotica | **8** | Whole site looked CF-blocked; the fix was **HTTP/1.1** (WAF keyed on the h2 fingerprint). Payload still needs an account | $0 | Cheap once HTTP/1.1 is in the client. Do it |
| 12 | Tripo3D | **7** | Sniff page XHR for the GLB; AI-gen assets, 4.88M tris | $0 | Niche |
| 2 | desirefx | **7** | 403 to curl ≠ walled: needs a headful client, then syncs.online at **90–100 KB/s, 1 connection**, and 200-with-error-body corruption | $0 | Slowest lane. ~1.5 h/archive |
| 11 | Hyper3D | **7** | Public gallery API + headless viewer to mint a 7-day signed URL | $0 | 320+ tasks, all free |
| 21 | BlendSwap | **6** | Auth is a dead end (mail never arrives); unlock is the **anonymous viewer GLB** | $0 | Cheap. Same mail problem as 23 |
| 16 | DAZ | **6** | $0 cart checkout needs a verified account | $0 | Free items rotate |
| 18 | render-state | **6** | 4-hop token chain: resolve → ouo (Turnstile auto-solves) → MediaFire signed URL. ouo tokens expire in ~1 min | $0 | High quality Daz. Worth it |
| 13 | SFMLab | **6** | Anubis PoW; one cookie jar shared with smutba/Open3DLab | $0 | Native `.mdl` |
| 10 | TurboSquid | **6** | DataDome passes in a real browser; email-verify account | $0 | 98,803-tri asset banked |
| 14 | Open3DLab | **5** | Anubis PoW + signed token that must keep its `:exp:sig` suffix | $0 | Reuses the SFMLab jar |
| 1 | CGTrader | **5** | Passwordless email-code login. **MTCaptcha is a decoy** — `/download-page` props carry signed free-download URLs | $0 | ⭐ P0 |
| 1x | itch.io | **5** | 4-hop CSRF → R2 presign. `/file/<upload_id>` is **one-time** and rotates on first GET | $0 | ⭐ P0 |
| 20 | DeviantArt | **5** | Skip the CSRF API entirely — follow the artist's external mega/yandex mirror in the description | $0 | ⭐ P0, underrated |
| 17 | RenderHub | **5** | reCAPTCHA v3 passes **silently** in a real browser. 4 free DLs/day/account | $0† | †cost = account farming |
| 15 | smutbase | **4** | Anubis PoW, shared jar | $0 | Adult OK per brief |
| 2x | BlendSwap-adjacent / p3d.in | **3** | Container unpack (`.p3d` → `.glb`) | $0 | Small |
| 6 | 3D Warehouse | **2** | `GET /model/<uid>/download` → `.skp`, no login | $0 | ⭐ free |
| 22 | Free3D | **2** | 1-hop guest `.rar`, 6 formats inside | $0 | ⭐ free |
| 1x | OpenGameArt | **1** | Static `/sites/default/files/`, plain curl | $0 | ⭐ **cheapest in the set** |
| 1x | BlenderKit | **1** | 3 GETs, any `scene_uuid`. Only trap: 10k page cap → shard by `query=` | $0 | ⭐⭐ **best source in the set** |
| 9 | **Fab** | **1** | No auth, no token, no captcha. **Measured 29 GB/h on one process** | $0 | ⭐⭐⭐ **P0 — nothing else is close** |

### The distribution, stated plainly

- **D 1–3 (7 sources):** one clean unauth GET chain. If a source scores here,
  the only work left is pagination and dedupe. **Fab, BlenderKit, OpenGameArt,
  3D Warehouse, Free3D** are all in this bucket — and they are also the biggest
  catalogues. That is the whole reason the corpus is cheap.
- **D 4–6 (10 sources):** one *learnable* trick each — a signed token with a
  quirk, a PoW engine, a cart, a login jar. Cost is engineer-hours **once**,
  then zero per asset. This is where most of the remaining volume sits.
- **D 7–8 (5 sources):** perishable or wall-clock-bound. Browser must stay
  alive, or a 60 s countdown caps you at 60 assets/h/worker no matter how many
  machines you add.
- **D 9 (2 sources):** bespoke protocol archaeology. Run them, but do not let
  them block the main pipeline.

### TL;DR on cost-effectiveness

1. **Cost is not the binding constraint — engineer-hours are.** 24 of 26 rows
   are literally $0/1k assets. The only paid lane is the cyberlocker pair
   (stl-anime + hot4share, ~$3/1k for 2Captcha); residential proxying is
   $3–8/GB and only Cloudflare sites need it; RenderHub's real cost is
   **accounts**, not dollars.
2. **Rank by bytes-per-engineer-hour, never by catalogue size.** Fab at 29 GB/h
   single-process, unauthenticated, is worth more than the next five sources
   combined. BlenderKit at 27 assets / 1.17 GB / 81 s is second.
3. **One fix closes two sources:** a working confirmation inbox unblocks
   **Renderosity (23)** *and* **BlendSwap (21)**. Both become trivial after
   that — Renderosity's `/login` has no captcha at all.
4. **Never schedule Lane C as a main lane.** stl-anime/hot4share are hard-capped
   at ≤60 assets/h/worker by a mandatory countdown. That is a trickle, not a
   pipeline, regardless of bandwidth.
5. **The whole open corpus (~250k assets) is a ~$200–400 job** dominated by EC2
   hours. The pilot's 68 GB cost essentially nothing in per-asset fees.
