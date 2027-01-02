# Scene spec v1 (`build_scene`)

`build_scene` compiles a declarative JSON scene into SketchUp geometry. Specs are
validated before any model mutation; errors are `-32602`, not partial builds.

## Root

```json
{
  "spec_version": 1,
  "scene": {"name": "Demo", "units": "mm", "seed": 1},
  "materials": [{"name": "plaster", "color": [230, 225, 215], "alpha": 1.0}],
  "nodes": [
    {"id": "root", "type": "group", "tag": "Demo", "position": [0, 0, 0]}
  ]
}
```

- `spec_version` must be `1`; `units` is `"mm"`; all numbers are finite.
- Exactly one root node (no `parent`); `id` is a unique non-empty string.
- Max depth 8; expanded node budget 5000 (array count counts toward expansion),
  max array count 256.
- `tag` is required on the root and optional on intermediate parents; leaf
  children stay on `Layer0` (tag on parent only).
- Transforms: `position` `[x,y,z]` mm; `rotation` `[rx,ry,rz]` degrees applied
  locally X then Y then Z; pivot is the node origin; `scale` is a positive
  scalar or `[sx,sy,sz]`.

## Node types

- `group` — empty container; children reference it via `parent`.
- Archetypes: `box`, `rect_box`, `cylinder`, `ellipsoid`, `panel`,
  `board_deck`, `stone_blocks`, `glazing`, `tree`, `bush`, `rock`,
  `pot_plant`, `slab`. Parameters are archetype-specific mm values; see
  `knowledge/archetypes.md`.
- `array` — container expanding `params.count` repetitions of
  `params.archetype` along `params.axis` (`x|y|z`, default `x`) with
  `params.spacing` (mm, default 1000); children get deterministic IDs
  `<node>/0`, `<node>/1`, ...

## Materials

`materials` entries create missing materials (`name`, `color` sRGB 0..255,
optional `alpha`). Existing material with the same name is reused only when
its color/alpha match; otherwise validation of the build fails.

## Validation

`python scripts/scene_check.py scene.json` validates schema, IDs, parent
links/cycles, depth, tag policy and expanded node limits without SketchUp.

## v2: node identity and incremental mode (2027-01-02)

- Every compiled group gets local attributes `spec_node_id`, `spec_name`,
  `spec_type`, `build_seq` in the `MCPforSketchUp_Scene` dictionary. The
  reply includes `root_id`, `entity_id`, `node_map` (`node_id -> entity_id`),
  `node_map_total`, `node_map_limit` (5000), `node_map_truncated`,
  `node_map_pages` and `array_expanded` (count per array node; expanded
  elements are not listed individually in `node_map`).
- The root stores `spec_state` JSON; the model dictionary
  `MCPforSketchUp_Scene_Builds` stores a build history entry per root with
  `spec_hash` (sha256 of nodes without `position`/`rotation`/`scale`) and
  node hashes.
- `mode="increment"` (optional `root_id`) compares node ids: new nodes are
  added; changed params/type/parent replace the node subtree
  (`updated_params`); changed transform/material/tag is applied to the
  existing entity (`updated_transform`); nodes removed from the spec are
  erased; matching nodes are untouched (`unchanged`). One Operation.run.
  Use `python scripts/scene_check.py new.json --predict --previous old.json`
  for an offline diff before applying it.
- `mode="append"` and `mode="replace"` keep their earlier behaviour; marker
  defaults to true and the root reports `marker_edge`.
