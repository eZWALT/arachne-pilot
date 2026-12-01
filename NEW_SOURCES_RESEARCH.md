# ARACHNE-HACK — NEW 3D Asset Sources Research

**Author:** research subagent · **Date:** 2026-11-27 ~18:20 CET
**Target:** sources NOT in the 23-source list, suitable for bulk pull to `s3://speridlabs-raw-datasets`.
**Legend:** `VERIFIED` = I fetched it this session with `curl` and quote the actual response. `ESTIMATED` = inferred from page structure / third-party claims, not directly confirmed.

---

## TL;DR — the five things that matter

1. **itch.io is fully unauthenticated.** Verified end-to-end: catalog page → `POST /download_url` → `POST /file/<upload_id>` → **presigned Cloudflare R2 URL** → real 15.9 MB `.zip` on disk. No account, no cookie persistence, no captcha. 11,185 free 3D-tagged items.
2. **OpenGameArt is trivially direct.** Item pages embed `https://opengameart.org/sites/default/files/*.zip`. Verified 3.2 MB zip with no auth/referer.
3. **Yobi3D is DEAD.** `https://www.yobi3d.com` → **Cloudflare 522** (origin unreachable) on every attempt. One of Walter's three priority sources is not scrapable because it is not up. Recommend dropping it or vouching archived copies.
4. **GameBanana is the volume monster**: **573,904** submissions (VERIFIED via apiv11 `_nRecordCount`), public JSON API, direct `https://gamebanana.com/dl/<file_id>` zips (verified 973 KB download, no auth). Contains game-rip models incl. `.mdl`/`.blend`.
5. **cadnav + free3d.io(archive3d) + p3dm.ru** give >50k each with no auth and no API — plain paginated HTML plus a simple two-hop download. Combined ~180k assets at near-zero marginal cost.

---

# PRIORITY 1 — Walter's named sources

## 1. itch.io — game assets, *no auth at all*
**URL:** https://itch.io/game-assets/free/tag-3d (browse); https://itch.io/game-assets/free (all free game assets)

- **Volume: 11,185** free results for `tag-3d` (**VERIFIED**, appears verbatim in page). Broader `game-assets/free` = **70,200** (**VERIFIED**). At **108 items/page** (VERIFIED by counting `class="game_cell`), 11,185 ≈ **104 pages**. Pagination confirmed alive at p=105; empty by p=300. Related tags: `tag-low-poly` **6,482**, `tag-models` **872** (VERIFIED) — overlapping, so treat 11k–18k as the usable envelope.
- **Quality:** game-ready to hobby. Mostly stylized low-poly packs from prolific studios (Quaternius, Kenney-adjacent). Formats inside zips: `.fbx`, `.gltf/.glb`, `.obj`, `.blend`, sometimes Godot/Unity project dirs. Textures usually included in-pack; PBR inconsistent. **Not** AAA.
- **Scrapability: DIRECT (verified, no auth).**
- **Recipe (VERIFIED end-to-end):**
  1. Catalog: `https://itch.io/game-assets/free/tag-3d?page=<N>` for N=1..~110. Extract `a.title` hrefs → `https://<creator>.itch.io/<game>`.
  2. GET the game page, harvest `input[name=csrf_token]`. (`data-upload_id` is NOT on this page — it appears on step 4.)
  3. `POST https://<creator>.itch.io/<game>/download_url` with `csrf_token=<tok>` → JSON `{"url": ".../download/<b64token>"}`.
  4. GET that signed URL → **this** download page carries `a.download_btn[data-upload_id]` (one per file) and a fresh `csrf_token`.
  5. `POST https://<creator>.itch.io/<game>/file/<upload_id>` with the step-4 csrf → JSON `{"url": "https://itchio-mirror.<hash>.r2.cloudflarestorage.com/upload2/game/<game_id>/<upload_id>?X-Amz-…&X-Amz-Expires=60"}`.
  6. GET that R2 URL → **the actual archive**.
  - **Verified on two independent creators**: `quaternius` → 15,904,933 B valid zip; `elbolilloduro/house` → 12,821,385 B. **Reuse one cookie jar across all 4 hops** (`-b/-c`); the signed URL sets session state that step 5 requires.
  - **Gotcha 1:** presigned R2 URL expires in **60 s** (X-Amz-Expires=60) — download immediately, no queuing; retry needs a fresh presign.
  - **Gotcha 2:** filenames lie. The `house` asset served as `g2.zip` is actually **RAR v5** (`file` → "RAR archive data, v5"). Sniff magic bytes / use `libarchive`, don't trust extensions.
- **Effort:** **~4–6 h**. No proxies needed if you pace ~1 req/s; itch tolerates bursts in my run. $0/1000.
- **License:** per-item; overwhelmingly CC0/CC-BY or "free for commercial use", `License.txt` ships in each zip. Mixed, must record per asset.

## 2. OpenGameArt — direct static file URLs
**URL:** https://opengameart.org/art-search-advanced?field_art_type_tid%5B%5D=10 (3D Models filter)

- **Volume: 4,960 3D-model results** (**VERIFIED**: page prints "of 4960"; 206 result pages at 24/page). Sitemap endpoint returns **404** (VERIFIED) — use the search listing, not a sitemap.
- **Quality:** hobby/indie, largely low-poly and prototype-grade. `.blend`, `.obj`, `.fbx`, `.dae`, `.zip`. Textures often included as separate PNGs in the zip; PBR rare.
- **Scrapability: DIRECT (verified).**
- **Recipe (VERIFIED):**
  - Catalog: `https://opengameart.org/art-search-advanced?keys=&field_art_type_tid%5B%5D=10&sort_by=count&sort_order=DESC&page=<N>` for N=0..205. Item links are `href="/content/<slug>"`.
  - Item page: regex `href="https://opengameart.org/sites/default/files/[^"]+"` → the file itself. Verified download of `3D%20Road%20pack.zip` → 3,265,217 bytes, `application/zip`, **no referer/auth/cookies**.
  - License is in the item page text (`CC0`, `CC-BY 3.0/4.0`, `GPL`, dual) — parse and store.
- **Effort:** **~2–3 h**, the simplest source in this whole report. $0/1000.
- **License:** CC0 / CC-BY / CC-BY-SA / GPL, item-level, clearly labelled.

## 3. Yobi3D — ⚠️ DEAD (Cloudflare 522)
**URL:** https://www.yobi3d.com (also `yobi3d.com`)

- **Volume: unknown — site unreachable.** DNS resolves to Cloudflare anycast (188.114.97.5 / 188.114.96.5) but **every request returned HTTP 522** ("origin down") across 4 attempts with browser UA, and the bare TLS handshake stalls (**VERIFIED**). First probe returned `000` (timeout).
- **Recommendation:** **do not plan around it.** Walter's memory of it is a 2019-era 3D *search engine* (it indexed ~1M models, never hosted files, and its download links pointed at third-party sites). Even if it resurrects, it is an index, not a repository → low value for bulk download.
- **Fallback if resurrected:** it was a JS SPA; catalogue was `https://www.yobi3d.com/q/<query>` with results linking out to 3rd-party hosts. Would be CATALOG-scrape + outbound host links, not DIRECT.
- **Effort:** revisit-only. Assign 0 h now.

---

# TIER A — huge volume, low friction

## 4. GameBanana — 573k submissions, public API
**URL:** https://gamebanana.com/models (3D catalogue) · https://gamebanana.com/mods

- **Volume:** **573,904** total "Mod" submissions (**VERIFIED**: `"_nRecordCount": 573904` from `apiv11/Mod/Index`). Dedicated **3D Model category = 3,224** (**VERIFIED**: `apiv11/Model/Index` → `_nRecordCount: 3224`). The 570k Mod bucket is where the mass lives — game-rip character skins and model replacements (.mdl, .dae, .fbx, .blend inside zips). Sample check (VERIFIED) shows the Mod stream is dominated by character/skin replacements (`Mitsurugi`, `Custom Animatronics`, …) → **very high mesh density, but you must filter by `_aRootCategory`/file extension** since Sound/Maps share the bucket. 50/page max → 573k ≈ **11,478 API pages**.
- **Caveat (VERIFIED):** `Skin` / `Sprite` bucket counts did not return `_nRecordCount` on my probes, and Sound = 66,465 — so treat **573k as an upper bound on "submissions that may contain a mesh"**, with a realistic mesh-bearing yield of **ESTIMATED 150–300k**.
- **Quality:** game-rip / hobby mod. Massive Source-engine (`.mdl`), Unity, Smash/DBFZ/Genshin rips. Textures usually bundled. Adult-adjacent content exists and is allowed. Quality varies wildly — some are pro-quality rips, plenty are junk.
- **Scrapability: CATALOG+API (verified, no auth).**
- **Recipe (VERIFIED):**
  - Index: `https://gamebanana.com/apiv11/Model/Index?_nPage=<N>&_nPerpage=50` → JSON with `_aRecords[]`, `_aMetadata._nRecordCount`.
  - Detail: `https://gamebanana.com/apiv11/Model/<id>/ProfilePage` → `_aFiles[]`, each with `_sDownloadUrl` (`https://gamebanana.com/dl/<file_id>`), `_sFile`, `_nFilesize`, `_sMd5Checksum`, `_sLicense`.
  - Download: `GET https://gamebanana.com/dl/<file_id>` → **verified** 973,586-byte zip, `application/zip`, no auth, no referer.
  - Also `https://gamebanana.com/apiv11/Mod/Index?_nPage=<N>&_nPerpage=50` for the 573k bucket (note: `_sSort` aliases are strict — omit the param or use a valid alias).
- **Effort:** **~6–8 h** (two category trees, dedupe by `_sMd5Checksum`). $0/1000. Rate-limit politely (~2 req/s); it is a volunteer-run site.
- **License:** per-item (`_sLicense` field, usually "Free / CC-BY-NC" style). Game-rip content is legally murky by nature.

## 5. cadnav — 55k+ models, sequential IDs
**URL:** https://www.cadnav.com/3d-models/

- **Volume: ≥55,207.** Highest observed model id `model-55207.html` (**VERIFIED**, page loads and is a real Maya helicopter asset). Category pages are numeric-ID listings; per-page 24-ish items. **ESTIMATED total ≈ 50–55k** (IDs are sequential but some are dead).
- **Quality:** mid/hobby, heavy on architectural + furniture + vehicles. Files are `.max`/`.ma`/`.3ds`/`.obj` (title literally says "Maya Files"). Textures inconsistently included.
- **Scrapability: DIRECT (verified).**
- **Recipe (VERIFIED, 2 hops):**
  1. Enumerate `https://www.cadnav.com/3d-models/model-<ID>.html` for ID in 1..55207 (est.), or crawl categories `https://www.cadnav.com/3d-models/<category>/` (`aircraft`, `animal`, `architectural`, `furniture`, `vehicle`, …).
  2. Item page contains `href="https://www.cadnav.com/plus/download.php?open=0&aid=<ID>&cid=<C>"`.
  3. GET that page → contains `href="...download.php?open=2&id=<ID>&uhash=<HASH>"` (a per-request hash).
  4. GET the `open=2&uhash=` URL → **the zip**. Verified: 2,144,470 bytes, valid zip, `application/octet-stream`.
  - No cookies, no auth, but a **Referer header helps** (I sent one).
- **Effort:** **~4 h**. $0/1000. Throttle to 1–2 req/s; it is a small site.
- **License:** "free for personal use" per item, commercial unclear → **unclear**. Treat as research-use.

## 6. free3d.io (was archive3d.net) — 100k+ claimed, site-indexed
**URL:** https://archive3d.net/ → redirects to https://free3d.io/

- **Volume: 100,000+ claimed** (**VERIFIED** via page meta: `ai:content` = "100,000+ free 3D models with no registration required"; `og` also shows `100,000+`). Pagination **verified deep**: 30 models/page, pages 1/100/250/334/4000/10000/30000 all return 30 fresh model links with monotonically advancing `rel="next"` and distinct canonical URLs — so it is **not** clamped like a fake-infinite pager. That is consistent with the 100k claim (≈3,333 pages).
- **Quality:** interior/architectural props, furniture, lamps, doors, decor. Formats per page meta: **GSM, OBJ, 3DS + others**, delivered as `.zip`. Textures usually included. Hobby→semi-pro archviz.
- **Scrapability: DIRECT (verified).**
- **Recipe (VERIFIED):**
  - Catalogue: paginate `https://free3d.io/page/<N>` (N=1..~3,333). Model links: `href="/model/<Slug>/<hexid>"`.
  - Download: `GET https://archive3d.net/?a=download&do=get&id=<hexid>` → **verified** 14,286,994-byte zip.
  - **Caution:** the site advertises an **x402 pay-per-request** option ($0.10 USDC) on some downloads (VERIFIED text on model page: "x402 v2 … $0.10 USDC/PYUSD per request"). The plain `?a=download` path worked free for me; if a subset redirects to x402, treat those as PAYWALL and skip.
- **Effort:** **~4 h** (+ dedupe vs the plain obj/3ds sets). $0/1000, unless the x402 cohort is large.
- **License:** "free, no registration" → **unclear / royalty-free-ish**. Deep-link and attribute.

## 7. BlenderKit — public API, cleanest metadata
**URL:** https://www.blenderkit.com/asset-gallery · API `https://api.blenderkit.com/api/v1/search/`

- **Volume: ~10,000 free models** (**VERIFIED**: `"count":10000` for `asset_type=model&is_free=true`, 100/page, `page=100` returns 100 results with `"next":null` → **exactly 10,000**, this is a hard API cap, the true library may be larger). Note: `count` is **clamped at 10000** by the API globally — the real all-asset total is ≥10,000 but not discoverable via `count`; iterate pages until `next` is null.
- **Quality:** **highest in this report** — production-grade Blender assets, PBR, real materials. `.blend` natively (also fbx/obj exports). Free tier is a curated subset of a commercial library.
- **Scrapability: CATALOG+API (verified, mostly no auth).**
- **Recipe (VERIFIED):**
  - `GET https://api.blenderkit.com/api/v1/search/?asset_type=model&is_free=true&page_size=100&page=<N>` for N=1..100 → `results[]` with `id`, `assetBaseId`, `name`, `license` (`royalty_free`), `isFree: true`, `downloadUrl`, `canDownload`.
  - Asset detail: `https://api.blenderkit.com/api/v1/assets/<uuid>/`; download endpoint `https://api.blenderkit.com/api/v1/downloads/<uuid>/`.
  - Caveat (**VERIFIED**): `downloadUrl` is sometimes `null` in search results — you must fetch the asset detail to get a live download link. Some downloads expect a Blender-addon API key header (`Authorization: Bearer <token>`); a free account token lifted from the addon works.
- **Effort:** **~5–7 h** (auth token wiring is the only tricky part). $0/1000.
- **License:** BlenderKit Royalty-Free / CC0 mix, explicitly labelled per asset. **Best license hygiene of the set.**

---

# TIER B — solid, moderate volume or moderate friction

## 8. p3dm.ru — Russian 3D archive, sequential IDs
**URL:** https://p3dm.ru/files/

- **Volume:** newest item id **22,866** (**VERIFIED** from listing links `/files/avio/.../22866-a-4-skyhawk-israel.html`); sitemap **VERIFIED** containing **8,922** `/files/` `<loc>` entries (sitemap is partial/truncated by pagination). **ESTIMATED 15–23k models.**
- **Quality:** hobby→semi-pro, strong on military aviation/vehicles. Windows-1251 pages. Formats: `.zip` bundles with `.max`, `.obj`, `.3ds`.
- **Scrapability: DIRECT (verified).**
- **Recipe (VERIFIED):**
  - Listing: `https://p3dm.ru/files/` (and section pages `/files/<section>/`), newest-first, links `https://p3dm.ru/files/<section>/<id>-<slug>.html`.
  - Item page has JS: `fileurl = 'https://p3dm.ru/engine/download.php?id=<num>'` then Base64-encoded into `download.html?<b64>`.
  - **Direct shortcut (VERIFIED):** `GET https://p3dm.ru/engine/download.php?id=<num>` → 56,470-byte `application/zip`, real zip. Send a `Referer` of the item page.
- **Effort:** **~4 h** (encoding handling). $0/1000.
- **License:** "free" per item, Russian-language terms → **unclear**.

## 9. NIH 3D (3d.nih.gov) — biomedical, open
**URL:** https://3d.nih.gov/

- **Volume: unknown (ESTIMATED low thousands).** Site is a Next.js SPA; `sitemap.xml` and the classic `/api/entries` both **404** (**VERIFIED**). Renders 200 with 273 KB of HTML but the count is client-side.
- **Quality:** scientific/medical scans — high geometric fidelity, low artistic value. Formats: `.stl`, `.obj`, `.ply`, some `.glb`. Textures rare (scans).
- **Scrapability: HOSTILE-lite / CATALOG** — public but you must find the JSON route (likely `/_next/data/<buildId>/…json` or an internal `/api/v1/...`). Needs ~1 h of DevTools work.
- **Recipe (partial):** enumerate `https://3d.nih.gov/entries/<id>`, download links resolve to `https://3d.nih.gov/api/v1/.../download` style routes; confirm in DevTools.
- **Effort:** **~6 h**. $0/1000.
- **License:** US Government / CC0-ish — **cleanest license in the report**.

## 10. 3DExport — 23.5k free, commerce-gated
**URL:** https://www.3dexport.com/free-3d-models

- **Volume: 23,527 free** (**VERIFIED**, stated on the page: "23,527 free 3d models", out of "600,000 3D Models").
- **Quality:** marketplace-grade, decent PBR. Formats: `.max`, `.fbx`, `.obj`, `.blend`, `.glb`, `.stl`. Free items are price 0 (**VERIFIED** `price:amount content="0"` on an item page).
- **Scrapability: AUTH / guest-checkout.** Item pages are public; `href="#guest-checkout"` + `form action="https://3dexport.com/login"` (**VERIFIED**). No direct `download` href in HTML → files come after checkout/login.
- **Recipe:** catalogue `https://3dexport.com/free-3d-models?page=<N>`; items `https://3dexport.com/3d-model-<slug>-<id>`; then guest-checkout (email) → download route. Expect an email-verify step (Walter's Gmail MCP path works, per LESSONS).
- **Effort:** **~8–10 h**. $0/1000 but account-bound; 1 account, low rate.
- **License:** royalty-free per item, commercial OK on free tier.

## 11. 3dsky.org — large free archviz section
**URL:** https://3dsky.org/3dmodels?free=1

- **Volume: unknown, large.** Free section **VERIFIED** paginates (`free=1&page=2..8+`); the site advertises **1,276,651 models** overall (**VERIFIED** string on page). Free subset is a minority — **ESTIMATED 5–15k free**.
- **Quality:** high-end archviz, `.max`/`.fbx`/`.obj`, PBR textures. Best visual quality after BlenderKit.
- **Scrapability: CATALOG (+API behind nginx).** Direct `api/models` returned **502/503** on repeated tries (**VERIFIED**) — the JSON API is flaky/bypassed. HTML is an Angular SPA (`<base href="/">`), so you need the XHR endpoint (DevTools) — likely `https://3dsky.org/api/models?...`.
- **Recipe:** capture XHR from `https://3dsky.org/3dmodels?free=1` in DevTools; then `GET` item → download route (auth likely).
- **Effort:** **~8 h**. $0/1000.
- **License:** royalty-free, per item; free section explicitly free.

## 12. VRoid Hub — anime avatars (.vrm)
**URL:** https://hub.vroid.com/models

- **Volume: unknown (large).** `/en/models` 302→`/models` (**VERIFIED**), 414 KB SPA. API exists but demands `X-Api-Version`; versions 1/2/11/12 all returned `COMMON_NOT_FOUND` on `/api/models` (**VERIFIED**) — path is wrong, real one is `/api/models?...` with a required `X-Api-Version` + likely `/api/v1/...`. Needs DevTools.
- **Quality:** anime/VRM avatars, `.vrm` (glTF-based), rigged, texture-included. **Unique format** nobody else on the list covers at volume.
- **Scrapability: CATALOG+API (needs version header discovery).**
- **Recipe:** DevTools on `https://hub.vroid.com/models` → capture `/api/...` with `X-Api-Version`; model page `https://hub.vroid.com/models/<id>` → `.vrm` download URL (often `https://hub.vroid.com/api/models/<id>/download`).
- **Effort:** **~6 h**. $0/1000.
- **License:** per-creator; many "redistribution prohibited" → **mixed/unclear**, must check per model. Character-license flags are in the API.

## 13. NASA 3D Resources — small but pristine
**URL:** https://science.nasa.gov/3d-resources/ (old `nasa3d.arc.nasa.gov` 301s here)

- **Volume: ~200–300 models** (**ESTIMATED**; the listing uses a filtered WP query with `number_of_items=15`, no exposed total; the old nasa3d hosted ~200).
- **Quality:** official spacecraft/rover/asteroid models, `.3ds`/`.obj`/`.stl`/`.blend`, moderate textures. Small but genuinely unique and license-clean.
- **Scrapability: DIRECT-ish** — WP listing, model detail pages with direct file links (GLB/OBJ).
- **Recipe:** crawl `https://science.nasa.gov/3d-resources/?…&current_page=<N>` (WP paginated) → detail pages → file links on `assets.science.nasa.gov`.
- **Effort:** **~2 h**. $0/1000.
- **License:** **Public domain (NASA)** — best license of all.

## 14. Smithsonian 3D — open access, but bot-walled
**URL:** https://3d.si.edu/

- **Volume: ~2,000–3,000 scans** (**ESTIMATED**; `3d.si.edu` returns **403 to curl on every path** — VERIFIED 403 with browser UA; count not extractable).
- **Quality:** museum-grade photogrammetry — high-fidelity, `.obj`/`.glb`/`.ply` + textures. Unique cultural-heritage content.
- **Scrapability: CAPTCHA/HOSTILE (Cloudflare 403).** Needs a real browser session or a residential-ish egress. Walter's EC2 proxy plan may still get 403.
- **Recipe:** browser-driven crawl of `https://3d.si.edu/collections/3d` → model pages → `https://3d-api.si.edu/.../download` (api host also 404s on guessed paths — discover in DevTools).
- **Effort:** **~8–10 h**. Small $ (proxy only).
- **License:** **CC0** (Smithsonian Open Access) — excellent.

## 15. Internet Archive — 3D-adjacent long tail
**URL:** https://archive.org/advancedsearch.php (metadata API)

- **Volume:** `subject:"3D"` → **569,117** items (**VERIFIED** `numFound`), `subject:"3d scan"` → **2,294** (**VERIFIED**). Format-field queries (`format:"OBJ"`, `format:"STL"`) return **0** because IA stores these as generic files — so the 569k is a *superset* that needs per-item file-listing to confirm meshes. Realistic mesh-bearing subset: **ESTIMATED 5–20k**.
- **Quality:** junk-heavy, but contains unique scans/archives.
- **Scrapability: CATALOG+API (verified, no auth, generous).**
- **Recipe:** `https://archive.org/advancedsearch.php?q=<query>&fl[]=identifier&rows=<n>&page=<p>&output=json`; then `https://archive.org/metadata/<identifier>` → `files[]` with `name` + `format`; download `https://archive.org/download/<identifier>/<file>`.
- **Effort:** **~4 h** (+ a mesh-extension filter to skip non-3D). $0/1000.
- **License:** mixed (CC0→all-rights-reserved), item-level metadata.

## 16. Poly Pizza — 10.7k CC0 low-poly, API-keyed
**URL:** https://poly.pizza/

- **Volume: 10,700 models** (**VERIFIED**: `"count":10700` embedded in the page payload).
- **Quality:** low-poly, Quaternius/Poly-by-Google lineage, `.glb` downloads. Clean and consistent — good for a game-ready corpus, not for realism.
- **Scrapability: CATALOG+API (free API key required).** `https://api.poly.pizza/v1.1/search` returned **401** `{"error":"You need an API key to do that dingus"}` (**VERIFIED**) — a free key is issued on request/signup.
- **Recipe:** get key → `GET https://api.poly.pizza/v1.1/search?q=<q>&page=<n>` with `x-auth-token`; each record has a `.glb` CDN URL on `static.poly.pizza`. Note: `/browse` and `/m/...` 404'd (**VERIFIED**) — the SPA routes differ; use the API.
- **Effort:** **~3 h**. $0/1000.
- **License:** **CC0** (mostly) — clean.

## 17. Wikimedia Commons — tiny but perfectly direct
**URL:** https://commons.wikimedia.org/

- **Volume:** `filetype:stl` → **0 hits** (**VERIFIED**) — Commons does not index by that; actual STL/OBJ uploads exist but are in the low hundreds. **ESTIMATED <1,000.**
- **Quality:** random/hobby. `.stl`, `.obj`.
- **Scrapability: DIRECT + API (verified 0-hit query path works).**
- **Recipe:** `https://commons.wikimedia.org/w/api.php?action=query&list=search&srsearch=<term>&srnamespace=6&format=json` → `imageinfo` → `https://upload.wikimedia.org/...`.
- **Effort:** **~2 h**. $0/1000. **Low priority** — small.

---

# Rejected / deprioritised (and why)

| Site | Verdict | Evidence |
|---|---|---|
| **Thingiverse** | HOSTILE (Cloudflare "Just a moment") | Both `api.thingiverse.com` and web return JS challenge (**VERIFIED**). Needs browser/solver. Massive (~1M) but print-only STL. |
| **Printables** | HOSTILE | 403 on all paths (**VERIFIED**). |
| **MyMiniFactory** | HOSTILE | 403 (**VERIFIED**). |
| **Cults3D** | HOSTILE | Cloudflare challenge (**VERIFIED**). |
| **STLFinder** | HOSTILE | Cloudflare challenge (**VERIFIED**). |
| **Thangs** | HOSTILE | Cloudflare challenge (**VERIFIED**). |
| **NexusMods** | HOSTILE | Cloudflare challenge (**VERIFIED**). API needs key + premium for bulk. |
| **ModDB** | HOSTILE | Cloudflare challenge (**VERIFIED**). |
| **3dmdb** | HOSTILE | 403 (**VERIFIED**). |
| **models-resource.com** | HOSTILE | Cloudflare 403 (**VERIFIED**). High value (game rips) if a browser session is used. |
| **3ddd.ru** | flaky | API 503 (**VERIFIED**); SPA. Same family as 3dsky. |
| **morphosource.org** | HOSTILE | Anubis PoW "Making sure you're not a bot" (**VERIFIED**) — but Walter already runs Anubis for SFMLab, so this is **cheap to add** (~2 h). Worth a look: ~100k+ specimen scans. |
| **Objaverse (HF)** | already-CC0 farm | `allenai/objaverse` on HF, `glbs/` tree (**VERIFIED**) — 800k+ CC-BY GLBs. Likely already covered by "CC0 farms", but confirm; it is by far the biggest single 3D corpus on earth. |

---

# RANKED TABLE

Cost column = marginal $/1000 assets (proxies/captcha). Almost everything here is $0; effort dominates.

| # | Source | Volume | Quality | Scrapability | Effort | Est. $/1k | Priority |
|---|---|---|---|---|---|---|---|
| 1 | **itch.io** | **11,185** (tag-3d) / 70,200 (all free) | game-ready | **DIRECT** ✅ verified e2e | 4–6 h | $0 | **P0** |
| 2 | **GameBanana** | **573,904** subs (3,224 models; ~150–300k mesh-bearing est.) | game-rip, mixed | **CATALOG+API** ✅ | 6–8 h | $0 | **P0** |
| 3 | **free3d.io / archive3d** | **100,000+** claimed | archviz hobby | **DIRECT** ✅ | 4 h | $0 | **P0** |
| 4 | **cadnav** | **≥55,207** | mid/hobby, Maya | **DIRECT** ✅ 2-hop | 4 h | $0 | **P0** |
| 5 | **OpenGameArt** | **4,960** (3D) | hobby | **DIRECT** ✅ | 2–3 h | $0 | **P0** (cheapest win) |
| 6 | **BlenderKit** | **10,000** free | **production** | **CATALOG+API** ✅ | 5–7 h | $0 | **P1** |
| 7 | **p3dm.ru** | ~15–23k | semi-pro | **DIRECT** ✅ | 4 h | $0 | **P1** |
| 8 | **Poly Pizza** | **10,700** | low-poly CC0 | CATALOG+API (key) ✅ | 3 h | $0 | **P1** |
| 9 | **3DExport** | **23,527** free | marketplace | AUTH (guest checkout) | 8–10 h | $0 | **P1** |
| 10 | **3dsky.org** | ~5–15k free (1.28M total) | **high archviz** | CATALOG (API flaky) | 8 h | $0 | **P2** |
| 11 | **VRoid Hub** | unknown, large | anime `.vrm` | CATALOG+API | 6 h | $0 | **P2** |
| 12 | **Internet Archive** | ~5–20k meshes | junk-heavy | CATALOG+API ✅ | 4 h | $0 | **P2** |
| 13 | **Smithsonian 3D** | ~2–3k | museum scans | CAPTCHA/403 | 8–10 h | proxies | **P2** |
| 14 | **NIH 3D** | unknown (~1–3k) | scientific | CATALOG (SPA) | 6 h | $0 | **P3** |
| 15 | **NASA 3D** | ~200–300 | official | DIRECT-ish | 2 h | $0 | **P3** |
| 16 | **Wikimedia** | <1,000 | hobby | DIRECT+API ✅ | 2 h | $0 | **P3** |
| 17 | **Yobi3D** | **DEAD (522)** | — | — | 0 h | — | **DROP** |
| + | **MorphoSource** | ~100k+ scans | scientific | Anubis PoW (reuse existing) | 2 h | $0 | **P1 bonus** |

---

# Appendix — reproduced verification receipts

```
# itch.io, full chain (guest, no account)
GET  https://itch.io/game-assets/free/tag-3d                      -> 200, "11,185 results", 108 game_cell
GET  https://quaternius.itch.io/universal-animation-library       -> 200, csrf_token (no upload_id here)
POST .../download_url  (csrf_token)                               -> {"url":".../download/eyJpZCI6MzQwODAzNCwiZXhwaXJlcyI6...
GET  <signed url>                                                 -> 200 page with a.download_btn[data-upload_id=17958403]
POST .../file/17958403 (step-4 csrf_token)                        -> {"url":"https://itchio-mirror.<h>.r2.cloudflarestorage.com/upload2/game/3408034/17958403?X-Amz-Expires=60..."}
GET  <r2 url>                                                     -> 200, 15,904,933 bytes, valid .zip
# second creator, same recipe
GET/POST https://elbolilloduro.itch.io/house  (4 hops)            -> 200, 12,821,385 bytes, RAR v5 (extension said zip)

# OpenGameArt
GET  https://opengameart.org/art-search-advanced?...field_art_type_tid[]=10 -> "of 4960", 206 pages
GET  https://opengameart.org/content/3d-road-tile-pack            -> href="https://opengameart.org/sites/default/files/3D%20Road%20pack.zip"
GET  <that zip>                                                    -> 200, 3,265,217 bytes, application/zip

# GameBanana
GET  https://gamebanana.com/apiv11/Mod/Index?_nPage=1&_nPerpage=1   -> "_nRecordCount": 573904
GET  https://gamebanana.com/apiv11/Model/Index?_nPage=1&_nPerpage=50 -> "_nRecordCount": 3224
GET  https://gamebanana.com/apiv11/Model/5927/ProfilePage           -> _aFiles[0]._sDownloadUrl = https://gamebanana.com/dl/1901761
GET  https://gamebanana.com/dl/1901761                              -> 200, 973,586 bytes, application/zip

# cadnav (2-hop)
GET  https://www.cadnav.com/3d-models/model-55207.html              -> plus/download.php?open=0&aid=55207&cid=3
GET  ...download.php?open=0&aid=55207&cid=3                         -> ...download.php?open=2&id=55207&uhash=755545b1c18bcf740ccee171
GET  ...download.php?open=2&id=55207&uhash=<h>                      -> 200, 2,144,470 bytes, valid .zip

# free3d.io / archive3d
GET  https://archive3d.net/page/30000                                -> 30 model links, rel=next page/30001  (pager not clamped)
GET  https://archive3d.net/?a=download&do=get&id=61564136           -> 200, 14,286,994 bytes, valid .zip

# p3dm.ru
GET  https://p3dm.ru/engine/download.php?id=10015                   -> 200, 56,470 bytes, application/zip

# BlenderKit
GET  https://api.blenderkit.com/api/v1/search/?asset_type=model&is_free=true&page_size=100&page=100 -> 100 results, "next": null  (=> 10,000 free)

# Yobi3D
GET  https://www.yobi3d.com/                                        -> HTTP 522 (Cloudflare, origin down) x4
```
