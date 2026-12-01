# ARACHNE-HACK pilot scrape — 23 sources

Walt mandate (Nov 27, 2026): pilot where we keep going until we have extracted assets
from ALL 23 sources in the ARACHNE-HACK Chrome tab group. License/adult constraints waived.
Lessons go to LESSONS.md so a later full-scale run can pull everything extractable to
`s3://speridlabs-raw-datasets` (or vorago).

Rules:
- Public pages only; no account login by us (Walt's accounts may exist but pilot avoids needing them).
- Sketchfab: browser-asset hack, NO API key.
- Save each source's proof asset under `assets/<source>/` with the response chain (html/json + binary).
- Every claim verified: file exists, size > 1 KB (text) / valid magic bytes (binaries), real 3D data.
- Never print secrets. Nothing is pushed to S3 in the pilot unless a quick AWS login is available; local proofs are enough for the pilot.

Verification helpers in `bin/`:
- `verify.sh <file>` — magic-byte sniff + size check.

Progress + lessons: LESSONS.md (one row per source).
