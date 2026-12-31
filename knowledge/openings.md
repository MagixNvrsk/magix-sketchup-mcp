<!-- kb-meta
{
  "id": "openings",
  "title": "Windows, doors and installation seams",
  "triggers": ["window", "door", "opening", "glazing", "window sill", "installation seam", "окна", "двери", "проём", "остекление", "отлив", "монтажный шов"],
  "applies_to": ["normative"],
  "checked": true,
  "rules": {
    "opening_fit_tolerance_mm": 10.0
  },
  "sources": [
    {"ref": "internal: opening fit validation tolerance", "checked": true},
    {"ref": "ГОСТ 23166 «Блоки оконные. Общие технические условия» — актуальная редакция требует проверки", "checked": false},
    {"ref": "ГОСТ 30971 «Швы монтажные узлов примыкания оконных блоков к стеновым проёмам» — актуальная редакция требует проверки", "checked": false}
  ]
}
-->
# Windows, doors and installation seams

## Load this topic when

Normative window/door openings, glazing units, sills, quarters or installation seams are designed or validated. Demo glazing walls do not need this topic unless openings are explicitly requested.

## Checkable rules (checked)

- **Seat fit.** Every window opening shall contain a seat whose clear dimensions fit the window block/quarter with tolerance **±10 mm** (`opening_fit_tolerance_mm`) — verify both width and height and report the measured numbers.
- **Sill below frame.** The exterior sill/apron (отлив) must be below the frame bottom and slope outward; a missing sill fails the `normative` opening check.
- **Installation seam.** The gap between frame and wall must have a documented installation seam (PSUL, vapour-permeable/waterproof tapes per GOST 30971) in the model/spec; do not silently assume it.

## Reference guidance (unverified)

- Double/triple glazing, multifunctional glass, argon and required `Uw` are selected by thermal calculation and client specification; verify GOST 23166 and project requirements before adding numeric thresholds.
- Quarter depth, mounting clearances, foam/tape layers and door thresholds depend on the system/ manufacturer's instructions.
- For the `demo` profile, glazed bays of the winter pavilion are accepted as non-normative glazing and are skipped by the opening check.

## Validator hooks

`geometry_check.py --profile winter-pavilion --phases openings` runs only for a normative opening set; with the `demo` profile it reports `SKIP (demo profile)`.
