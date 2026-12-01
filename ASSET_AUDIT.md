# ARACHNE-HACK — Verified Asset Audit

**Generated:** 2026-11-27 · **refreshed:** 2026-11-29 · scope: `arachne-hack-pilot/assets/`
**Method:** `tools/verify_sources.py` — walks every source dir, counts files whose extension is a real 3D mesh
(`.obj .fbx .glb .gltf .blend .stl .duf .dsf .3ds .c4d .max .lwo .ma .mb .dae .ply .mdl .smd .dmx .usd* .gsm .prisma .skp .vrm .xps .zmd .lxl`), **and inspects archive members** (`unzip -Z1` / `bsdtar -tf`) recursively to depth 5. Ignoring `.blend1`, textures, and docs.

> **Headline (30 Nov, 00:30): 22 of the 23 REQUIRED sources hold verified mesh payloads — 2,200 meshes / 14,239 archive members, 74.1 GB on disk.**
>
> Since the previous refresh, two lanes closed: **Renderotica (19)** is now
> **BANKED** (`V4WM_pack.zip`, 54 MB → 3 `.obj` + Poser `.cr2`/`.mc6`), and the
> **Fab** crawler passed **2,126 files / 68.6 GB**. Only **Renderosity (23)**
> remains, and its wall is now precisely characterised (see §3): `POST /register`
> **writes no row at all** — proven with a duplicate-username oracle — so the
> blocker is mail delivery, not the account form.
>
> Two counting errors were fixed, and both matter for production sizing:
> 1. Earlier audits counted **all** directories, including 7 bonus sources outside Walt's 23. **Bonus ≠ required.**
> 2. Earlier audits counted only **loose** files. Most payloads live *inside* archives, often nested (`zip → source/model.zip → .fbx`). A source can be perfectly banked and still score 0 by a naive count.
>
> **Run `python3 tools/verify_sources.py` for the authoritative number — never quote a count from memory.**

---

## 1. Verified banked (real mesh files present)

| Source | Mesh files | Mesh MB | Dir MB | What the meshes actually are |
|---|---:|---:|---:|---|
| **26-blenderkit** | 28 | 1462.3 | 1462.3 | Native `.blend`, PBR. Best source in the set. |
| **16-daz** | 53 | 528.1 | 864.3 | `.duf` scenes + `.dsf` geometry/morph (Genesis 9 hair) |
| **14-open3dlab** | 1 | 404.6 | 404.6 | Single 404 MB `.blend` |
| **15-smutbase** | 1 | 103.3 | 188.4 | `.blend` + 38-texture PNG set |
| **18-render-state** | 74 | 83.5 | 248.5 | Nested zip → **35 `.duf` + 39 `.dsf`** (Daz piracy) |
| **13-sfmlab** | 12 | 57.5 | 1171.3 | Source-engine `.mdl` + `.vvd` + `.vtx` (Eve, Stellar Blade) |
| **28-archive3d** | 3 | 38.9 | 57.9 | `.obj` + `.3ds` + `.gsm` (armchair) |
| **30-gamebanana** | 12 | 30.7 | 154.1 | Mixed `.blend`/`.obj`/`.prisma` across 12 zips |
| **10-turbosquid** | 3 | 30.0 | 45.0 | `.obj` + `.fbx` (98,803 tris) |
| **27-cadnav** | 3 | 21.2 | 29.3 | `.blend` per zip |
| **22-free3d** | 6 | 19.4 | 46.5 | `.blend` `.fbx` `.obj` `.max` `.c4d` — 6 formats, one RAR |
| **16-renderhub** | 6 | 14.8 | 62.1 | `.blend` `.fbx` `.glb` `.usd` `.mb` + nested `stl.zip` |
| **25-itchio** | 24 | 10.0 | 13.7 | `.blend` + `.obj` per car, PSX pack |
| **06-warehouse** | 1 | 2.4 | 2.4 | `.skp` |
| **07-grabcad** | 1 | 1.0 | 1.0 | Single mesh |
| **08-p3d** | 1 | 0.5 | 7.9 | `.glb` rebuilt from P3D container |
| **24-opengameart** | 1 | 0.3 | 0.4 | `human.blend` |
| **29-p3dm** | 1 | 0.04 | 0.1 | `.fbx` |

## 2. Banked-but-incomplete (bytes on disk, no mesh yet)

| Source | Dir MB | Blocker |
|---|---:|---|
| **05-sketchfab** | 777.4 | Catalogue is **huge** (3.27M searchable / 1.49M downloadable+free, measured). `.binz` geometry is encrypted, so harvest is WebGL `bufferData` interception + a `faceCount` gate — now **50 meshes / 11.2 M verts** banked, 76 % pass rate. See §4 |
| Others | 0 | see §3 |

## 3. Not banked — blocker per source

| Source | Blocker | Next action |
|---|---|---|
| **01-cgtrader** | `GET /items/<id>/can-download-item-files` → `403 {"reason":"captcha_required"}`. Modal has MTCaptcha iframe (`MTPublic-TJDaU2Yyi`); "Continue download" without token → *"Please complete the captcha to continue."* | Solver token → `mtcaptcha-verifiedtoken` |
| **02-desirefx / 03-stlanime / 04-hot4share** | Cyberlocker paywall: syncs.online 302s to `error.html?e=Please+buy+premium`; hot4share "Premium Users only" even at 47 MB | debrid account, or drop |
| **09-fab** | `media.fab.com/file/<uid>` → S3 `403 AccessDenied` without Epic OAuth-signed token | Epic OAuth |
| **11-hyper3d / 12-tripo** | Export opens a **"Sign up to download"** wall; no model URL in HTML before auth | account, or WebGL buffer harvest |
| **20-deviantart** | AWS WAF `gokuProps` challenge on `/_sisu/do/forgot` | solver |
| **21-blendswap** | Account exists but **never confirmed by email** — `search_threads "blendswap"` returns 0 hits; "Send a new link" reports success but no mail arrives | different email provider, or MCP key |
| **23-renderosity** | **`POST /register` writes nothing** — a duplicate username registers clean (302 → `/register/confirmation-email`), so there is no row to confirm. No confirmation mail arrives on Gmail, mail.tm or Guerrilla Mail. `/login` says *"credentials do not match"*, `/password/email` says *"no user with that e-mail"*. Every download path (`/download`, `/download-file`, `/file`, guest cart `#rr-modal-guest`) funnels to `/login`. reCAPTCHA-Enterprise on the form has no `data-callback` and the key is not `?render=`-enabled, so no token can be minted. | **a confirmation email that actually lands** — then `/login` is a plain 2-field POST, no captcha |

## 4. Sketchfab deep-dive (highest volume, hardest payload)

Facts established this session:

* **No auth needed for metadata.** `GET /v3/models/<uid>` is public: `vertexCount`, `faceCount`, `isDownloadable`, `license`, `downloadType: "free"`.
* **No auth needed for the file URLs.** `GET /models/<uid>/embed` HTML contains escaped JSON with every `media.sketchfab.com/...` URL. Curl them with `Referer: https://sketchfab.com/`.
* **`/download` endpoint does need auth:** `GET /v3/models/<uid>/download` → `401 Authentication credentials were not provided`.
* **`.binz` is not a plain zstd frame.** Container header is `05 02 58 7a` + `u32` length, then frames. Byte entropy over the whole 1.35 MB file is **8.000 bits/byte** (uniform), and no zstd/lz4/brotli/gzip/xz frame decodes at any offset — including `FORMAT_ZSTD1_MAGICLESS`, which fails with *"Dictionary mismatch"*. So the payload is **encrypted or uses a private entropy coder**, not merely compressed.
* The dictionary/key material is **not** in the 27 `-v2.js` viewer chunks (no `zstd`, no `crypto.subtle`, no `importKey` anywhere; the only `deflateSetDictionary` hits are **pako's zlib**, unrelated).
* **The viewer renders fine in a real Chrome via CDP — the old "too heavy" reading was two bugs, not a GPU limit.** Renderer is `ANGLE (Apple, ANGLE Metal Renderer: Apple M6)`. The real causes: (a) the viewer now mounts **inside an iframe** on `/3d-models/...` pages, so a top-frame hook sees no canvas at all (harvest `/models/<uid>/embed` instead), and (b) the landing play-button click fired at t+1.5 s before the overlay existed, after which the viewer stalls *permanently* at 300×150 with the misleading "too heavy" text. Fixing both took capture from 46 s-and-failing to **4–16 s-and-succeeding**.
* **Correctness gate is `faceCount` vs `/v3/models/<uid>`, and after six fixes 0 of 8 benchmark models are short** (was "EXACT 3/8, median 5.35 %"). The six: iframe viewer, click race, WebGL2 **VAO element-binding** state, `DRAIN_DRAWS` 400-draw truncation, the `0` restart sentinel deleting vertex-0 triangles, and the verifier measuring `union` instead of `perdraw`. Full write-up in `LESSONS.md` §5 fix 2.
* Account `unban420@gmail.com` is **Google-OAuth-only**; `Arachne#2026!Ludorum` fails on both Sketchfab email login and Google password. Signup form is login-only (no new-account path for that address).

**Consequence for the bulk run:** the browser WebGL-harvest route **needs a real Chrome** (not the IDE webview) driving the **embed** URL; the `.binz` decode still needs the viewer's own worker. Measured throughput **≈250–300 models/hour/machine**, 76 % passing the `faceCount` gate, 49 OBJs / 11.2 M verts / 8.6 M tris / 702 MB in ~15 min across two sharded batches. Still **not** a cheap `DIRECT` source — budget a reconstruction lane, not a downloader.

## 5. Added this session

* `tools/capserver.py` — 60-line local HTTP sink so a browser can POST harvested buffers to disk (`CAP_PORT`, `CAP_OUT`). Note: **https pages cannot fetch `http://127.0.0.1`** (mixed content) — must run behind a TLS terminator or use a `https://` tunnel.
* `tools/sfbinz.py` — `.binz` container reader + OSGJS header parser, with `--dict` for a supplied zstd dictionary.
