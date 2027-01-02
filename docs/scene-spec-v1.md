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
