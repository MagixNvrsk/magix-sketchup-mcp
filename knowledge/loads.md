<!-- kb-meta
{
  "id": "loads",
  "title": "Climatic loads by region",
  "triggers": ["snow load", "wind load", "region", "climate", "снег", "ветер", "нагрузка", "регион", "климат"],
  "applies_to": ["normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "СП 20.13330 «Нагрузки и воздействия» — актуальная редакция, карты и приложения требуют проверки", "checked": false},
    {"ref": "Candidate: Novorossiysk wind district I, snow district II — unverified, do not use as checked value", "checked": false}
  ]
}
-->
# Climatic loads by region

## Load this topic when

Normative snow/wind loads or climate inputs are needed for structural checks. Draft topic; all values are unverified candidates and **must not be used as pass/fail thresholds** until confirmed against the current SP 20.13330 edition and official maps.

## Notes (unverified)

- Snow district and wind district are determined from the current SP 20.13330 maps and appendices, taking into account elevation, exposure and terrain type.
- Candidate for Novorossiysk: wind district I, snow district II — **verify**; do not copy into a calculation or validator rule without checking the current official source.
- Record `region`, `source_ref` (document, edition, table/map), `checked_at` and the responsible reviewer whenever a value is confirmed.
- Loads feed structural calculations (rafters, foundations, walls); they are not geometric postconditions themselves.

## Validator hooks

`geometry_check.py` does not use unchecked load values. `loads.md` is intentionally excluded from machine rules until verified.
