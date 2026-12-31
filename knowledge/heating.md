<!-- kb-meta
{
  "id": "heating",
  "title": "Heating, hydraulics and flue clearances",
  "triggers": ["heating", "boiler", "radiator", "manifold", "underfloor heating", "flue", "отопление", "котёл", "радиатор", "коллектор", "тёплый пол", "дымоход", "отступ"],
  "applies_to": ["normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "СП 60.13330 «Отопление, вентиляция и кондиционирование» — актуальная редакция требует проверки", "checked": false},
    {"ref": "СП 7.13130 «Отопление, вентиляция и кондиционирование. Противопожарные требования» — verify current edition", "checked": false},
    {"ref": "Equipment installation manuals — manufacturer-specific clearances", "checked": false}
  ]
}
-->
# Heating, hydraulics and flue clearances

## Load this topic when

Boiler room layout, radiators, manifolds, underfloor heating loops, pipe slopes or chimney/flue clearances from combustibles are designed. Draft topic; no verified thresholds.

## Checklist notes (unverified)

- Record heat source (boiler/heat pump), fuel, flue type and rated output.
- Radiator/manifold placement, underfloor loop spacing and supply/return temperatures come from the thermal/hydraulic calculation; do not hard-code values without that calculation.
- Pipe slopes, air vents and drain points must be documented.
- Flue/chimney: channel section, height above roof, roof penetration with flashing, and minimum clearance to combustible structures are statutory/fire-safety requirements; verify SP 7.13130 and manufacturer instructions before putting numbers into rules.
- For the winter pavilion demo, the brick stove and stainless flue are illustrative; `demo` profile checks only roof penetration geometry, not heating norms.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases heating` reports `SKIP (draft topic / demo profile)`.
