# Benchmark-сцена SketchUp — 2026-12-31

Сцена построена через одно постоянное MCP-соединение в модели `C:\Users\Админ\Documents\MultiTool\HomeChats\Chat-11\sketchup-test-scene.skp` (не сохранялась), объекты с префиксом `BENCH_`.

- Вызовов: **44**, суммарное время: **6.365 с**
- Сущностей в модели: 43 → 61
- Ошибок: 0

## Время по фазам

| Фаза | Время, с | Вызовов |
|---|---:|---:|
| Примитивы: плита, стена, колонна + массив, стол, цилиндр/конус/сфера | 0.909 | 8 |
| Batch: 3 объекта + $ref-перемещение | 0.090 | 1 |
| Выделение, transform_entities, copy_entities | 0.547 | 5 |
| chamfer_edges и fillet_edges (по 12 рёбер) | 1.449 | 4 |
| Материалы, текстуры, позиционирование текстуры | 1.070 | 10 |
| rendering_options и стили | 0.550 | 5 |
| measure_distance / measure_area / measure_angle | 0.330 | 3 |
| explode + delete_entities с ignore_missing | 0.462 | 4 |
| purge_materials | 0.088 | 1 |

## Проверки функций

- batch с `$ref`: ok=True, шагов=4
- copy_entities (3 колонны + 2 копии): выполнено
- chamfer_edges: id=685530, рёбер=12, 0.335 с, stats={'attempted': 12, 'skipped_no_match': 0, 'subtract_failed': 0, 'succeeded': 12, 'skipped_seam': 0, 'skipped_concave': 0, 'skipped_curved': 0}
- fillet_edges: id=745745, рёбер=12, 0.899 с, stats={'attempted': 12, 'skipped_no_match': 0, 'subtract_failed': 0, 'succeeded': 12, 'skipped_seam': 0, 'skipped_concave': 0, 'skipped_curved': 0, 'softened_edges': 156}
- texture: material=BENCH_TEX, positioned=True, width_mm=120.0
- measure: distance=3200.0, area=57600.000000000044, angle=90.0
- explode: 18 новых id; delete_entities ignore_missing: {'ok': True, 'deleted': 1, 'missing': [999999999]}
- rendering_options до: {'options': {'RenderMode': 2, 'Texture': True}}
- стиль: {'styles': [{'index': 0, 'name': '[Simple Style]', 'description': '[Default face colors. Blue sky and gray background color.]', 'selected': True}], 'selected': '[Simple Style]'}
- камера/скриншот: {'groups': 18, 'image_ok': True} (C:/skwork/bench-scene.png)

## Ошибки

- нет

Полный список вызовов — в JSON-выводе скрипта.
