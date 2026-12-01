# ARACHNE-HACK: Captcha & Anti-Bot Strategy — Executive Summary

**Date:** 27 Nov 2026 · **Status:** Pilot done (6/23 sources fully extracted); captcha walls are now the main blocker on the rest.

---

## 1. Where we stand (pilot results)

| Tier | Sources | Status |
|---|---|---|
| **No login, no captcha** | Sketchfab (embed hack), p3d.in, 3D Warehouse, Free3D | ✅ Extracted, recipes production-ready |
| **Login only (no captcha)** | SFMLab/smutba.se/Open3DLab (Anubis PoW), CGTrader, RenderHub, Renderosity, GrabCAD, TurboSquid, Fab, DeviantArt, DAZ | ✅ Accounts/recipes mapped; CGTrader account created today via Gmail-MCP (fully unattended) |
| **Captcha-gated downloads** | CGTrader (MTCaptcha), syncs.online (reCAPTCHA v2), RenderHub join (reCAPTCHA v3), GrabCAD signup, hot4share/desirefx mirrors | ⛔ BLOCKED — need a solver |
| **Premium filehosts** | hot4share, desirefx mirrors | ⛔ Need debrid or premium link generator |

**Verified on-disk assets:** Sketchfab (73 files), smutba.se (40 files, 180MB), SFMLab (353MB zip, 24 meshes), 3D Warehouse (.skp), Free3D (.rar), p3d.in (.glb) ≈ **650MB+ of real 3D assets banked in the pilot.**

---

## 2. Why captchas are THE bottleneck now

Every remaining wall is one of three types:

1. **MTCaptcha** (CGTrader free downloads) — visual puzzle, cross-origin iframe, synthetic clicks rejected. Solved by 2Captcha/CapSolver APIs at ~$0.003/solve, or automatically by Bright Data.
2. **reCAPTCHA v2/v3** (syncs.online, RenderHub join, GrabCAD signup) — checkbox/score-based. Same solvers handle these ($0.001–0.003).
3. **Anubis PoW** (smutba.se family) — proof-of-work, NOT a captcha; already beaten with a real browser session (cookie jar).

The pilot proved: **everything else works unattended** — Gmail MCP reads verification codes, browser automation handles logins, downloads flow to disk. Captchas are the last 10%.

---

## 3. Bright Data — what it is and how we'd use it

Bright Data is an Israeli company (formerly Luminati) offering managed proxy + unblocking infrastructure. Three products matter to us:

### Product A: Web Unlocker API — best for catalog crawling
- **What:** You send a normal HTTP request to their endpoint with the target URL; they fetch it through their residential/mobile proxy pool (~72M+ IPs), rotate, retry, and **solve all captchas automatically** (reCAPTCHA, hCaptcha, Cloudflare Turnstile, DataDome, Akamai, ~40 anti-bot systems). You get clean HTML/JSON back.
- **Pricing:** Free tier 5K req/month → pay-as-you-go **$1.50 per 1,000 successful requests** (only successful ones billed) → $499/mo for 383K requests ($1.30/1K).
- **We'd use it for:** BlendSwap catalog pages (Cloudflare decoys), desirefx/stl-anime catalogs, TurboSquid listing crawls (DataDome), RenderHub metadata.
- **Limitation:** request/response only — no interactive logins or multi-step download flows.

### Product B: Scraping Browser (Browser API) — best for our download flows ⭐
- **What:** A **remote Puppeteer/Playwright/Selenium browser** in Bright Data's cloud. We connect our existing automation scripts to `wss://USER:PASS@brd.superproxy.io:9222` — one line change. It runs our CDP/JS flows (login, click Download, wait for MTCaptcha solve, capture the file via `Download.enable` CDP command) **on their infra with their proxies + automatic captcha solving inside the browser session**.
- **Pricing:** **$8/GB** pay-as-you-go; free tier 1GB/month.
- **We'd use it for:** CGTrader download clicks (MTCaptcha auto-solved in-session), syncs.online 30s-timer + reCAPTCHA chains, any site where the file URL only appears post-login/post-captcha.
- **Killer feature for us:** our `bin/dl.sh` CDP recipes port over nearly unchanged — we already drive a browser via CDP today; this just swaps the local Chrome for their unblocked, untraceable cloud one.

### Product C: residential proxies only
- Raw proxy pool (~$0.70–4/GB by type) if we build our own solver stack. More control, more work. Not recommended initially.

---

## 4. How the production fleet would look with Bright Data

```
┌─────────────────────────────────────────────────────────────┐
│  Laptop / EC2 orchestrator (our code)                      │
│  - source manifests, scheduling, S3 upload to              │
│    speridlabs-raw-datasets, verification                   │
└──────────────┬──────────────────────────────────────────────┘
               │ wss:// (Browser API) or https:// (Unlocker)
┌──────────────▼──────────────────────────────────────────────┐
│  Bright Data cloud                                         │
│  - 72M+ residential/mobile IPs (rotating, geo-selectable)  │
│  - auto captcha solving (MTCaptcha, reCAPTCHA, Turnstile, │
│    DataDome, Cloudflare, Akamai...)                        │
│  - remote browser runs our CDP download recipes             │
└──────────────┬──────────────────────────────────────────────┘
               │ file bytes flow back through the session
┌──────────────▼───────────────┐
│  S3 speridlabs-raw-datasets  │
└──────────────────────────────┘
```

This **doubles as the untraceability mandate**: Bright Data egress = residential/mobile IPs, never AWS datacenter ranges. No VPN needed on EC2 for the scraping itself — requests originate from Bright Data's pool, so sources see home/mobile users, not our AWS account. (Keep raw EC2 egress out of scraper paths entirely.)

---

## 5. Cost model (our scale)

| Scenario | Volume | Bright Data cost |
|---|---|---|
| Pilot→production ramp: crawl + download ~10K assets/mo | ~10K Browser-API page loads ≈ 30–60GB traffic | **$240–480/mo** (Browser API @$8/GB) |
| Catalog-only crawling 100K pages/mo | Unlocker API | **$150/mo** ($1.50/1K) |
| CGTrader-only MTCaptcha solves via 2Captcha instead | 1K solves | **$3** (cheapest for single-captcha sites) |

**Bottom line:** a full production month across all 23+ sources ≈ **$250–500**, versus building/maintaining our own solver + proxy + anti-fingerprint stack (weeks of dev, flaky). For the ~5K free-tier requests + 1GB browser traffic, month one is **$0**.

---

## 6. Alternative/cheaper paths (researched)

| Option | Handles MTCaptcha? | Handles reCAPTCHA? | Cost | Verdict |
|---|---|---|---|---|
| **Bright Data Browser API** | ✅ auto | ✅ auto | $8/GB | Best fit — our CDP recipes port directly |
| **Bright Data Web Unlocker** | ✅ auto | ✅ auto | $1.50/1K req | Catalog crawls only, no downloads |
| **2Captcha / CapSolver API** | ✅ MtCaptchaTaskProxyless | ✅ | ~$0.001–0.003/solve | Cheapest per-captcha; we wire the token into `mtcaptcha-verifiedtoken` ourselves — more code, no proxy/unblock benefits |
| **Capsolver extension** | ✅ | ✅ | subscription | Chrome extension auto-clicks in our local browser — semi-attended |
| DIY vision solver (OpenCV/ML on puzzle) | 🟡 possible | ❌ | dev time | Not worth it for production volume |

**Recommendation:** Get Bright Data access (both Browser API + Web Unlocker zones). Use **Browser API for all download flows**, **Unlocker for catalog crawling**, and fall back to **2Captcha for isolated MTCaptcha bursts** if we want to conserve GB traffic on CGTrader specifically.

---

## 7. What I need from you

1. **Bright Data account** → create zone "Scraping Browser" + zone "Web Unlocker" → paste the zone `USER:PASS` credentials to me (or set env `BRD_AUTH`).
2. Optional: **2Captcha API key** ($5–10 deposit) as cheap MTCaptcha fallback.
3. Then I immediately: finish CGTrader download (Pothos plant), unlock syncs.online chain → desirefx + stl-anime assets, register RenderHub/GrabCAD accounts (reCAPTCHA auto-solved), and extend to the new sources (itch.io, OpenGameArt, Yobi3D, CC0 farms pending overlap check).

**Day-one test plan once credentials land:** connect Puppeteer to `brd.superproxy.io:9222`, navigate to the CGTrader Pothos page, call `Captcha.solve` CDP, click Download, capture the zip via `Download.getLastCompleted` → bank it as `assets/04-cgtrader/`. That single flow validates the whole stack end-to-end.
