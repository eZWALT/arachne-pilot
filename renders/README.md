# Renders — visual verification of the ARACHNE-HACK pilot

All images are real renders of the banked files (z-buffered rasterizer, no
vendor thumbnails). Verdicts come from `tools/validate_all.py`: faces per
connected island after welding (`real ≥ 20 · fragmented ≥ 3 · shredded < 3`).

| file | what it shows |
|---|---|
| `gallery.png` | **5 meshes per source, worst-first** — the audit sheet |
| `contact_sheet.png` | one mesh per source, verdict-labelled |
| `sketchfab_repair.png` | Sketchfab raw WebGL capture vs welded+repaired |
| `sketchfab_ab.png` | our render vs the site's own thumbnail |
| `bridge_raw_vs_truth.png` | the failure that started this: cube vs real bridge |
| `validation.json` | full per-file sweep results (482 files, 25 sources) |

## Sweep result (2026-11-30)

    real 405 · fragmented 7 · missing-companion 4 · nonstandalone 63
    unreadable 1 · shredded 1 · oversize 1          — 84% fully real
    80.4M faces of verified geometry

`missing-companion` = Fab .gltf whose .bin wasn't downloaded (driver fixed).
`nonstandalone` = .duf/.mdl/.pmx needing DAZ/Source toolchains (not errors).
`oversize` = Summer_Garden.blend → 20 GB decoded (capped).

## Regenerate

    tools/validate_all.py --root assets --out renders/validation.json
    tools/gallery.py --val renders/validation.json --out renders/gallery.png
    tools/is_real.py   --root assets          # .obj-only quick audit
    tools/clean_obj.py  in.obj out.obj         # weld → dedupe → drop debris
