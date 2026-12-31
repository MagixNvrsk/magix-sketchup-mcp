# Результаты тестов — 2026-12-31

Состояние `master`: `7c557c6` (`docs(roadmap): live-model checkpoints, M7 hardening, entityID and version rules`).
Окружение: Windows, Python 3.14 (`uv run`), Ruby 3.4.13 (`C:\Ruby34-x64\bin`), ASCII-копия `C:\skwork\sk_mcp2` (robocopy из репозитория).

## Python

`uv run pytest tests/ -q`

```
276 passed, 1 skipped in 2.99s
```

## Ruby

`ruby test/run_all.rb` (из ASCII-копии)

```
822 runs, 3465 assertions, 3 failures, 5 errors, 1 skips
```

Все 8 падений — известная базовая линия Windows-среды (те же на чистом `master`, новых нет):

- Error: `TestLogger#test_log_to_file_disabled_does_not_create_file` — `Errno::EACCES` (`File.delete`)
- Error: `TestLogger#test_log_to_file_writes_non_ascii_as_utf8` — `Errno::EACCES` (`File.delete`)
- Error: `TestLogger#test_log_to_file_enabled_writes_to_path` — `Errno::EACCES` (`File.delete`)
- Error: `TestLogger#test_log_to_file_append_semantics` — `Errno::EACCES` (`File.delete`)
- Error: `TestPackageOutput#test_package_rb_emits_one_unsuffixed_rbz_with_a_correct_loader` — `Errno::EACCES` (`mcp_for_sketchup_v0.5.0.rbz`)
- Failure: `TestSettingsValidator#test_log_to_file_normalizes_boolean` — `Expected false to be truthy`
- Failure: `TestApplicationFileUri#test_non_ascii_path_is_percent_encoded` — `file:///C:/tmp/...`
- Failure: `TestApplicationFileUri#test_path_with_spaces_is_percent_encoded` — `file:///C:/tmp/...`

## Живая приёмка M2

Модель `маяковского 1в новый проект2026` (SketchUp 2027, pid 11552, путь `C:\Users\Админ\Downloads\маяковского 1в новый проект2026.skp`), вызовы через `scripts/dev_call.py` (bridge, 127.0.0.1:9876).

- Исходно: 454 сущности, `editing=[]`, bbox `[15204.941966126331, -12100.612836485598, -1300.000000000021] … [87928.94691143665, 15902.555341062212, 8475.478823760417]` мм.
- `create_component`: куб 200×200×200, `position=[700000,0,0]`, `name="M2 acceptance"` → id `519157`.
- Одна `batch`-транзакция:
  - `copy_entities`: `count=3`, `offset=[300,0,0]` → id `519215` (700300..700500), `519276` (700600..700800), `519337` (700900..701100);
  - `transform_entities`: `move=[0,0,100]`, `rotation=[0,0,30]` → bbox `699963.40..700236.60 × −36.60..236.60 × 100..300`;
  - `open_context 519157` → `editing=[519157]`;
  - `push_pull` по верхней грани `519181`, `distance=100` → bbox по Z `100..400`.
  - После batch: 458 сущностей, `find_components name="M2 acceptance"` → 4 экземпляра.
- Отмена: первый `undo` откатил всю batch-транзакцию (копии исчезли, `519157` снова `700000..700200 × 0..200 × 0..200`), `close_context` → `editing=[]`, второй `undo` удалил созданный компонент.
- Итог: 454 сущности, `editing=0`, выделение пусто, `find_components "M2 acceptance"` → 0, bbox совпадает с исходным (в пределах 1e-11 мм); файл модели не сохранялся.

Примечания:
- Проекта котельной и схемы SketchPipe нет — по указанию пользователя приёмка выполнялась на открытой модели дома «маяковского 1в новый проект2026»; «сверка со схемой» заменена сверкой метрик модели (bbox, состав, число экземпляров).
- Создание компонента — отдельный undo-шаг до batch, поэтому полный откат сценария занял 2 undo (batch из 4 шагов откатывается одним undo).

## Review-fix smoke

Коммиты: `efc0012` (`fix(mcp): forbid eval_ruby and context tools inside batch`), `8e139fc` (`fix(mcp): dedup nested ids in transform_entities`), `6abaea7` (`fix(mcp): require offset or angle_deg for multi-copy`), `d5f789d` (`feat(mcp): measurement read-only tools (distance, area, angle)`).

QA перед коммитом измерителей (`d5f789d`):

- Python: `uv run --no-sync pytest tests/ -q` → `281 passed, 1 skipped in 3.23s`.
- Ruby (`C:\skwork\sk_mcp2`): `843 runs, 3534 assertions, 4 failures, 4 errors, 1 skips` — ровно базовая линия Windows (4×`TestLogger` EACCES, `TestPackageOutput` EACCES, `TestSettingsValidator`, 2×`TestApplicationFileUri`), новых падений нет.

Живой smoke через `scripts/dev_call.py` (127.0.0.1:9876, SketchUp 2027 pid 11552). В момент прогона в SketchUp была открыта несохранённая модель «Без названия*» (`path=""`); целевая модель «маяковского 1в новый проект2026» не была открыта, файл не открывался, чтобы не потерять несохранённые правки. Временный куб `REVIEW_SMOKE_CUBE` (200×200×200 мм, `id 570693`, грань `570702`, bbox `[20000,0,-200]…[20200,200,0]`) создан отдельной операцией.

- а) `batch` с `eval_ruby`: отказ `SketchUp error: calls[0]: eval_ruby cannot be run inside batch` (код `-32602`), exit 1.
- б) `copy_entities ids=[570693], count=2` без `offset`/`angle_deg`: отказ `pass offset (linear array) or angle_deg (circular array); without a step copies overlap in place` (код `-32602`), exit 1.
- в) `transform_entities ids=[570693,570702], move=[100,0,0]`: bbox до `[20000,0,-200]…[20200,200,0]`, после `[20100,0,-200]…[20300,200,0]` — сдвиг ровно на +100 мм по X, не на 200.
- г) `measure_distance p1=[20100,0,0], p2=[20300,0,0]` → `200.0`.
- Дополнительно: `measure_area id=570702` → `40000.000000000146`; `measure_angle p1=[20200,0,0], apex=[20100,0,0], p2=[20100,200,0]` → `90.0`.

Уборка: `REVIEW_SMOKE_CUBE` удалён отдельной операцией (`smoke_left: 0`), модель не сохранялась (`path=""`, `modified=true`). На момент проверки после уборки в модели было: entities 54, groups 33, components 1, Edge 12, Face 6, ConstructionLine 1, ConstructionPoint 1 (кроме smoke, в модели присутствовали изменения, сделанные вне smoke).

## M3b: модульные тесты и живой smoke

Коммит `16e540b` (`feat(mcp): M3b textures, rendering options and styles`); тесты и фикс после него.

- Python: добавлен `tests/test_m3b_tools.py` (10 тестов на аргументы обёрток); `uv run --no-sync pytest tests/ -q` → `291 passed, 1 skipped in 3.07s`.
- Ruby: добавлен `test/test_z_m3b.rb` (21 тест, 115 assertions: текстуры, `rendering_options`, стили); `ruby test/run_all.rb` → `873 runs, 3689 assertions, 4 failures, 4 errors, 1 skips` — 8 известных падений Windows, новых нет.
- Живой smoke через `scripts/dev_call.py` (SketchUp 2027 pid 11552, плагин перезагружен на `0.7.0`): модель `sketchup-test-scene` (`C:\Users\Админ\Documents\MultiTool\HomeChats\Chat-11\sketchup-test-scene.skp`, `modified=true`, не сохранялась), временный куб `REVIEW_M3B_CUBE` id `570934`, грань `570943`.
  - `set_texture`: texture `C:/skwork/tex-probe.png`, material `REVIEW_M3B_TEX`, `width_mm=100`, `height_mm=100` → `texture.width_mm=100.0`, `height_mm=100.0`, image `64×64`; материал назначен грани.
  - `get_face_texture` до позиционирования: `material="REVIEW_M3B_TEX"`, `texture.filename="C:/skwork/tex-probe.png"`, `positioned=false`, `projected=false`.
  - `position_texture` (`rotation_deg=30`, `front=true`) прошёл без ошибки. Живой smoke выявил дефект: `Face#texture_positioned?(material)` и `texture_projected?(material)` в SketchUp 2027 требуют аргумент `material`; вызов без него давал `ArgumentError`, который `rescue` превращал в `false`. Исправлено; после перезагрузки `get_face_texture` вернул `positioned=true`, `projected=false`.
  - `get_rendering_options keys=["RenderMode","Texture"]` → `{"RenderMode":2,"Texture":true}`; `set_rendering_options {"RenderMode":3}` → `{"ok":true,"options":{"RenderMode":3}}`; восстановлено `{"RenderMode":2}`.
  - `list_styles` → `[{index:0,name:"[Simple Style]",description:"[Default face colors. Blue sky and gray background color.]",selected:true}]`, `selected="[Simple Style]"`; `set_style {"name":"[Simple Style]"}` → `ok:true`.
- Уборка: `REVIEW_M3B_CUBE` удалён, материал `REVIEW_M3B_TEX` удалён (`removed_group:true`, `removed_material:true`), `smoke_left:0`, `material_left:false`, `RenderMode=2`, стиль `[Simple Style]`, состав модели вернулся к исходным `36` сущностям (`33` группы, `1` компонент); модель не сохранялась.

## M4–M6: камера/сцены/сечения/тени, файлы, теги/атрибуты/аннотации/настройки/видимость

Коммиты: `1a8655b` (M4), `c2af057` (M5), `8eb0794` (M6), `4d16f5c` (фикс Ruby-теста M6), `c2f99ec` (папки тегов и штриховка M6, версия `0.11.0`); все изменения запушены в `origin/master`.

- Python: `tests/test_m4_tools.py`, `tests/test_m5_tools.py`, `tests/test_m6_tools.py`; обновлены аннотации/контрактные тесты и счётчик инструментов (98). `pytest tests/ -q` → `326 passed, 1 skipped`.
- Ruby: `test/test_z_m4.rb` (17), `test/test_z_m5.rb` (14), `test/test_z_m6.rb` (12), `test/test_z_operation_reset.rb` (1), обновлён `test/test_handler_atomicity.rb` (61 runs). Полный прогон `ruby test/run_all.rb` из ASCII-копии → `986 runs, 4273 assertions, 3 failures, 5 errors, 1 skip` — только известная Windows-база (`TestLogger` ×4 EACCES, `TestPackageOutput` EACCES, `TestSettingsValidator`, 2×`TestApplicationFileUri`); новых падений нет.
- M4: `get_camera`, `set_camera`, `zoom_to`, `list_scenes`, `create_scene`, `update_scene`, `select_scene`, `create_section_plane`, `set_section_plane`, `list_section_planes`, `shadow_info`.
- M5: `export_scene` расширен форматами `dwg`/`dxf`/`pdf` и `scope: selection` (для `obj`, `dae`, `stl`, `dwg`, `dxf`, `pdf`; для `skp`/`png`/`jpg` `selection` отклоняется), добавлены `read_export_file`, `import_scene`, `save_model`, `save_as` (без перезаписи), `open_model` (защита от несохранённых изменений, `force`).
- M6: теги/слои (`rename_layer`, `delete_layer`, `set_layer_color`, `set_layer_visible`, `set_entity_layer`), папки тегов (`list_layer_folders`, `create_layer_folder`, `set_layer_folder`), штриховка (`list_hatch_patterns`, `add_hatch_pattern`, `set_hatch_pattern`, `get_hatch_pattern`), атрибуты (`get_attribute`, `set_attribute`, `list_attributes`, `delete_attribute`), аннотации (`add_text`, `add_3d_text`, `add_dimension_linear`, `add_dimension_radial`), модель (`model_settings`, `get_statistics`, `purge_model`), видимость (`set_visibility`, `isolate`, `show_all`).
- Назначение слоёв: канонический путь — MCP-инструмент `set_entity_layer`. Массовый помощник `assign_layers_by_prefix` в `scripts/mcp_bench_common.py` остаётся ускоряющим обходным путём для бенчмарка (один `eval_ruby` по префиксу имени `<Layer>__<tag>__<номер>`); проверено на gazebo: `5208/5208` групп, `missing=[]`. Правило зафиксировано в `docs/mcp-extension-cheatsheet.md`.

## M7: живая приёмка на копии модели

- Среда: SketchUp Pro 2027 (27.0.267), плагин установлен из рабочей копии (`rake plugin:install`), версия `0.11.0`; клиент `0.11.0`; сервер запущен через `-RubyStartup`; копия `C:/skwork/gazebo-final-glass2/gazebo-max-before-m7.skp` (5208 сущностей, 27 слоёв), на диске не изменялась.
- Штатный `examples/smoke_check.py` на непустой модели падает на шаге 16 (`list_components` truncated из-за 5213 сущностей > лимита 50): это ожидаемо — скрипт рассчитан на пустую модель; тестовые объекты откатаны перезапуском копии.
- Живой чек M7 (17 проверок через MCP): рукопожатие `get_version`; `get_model_info`; M4 списки/камера/сцены+2 undo/сечение/тени; M5 `export_scene skp`, `read_export_file`, `import_scene png`; M6 создание тестовой группы, теги/папки/штриховка, атрибуты (включая отказ объекта `-32602`), текст+линейный размер, `model_settings`/`get_statistics`, `visibility`/`isolate`/`show_all`, уборка. Итог: **17/17 PASS**.
- Найденные и исправленные дефекты (подробно в [`docs/bugs.md`](bugs.md)): `set_attribute` молча терял Hash-значения → валидация с `-32602`; `Operation.run` оставлял `@depth=1` при ошибке `start_operation` → сброс глубины; `import_scene` не должен оборачивать `Model#import` в `Operation.run` (иначе `commit_operation` падает с «Undo operation already open»). OBJ-импорт SketchUp на этой машине возвращает `false` даже для валидных OBJ (PNG импортируется) — закрыто как внешнее ограничение импортёра.
- Полный живой чек-лист (2026-12-31): пройден по всем 98 MCP-инструментам — **98/98 PASS**, 0 пропусков; таблица «инструмент → дата приёмки → результат» — [`docs/m7-full-checklist.md`](m7-full-checklist.md). Временные объекты `M7F_*` убраны, в конце `open_model(force=true)` на чистую копию (5208 сущностей); исходные копии на диске не изменялись. Новых дефектов продукта нет. Полный DoD M7 по живому чек-листу выполнен.
