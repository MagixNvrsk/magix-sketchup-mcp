# AGENTS.md

Instructions for AI agents in `magix-sketchup-mcp` (repository `MagixNvrsk/magix-sketchup-mcp`). This file is the small always-loaded core (<= 80 lines).

## Start here — lazy knowledge loading

- Read this core before any task. Do not read all reference files by default.
- `docs/knowledge-base.md` is a technical lookup (MCP/architecture/tool details); open relevant sections only when needed, not before every task.
- For a constructive or domain task open [`knowledge/INDEX.md`](knowledge/INDEX.md), pick only the triggered topic(s) (usually 1–2) and load them with `python scripts/kb.py get <topic>`.
- Constructive blocks: roof / walls / openings / foundation / site / floors / heating / loads / textures / hierarchy / ruby_api / archetypes / solid_modeling / transactions / versions / look — see [`knowledge/INDEX.md`](knowledge/INDEX.md). Ordinary geometry, selection, color, transforms, export or camera tasks need **no** reference topic.
- Report consulted topics in the result: e.g. `KB: roof, walls`.
- Numeric acceptance thresholds come only from topics with `checked: true` (`python scripts/kb.py rules <topic>`). Topics/values marked unchecked are notes, never pass/fail rules.

## Core invariants (always)

- **Solid modeling:** monolithic closed solids by functional role by default; individual bricks only when explicitly requested. No overlapping solid volumes — union for monoliths, difference for cutouts/notches, intersection for trimming; joints are disjoint fillers/gaps. Load `knowledge/solid_modeling.md` for multi-solid assemblies.
- **Hierarchy:** one logical object (stove, chair, table, cabinet, sofa) is one parent group/component with nested details; name/tag on parent, children on Layer0; repeated objects are components, unique ones groups. Call `get_guide("hierarchy")` before assemblies/furniture.
- **Declarative scenes:** `build_scene` accepts scene-spec-v1 (validate offline with `scripts/scene_check.py`; see `docs/scene-spec-v1.md` and `knowledge/archetypes.md`); v2 writes node attributes and `node_map`, edits use `mode="increment"` by `node_id` after `scene_check.py --predict --previous old.json`. Archetypes stay universal, domain recipes live in `examples/`. After a scene build run one `look(mode="scene_views")` and `geometry_check --profile scene`; save cameras explicitly with `create_scene`/`update_scene`.
- **Containers and versions:** empty groups vanish on transaction commit; typed container tools add an idempotent marker edge (`marker: false` opts out, `marker_edge` returned) — see `knowledge/transactions.md`. Hatching and tag folders require SketchUp 2027+; check `capabilities` from `get_model_info`/`dev_call --doctor` and expect `-32602` with a hint on 2026 — see `knowledge/versions.md`.
- MCP arguments/results are **mm** and **degrees**; coordinates/`bbox_mm` are world coordinates. SketchUp Ruby uses inches.
- Typed MCP tools first; `eval_ruby` only for lifecycle/camera/diagnostics and when typed tools cannot express the operation.
- One mutating call = one undo step via `Helpers::Operation.run`; verify `bbox_mm`/result after mutation.
- Never log/print the token. Never save the user's model without consent. Work `.skp`/PNG files live in an ASCII directory.
- Acceptance order: plan/`--dry-run` → smoke → result → **geometry_check PASS**. A FAIL stops acceptance; fix and rerun.
- Source of truth if docs disagree with code/tests: code and tests; update the knowledge files in the same change.

## Construction checklist (verify with validator; load the topic for details)

- **Roof bearing:** rafter ends bear on wall plate / wall top, tolerance ±5 mm. Bounding boxes of rotated rafters are not proof — use world-space edge geometry from typed MCP tools.
- **Hip rafters:** start at box corners, meet ridge ends, ±5 mm.
- **Ridge height:** `z_ridge = z_eave + half_span * tan(pitch)`, ±5 mm; set datums explicitly, never "approximately".
- **Roof penetrations:** cut every intersecting roof layer with boolean difference using pipe-sized cutters; zero lathing/finish intersections with the opening; flashings present.
- **Walls:** wall top matches datum ±5 mm; verticality drift ≤ ±5 mm; wall plate supported by wall/ring beam without gap.
- **Openings (normative):** window seat fits ±10 mm, sill/apron below frame, installation seam documented. Demo glazing bays skip this check in the `demo` profile.
- **Foundation (normative):** below design frost depth or justified insulated slab; demo plinth is not a normative foundation.
- **Flue/chimney:** channel, clearance to combustibles and roof cutout with flashing; verify current standards before using numbers.
- **Profiles:** run `demo` checks on demo models and `normative` checks only when verified data exists; do not fail a demo model for missing normative elements.

## Process (roadmap R10 — model faster)

- **R10a:** keep turns compact; do not mix modeling, explanation and publication in one turn — long mixed turns hit step limits (~49% of the Blender/SketchUp gap was pauses after step limits in that test).
- **R10c:** split modeling and publication — report, README, checklist and commit are a separate step after model acceptance.
- **R10d:** prefer coarser scene granularity where per-group tagging is not needed — merge repeated bricks/mortar/wood into monolithic solids/meshes; individual bricks only when explicitly requested.
- **R10e:** for photo-based models, verify orientation and node composition against the reference photo before starting publication.
- **R10f:** pass materials in `build_scene` node params (not a post-hoc `eval_ruby` repaint loop — painting 1601 trees took 11.52 s).
- **R10g:** build and verify optional scene elements separately; do not rebuild a whole phase because an optional element failed.
- **R10h:** edit compiled scenes with `build_scene(mode="increment")` by spec node_id; run `scene_check.py --predict --previous old.json` first instead of rebuilding a phase.

## Commands

- Bootstrap (Windows): `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1` (`-Check` for diagnostics); client config: `python scripts/client_config.py --client multitool` / `--check --config <path>` (`docs/clients.md`).
- Knowledge check: `python scripts/kb.py check` · topics: `python scripts/kb.py topics`
- Geometry validator: `python scripts/geometry_check.py --profile winter-pavilion --phases roof,walls,openings`; scene attributes: `--profile scene`
- Preflight: `python scripts/preflight.py` (`--tests`, `--live`, `--full`)
- Tests: `pytest tests/ -q`; Ruby: `ruby test/run_all.rb` (Windows: 0 failures/errors, 1 POSIX-modes skip).
- After editing `docs/knowledge-base.md`: `python scripts/knowledge_sync.py --write`; check `--check` (also syncs `knowledge/textures.md`).
- Full MCP live checklist: [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).
