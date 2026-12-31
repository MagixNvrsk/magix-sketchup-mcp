<!-- kb-meta
{
  "id": "roof",
  "title": "Roof structure and penetrations",
  "triggers": ["roof", "rafters", "ridge", "hip rafter", "lathing", "eave", "chimney cutout", "кровля", "стропила", "конёк", "накосные", "обрешётка", "свес", "дымоход", "вырез"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "bearing_tolerance_mm": 5.0,
    "ridge_tolerance_mm": 5.0,
    "hip_corner_tolerance_mm": 5.0,
    "cutout_intersections_max": 0
  },
  "sources": [
    {"ref": "internal: roof geometry contract verified by winter-pavilion benchmark (wall plates, rafters, ridge, hips; commit 01470bd)", "checked": true},
    {"ref": "СП 17.13330 «Кровли» — актуальная редакция и таблицы требуют проверки", "checked": false},
    {"ref": "СП 20.13330 «Нагрузки и воздействия» — актуальная редакция и карты требуют проверки", "checked": false}
  ]
}
-->
# Roof structure and penetrations

## Load this topic when

Roofs, rafters, hips, ridges, lathing, eaves, roof bearing and chimney/flue cutouts are created or checked. Load `walls.md` too when wall plates or wall tops are involved.

## Checkable rules (checked)

- **Rafter bearing.** Each common rafter bears at its ends on the wall plate (`wallplate`) or on the top face of the supporting wall. Check the lower edge/end against the support top with tolerance **±5 mm** (`bearing_tolerance_mm`).
- **Hip rafters.** Hip rafters start at the box corners and meet the ridge ends; horizontal corner tolerance **±5 mm** (`hip_corner_tolerance_mm`).
- **Ridge elevation.** Ridge height is a function of eave datum, roof half-span and pitch: `z_ridge = z_eave + half_span * tan(pitch)`. Do not set wall/ridge heights "approximately"; use explicit datums. Tolerance **±5 mm** (`ridge_tolerance_mm`).
- **Roof cutouts.** Openings for chimneys/flues are cut through every intersecting roof layer (finish, lathing, framing as applicable) with boolean `difference` using cutters sized to the pipe outer dimensions. Lathing/finish intersections with the opening prism must be **0** (`cutout_intersections_max`); flashings/aprons surround the opening.
- **Bearing geometry contract.** A bounding box of a rotated rafter does not prove end bearing. The validator must reconstruct the rafter lower edge from world-space edge geometry (via typed MCP tools) or use an explicit typed geometry-probe tool; never use `eval_ruby` in the validator.

## Reference guidance (unverified, not hard thresholds)

- Typical eave overhang is 400–600 mm for this kind of pavilion — confirm against the project brief/climate and the current SP 17.13330 edition before treating it as a rule.
- Slope minimums depend on the covering (shingles, tiles, membranes); check the manufacturer's instructions and SP 17.13330.
- Snow/wind loads: see `loads.md`; those values remain unchecked until verified against SP 20.13330.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases roof` reads `rules` from this file through `kb.py rules roof`.
