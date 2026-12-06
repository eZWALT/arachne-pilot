# ARCHITECTURE — scaling ARACHNE-HACK to full-corpus extraction

Everything below is grounded in numbers measured during the pilot, not estimates.
Where a number was not measured it is labelled **ASSUMPTION** with its basis.

---

## 1. What the pilot actually proved

| Fact | Evidence |
|---|---|
| **22 of 23 required sources banked** (2,200 meshes, 74.1 GB) | `python3 tools/verify_sources.py` |
| 23 sources split into 6 distinct anti-bot tiers | `LESSONS.md` cross-cutting section |
| Cheapest tier needs no auth at all | Fab: open JSON API → Epic CDN |
| Fab throughput, one unauthenticated process | **402 files / 11.7 GB**, resumed across restarts modelling ~24–29 GB/h |
| **Search depth was the real Fab bottleneck, not bandwidth** | `?cursor=` paging is trivial; 1 page gave `sword` **5** free listings, 12 pages gave **39** (~8×). Walking cursors is cheaper than adding machines |
| **Sketchfab is a reconstruction lane, not a downloader** | geometry ships encrypted (`file.binz`, entropy 8.000); recovered from WebGL `bufferData` at **250–300 models/h/machine**, 76 % passing a `faceCount` gate. Its throughput ceiling is CPU + per-model Chrome launch, so scale it by **process count with disjoint `q=` shards**, never by tabs |
| One archive can hold thousands of triangles | 500k-tri STL, 4.88M-tri GLB, 98.8k-tri OBJ |
| Verification must look *inside* archives | depth-3 limit under-counted 2+ sources; real depth is 5 |
| Captcha-free sources dominate volume | 5 of 23 required zero interaction |

**Two things that killed throughput were self-inflicted, not the sites':** (1)
counting only loose files instead of archive members, and (2) dropping workers on
shell teardown because `nohup` does not survive a process-group kill. Both are
now fixed at the tool level (`verify_sources.py`, `fab_supervise.sh` + tmux), and
both are recorded in `LESSONS.md` — in production these are the failures that
make a night's run silently yield half.

The pilot's job was to answer "is each source extractable, and how?" — that is now
answered per source in `LESSONS.md`. Scaling is a different problem: throughput,
proxies, rate limits, dedupe, and cost.

---

## 2. The core insight: three independent lanes, not one pipeline

The 23 sources do **not** share a retrieval mechanism. Forcing them into one
worker type is what makes naive designs slow. Split by cost profile — four
lanes, not three:

### Lane A — "pure HTTP" (no browser, no auth)
Fab, BlenderKit, itch.io, cadnav, archive3d, p3dm, GameBanana, Free3D, plus the
open parts of SketchUp/GrabCAD.

- Cost per asset: **1–3 HTTP requests** (search page → file listing → CDN GET).
- Concurrency: 32–64 per IP is safe; these are CDNs, not session-bound apps.
- **This lane is ~90 % of achievable volume and ~10 % of the engineering effort.**
  Fab alone at 29 GB/h/process means 10 processes ≈ 290 GB/h.
- No proxies needed initially — it is public, unauthenticated, and polite. Add
  proxies only if a specific host starts 429-ing.

### Lane B — "session-bound" (browser or cookie jar, maybe email)
CGTrader, RenderHub, DAZ, TurboSquid, GrabCAD, BlendSwap, DeviantArt,
Renderosity, Poly Haven-style accounts.

- Cost per asset: **1 browser context + 5–20 requests**, plus a login amortized
  over *hundreds* of assets.
- The unit of work is a **session**, not a request. Log in once, keep the cookie
  jar, then run many asset fetches through it.
- Email codes expire in ~5 min, so the login step must be a *queue with a
  deadline*, not a step inside a download job. One "auth worker" per site keeps a
  warm jar; download workers lease it.
- reCAPTCHA **v3 passes silently in-browser**, so this lane must drive a real
  form, not a hand-rolled POST. One headful-capable Chrome per concurrent
  session.

### Lane C — "adversarial" (captcha tokens, Cloudflare, JS-obfuscated hosts)
CGTrader (MTCaptcha), hot4share/syncs (image captcha + 60 s countdown),
Renderotica + desirefx (Cloudflare).

- Cost per asset: **cents + tens of seconds**. hot4share alone is 3 captcha gates
  and a mandatory 60 s wait → ≤60 assets/hour/worker, hard ceiling by wall clock.
- Only worth running where the payload is large (an STL with 500k triangles) or
  the catalogue is unique.
- Cloudflare needs a persistent browser profile or residential proxy; captchas
  need a paid solver (~$0.003 per MTCaptcha).

### Lane D — "reconstruction" (Sketchfab only, and it is 24× the volume)

Genuinely its own lane: the bytes on the CDN are **encrypted**, so there is
nothing to download — geometry is recovered by intercepting WebGL
`bufferData` in a live Chrome and rebuilding the draws. It is not adversarial
(no captcha, no Cloudflare, no account) but it is **CPU- and launch-bound**:

- **~250–300 models/hour/machine**, 76 % passing a `faceCount` gate. The cost
  driver is one Chrome launch per model, not bandwidth.
- Scale by **process count with disjoint `q=` search shards** (the integer cursor
  clamps past ~1.5 M rows). Never parallelise with tabs in one Chrome — each
  harvest spawns and kills its own browser.
- Needs a **real Chrome**, not a webview, and must drive the **embed** URL
  (`/models/<uid>/embed`) — on `/3d-models/...` the viewer is inside an iframe
  the top-frame hook cannot see.
- Budget it as a **CPU fleet**, not a bandwidth fleet: 1.49 M downloadable-free
  models ÷ 275/h ≈ **5,400 machine-hours** at $0 marginal egress.

**Consequence:** plan volume by lane. Lane A is where the bandwidth-oriented
petabytes are; Lane D is where the *asset count* is, at a fixed machine-hour
cost rather than a dollar-per-byte cost.

---

## 3. Reference topology (AWS)

```
                        ┌──────────────────────────┐
                        │  Orchestrator (ECS/Fargate│
                        │  or 1 small EC2)          │
                        │  - per-source queue       │
                        │  - dedupe registry        │
                        │  - lane assignment        │
                        └───────────┬──────────────┘
                                    │ SQS: one queue per lane
        ┌───────────────────────────┼───────────────────────────┐
        ▼                           ▼                           ▼
┌───────────────┐          ┌────────────────┐          ┌──────────────────┐
│ Lane A fleet  │          │ Lane B fleet   │          │ Lane C fleet     │
│ c7g.xlarge    │          │ m7g.xlarge     │          │ m7g.large        │
│ 32–64 conc.   │          │ 2–4 Chrome     │          │ 1–2 Chrome       │
│ spot, 4–8 nodes│         │ spot, 2–4 nodes│          │ on-demand, 2–4   │
└───────┬───────┘          └───────┬────────┘          └────────┬─────────┘
        │                          │                            │
        └────────────► S3 multipart upload ───────────────────────┘
                                    │
                        s3://speridlabs-raw-datasets/vorago/arachne/<source>/<hash>.<ext>
```

- **SQS per lane**, not per source: a source's backlog must not block another's.
  A single FIFO per source (max ~23) is fine at this scale.
- **Workers are stateless and spot-friendly.** Every job = (source, item id) →
  (bytes, manifest json). Retry is idempotent because destinations are
  content-addressed.
- **S3**: write to `…/arachne/<source>/<sha256[:2]>/<sha256>.<ext>` with
  `MANIFEST.sha256` and size, matching the Vorago convention so the Eidos side
  can consume it unchanged.

### Instance sizing, derived

- Lane A: one `c7g.xlarge` (4 vCPU) runs ~10 of my 29 GB/h processes
  (**ASSUMPTION**: Fab's API allows ~10 concurrent per IP without 429 — verify
  with a 1-hour ramp). → ~200–290 GB/h per node.
- Full-day run, 6 Lane-A nodes: **~30–40 TB/day**. That is a bandwidth and S3
  cost statement, not a compute one.
- Egress is the cost driver, not CPU. At ~$0.09/GB egress, 40 TB ≈ $3.6k/day
  **if** you pull it out of AWS. Fetch *inside* the region and write to S3 — then
  egress is $0 and you only pay S3 PUT + storage.

---

## 4. The cost that actually bites: NAT gateway

This is the trap. A fleet of private-subnet instances pulling tens of TB/day
through a **NAT Gateway** pays ~$0.045/GB *processed* on top of everything else.
At 40 TB that is **~$1.8k/day in NAT alone**.

Fix, pick one:
1. **Public subnets with public IPs** for Lane A (no NAT at all). Cheapest and
   simplest; these are outbound-only crawlers.
2. **S3 Gateway Endpoint** — free, and it removes all S3 traffic from NAT. Do
   this unconditionally; it is a 5-minute change that saves most of the bill.
3. VPC endpoints for anything else (SQS, SNS, ECR) — $7/endpoint/month, trivial.

With a Gateway Endpoint + public IPs, the marginal cost per GB is ~$0.09 for the
fetch and ~$0.023/GB-month for storage. That is it.

---

## 5. Proxies / untraceability

Walt's requirement: don't look like one machine hammering everything.

- **Lane A**: rotate a small pool of residential IPs *per host*, not per request.
  Sticky sessions (10-min) avoid re-doing TLS and look human. 5–20 IPs is enough
  for tens of TB/day.
- **Lane B**: **one sticky IP per account**, always. Account↔IP churn is the #1
  cause of "suspicious login" locks. Pin the jar to the IP.
- **Lane C**: residential is mandatory (datacenter IPs get insta-challenged by
  Cloudflare). Budget ~$3–8/GB on residential — which is why Lane C stays small.
- Never reuse an account across two IPs concurrently.

---

## 6. Dedupe and provenance

- Content-address by **sha256 of the extracted mesh file**, not the archive.
  Farms re-zip the same model constantly; archive hashes are near-useless.
- Keep a lightweight geometry fingerprint alongside: `(vertexCount,
  triangleCount, bbox, sorted-edge-hash sample)` from `LESSONS.md`'s
  reproducibility contract. This catches re-exports that differ only in header.
- Store licence + attribution at ingest (`licenses[].name`, `isCc0`) — Fab
  exposes it, and it is free to capture then and expensive to reconstruct later.

---

## 7. What I would do next, in order

1. **Lane A only, one week.** Fab + BlenderKit + itch.io + the 4 CAD/community
   sources. Target 5–10 TB. Prove the S3 layout and dedupe rate before spending
   on anything else.
2. **Add Lane B with a warm session worker.** CGTrader/RenderHub/DAZ. Measure
   how many assets one email-code login actually unlocks (that ratio decides
   fleet size).
3. **Lane D (Sketchfab) as its own CPU fleet**, not part of the byte pipeline.
   It is the largest single catalogue (1.49 M downloadable-free) and now
   measured at **250–300 models/h/machine, 76 % passing a `faceCount` gate**
   (`LESSONS.md` §5 fix 2). Size it in machine-hours — 1.49 M ÷ 275/h ≈ 5,400
   machine-hours — and run it with disjoint `q=` shards, one Chrome per model.
4. **Lane C last, on-demand only**, for payloads worth the marginal cost.
5. Instrument **429/403 rate per host** from day one; that is the real signal for
   when a proxy is needed.

### Things to measure before committing budget
- **ASSUMPTION**: Fab tolerates 10 concurrent per IP. Verify with a ramp; if it
  429s at 5, halve the throughput estimate.
- **MEASURED, replaces the old guess**: Fab's binding constraint was **listing
  depth, not concurrency**. Cursor paging lifted free listings per term ~8×
  (`sword`: 5 → 39). Before adding machines, exhaust cursors — measure
  `free_listings(term, pages=1)` vs `pages=12` on 10 terms and use the ratio to
  size the term list. Term list must then be **large and diverse** (the current
  run uses ~190 seeds) because dedupe across terms is heavy.
- **ASSUMPTION**: Lane B login unlocks ≥100 assets. If it's 4 (RenderHub's daily
  quota), the economics change completely and Lane B needs many accounts.
- **Measured**: 60 s countdown caps Lane C at ≤60 assets/h/worker regardless of
  bandwidth — schedule it as a background trickle, never as a main lane.
- **Measured**: syncs.online (desirefx/stl-anime host) is **90–100 KB/s, one
  connection, and returns HTTP 200 containing the string `Error: Too many
  concurrent download requests.`** Any downloader must inspect the first bytes of
  every chunk. This class of host is the slowest lane in the set: ~1.5 h per
  546 MB archive.
- **Operational, not theoretical**: workers must be launched under **tmux**, not
  `nohup` (process-group kill drops them), and every crawler must be
  manifest-resumable. Budget for a supervisor per lane; without it a night's run
  silently half-finishes.
