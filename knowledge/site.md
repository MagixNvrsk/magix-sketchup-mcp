<!-- kb-meta
{
  "id": "site",
  "title": "Site, grading and landscaping",
  "triggers": ["site", "soil", "grading", "drainage", "apron", "landscaping", "участок", "грунт", "планировка", "дренаж", "отмостка", "благоустройство"],
  "applies_to": ["demo", "normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "Project survey / geotechnical report — required for normative site design", "checked": false},
    {"ref": "СП 22.13330, СП 34.13330 (site/roads) — verify current editions if used", "checked": false}
  ]
}
-->
# Site, grading and landscaping

## Load this topic when

Site layout, ground levels, drainage, aprons, paths, ponds or landscaping are designed. No machine thresholds are verified yet.

## Checklist notes (unverified)

- Record site extents, existing grade, design grade, drainage direction and flood/runoff paths.
- Keep water draining away from foundations and roof runoff directed to a defined outlet.
- Paths, ponds and landscape objects must not intersect buildings or buried utilities.
- For the winter pavilion demo, site objects (snow, paths, trees, lanterns) are illustrative; site norms are not enforced in the `demo` profile.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases site` validates only structural invariants where applicable; no normative site checks.
