# M7: полный живой чек-лист (98 инструментов)

Дата приёмки: **2026-12-31**

- Среда: SketchUp Pro 2027 (27.0.267), плагин `mcp_for_sketchup` **0.11.0**, MCP-клиент **0.11.0**.
- Модель: рабочая копия `C:/skwork/m7-full-model.skp` (5208 сущностей, 27 слоёв; исходная копия `gazebo-max-before-m7.skp` на диске не изменялась).
- Способ: сквозной живой прогон через MCP-соединение (`C:/skwork/m7_full_check.py`), по одной проверке на каждый MCP-инструмент; временные объекты `M7F_*` расположены вне геометрии модели и убираются после блоков; в конце — `open_model(force=true)` на чистую копию `C:/skwork/m7-open-target.skp` (снова 5208 сущностей).
- Результат: **98/98 PASS**, провалов нет, пропусков нет. Сводка сохранена в `C:/skwork/m7-full-results.json`, полный лог — `C:/skwork/m7-full-run.log`.

Примечания по ходу приёмки:
- Для `add_hatch_pattern` использован реальный файл развёртки `C:/ProgramData/SketchUp/SketchUp 2027/SketchUp/HatchPatterns/Default Hatching/BRICK.skh`; `test/fixtures/atomic_hatch.skh` — намеренная заглушка для юнит-тестов и реальным SketchUp не загружается.
- Прямой wire-вызов `chamfer_edges`/`fillet_edges` принимает `entity_id` (MCP-обёртка `chamfer_edge`/`fillet_edge` преобразует `id` в `entity_id`); для `get_viewport_screenshot` переданы обязательные wire-поля `view_preset` и `style`.
- `follow_me` возвращает `valid: false`, так как исходная профильная грань потребляется операцией; фактический результат проверен по геометрии: число граней группы выросло с 1 до 6, рёбер — с 1 до 12. Это не дефект.
- Новых дефектов продукта в этом прогоне не выявлено; `docs/bugs.md` не пополнялся.

| № | Инструмент | Дата приёмки | Результат | Живая проверка (кратко) |
|---:|---|---|---|---|
| 1 | `add_3d_text` | 2026-12-31 | PASS | {"ok": true, "type": "3d_text", "text": "OK", "height_mm": 20.0, "depth_mm": 2.0, "alignment": "center", "fon… |
| 2 | `add_dimension_linear` | 2026-12-31 | PASS | {"ok": true, "id": 378293, "type": "dimension_linear"} |
| 3 | `add_dimension_radial` | 2026-12-31 | PASS | {"arc_id": 378299, "dim_id": 378317} |
| 4 | `add_hatch_pattern` | 2026-12-31 | PASS | {"ok": true, "name": "M7F_Hatch"} |
| 5 | `add_text` | 2026-12-31 | PASS | {"ok": true, "id": 377185, "type": "text", "text": "M7F", "position": [60000.0, 1800.0, 0.0]} |
| 6 | `batch` | 2026-12-31 | PASS | {"count": 2} |
| 7 | `boolean_operation` | 2026-12-31 | PASS | {"result_id": 378543} |
| 8 | `chamfer_edge` | 2026-12-31 | PASS | {"id": 396348, "edges_chamfered": 12, "stats": {"attempted": 12, "skipped_no_match": 0, "subtract_failed": 0,… |
| 9 | `close_context` | 2026-12-31 | PASS | {"editing": []} |
| 10 | `copy_entities` | 2026-12-31 | PASS | {"created": [377042, 377103]} |
| 11 | `create_component` | 2026-12-31 | PASS | {"id": 376979, "bbox": {"min": [59999.99999999999, 0.0, 0.0], "max": [60099.99999999999, 100.0, 100.0]}} |
| 12 | `create_guide` | 2026-12-31 | PASS | {"line": 377164, "point": 377165} |
| 13 | `create_layer` | 2026-12-31 | PASS | {"name": "M7F_Layer"} |
| 14 | `create_layer_folder` | 2026-12-31 | PASS | {"ok": true, "name": "M7F_Folder", "parent": null} |
| 15 | `create_material` | 2026-12-31 | PASS | {"name": "M7F_Mat", "color": "Color(255, 0, 0, 255)", "rgb": [255, 0, 0], "alpha": 0.8, "texture": null, "met… |
| 16 | `create_mortise_tenon` | 2026-12-31 | PASS | {"mortise": 448106, "tenon": 448316} |
| 17 | `create_scene` | 2026-12-31 | PASS | {"ok": true, "scene": {"index": 0, "name": "M7F_Scene", "description": "full checklist", "selected": true}} |
| 18 | `create_section_plane` | 2026-12-31 | PASS | {"id": 376954} |
| 19 | `delete_attribute` | 2026-12-31 | PASS | {"ok": true, "dictionary": "M7F", "key": "k", "deleted": 1} |
| 20 | `delete_component` | 2026-12-31 | PASS | {"ok": true} |
| 21 | `delete_entities` | 2026-12-31 | PASS | {"ok": true, "deleted": 1, "missing": []} |
| 22 | `delete_layer` | 2026-12-31 | PASS | {"ok": true, "removed": "M7F_DelLayer"} |
| 23 | `draw_entity` | 2026-12-31 | PASS | {"id": 377170, "faces": 1, "edges": 4} |
| 24 | `edit_material` | 2026-12-31 | PASS | {"name": "M7F_Mat", "color": "Color(  0, 255, 0, 255)", "rgb": [0, 255, 0], "alpha": 0.5, "texture": null, "m… |
| 25 | `eval_ruby` | 2026-12-31 | PASS | 5208 |
| 26 | `explode` | 2026-12-31 | PASS | {"ok": true, "id": 448605, "type": "group", "name": "M7F_Explode", "new_entity_ids": [448610, 448611, 448612,… |
| 27 | `export_scene` | 2026-12-31 | PASS | {"format": "skp", "bytes": 3561516} |
| 28 | `fillet_edge` | 2026-12-31 | PASS | {"id": 444151, "edges_filleted": 12} |
| 29 | `find_components` | 2026-12-31 | PASS | {"found": 1} |
| 30 | `follow_me` | 2026-12-31 | PASS | {"group": 448464, "faces_after": 6, "valid": false} |
| 31 | `get_attribute` | 2026-12-31 | PASS | {"dictionary": "M7F", "key": "k", "found": true, "value": [1, "a", true]} |
| 32 | `get_camera` | 2026-12-31 | PASS | {"perspective": true} |
| 33 | `get_component_info` | 2026-12-31 | PASS | {"type": "group", "bbox": {"min": [59999.99999999999, 0.0, 0.0], "max": [60099.99999999999, 100.0, 100.0]}} |
| 34 | `get_face_texture` | 2026-12-31 | PASS | {"id": 377179, "type": "face", "material": "M7F_Tex", "texture": {"filename": "C:/skwork/tex-probe.png", "wid… |
| 35 | `get_hatch_pattern` | 2026-12-31 | PASS | {"material": "M7F_Tex", "pattern": null} |
| 36 | `get_model_info` | 2026-12-31 | PASS | {"entity_count": 5208, "layers": 27} |
| 37 | `get_rendering_options` | 2026-12-31 | PASS | {"keys": 70} |
| 38 | `get_selection` | 2026-12-31 | PASS | {"entities": []} |
| 39 | `get_statistics` | 2026-12-31 | PASS | {"entities": 114373, "faces": 36411, "edges": 72754, "groups": 5208, "components": 0, "definitions": 5209, "m… |
| 40 | `get_version` | 2026-12-31 | PASS | {"ruby_version": "0.11.0", "min_compatible_python": "0.8.0"} |
| 41 | `get_viewport_screenshot` | 2026-12-31 | PASS | {"png_base64": "iVBORw0KGgoAAAANSUhEUgAAAQAAAACFCAIAAAA7GrHuAAAADmVYSWZNTQAqAAAACAAAAAAAAADSU5MAAAAJb0ZGcwAAA… |
| 42 | `import_scene` | 2026-12-31 | PASS | {"path": "C:/skwork/tex-probe.png", "remaining_images": 0} |
| 43 | `intersect_entities` | 2026-12-31 | PASS | {"id": 378916, "name": "Пересечение", "type": "group", "bbox_mm": {"min": [63249.99999999999, 0.0, 0.0], "max… |
| 44 | `isolate` | 2026-12-31 | PASS | {"isolated": true, "shown": true} |
| 45 | `list_attributes` | 2026-12-31 | PASS | {"dictionaries": {"M7F": {"k": [1, "a", true]}}} |
| 46 | `list_components` | 2026-12-31 | PASS | {"components": [{"id": 371229, "name": "Site_Grass__lawn__00001", "type": "group", "layer": "Site_Grass", "de… |
| 47 | `list_entities` | 2026-12-31 | PASS | {"entities": [{"id": 371229, "name": "Site_Grass__lawn__00001", "type": "group", "layer": "Site_Grass", "dept… |
| 48 | `list_hatch_patterns` | 2026-12-31 | PASS | {"patterns": [], "selected": null} |
| 49 | `list_layer_folders` | 2026-12-31 | PASS | {"folders": []} |
| 50 | `list_layers` | 2026-12-31 | PASS | {"layers": [{"name": "Layer0", "visible": true, "color": "Color(255, 255, 255, 255)", "id": 149}, {"name": "S… |
| 51 | `list_materials` | 2026-12-31 | PASS | {"materials": [{"name": "Colin_Watch_2", "color": "Color( 40, 40, 36, 255)", "rgb": [40, 40, 36], "alpha": 1.… |
| 52 | `list_scenes` | 2026-12-31 | PASS | {"scenes": [], "selected": null} |
| 53 | `list_section_planes` | 2026-12-31 | PASS | {"section_planes": [], "active_id": null} |
| 54 | `list_styles` | 2026-12-31 | PASS | {"styles": [{"index": 0, "name": "[Simple Style]", "description": "[Default face colors. Blue sky and gray ba… |
| 55 | `make_unique` | 2026-12-31 | PASS | {"id": 448572} |
| 56 | `measure_angle` | 2026-12-31 | PASS | 90.0 |
| 57 | `measure_area` | 2026-12-31 | PASS | 10000.000000000031 |
| 58 | `measure_distance` | 2026-12-31 | PASS | 500.0 |
| 59 | `model_settings` | 2026-12-31 | PASS | {"precision_before": 4, "units": "feet"} |
| 60 | `offset_edges` | 2026-12-31 | PASS | {"ok": true, "edge_ids": [378404, 378405, 378406, 378407]} |
| 61 | `open_context` | 2026-12-31 | PASS | {"opened": true, "closed": true} |
| 62 | `open_model` | 2026-12-31 | PASS | {"path": "C:\\skwork\\m7-open-target.skp", "entity_count": 5208} |
| 63 | `outer_shell` | 2026-12-31 | PASS | {"id": 379341, "name": "Внешняя оболочка", "type": "group", "bbox_mm": {"min": [63399.99999999999, 0.0, 0.0],… |
| 64 | `position_texture` | 2026-12-31 | PASS | {"id": 377179, "type": "face", "material": "M7F_Tex", "texture": {"filename": "C:/skwork/tex-probe.png", "wid… |
| 65 | `purge_materials` | 2026-12-31 | PASS | {"ok": true, "removed": 27, "remaining": 24} |
| 66 | `purge_model` | 2026-12-31 | PASS | {"ok": true, "before": {"definitions": 5211, "materials": 24, "layers": 28}, "after": {"definitions": 5211, "… |
| 67 | `push_pull` | 2026-12-31 | PASS | {"delta_z": 30.0} |
| 68 | `read_export_file` | 2026-12-31 | PASS | {"format": "png", "size": 305} |
| 69 | `redo` | 2026-12-31 | PASS | {"ok": true} |
| 70 | `rename_entity` | 2026-12-31 | PASS | {"name": "M7F_A2"} |
| 71 | `rename_layer` | 2026-12-31 | PASS | {"new_name": "M7F_Layer2"} |
| 72 | `save_as` | 2026-12-31 | PASS | {"path": "C:\\skwork\\m7-full-saveas-1798721817.skp", "bytes": 3542946} |
| 73 | `save_model` | 2026-12-31 | PASS | {"ok": true, "path": "C:\\skwork\\m7-full-saveas-1798721817.skp"} |
| 74 | `select_scene` | 2026-12-31 | PASS | {"ok": true, "scene": {"index": 0, "name": "M7F_Scene", "description": "updated", "selected": true}} |
| 75 | `set_attribute` | 2026-12-31 | PASS | {"ok": true, "dictionary": "M7F", "key": "k"} |
| 76 | `set_camera` | 2026-12-31 | PASS | {"fov": 35.0} |
| 77 | `set_entity_layer` | 2026-12-31 | PASS | {"layer": "M7F_Layer2"} |
| 78 | `set_hatch_pattern` | 2026-12-31 | PASS | {"material": "M7F_Tex", "pattern": "M7F_Hatch"} |
| 79 | `set_layer_color` | 2026-12-31 | PASS | {"ok": true, "name": "M7F_Layer2", "color": "#112233"} |
| 80 | `set_layer_folder` | 2026-12-31 | PASS | {"ok": true, "layer": "M7F_Layer2", "folder": "M7F_Folder"} |
| 81 | `set_layer_visible` | 2026-12-31 | PASS | {"toggled": true} |
| 82 | `set_material` | 2026-12-31 | PASS | {"id": 376979, "name": "M7F_A2", "type": "group", "bbox_mm": {"min": [59999.99999999999, 0.0, 0.0], "max": [6… |
| 83 | `set_rendering_options` | 2026-12-31 | PASS | {"key": "RenderMode", "value": 2} |
| 84 | `set_section_plane` | 2026-12-31 | PASS | {"ok": true, "section_plane": {"id": 376954, "name": "M7F_Cut2", "active": false, "origin": [-0.0, -0.0, -0.0… |
| 85 | `set_selection` | 2026-12-31 | PASS | {"entities": [{"id": 376979, "name": "M7F_A2", "type": "group", "layer": "M7F_Layer2", "depth": 0, "shared": … |
| 86 | `set_style` | 2026-12-31 | PASS | {"styles": 1, "selected": 0} |
| 87 | `set_texture` | 2026-12-31 | PASS | {"material": "M7F_Tex", "width_mm": 50.0} |
| 88 | `set_visibility` | 2026-12-31 | PASS | {"ok": true} |
| 89 | `shadow_info` | 2026-12-31 | PASS | {"restored": false} |
| 90 | `show_all` | 2026-12-31 | PASS | {"ok": true, "shown": 0} |
| 91 | `soften_smooth` | 2026-12-31 | PASS | {"ok": true, "edges": 0} |
| 92 | `transform_component` | 2026-12-31 | PASS | {"min_x": 60049.99999999999} |
| 93 | `transform_entities` | 2026-12-31 | PASS | {"min_x": 60059.99999999999} |
| 94 | `undo` | 2026-12-31 | PASS | {"undo_min_x": 65400.0, "redo_min_x": 65450.0} |
| 95 | `unpaint` | 2026-12-31 | PASS | {"id": 376979, "name": "M7F_A2", "type": "group", "bbox_mm": {"min": [59999.99999999999, 0.0, 0.0], "max": [6… |
| 96 | `update_scene` | 2026-12-31 | PASS | {"ok": true, "scene": {"index": 0, "name": "M7F_Scene", "description": "updated", "selected": true}} |
| 97 | `weld_edges` | 2026-12-31 | PASS | {"ok": true, "curves": 1} |
| 98 | `zoom_to` | 2026-12-31 | PASS | {"ok": true, "mode": "extents", "count": 0, "camera": {"eye": [5688.127051414823, -11852.97058966686, 3905.66… |

Итого: **98/98 PASS**.
