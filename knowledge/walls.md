<!-- kb-meta
{
  "id": "walls",
  "title": "Walls, masonry and wall tops",
  "triggers": ["walls", "masonry", "brick", "lintel", "bond beam", "wall plate", "window quarter", "стены", "кладка", "кирпич", "перемычка", "армопояс", "мауэрлат", "четверть"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "wall_top_tolerance_mm": 5.0,
    "verticality_tolerance_mm": 5.0
  },
  "sources": [
    {"ref": "internal: wall top datum and verticality geometry contract (pavilion/gazebo validation)", "checked": true},
    {"ref": "ГОСТ 530 «Кирпич и камень керамические» — актуальная редакция требует проверки", "checked": false},
    {"ref": "СП 15.13330 «Каменные и армокаменные конструкции» — актуальная редакция требует проверки", "checked": false}
  ]
}
-->
# Walls, masonry and wall tops

## Load this topic when

Walls, masonry, brickwork, lintels, bond beams, wall plates (mauerlat), window quarters or wall-top checks are required. For openings also load `openings.md`.

## Checkable rules (checked)

- **Wall top datum.** The top of each wall/wall-plate must match the planned datum with tolerance **±5 mm** (`wall_top_tolerance_mm`); check the top face/edge heights, not the object's center.
- **Verticality.** The horizontal drift between the bottom and top reference edges of a wall/column must not exceed **±5 mm** (`verticality_tolerance_mm`). A level top alone does not prove plumbness; use edge/face geometry when available and report the method.
- **Wall plates.** Mauerlat/wall plate sits on the wall/ring beam and is the bearing surface for rafters; do not leave a gap between wall top and plate.
- **Openings in masonry.** Normative walls require quarters, lintels and window seats — see `openings.md`; a demo glazed pavilion without quarters is not failed by `openings` in the `demo` profile.

## Reference guidance (unverified)

- Typical clay brick module: 250 × 120 × 65 mm with 10 mm mortar joint; verify the applicable GOST 530 edition and project specification.
- Masonry bond, minimum reinforcement, lintel bearing and bond-beam requirements depend on the project and SP 15.13330; do not put unverified numbers into machine rules.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases walls` reads `rules` from this topic.
