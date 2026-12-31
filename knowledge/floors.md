<!-- kb-meta
{
  "id": "floors",
  "title": "Floors, ceilings and joists",
  "triggers": ["floor", "slab", "joist", "lag", "insulation", "floor pie", "пол", "перекрытие", "лага", "балка", "утеплитель", "пирог пола"],
  "applies_to": ["normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "СП 64.13330 «Деревянные конструкции» — актуальная редакция требует проверки", "checked": false},
    {"ref": "СП 29.13330 «Полы» — актуальная редакция требует проверки", "checked": false}
  ]
}
-->
# Floors, ceilings and joists

## Load this topic when

Floors on joists or slabs, floor pies, insulation and joist spacing are designed. Draft topic; no verified machine rules.

## Checklist notes (unverified)

- Record the structural scheme: floor on ground / floor on joists / slab, spans, joist section and spacing.
- Record insulation, vapour barrier, waterproofing, screed and finish layers and their order.
- Check that floor level datum matches walls and thresholds; verify stair/step heights separately.
- Joist spans, sections and step spacing must be justified by structural calculation and the current SP 64.13330 / SP 29.13330 — do not hard-code unverified values in the validator.
- For the winter pavilion demo, floor boards on a stone plinth are illustrative; normative floor checks are skipped.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases floors` reports `SKIP (draft topic / demo profile)`.
