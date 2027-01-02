<!-- kb-meta
{
  "id": "transactions",
  "title": "Undo transactions and marker geometry for containers",
  "triggers": ["transaction", "start_operation", "commit_operation", "empty group", "marker", "container", "транзакция", "пустая группа", "маркер", "контейнер"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "marker_edge_mm": 1.0
  },
  "sources": [
    {"ref": "internal: SketchUp undo transaction behavior reproduced in АУРЕЛИЯ run (3 restarts, empty groups vanished after commit_operation); marker helper tested in test/test_marker.rb and test/test_capabilities.rb", "checked": true}
  ]
}
-->
# Undo transactions and marker geometry for containers

## Load this topic when

You create groups or other containers inside `start_operation`/`commit_operation`
(or a tool that does), or a container appears to disappear after a commit.

## Core rules (checked)

- **Empty groups vanish after commit.** A group created inside a SketchUp undo
  transaction with no geometry is removed when the transaction commits. A
  restart does not preserve it either.
- **Containers get a marker edge.** `Helpers::Marker.add` puts a 1 mm edge at a
  local bbox corner on the dedicated tag `MCPforSketchUp_Marker`. Mutating
  container tools return `marker_edge` (the edge id) so the caller can erase
  it after filling the container.
- **Opt out explicitly.** `marker: false` disables the marker; the default is
  `true` for container-creating tools.
- **Check right after creation.** Call `list_entities` on the new container
  immediately after the tool returns; if it is empty, it vanished or was
  created without a marker.
- **Marker edges do not change solid metrics.** `shell_metrics` and container
  counts ignore marker edges; closed bodies keep their volume after a marker
  is added.

## Typical workarounds

1. Let the typed tool create the container (it adds the marker) and erase
   `marker_edge` after filling it.
2. For an ad-hoc container in `eval_ruby`, create the group and add a temporary
   edge (or other geometry) before committing the transaction.
3. Prefer building inside an already existing non-empty group; do not commit an
   empty group and expect it to survive.

## Related

- `get_guide("transactions")` is registered in the guide index.
- Tool reference: `create_component`, `draw_entity`, `copy_entities`,
  `loft_profiles`, `sweep_profile`, `lathe_profile`, `shell_entities`,
  `mirror_entities`, `build_scene`.
