# Roadmap развития форка sketchup-mcp2

Рабочий план расширения MCP-сервера SketchUp (форк `MagixNvrsk/sketchup-mcp2`).
Все размеры на границе MCP — миллиметры, углы — градусы, координаты — мировые.
Каждый мутирующий инструмент: одна операция = один undo-шаг (`Helpers::Operation.run`),
атомарный откат при ошибке, отказ на shared-определениях (`Frames.require_unshared!`).

## Правила работы (зафиксировано 2026-12-31)

- **Ruby для тестов установлен:** Ruby 3.4.13 (winget `RubyInstallerTeam.Ruby.3.4`) + gem
  `rubyzip`. Ruby-тесты запускаются `ruby test/run_all.rb` из ASCII-копии репозитория
  (`C:\skwork\sk_mcp2`), т.к. кириллица в пути (`C:\Users\Админ\...`) ломает `require_relative`
  в Ruby на Windows. 8 падений (`TestSettingsValidator`, `TestApplicationFileUri` ×2,
  `TestLogger` ×4, `TestPackageOutput`) — особенности Windows-среды, они есть и на чистом
  `master`; наша задача — не добавлять новых.
- **OpenCode пока не трогаем:** работа со SketchUp идёт напрямую через
  `scripts/dev_call.py` (и горячую перезагрузку изменённых Ruby-файлов через `eval_ruby`
  в запущенный SketchUp).
- **Все зелёные изменения коммитятся сразу и вливаются в main (ветка `master` этого форка)
  без дополнительного подтверждения.**
- **После успешного выполнения пункта сразу начинается следующий пункт роадмапа**
  (непрерывная реализация).

## Этап 0. Фундамент (2–3 дня)

- `Helpers::Entities.find_deep!` — поиск сущности по `entityID` на любой глубине.
- `list_entities` — чтение под-сущностей контейнера (грани, рёбра, вершины, группы, компоненты).
- Единый селектор под-сущностей (id + типы) для мутирующих инструментов.
- `redo` — `Sketchup.send_action("editRedo:")`.
- `batch` — несколько вызовов в одном undo-шаге, всё или ничего (вложенный `Operation.run`
  присоединяется к внешней транзакции через reentrancy-флаг, без вложенных start/commit).
- `scripts/dev_call.py` — прямой вызов инструмента из оболочки в обход OpenCode.

## M1. Выделение, контекст, трансформации и копии (3–5 дней)

- `set_selection` — clear / replace / add / remove / toggle по id.
- `open_context` / `close_context` — вход в группу/компонент и выход (`Model#active_path=`).
- `transform_entities` — move / rotation / scale / mirror для групп, компонентов, граней и рёбер.
- `copy_entities` — копии групп/компонентов, линейный массив (`offset`) и круговой (`angle_deg` + `pivot`).
- `list_entities` — id/типы/bbox под-сущностей (см. этап 0).
- `rename_entity` (имя + описание), `make_unique`, `explode`.

## M2. Рисование и твердотельное редактирование (5–8 дней)

- `draw_entity` — line / polyline / rectangle / circle / arc / polygon.
- `push_pull` (`Face#pushpull`), `follow_me` (`Face#followme`), `extrude` как их комбинация.
- `offset_edges` — спайк: плоские замкнутые контуры (прямого `Entities#offset` нет).
- `weld_edges` (`Entities#weld`), `soften_smooth`, `outer_shell`, `intersect_entities`.
- `create_guide` / `delete_entities` — направляющие и удаление под-сущностей.

## M3. Материалы и текстуры (4–6 дней)

- M3a: `list_materials`, `create_material` / `edit_material` (цвет, прозрачность, PBR),
  `unpaint`, `purge_materials`.
- M3b: `set_texture`, `position_texture` (плоская проекция), `get_face_texture`,
  `rendering_options` get/set, выбор стиля.

## M4. Камера, сцены, сечения, свет (3–4 дня)

- `get_camera` / `set_camera`, `zoom_to`.
- `list_scenes` / `create_scene` / `update_scene` / `select_scene`.
- `create_section_plane` / `set_section_plane` / `list_section_planes`.
- `shadow_info` get/set.

## M5. Файлы, история, пакеты (4–6 дней)

- `import_scene`, `save_model` / `save_as` (явный путь, без перезаписи), `open_model` (с защитой).
- `export_scene`: dwg/dxf/pdf + `scope: all|selection`; `read_export_file` для раздельных хостов.
- `redo`, `batch` (базовые версии — в этапе 0).
- Гигиена `eval_ruby` (изоляция `def`/констант) — опционально.

## M6. Остальное (4–6 дней)

- Теги: rename/delete/color/visible, `set_entity_layer`, папки тегов, штриховка.
- Атрибуты: get/set/list/delete attribute.
- Аннотации: текст, 3D-текст, размеры линейные/радиальные.
- Модель: единицы/точность, геолокация/север/оси, `get_statistics`, `purge_model`.
- Видимость: hidden/locked, isolate / hide rest.

## Дополнительные пункты (вне основного объёма)

1. **Пилот terse (после M1/M2).** Опционально обернуть MCP-сервер в lossless-прокси
   `terse` (`inth3shadows/terse`) и замерить экономию токенов на реальных больших ответах
   (`list_components`, `list_entities`, `get_component_info`). Критерии приёмки: `terse gate -`
   на 5–10 реальных payload'ах, сверка точности чтения сжатого JSON агентом, отсутствие
   регрессий в OpenCode. В ядро форка зависимость не вшивать — только внешний прокси
   с бэкапом конфига.
2. **`scripts/dev_call.py` и dev-цикл без OpenCode.** Простой скрипт прямого вызова любого
   MCP-инструмента через Python-соединение (`get_connection` → `send_command`) для быстрой
   проверки без OpenCode. `kitsune-mcp` как зависимость не берём: Ruby-расширение он не
   перезагружает, а цикл правок Python-сервера закрывается скриптом, `pytest` и
   `examples/smoke_check.py`.

## Не планируется (вне Ruby API)

LayOut, 3D Warehouse / Extension Warehouse, нативные диалоги, формулы динамических
компонентов, автоматическая починка non-manifold геометрии (только диагностика).

## Definition of Done для инструмента

- типизированные аргументы в `tools.py` + запись в `ALLOWED_ARGS` (`dispatch.rb`);
- `annotations.py` (`TOOL_ANNOTATIONS`, при другом имени — `WIRE_NAMES`);
- проверки мм/градусов, мировые координаты, отказ на shared-определениях;
- один undo-шаг (`Helpers::Operation.run`), атомарный откат;
- возврат `{id, name, type, bbox_mm}`; Python- и Ruby-тесты; контрактные тесты зелёные;
- при необходимости — шаг в `examples/smoke_check.py` и обновление `prompts.py` / README.
