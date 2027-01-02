# Knowledge Index (lazy-load map)

**Do not read every file in this folder.** Read `AGENTS.md` first, then open only the topic(s) triggered by the task (usually one or two). Ordinary geometry, selection, material and camera tasks need no reference topic at all.

`python scripts/kb.py topics` lists topics; `python scripts/kb.py get <topic>` prints one; `python scripts/kb.py rules <topic>` prints its machine-checkable geometry thresholds; `python scripts/kb.py check` validates the index and metadata.

| Task triggers (EN / RU) | Topic | Load when |
|---|---|---|
| solid, boolean, CSG, monolith, overlap, mortar, joint, arch, voussoir, loft, profiles, superellipse, twist / сплошной, монолит, пересечение, булева, шов, раствор, арка, клин, лофт, закрутка, суперэллипс, переход | [solid_modeling.md](solid_modeling.md) | Building complex assemblies from multiple solids: monolithic volumes, CSG cuts/unions, non-overlapping joints, roofs and brick arches, and closed lofted transitions |
| roof, rafters, ridge, hip rafters, lathing, eave, chimney cutout / кровля, стропила, конёк, накосные, обрешётка, свес, дымоход, вырез | [roof.md](roof.md) | Building or changing any roof structure, inspecting roof bearing, ridge, hips or penetrations |
| walls, masonry, brick, lintel, bond beam, wall plate, window quarter / стены, кладка, кирпич, перемычка, армопояс, мауэрлат, четверть | [walls.md](walls.md) | Building walls, masonry, wall top/wall plate, wall openings or checking wall geometry |
| window, door, opening, glazing, window sill, installation seam / окна, двери, проём, остекление, отлив, монтажный шов | [openings.md](openings.md) | Placing or validating windows, doors, glazing bays, sills or installation seams |
| foundation, soil, frost depth, drainage, apron / фундамент, грунт, промерзание, дренаж, отмостка | [foundation.md](foundation.md) | Designing or checking foundations and ground works (normative profile) |
| site, soil, grading, drainage, apron, landscaping / участок, грунт, планировка, дренаж, отмостка, благоустройство | [site.md](site.md) | Site planning, ground levels, surface water or landscaping tasks |
| floor, slab, joist, lag, insulation, floor pie / пол, перекрытие, лага, балка, утеплитель, пирог пола | [floors.md](floors.md) | Designing or checking floors/ceilings and their layers |
| heating, boiler, radiator, manifold, underfloor heating, flue clearances / отопление, котёл, радиатор, коллектор, тёплый пол, дымоход, отступ | [heating.md](heating.md) | Heating, hydraulics and chimney/flue clearance tasks |
| snow load, wind load, region, climate / снег, ветер, нагрузка, регион, климат | [loads.md](loads.md) | Selecting climate/load inputs; only for normative design profiles |
| texture, material, procedural texture, repeat_mm / текстура, материал, процедурная текстура | [textures.md](textures.md) | Choosing or generating procedural textures and repeat sizes |
| assembly, group, component, furniture, chair, table, stove, cabinet, hierarchy / мебель, стул, стол, печь, шкаф, иерархия, вложенность | [hierarchy.md](hierarchy.md) | Building multi-part assemblies and furniture with one parent object and nested details |
| ruby, api, eval_ruby, version, start_operation, commit_operation, localization / скрипт, версия, локализация | [ruby_api.md](ruby_api.md) | Writing or debugging Ruby for eval_ruby and handling SketchUp API differences between versions |
| scene, build_scene, spec, archetype, archetypes, сцена, архетип | [archetypes.md](archetypes.md) | Writing a declarative build_scene specification and choosing archetypes |
| transaction, start_operation, commit_operation, empty group, marker, container / транзакция, пустая группа, маркер, контейнер | [transactions.md](transactions.md) | Creating containers inside undo transactions; empty groups vanish after commit, marker edges keep them alive |
| version, capabilities, SketchUp 2026, SketchUp 2027, hatching, tag folders / версия, совместимость, штриховка, папки тегов | [versions.md](versions.md) | Multi-version compatibility matrix and capability gating across computers |
| look, screenshot, png_base64, scene_views, viewport / скриншот, ракурс, внешний вид | [look.md](look.md) | Reading look responses, saving PNG output and the one-pass screenshot rule |

## Rules for using topics

- A topic is loaded **on demand**, not preloaded wholesale. Do not paste topic contents into unrelated tasks.
- Every numeric threshold used for acceptance must be marked `checked: true` in its topic metadata (or come from `kb.py rules`). Values marked unchecked are notes only and must not be used as pass/fail thresholds.
- The `checked` flag describes the metadata/rules block, not every statement in the prose. Normative references that still need verification are kept in prose marked **unverified**.
- For construction/validation tasks report which topics were consulted: e.g. `KB: roof, walls`.
- `docs/knowledge-base.md` remains the technical lookup for MCP/architecture/tool details; it is **not** a mandatory per-task read.
