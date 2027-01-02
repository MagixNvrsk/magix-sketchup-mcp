<!-- kb-meta
{
  "id": "archetypes",
  "title": "Scene compiler archetypes (build_scene)",
  "triggers": ["build_scene", "scene spec", "archetype", "archetypes", "сцена", "архетип", "спецификация сцены"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "scene_max_depth": 8,
    "scene_max_expanded_nodes": 5000,
    "scene_array_count_max": 256
  },
  "sources": [{"ref": "docs/scene-spec-v1.md and scripts/scene_check.py", "checked": true}]
}
-->
# Scene compiler archetypes (`build_scene`)

`build_scene` accepts a declarative scene spec (see `docs/scene-spec-v1.md`).
Archetypes are universal geometry building blocks, not domain recipes:

| Archetype | Main params (mm) | Geometry |
|---|---|---|
| `box`, `rect_box` | `width_mm`, `depth_mm`, `height_mm` (or `dimensions:[w,d,h]`) | closed box from local origin |
| `cylinder` | `radius_mm`, `height_mm`, `segments` (default 24) | closed extruded regular n-gon |
| `ellipsoid` | `radius_x_mm`/`radius_mm`, `radius_y_mm`, `radius_z_mm`, `segments` | triangulated closed ellipsoid |
| `panel` | `width_mm`, `height_mm`, `thickness_mm` | thin closed box |
| `board_deck` | `width_mm`, `depth_mm`, `board_width_mm`, `gap_mm`, `thickness_mm` | parallel disjoint boards |
| `stone_blocks` | `rows`, `cols`, `block_w_mm`, `block_d_mm`, `block_h_mm`, `gap_mm` | disjoint block grid |
| `glazing` | `width_mm`, `height_mm`, `thickness_mm` | thin closed panel (transparent material via spec) |
| `tree`, `bush` | `height_mm`, `radius_mm`, `seed` | trunk + deterministic foliage/ellipsoid |
| `rock`, `pot_plant`, `slab` | `size_mm` / `radius_mm`, `height_mm`, `thickness_mm` | simple closed primitive |

Domain objects (kitchen, sofa) are not archetypes: keep them as `examples/`
recipes. Errors in unknown archetype names or params are fatal `-32602`
before any model mutation. The compiler reuses the same Ruby helpers and
`Operation.run` semantics as typed tools.

## v2 node identity and increment

Every compiled group has local attributes `spec_node_id`, `spec_name`,
`spec_type`, `build_seq`; the reply carries `node_map` (`node_id -> entity_id`,
limit 5000, with `node_map_total`/`node_map_truncated`/`node_map_pages`) and
`array_expanded` counts. `mode="increment"` compares node ids and reports
`added`, `updated_transform`, `updated_params`, `removed`, `unchanged`
(changed params replace the node subtree; changed transform/material/tag is
applied in place). Predict offline with
`python scripts/scene_check.py new.json --predict --previous old.json`.
Edited scenes should use increment by spec rather than a full phase rebuild
(R10h).
