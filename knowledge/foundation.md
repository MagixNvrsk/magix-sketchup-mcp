<!-- kb-meta
{
  "id": "foundation",
  "title": "Foundations and ground bearing",
  "triggers": ["foundation", "soil", "frost depth", "drainage", "apron", "фундамент", "грунт", "промерзание", "дренаж", "отмостка"],
  "applies_to": ["normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "СП 22.13330 «Основания зданий и сооружений» — актуальная редакция требует проверки", "checked": false},
    {"ref": "СП 25.13330 «Основания и фундаменты на вечномерзлых грунтах» — not applicable to Krasnodar, verify if needed", "checked": false},
    {"ref": "Regional frost-depth map / official climate data (Krasnodar Krai ~0.8 m — candidate, not verified)", "checked": false}
  ]
}
-->
# Foundations and ground bearing

## Load this topic when

Normative foundations, frost-depth checks, soil bearing, drainage or aprons around a building are designed or validated. This topic is **draft/unchecked** — no machine-readable thresholds yet.

## Checklist notes (verify before use)

- **Frost depth.** Strip foundations or pile tips must be below the design frost depth, OR use an insulated slab (UShP/insulated MZLF) with a documented thermal justification. Krasnodar Krai frost depth is a *candidate* value (~0.8 m) and must be checked against the current official regional map and project surveys — `checked: false`.
- **Base preparation.** Record the soil type, groundwater level, bearing layer, compacted sand/gravel cushion thickness and drainage solution.
- **Reinforcement.** Strip/monolithic slab reinforcement, cover and anchorage must come from a project calculation; do not invent diameters/spacing as machine rules.
- **Drainage and apron.** Provide perimeter drainage where required and a sloped waterproof apron; slope and width follow the project and current norms (verify SP 22.13330).
- **Demo profile.** The winter pavilion stands on a 450 mm stone plinth and is a demonstration model, not a frost-depth-compliant foundation. Normative foundation checks do not pass/fail it; run them only with `--profile normative`.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases foundation` skips this topic in the `demo` profile and reports `SKIP`; a normative project needs verified data first.
