# arachne-hack-pilot

3D asset harvesting pilot for the ARACHNE-HACK source list.
Local assets live under `assets/` (not committed), knowledge docs at the root.

## Layout (for other agents)

| path | contents |
|---|---|
| `lib/` | **core, tested** — decoders, validation, rendering. Import these, nothing else. |
| `harvest/` | executable entry points: per-source pullers, contact-sheet builders |
| `attic/` | one-off probes and superseded experiments (kept for provenance, do **not** import) |
| `tests/` | `pytest tests/` — includes the ink-contract tests that catch blank renders |
| `assets/` | downloaded pilot data, per-source dirs (`05-sketchfab`, …) |

### lib/

| module | does | notes |
|---|---|---|
| `coherence` | OBJ reader, vertex weld, connected components | `read_obj(path)` |
| `render_sources` | universal `(V,F)` loader: trimesh → gltf-transform (meshopt/Draco) | range-guards decoded bbox |
| `mdl_obj` | Valve Source `.mdl`+`.vtx`+`.vvd` → triangles | pure stdlib `struct` |
| `dsf_obj` | DAZ `.dsf` geometry → triangles | plain JSON, `nv = len(entry)-2` |
| `viewport` | contact-sheet rendering via matplotlib mplot3d | the *only* renderer |
| `validate_all` | per-file verdicts (`real`/`fragmented`/`shredded`/…) | decodes via Blender/assimp when needed |
| `is_real`, `clean_obj` | mesh hygiene | scipy fast path |

## Run

```bash
python -m pytest tests/                      # ~4 s, all must pass
python harvest/gallery_all.py --per-source 3 # rebuild renders/sources_all.png
python lib/validate_all.py --root assets      # refresh verdicts
```

## Environment

`requirements.lock` pins the interpreter deps. External tools used by
`lib/validate_all.py` when present: Blender (`/Applications/Blender.app`),
`assimp` CLI, `npx @gltf-transform/cli` (meshopt/Draco decode fallback).

## Contracts

- `render()` output **must** have ink > 1% on a visible triangle — enforced
  by `tests/test_lib.py::TestRender::test_triangle_has_ink`. If a sheet ever
  looks blank, that test is the tripwire.
- `load()` self-heals meshopt/EXPONENTIAL GLBs: garbage magnitudes trigger a
  gltf-transform re-decode (Tripo retriever case).
