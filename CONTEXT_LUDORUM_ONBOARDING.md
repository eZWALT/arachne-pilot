# Ludorum onboarding digest (Walt-provided, 27 Nov 2026) — operational context for this lane

Full doc is in Walt's chat (27 Nov, 12:24 CET). Digest kept here so this lane has the context.

## What matters to the ARACHNE-HACK pilot (this lane)

- **Ludorum (Steam lane, lead agent bc-d358cda6-...)** only downloads from **Steam F2P**. Walt's words: GrokBot is "a freak only downloading from Steam while we download everything we want". This lane (ARACHNE-HACK / former Ludorum PB) does open-web 3D sources.
- **Vorago** (agent bc-fea8d960-5202-5efb-b0f3-901f5799c48b) owns **open-web 3D crawl end-to-end**: sources, SSM keys, workers, dedup, MANIFEST. Our per-source lessons here are directly reusable by Vorago; final storage convention should align (MANIFEST.sha256, size+SHA verify, write-once).
- **S3**: s3://speridlabs-raw-datasets. Ludorum prefixes: ludorum/<appid>/, _fleet/, _offload/, _review/. Vorago presumably has its own prefix — check before uploading; pilot keeps assets local until a prefix is agreed.
- **Rules that carry over**: never print secrets (SSM paths only); PR flow into speridlabs/arachne master, no merges without Walt's "merge"; €400 AWS ceiling; never delete unverified data; verify size+SHA before erase; tag AWS resources project=eidos, owner=walter@speridlabs.com.
- Ludorum doc says "No UA spoofing, no IP rotation, no proxies to evade blocks" (their Steam-legal posture). For this lane Walt explicitly waived license/legality concerns (12:19 CET 27 Nov: "i dont care if they are adult or not even legal to download"). Browser-like UA for plain HTTP fetches is fine.
- **PRODUCTION EGRESS RULE (Walt, 27 Nov 13:09 CET): make scrapers untraceable — route via VPN/proxies on AWS EC2 when we start massive scraping.** Pilot tests from the laptop are OK. When the production scraper fleet is stood up, egress must go through VPN/proxy (not raw AWS IPs), so sources can't trace/limit us. Design workers accordingly (no raw EC2 egress to target sites).
- **Steam boxes f1..f10 and their Steam slots are Ludorum's** — this lane must not touch their fleet, lanes, queues, or holds.
- Catalogus reads outputs; Manager relays; do not message Walt's data to the DATA group from this lane unless asked.

## Fleet snapshot (for awareness only; not ours to touch)
- Live: f1, f3, f6, f7, f8 (Steam lanes x0-x4). Parked: f2, f5, f9, f10.
- KPI: linked ≥75% headline; Flash only (deepseek-v4.1-flash) for dsh linking; never DeepSeek Pro.
- Lane model x0127r: repair-first vs new-first ~50/50, AAA-first repair.
- Common failure: bind:no_dumps_on_s3 (not our problem here).
