<!-- kb-meta
{
  "id": "hierarchy",
  "title": "Object hierarchy for assemblies and furniture",
  "triggers": ["assembly", "group", "component", "furniture", "chair", "table", "stove", "cabinet", "hierarchy", "nested", "мебель", "стул", "стол", "печь", "шкаф", "иерархия", "вложенность"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "hierarchy_max_depth": 3,
    "detail_suffix_allowlist_top_level": 0
  },
  "sources": [
    {"ref": "internal: object hierarchy policy for this repository (one logical object = one parent group/component, details Layer0); validator scripts/geometry_check.py --profile structure", "checked": true}
  ]
}
-->
# Object hierarchy for assemblies and furniture

## Load this topic when

You build or edit a multi-part logical object: a stove, chair, table, cabinet, sofa, armchair, kitchen, machine or similar assembly. Ordinary single solids and deliberately flat architectural sets do not need it.

## Core rules (checked)

- **One logical object — one parent group or component.** A stove, chair, table, cabinet, sofa or armchair is a single parent container with nested detail groups/components, not a flat list of unrelated top-level details.
- **Name and tag live on the parent.** Put the readable object name and its layer/tag on the parent group or component instance. Child details stay on the default layer (`Layer0`), so hiding or recoloring the parent controls the whole object.
- **Repeated objects are components; unique objects are groups.** Use a `ComponentDefinition` plus instances for repeated chairs or cabinets; use a `Group` for one-off objects.
- **Parent is not a replacement for boolean union.** Functional parts stay closed monolithic solids per `knowledge/solid_modeling.md`; do not merge every detail into one solid just to create hierarchy. Do not wrap an isolated single solid in an unnecessary parent group.
- **Respect deliberate flat sets.** `Loft_*`, `Pavilion_*`, `Roof_*`, `Gazebo_*` and similar level-organized sets keep their existing structure.
- **Validator:** `python scripts/geometry_check.py --profile structure` checks top-level detail names and parent/child tags; numeric limits are in the metadata above.
