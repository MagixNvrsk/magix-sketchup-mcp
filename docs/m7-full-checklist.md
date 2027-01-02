# M7: полный живой чек-лист (114 инструментов)

Дата приёмки: **2026-12-31** (основной прогон); **2027-01-01** (живой smoke `look`; живой smoke P1: `get_guide`, `summarize_scene`, safe mode, context log; живой smoke P2: `ruby_api_lookup`, `describe_sketchup_type`, `pick_entity`, `state_snapshot`, ресурсы; живой smoke P3: `activity_log` (observers)); **2027-01-02** (живой smoke 0.25.0: `examples/smoke_check.py` 28/28 + `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings`, `sweep_profile scale`)

- Среда: SketchUp Pro 2027 (27.0.267), плагин `mcp_for_sketchup` **0.11.0** (основной прогон 98 инструментов) / **0.12.0** (живой smoke `export_plan_projection`) / **0.13.0** (живой smoke `look`) / **0.14.0** (живой smoke P1) / **0.15.0** (живой smoke P2) / **0.16.0** (живой smoke P3) / **0.25.0** (живой smoke 0.25.0), MCP-клиент **0.11.0** / **0.12.0** / **0.13.0** / **0.14.0** / **0.15.0** / **0.16.0** / **0.25.0**.
- Модель: рабочая копия `C:/skwork/m7-full-model.skp` (5208 сущностей, 27 слоёв; исходная копия `gazebo-max-before-m7.skp` на диске не изменялась). Для `export_plan_projection` — открытая сохранённая модель `C:/skwork/gazebo-final-r6/gazebo-max.skp` (1493 группы, 28 слоёв), только read-only вызовы без сохранения. Для `look`, `get_guide`, `summarize_scene`, `pick_entity`, `state_snapshot` и ресурсов — сохранённая копия `C:/skwork/plan-live-smoke/smoke.skp` (2 530 685 Б), только read-only вызовы без сохранения. Для `activity_log` — та же копия `smoke.skp`: MCP-правки (создание/удаление куба) и правка таймером для origin `user` выполняются только на копии, файл не сохраняется (`modified?` меняется false→true, файл на диске не тронут).
- Способ: сквозной живой прогон через MCP-соединение (`C:/skwork/m7_full_check.py`), по одной проверке на каждый MCP-инструмент; временные объекты `M7F_*` расположены вне геометрии модели и убираются после блоков; в конце — `open_model(force=true)` на чистую копию `C:/skwork/m7-open-target.skp` (снова 5208 сущностей). Для `export_plan_projection` — отдельный скрипт `C:/skwork/plan_live_smoke.py` (результат `C:/skwork/plan_live_smoke_result.json`). Для `look` — отдельный скрипт `C:/skwork/look_live_smoke.py` (результат `C:/skwork/look_live_smoke/result.json`, PNG-снимки рядом). Для P1 — `C:/skwork/p1_live_smoke.py` (результат `C:/skwork/p1_live_smoke/result.json`, context log `C:/skwork/p1_live_smoke/context.jsonl`). Для P2 — `C:/skwork/p2_live_smoke.py` (результат `C:/skwork/p2_live_smoke/result.json`). Для P3 — `C:/skwork/p3_live_smoke.py` (результат `C:/skwork/p3_live_smoke/result.json`).
- Результат: **98/98 PASS** (полный чек-лист 0.11.0, провалов и пропусков нет; сводка `C:/skwork/m7-full-results.json`, лог `C:/skwork/m7-full-run.log`) + `export_plan_projection` — **PASS (smoke 0.12.0)** + `look` — **PASS (smoke 0.13.0)** + `get_guide`, `summarize_scene`, safe mode, context log — **PASS (smoke 0.14.0)** + `ruby_api_lookup`, `describe_sketchup_type`, `pick_entity`, `state_snapshot`, ресурсы — **PASS (smoke 0.15.0)** + `activity_log` (observers) — **PASS (smoke 0.16.0)** + `loft_profiles` — **PASS (smoke 0.18.0, 2027-01-01)** + живой smoke 0.25.0 (2027-01-02): `examples/smoke_check.py` — **28/28 PASS**; `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings`, `sweep_profile scale` — **PASS**.

Примечания по ходу приёмки:
- Для `add_hatch_pattern` использован реальный файл развёртки `C:/ProgramData/SketchUp/SketchUp 2027/SketchUp/HatchPatterns/Default Hatching/BRICK.skh`; `test/fixtures/atomic_hatch.skh` — намеренная заглушка для юнит-тестов и реальным SketchUp не загружается.
- Прямой wire-вызов `chamfer_edges`/`fillet_edges` принимает `entity_id` (MCP-обёртка `chamfer_edge`/`fillet_edge` преобразует `id` в `entity_id`); для `get_viewport_screenshot` переданы обязательные wire-поля `view_preset` и `style`.
- `follow_me` возвращает `valid: false`, так как исходная профильная грань потребляется операцией; фактический результат проверен по геометрии: число граней группы выросло с 1 до 6, рёбер — с 1 до 12. Это не дефект.
- `export_plan_projection` (0.12.0): плагин установлен на диск из `mcp_for_sketchup_v0.12.0.rbz`; в работающей сессии обновлённые `core/compat.rb`, `handlers/plan.rb`, `handlers/export.rb`, `handlers/dispatch.rb` загружены в память, так как в SketchUp открыт ещё один несохранённый документ «Без названия 2» и чистый перезапуск отложен. Живой smoke: контейнеры — 1493 группы, файл 773 258 Б, sha256 совпал у двух вызовов; `Gazebo_Frame` geometry — 20 контейнеров, 40 граней, 160 рёбер, 80 вырожденных граней, 80 вырожденных рёбер; `max_entities=2` — `truncated: true`, `containers_omitted: 18`, JSON прочитан через `read_export_file`; PNG 640×480 — корректная сигнатура/IHDR, ортографическая камера `perspective=false`, `up=[0,1,0]`, кадр 25 756 × 19 317 мм по видимой геометрии; неизвестный аргумент — `-32602`; после вызовов `modified?` = false, слои не изменились, камера восстановлена.
- `look` (0.13.0): плагин установлен из `mcp_for_sketchup_v0.13.0.rbz` (`rake plugin:install`), SketchUp запущен на копии `C:/skwork/plan-live-smoke/smoke.skp` со стартовым скриптом `start_mcp.rb`. Живой smoke: `viewport` — 1 PNG 768×399, камера не тронута; `angles` по умолчанию — 4 PNG 768×399 (`front`, `right`, `top`, `three_quarter`), `bounds_mm` = [-10 424.5..10 381.75] × [-9000..8652.75] × [-63.65..7862.25]; пользовательские виды `back` + `dir[0.0, -1.0, 0.25]`, `shading=xray`, `max_size=640` — 2 PNG 640×333; `plan` — PNG 640×333; `target_ids=[239689]` — кадр по группе [-9500..9500] × [-9000..8000] × [-60..0], PNG 400×208; у всех PNG верная сигнатура/IHDR, `bytes` совпал с декодированным размером; отказы `-32602`: неизвестный `mode`, `views` при `mode=viewport`, `max_size=100`, неизвестный аргумент `bogus`; после всех вызовов `modified?` = false, слои/сцены/выделение/active_path не изменились, камера (eye/target/up/fov/perspective) и `render_mode=2` восстановлены.
- P1 (0.14.0): плагин установлен из `mcp_for_sketchup_v0.14.0.rbz` (`rake plugin:install`), SketchUp запущен на копии `C:/skwork/plan-live-smoke/smoke.skp`; smoke запущен с `SKETCHUP_MCP_SAFE_MODE=1` и `SKETCHUP_MCP_CONTEXT_LOG=1`. `get_guide`: индекс — 10 тем, `roof` — 2991 символ с `kb-meta`, текст совпал с MCP-ресурсом `sketchup://guide/roof` (`text/markdown`), неизвестная тема — error-результат со списком доступных; `summarize_scene`: по умолчанию (`id,name,type,tag,hidden,bbox`) — `total` 1493, `returned` 50, `truncated: true`, 10 297 символов; `get_component_info` по id 239689 из строки сводки подтвердил ту же группу; расширенные поля (200 строк) включают `children_count`, `children`, `size`, `location`, `topology`, `materials`, `shared`, `depth`, `definition`; `query=site_lawn__lawn__00001` → 1 строка; `root=239689` вернул `{id: 239689, name: ..., type: "group"}` и 0 строк (листовая группа; копия плоская — у всех 1493 групп верхнего уровня `children` пуст, сценарий с детьми покрыт юнит-тестом `test_summarize_scene.rb`); неизвестное поле и неизвестный аргумент — `-32602`. Safe mode: `eval_ruby` 1+1 → 2; `system(...)` и `File.write(...)` через Python-обёртку и backticks через wire отклонены `-32602` «safe mode refused … (Ripper AST)»; `Ripper` в Ruby SketchUp доступен (`true`), запрещённый файл не создан; обычный `eval_ruby` без `safe_mode` работает (`Sketchup.active_model.title` → `smoke`). Context log: 11 строк, события `tools/call` и `tools/list`, только имена и размеры (`tools/list` — 102 инструмента, 125 824 символа, prompt 8743), содержимое и имена объектов в лог не попали. После вызовов: `modified?` = false, слои/камера/RenderMode не изменились; `ruby_version` = 0.14.0.
- P2 (0.15.0): плагин установлен из `mcp_for_sketchup_v0.15.0.rbz` (`rake plugin:install`), SketchUp запущен на копии `C:/skwork/plan-live-smoke/smoke.skp`. `ruby_api_lookup("pushpull")` — `indexed_classes` 37, метод найден: `Sketchup::Face#pushpull`, arity -1, parameters `[["rest", null]]`, own; неизвестный запрос — 0 результатов и 5 подсказок. `describe_sketchup_type("Sketchup::Face")` — found, 59 методов, 7 констант, superclass `Sketchup::Drawingelement`, `pushpull` own; «Sketchup::Fce» — found false и 5 подсказок. `pick_entity`: вьюпорт 1448×753, в центре (724, 376) выбрана группа 240063 `Gazebo_Walls__plank__00375` (tag `Gazebo_Walls`, shared false), путь из 2 сущностей; x=1498 вне вьюпорта — `-32602`. `state_snapshot`: первый вызов — `compared_to_previous: false`, `changes: null`, fingerprint 16 символов, 1493 группы верхнего уровня, `modified: false`; второй — `compared_to_previous: true`, `changed: false`, added/removed 0. Ресурсы: `sketchup://model` → `title: smoke`, `entity_count: 1493` (application/json); `sketchup://object/239689` → id/имя совпали с `get_component_info`; `sketchup://material/Colin_Watch_2` совпал со строкой `list_materials` (45 материалов), неизвестный материал — ошибка с подсказками. `get_guide` — 11 тем, `ruby_api` 3469 символов с `kb-meta`. После вызовов: `modified?` = false, слои и камера не изменились; `ruby_version` = 0.15.0.
- P3 (0.16.0): плагин установлен из `mcp_for_sketchup_v0.16.0.rbz` (`rake plugin:install`), SketchUp запущен на копии `C:/skwork/plan-live-smoke/smoke.skp` (скрипт `C:/skwork/p3_live_smoke.py`, результат `C:/skwork/p3_live_smoke/result.json`). `tools/list` — 107 инструментов, `activity_log` в схеме (`origin`, `since_seq`, `limit`, max 200). Базовый вызов `activity_log`: `tracked: true`, буфер 200, 1 событие `model_opened` (origin `user`) от открытия модели, `modified: false`. MCP-правки: `create_component` куба `P3_Smoke_Cube` → события `transaction_start`, `entity_added` (`{id: 241668, name: "P3_Smoke_Cube", type: "group"}`), `transaction_commit`, все `origin: "mcp"`; `delete_component` → `transaction_start`, `entity_removed` (`entity_id: 241668`), `transaction_commit`, `origin: "mcp"`. Правка «пользователя» таймером `UI.start_timer` вне MCP-вызова: группа `P3_User_Edit` с гранью → `transaction_start`, `entity_added` (`{id: 241732, name: "P3_User_Edit", type: "group"}`), `transaction_commit`, все `origin: "user"` (пустую группу SketchUp удаляет при коммите — особенность API, не дефект; в живом smoke в группу добавлена грань). Пагинация: `since_seq=1`, `limit=2` → 2 события, `truncated: true`, повтор с тем же курсором вернул те же seq, следующая страница — остальные 10 событий без пересечений, `latest_seq` совпал. Итог: `origins {user: 4, mcp: 9}`, `buffered: 13`, `dropped: 0`, счётчики по видам: `entity_added` 2, `entity_removed` 2, `model_opened` 1, `transaction_commit` 4, `transaction_start` 4. Отказы: Python-граница (`mcp.call_tool`) — ошибка валидации для `origin="bogus"`; Ruby — `-32602` для `origin="bogus"`, `since_seq=-1`, `limit=201` и `unknown argument 'clear' (allowed: origin, since_seq, limit)`. `get_guide` — 11 тем. После вызовов: слои и камера не изменились, выделение 0→0, путь модели прежний, `modified?` false→true (правки только на копии, файл на диске не тронут); `ruby_version` = 0.16.0.
- 0.26.0 (2027-01-02): QA без живого smoke нового плагина — pytest `483 passed, 1 skipped`, Ruby `1161 runs, 5859 assertions, 0 failures, 0 errors, 1 skip`, `preflight.py` 6/6 (ранее `--live` 7/7 на 0.25.0). Trimble-подписанный `mcp_for_sketchup_v0.26.0-signed.rbz` (46 `.rbe` + `mcp_for_sketchup.susig`, 731 254 байта, SHA-256 `2C6A7D3B4B9AFDF88112962D9DC350222EFAC41300A7A50C33D621268393D39D`) приложен к опубликованному GitHub Release `v0.26.0`; PyPI `magix-sketchup-mcp==0.26.0` опубликован. Живой плагин в запущенном SketchUp оставался 0.25.0, поэтому capabilities/marker/`build_scene` v2 в реальном SketchUp 2026/2027 не перепроверялись; live smoke 0.26.0 не выполнялся.
- 0.25.0 (2027-01-02): установлен подписанный `mcp_for_sketchup_v0.25.0-signed.rbz` (44 `.rbe` + `mcp_for_sketchup.susig`) в SketchUp 2027; `examples/smoke_check.py` — **28/28 PASS**, handshake `python=0.25.0 ruby=0.25.0 compatible=true`. Адресные проверки: `build_scene` (root group + box, `groups=2`, `faces=6`, `edges=12`, `materials=["probe_mat"]`, `build_ms=2.224`); `look(mode="scene_views")` — 4 изображения `iso, front, right, plan`; `lathe_profile` — замкнутое тело, `volume_mm3=6273096.98`, `bbox=[-100..100,-100..100,0..200]`, `faces=1536`, `edges=3008`; `sweep_profile` `scale=0.5` — `closed=true`, `volume_mm3=3500000`, `bbox=[-50..50,-50..50,0..600]`; `shell_entities` `ends="rings"` — `closed=true`, `genus=1`, `ring_ends=2`, `volume_outer_mm3=54000000`, `cavity_volume_mm3=29040000`, `wall_volume_mm3=24960000`. После проверок тестовые группы/теги/материалы удалены; модель — только шаблонный `Colin`, слой `Layer0`, `entity_count=1`.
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
| 99 | `export_plan_projection` | 2026-12-31 | PASS (smoke 0.12.0) | {"ok": true, "schema": "sketchup-plan-projection/1", "containers": 1493, "truncated": false}; geometry Gazebo_Frame: 20 containers, 40 faces, 160 edges, 80 degenerate faces/edges; PNG 640×480 orthographic_top; read_export_file(.json) ok; unknown arg -32602; modified? false |
| 100 | `look` | 2027-01-01 | PASS (smoke 0.13.0) | viewport 768×399 PNG, camera untouched; angles default front/right/top/three_quarter 4 PNG 768×399; custom back + dir[0.0,-1.0,0.25], xray, max_size 640 → 2 PNG 640×333; plan 640×333; target_ids 239689 → PNG 400×208; bad mode/views/max_size/unknown arg → -32602; modified? false, camera + RenderMode restored; scene_views (0.25.0): 4 PNG iso/front/right/plan, mode scene_views |
| 101 | `get_guide` | 2027-01-01 | PASS (smoke 0.14.0) | index: 10 topics; roof: 2991 chars with kb-meta, equals resource sketchup://guide/roof (text/markdown); unknown topic → error result listing available topics; local tool, no SketchUp round-trip |
| 102 | `summarize_scene` | 2027-01-01 | PASS (smoke 0.14.0) | default fields id,name,type,tag,hidden,bbox: total 1493, returned 50, truncated true, 10 297 chars; drill-down get_component_info id 239689 ok; rich fields 200 rows; query site_lawn__lawn__00001 → 1 row; root=239689 → root info + 0 rows (leaf group, flat model); bad field / unknown arg → -32602 |
| 103 | `ruby_api_lookup` | 2027-01-01 | PASS (smoke 0.15.0) | indexed_classes 37; pushpull → Sketchup::Face#pushpull, arity -1, parameters [["rest", null]], own true; unknown query → 0 results + 5 suggestions |
| 104 | `describe_sketchup_type` | 2027-01-01 | PASS (smoke 0.15.0) | Sketchup::Face: 59 methods, 7 constants, superclass Sketchup::Drawingelement, pushpull own; unknown type → found false + 5 suggestions |
| 105 | `pick_entity` | 2027-01-01 | PASS (smoke 0.15.0) | viewport 1448×753; center (724, 376) → group 240063 Gazebo_Walls__plank__00375 (tag Gazebo_Walls, shared false), path len 2, count 2; x=1498 → -32602; camera/layers/modified unchanged |
| 106 | `state_snapshot` | 2027-01-01 | PASS (smoke 0.15.0) | first: compared false, changes null, fingerprint 16 chars, top_level 1493, entity_count 1493, modified false; second: compared true, changed false, added 0, removed 0 |
| 107 | `activity_log` | 2027-01-01 | PASS (smoke 0.16.0) | tracked true; mcp create/delete → transaction_start/entity_added P3_Smoke_Cube (id 241668)/transaction_commit origin mcp; user timer edit P3_User_Edit (id 241732) origin user; cursor since_seq=1 limit=2 → 2 events truncated true, repeat same page, next page 10 events disjoint; origins user 4 mcp 9; invalid origin/since_seq/limit/unknown arg → -32602; layers/camera/selection unchanged, modified false→true on copy (file untouched) |
| 108 | `loft_profiles` | 2027-01-01 | PASS (smoke 0.18.0) | superellipse + twist 45°: closed true, volume 2 376 200.37 mm³, faces 34 (logical panels; mesh triangulated where non-planar), edges 128, twisted true, self_intersection_risk false; geometry_check --profile loft PASS |
| 109 | `measure_volume` | 2027-01-01 | PASS (smoke 0.19.0) | cube 100 mm: volume_mm3 1000000.0, closed true, faces 6, edges 12; mirrored copy 1000000.0 closed true |
| 110 | `mirror_entities` | 2027-01-01 | PASS (smoke 0.19.0) | plane x=100 copy: bbox 100..200, closed_count 1, volume 1000000; batch mode=move refused; mode=move + undo restores original 1000000 |
| 111 | `shell_entities` | 2027-01-01 | PASS (smoke 0.19.0; v2 0.25.0) | box 200x100x100 t=10: volume_mm3 848000, wall_volume_mm3 848000, closed true, bbox 400..600 x 0..100 x 0..100; v2 ends=rings 0.25.0: closed true, genus 1, ring_ends 2, volume_outer 54000000, cavity 29040000, wall_volume 24960000 |
| 112 | `sweep_profile` | 2027-01-01 | PASS (smoke 0.19.0; scale 0.25.0) | rect 20x10 mm along 100 mm path: volume_mm3 20000, bbox 800..900 x -10..10 x -5..5, faces 6, edges 12, sections 2, path_length 100, closed true; scale=0.5 0.25.0: closed true, volume 3500000, bbox [-50..50,-50..50,0..600] |
| 113 | `lathe_profile` | 2027-01-02 | PASS (smoke 0.25.0) | profile [0,0]-[100,0]-[100,200]-[0,200], segments 64, prof_segments 24: closed true, volume_mm3 6273096.98, bbox [-100..100,-100..100,0..200], faces 1536, edges 3008, warnings [] |
| 114 | `build_scene` | 2027-01-02 | PASS (smoke 0.25.0) | spec_version 1, root group + box: root_id 104962, groups 2, faces 6, edges 12, materials [probe_mat], build_ms 2.224, warnings [] |

Итого: **98/98 PASS** (полный чек-лист 0.11.0) + **`export_plan_projection` PASS** (живой smoke 0.12.0, 2026-12-31) + **`look` PASS** (живой smoke 0.13.0, 2027-01-01) + **`get_guide`, `summarize_scene`, safe mode, context log PASS** (живой smoke 0.14.0, 2027-01-01) + **`ruby_api_lookup`, `describe_sketchup_type`, `pick_entity`, `state_snapshot`, ресурсы PASS** (живой smoke 0.15.0, 2027-01-01) + **`activity_log` (observers) PASS** (живой smoke 0.16.0, 2027-01-01) + **`loft_profiles` PASS** (живой smoke 0.18.0, 2027-01-01) + **`look scene_views`, `shell_entities` v2 `ends=rings`, `sweep_profile scale`, `lathe_profile`, `build_scene` PASS** (живой smoke 0.25.0, 2027-01-02).
