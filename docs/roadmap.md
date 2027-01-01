# Roadmap развития форка magix-sketchup-mcp

Рабочий план расширения MCP-сервера SketchUp (репозиторий `MagixNvrsk/magix-sketchup-mcp`, форк `zinin/sketchup-mcp2`).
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
- **Живучесть entityID:** идентификаторы сущностей не переживают пересохранение или
  повторное открытие файла. После save/reload модели агент обязан заново перечитать
  состав (`list_entities` / `list_components` / `get_model_info`) и никогда не
  использовать id из предыдущей сессии. При построении сцены из SketchPipe
  перечитывание состава — первый шаг после каждой загрузки модели.
- **Версионный пол форка:** любой новый инструмент, добавляемый на обе стороны
  (`tools.py` + Ruby-хендлер + `dispatch.rb`), поднимает минорную версию форка
  синхронно на обеих сторонах, чтобы исключить тихий рассинхрон клиента и плагина.

## Текущие шаги: ревью после тестовой сцены (2026-12-31)

Очередь работ по итогам прогона тестовой сцены на версии 0.7.0. M3b уже влит
(`16e540b`, тесты и фикс `01d99f9`); сначала закрываем пункты ниже, затем
продолжаем M4–M7 по основному роадмапу. Каждый шаг — отдельный коммит с QA
(Python + Ruby) и регрессионным тестом; живые проверки — через `dev_call.py`.

### Шаг 1. Разблокировать мост и синхронизировать версии
- Пересобрать `.rbz` из текущего `mcp_for_sketchup`, установить через Extension
  Manager и перезапустить SketchUp: в репозитории уже 0.7.0, но установленный
  плагин может оставаться 0.6.0 и валить handshake с `IncompatibleVersionError`.
  Горячая перезагрузка из `C:\skwork\sk_mcp2` установленный плагин не заменяет.
- В `Rakefile` (сейчас только `test`) добавить `plugin:build` (обёртка над
  существующим `mcp_for_sketchup/package.rb`) и `plugin:install` (установка
  `.rbz` в Plugins), описать в README. Пересборку не писать с нуля.
- Убрать рассинхрон версий: единый источник или CI-тест, сверяющий
  `pyproject.toml`, `src/sketchup_mcp/__init__.py`, `compat.py` (`MIN_RUBY`),
  `mcp_for_sketchup.rb` (`ext.version`), `package.rb` (`VERSION`),
  `core/compat.rb` (`SERVER_VERSION`, `MIN_PYTHON`) и метаданные/`uv.lock`.
- В `scripts/dev_call.py` добавить `--doctor`: печатать версии клиента и
  плагина, путь установленного плагина и команду обновления. В сообщении
  `compat.py` об устаревшем плагине указать путь/подсказку, что именно обновить.

### Шаг 2. create_component: строгая валидация dimensions по типу
- В `src/sketchup_mcp/tools.py:162-167` сейчас `Field(ge=0.1)` на каждом
  элементе `dimensions`, из-за чего `cylinder` с `[280, 0, 1800]` падает в
  Pydantic ещё до Ruby, хотя `[1]` для cylinder/cone игнорируется.
- Заменить поэлементную схему на `model_validator(mode="after")` по `type`:
  cube — все три `>= 0.1`; cylinder/cone — `[0]` и `[2] >= 1.0`, `[1]` любой;
  sphere — `[0] >= 1.0`, `[1]`/`[2]` игнорируются.
- Синхронизировать тексты ошибок с Ruby `validate_min_dimensions!`
  (`handlers/geometry.rb`; там валидация по типу уже есть).
- Тесты: `[280, 0, 1800]` cylinder, `[600, 0, 900]` cone, `[400, 0, 0]` sphere.

### Шаг 3. explode: актуальные new_entity_ids и устойчивый delete_entities
- `handlers/model.rb:510-528`: `new_entity_ids` собираются из `entity.explode`
  с проверкой `child.valid?` внутри операции, но SketchUp при коммите
  объединяет копланарные грани и удаляет часть рёбер — id становятся
  устаревшими (наблюдалось у агента: из 56 id следующий `delete_entities` упал
  на отсутствующем `570635`).
- Снимать `before` по `entity.parent.entities` до `explode`, а новые id
  вычислять после коммита (post-commit hook в `Helpers::Operation.run` или
  эквивалент); тест: `explode`, затем все возвращённые id валидны и
  `delete_entities`/`get_component_info` не падают.
- `delete_entities` (`handlers/geometry.rb:785+`) сейчас делает
  `raw_ids.map { |id| E.find_deep!(id) }` до удаления, поэтому один устаревший
  id отменяет весь вызов. Добавить явный режим устойчивого удаления
  (`ignore_missing: true` или возврат `{deleted, missing}`) с проверкой каждого
  id; атомарное поведение по умолчанию сохранить.

### Шаг 4. fillet_edges: авто-сглаживание рёбер скругления
- В `handlers/operations.rb` `run_edge_op` после получения `fresh`
  (`:334`) не выставляет `soft`/`smooth`; для скругления из 8 сегментов видны
  жёсткие кромки.
- Только для `Fillet Edges`, до `describe_entity`: для рёбер результата с двумя
  смежными гранями и углом между ними не выше порога выставить
  `edge.soft = true`, `edge.smooth = true`. Порог — параметр
  `soften_angle_deg` (по умолчанию 30°) и/или `max(2.5 * 90.0 / segments, 5.0)`;
  для фаски не включать.
- Добавить `softened_edges` в stats ответа; тест: после `fillet_edges` на кубе
  рёбра скругления `soft? == true` и `smooth? == true`, после `chamfer_edges`
  сглаживания нет; визуальная проверка скриншотом.

### Шаг 5. Контракт геометрии и purge
- `tools.py` для `intersect_entities` и `outer_shell` молчит о судьбе исходных
  тел (агент наблюдал удаление обоих исходников). Явно описать в docstring
  «consumes target and tool; originals are removed» и вернуть
  `consumed_ids`/`originals_deleted` (либо сохранять оригиналы — решение
  зафиксировать). Добавить контрактный тест на семантику исходников.
- `purge_materials` сейчас вызывает только `model.materials.purge_unused`;
  после удаления шаблонной фигуры остаётся неиспользуемое определение
  (`Colin_Watch1`). Добавить очистку `definitions.purge_unused` (отдельным
  инструментом или в составе purge с явным контрактом) либо задокументировать
  раздельное поведение; учесть будущий `purge_model` в M6.

### Шаг 6. Имена инструментов, discovery и DX dev_call
- `dev_call.py` принимает только wire-имена; добавить перевод MCP-имён через
  `annotations.WIRE_NAMES` (`chamfer_edge → chamfer_edges`,
  `fillet_edge → fillet_edges`, `export_scene → export`), `--list` и понятную
  ошибку. `face_area` в текущем репозитории отсутствует — инструмент уже
  называется `measure_area` с обеих сторон, алиас не нужен.
- В `dispatch.rb` в сообщении `unknown argument` перечислять допустимые
  аргументы (`allowed: ...`). Алиасы в `dispatch.rb` добавлять только после
  обновления `tests/test_contract.py` (там закреплены wire-имена); на первом
  шаге достаточно `dev_call.py`.
- `dev_call.py`: добавить `--out FILE` для `get_viewport_screenshot` (декодировать
  `png_base64` в файл, не печатать огромный JSON в консоль); `--batch-file`/JSONL
  — см. шаг 8.

### Шаг 7. Живые интеграционные проверки (не только unit)
- `tests/test_contract_wire.py` уже гоняет каждый MCP-инструмент через реальный
  клиент/сокет и echo-server `test/contract/echo_server.rb`, но не через
  настоящий SketchUp. Добавить отдельный живой сценарий/скрипт с временной
  сценой и откатом: `measure_*`, `chamfer_edges`/`fillet_edges`,
  `create_component` (cylinder/cone/sphere с игнорируемыми dimensions),
  `explode → delete_entities`, `intersect_entities`/`outer_shell`, флаги текстур.
- Регрессия из M3b: живой smoke нашёл `Face#texture_positioned?(material)` и
  `texture_projected?(material)` (в SketchUp 2027 обязателен аргумент
  `material`); закрепить проверку в живом сценарии. Найденные дефекты
  фиксировать в `docs/bugs.md` по правилам M7.

### Шаг 8. Скорость и dev-цикл
- Соединение: в `connection.py` singleton уже есть, но `scripts/dev_call.py:32`
  закрывает соединение после каждого вызова, а сборщики запускают новый процесс
  Python на фазу. Держать один процесс/соединение на все вызовы, убрать
  `close_connection()` из каждого шага; в `dev_call.py` добавить `--batch-file`
  (JSONL-команды через одно соединение) или REPL.
- `core/server.rb:11`: `TIMER_INTERVAL = 0.1` даёт до ~100 мс ожидания на тик.
  Сначала замерить задержки и CPU в простое, затем пробовать 0.02–0.01 с;
  `IO.select` не блокировать на UI-потоке SketchUp, следить за отзывчивостью.
- `batch`: поддержка именованных результатов `{"tool": ..., "as": "seat", ...}`
  и ссылок `{"$ref": "seat.id"}` (валидация ссылок/циклов, один undo-шаг,
  сохранить `BATCH_FORBIDDEN` для `eval_ruby`/`open_context`/`close_context`).
- Дисциплина ответов: `response_format="concise"`, `limit`/`offset`,
  `find_components` с фильтрами вместо полного дампа; скриншоты `max_size`
  800–1200 и только по необходимости; `get_model_info` — в конце этапа.
- Тяжёлая геометрия: профилировать `run_edge_op` и поиск живого ребра
  (`find_current_edge_spec`), при подтверждении добавить кэш/подпись; уже
  существующий `edge_indices` использовать для выборки рёбер; добавить
  длительность в stats.
- Бенчмарк-скрипт (вне CI, требует SketchUp): 100 `get_model_info` на одном
  соединении; 20 `create_component` в одном `batch` против 20 отдельных;
  один `fillet_edges` на кубе — время и число `softened_edges`.

### После закрытия очереди
- Продолжить основной роадмап: M4 → M5 → M6 → M7; M3b уже влит.
- Критерий выхода из текущей очереди: установленный плагин 0.7.0 проходит
  handshake, все новые багфиксы/тесты зелёные (Python + Ruby без новых падений),
  живой smoke по шагу 7 выполнен и записан в `docs/test-results-2026-12-31.md`.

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
- Приёмка на живой модели после M2: на настоящей модели котельной из SketchPipe,
  открытой в SketchUp, прогнать контрольный сценарий: создать компонент,
  скопировать линейным массивом, трансформировать (move/rotate), зайти в контекст
  (`open_context`) и отредактировать грань, отменить всё одним undo. Результат
  сверить со схемой SketchPipe. Выполняется через bridge (`dev_call.py` / MCP);
  если модель нужно открыть или сохранить — согласовать с пользователем.
  **M2 уже влит: это следующий пункт очереди — непрерывную реализацию приостановить
  до его выполнения, после него продолжить с M3.**
- Измерительные тулы: расстояние точка-точка (мировые мм), площадь грани, угол.
  Read-only, без undo-шага, включить в `READ_ONLY_TOOLS`. Цель — агент проверяет
  размерности после трансформаций (например, зазор радиатор–стена) без скриншотов
  и ручных вычислений.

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
- Приёмка на живой модели после M5: экспорт dwg/dxf/pdf из реальной модели,
  повторное открытие файла, перечитывание состава (правило про entityID),
  подтверждение целостности геометрии.

## M6. Остальное (4–6 дней)

- Теги: rename/delete/color/visible, `set_entity_layer`, папки тегов, штриховка.
- Атрибуты: get/set/list/delete attribute.
- Аннотации: текст, 3D-текст, размеры линейные/радиальные.
- Модель: единицы/точность, геолокация/север/оси, `get_statistics`, `purge_model`.
- Видимость: hidden/locked, isolate / hide rest.

## M7. Приёмка и hardening (в конце основного объёма)

- Чек-лист по каждому инструменту этапов 0–M6 на живой модели (реальная
  котельная или её копия), по одному инструменту за прогон, последовательно.
- Каждый найденный дефект фиксируется до исправления: `docs/bugs.md` с полями
  (тул, шаги воспроизведения, ожидаемое, фактическое) либо issue форка.
  Запрещено чинить «на лету» без записи — иначе к концу этапа не видно,
  что проверено, а что нет.
- Исправление по порядку: каждый багфикс сопровождается регрессионным тестом
  (Python или Ruby, где уместно) до перехода к следующему пункту.
- Итог этапа: таблица «тул → дата приёмки → результат (ок / баг → починено)»;
  Definition of Done — все тулы прошли живой чек-лист, `docs/bugs.md` пуст или
  все пункты закрыты, контрактные тесты зелёные.

## Дополнительные пункты (вне основного объёма)

1. **Пилот terse — выполнен (2027-01-01).** `terse gate -` на 10 реальных payload'ах с живой копии `smoke.skp` (terse-mcp 0.52.2): 7 массивов записей — 18.7–47.0% экономии cl100k-токенов, все 10 — `round-trip lossless: PASS` и независимая проверка `values_equal`; компактные JSON — 0% (passthrough), markdown — passthrough. В ядро зависимость не вшита, клиентские конфиги (OpenCode) не менялись. Подробности и таблица: [`docs/terse-pilot-2027-01-01.md`](terse-pilot-2027-01-01.md). Живое подключение `terse proxy -- magix-sketchup-mcp` к клиенту — опционально и выполняется вручную с бэкапом конфига.
2. **`scripts/dev_call.py` и dev-цикл без OpenCode.** Простой скрипт прямого вызова любого
   MCP-инструмента через Python-соединение (`get_connection` → `send_command`) для быстрой
   проверки без OpenCode. `kitsune-mcp` как зависимость не берём: Ruby-расширение он не
   перезагружает, а цикл правок Python-сервера закрывается скриптом, `pytest` и
   `examples/smoke_check.py`.
3. **Оптимизация `list_entities` — выполнено (2027-01-01).**
   `mcp_for_sketchup/mcp_for_sketchup/handlers/model.rb`, `list_entities`: сначала собираются
   лёгкие пары `[entity, type]` с фильтрацией по `types` и точным `total`, затем
   `slice(offset, limit)`, и только для строк страницы вычисляются `bbox_mm`, `length_mm` и
   `describe_placed` (placement/bbox). Порядок строк, `total`, `offset`, `truncated`,
   `concise` и контракт ответа сохранены; регрессия покрыта `test/test_model_list_entities.rb`
   (считает вызовы `bounds`/`length` и проверяет, что вне страницы дорогие поля не считаются).
   Оптимизация `collect_components`/`find_components` остаётся отдельной задачей: там действует
   принятое решение P-03 в `model.rb` о полном обходе ради точного `total`.
4. **Иерархия объектов и доставка правил агенту — запланировано (2027-01-01).**
   Проблема: агент после установки плагина не читает `AGENTS.md` из репозитория, а в
   `INSTRUCTIONS`/strategy prompt нет требования собирать объект в родительскую группу или
   компонент; в результате печь, стулья, столы, кухня и другая мебель остаются плоским
   списком верхнеуровневых групп-деталей, которые нельзя переместить/отредактировать одним
   объектом. План:
   - **Правило:** один логический объект (печь, стул, стол, шкаф, диван, кресло) — одна
     родительская группа или компонент с вложенными деталями; имя и тег — на родителе/
     экземпляре компонента, дети — на default layer (`Layer0`). Повторяющиеся объекты —
     компоненты (`ComponentDefinition` + экземпляры), уникальные — группы. Родитель — это
     контейнер сборки, а не замена булеву объединению: функциональные детали остаются
     замкнутыми монолитными solid'ами по `knowledge/solid_modeling.md`; одиночный простой
     solid не оборачивать в лишнюю группу. Не ломать осознанные плоские наборы
     (`Loft_*`, `Pavilion_*`, `Roof_*`, `Gazebo_*` и т. п.).
   - **Каналы доставки:** краткое правило в `src/sketchup_mcp/app.py` → `INSTRUCTIONS`;
     раздел «Object hierarchy» в `docs/knowledge-base.md` → `strategy_prompt.py` через
     `scripts/knowledge_sync.py --write`; новая тема `knowledge/hierarchy.md` с
     `kb-meta` (`checked: true`, триггеры EN/RU: assembly, group, component, furniture,
     chair, table, stove, cabinet, мебель, стул, стол, печь, шкаф, иерархия, вложенность)
     и строка в `knowledge/INDEX.md` → `guides_data.py` и `get_guide("hierarchy")`;
     одна строка в `AGENTS.md` (файл держать ≤80 строк) и раздел «После установки агент
     должен…» в `README.md` с примером стартового промпта и оговоркой, что клиент может не
     показать `INSTRUCTIONS` — тогда нужен явный `get_guide("hierarchy")` или prompt
     `sketchup_modeling_strategy`. Обновить счётчики тем (11 → 12) и затронутые тесты.
   - **Машинная проверка:** в `scripts/geometry_check.py` добавить opt-in профиль/фазу
     `structure` (`evaluate_hierarchy`): искать верхнеуровневые группы-детали без родителя
     по явной конвенции имён/списку суффиксов деталей (не по любому общему префиксу),
     проверять наличие детей у родителя и (настраиваемо) теги родителя/детей; существующие
     профили `winter-pavilion`, `gazebo`, `gazebo-final`, `loft`, `normative` не ломать.
     В `preflight.py` добавить только проверку наличия профиля и unit-тест чистой функции —
     живая геометрия в офлайн-preflight не проверяется.
   - **Тесты на дрейф правил:** обновить точный пин `INSTRUCTIONS` в `tests/test_app.py` и
     ключевые фразы; `tests/test_prompts.py` — фразы в `STRATEGY_TEXT`; `tests/test_knowledge.py`
     — новая тема и счётчик; `tests/test_geometry_check.py` — PASS/FAIL для
     `evaluate_hierarchy`, включая allowlist `Loft_*`/`Pavilion_*`/`Roof_*`/`Gazebo_*`.
     При необходимости — добавить в `get_guide` описание «for assemblies/furniture call
     get_guide("hierarchy") before building».
   - **Опциональные подсказки инструментов:** необязательное поле `hierarchy_warnings` в
     `get_model_info`/`state_snapshot` (только при подозрении на плоские детали, добавлять
     обратно совместимо) либо отдельная read-only проверка; не менять контракты существующих
     инструментов без тестов.
   - **Перепаковка уже построенной модели (`bs-60-75-model.skp`):** сделать копию; в
     Ruby-хелпере добавить `grp(name, tag, parent: nil)` и сборку повторяющихся объектов через
     компоненты; родительские группы `Печь-камин`, `Стул_*`, `Стол*`, `Диван`, `Кресло*`,
     `Кухня_*` собрать и перенести в них дочерние детали (API `Entities#add_group`/
     `add_instance` предварительно проверить через `ruby_api_lookup`); тег — на родителе,
     дети на `Layer0`; проверить `geometry_check --profile structure`, `summarize_scene` и
     `look`; закрывать SketchUp штатно, не `Stop-Process -Force`. Это отдельная задача после
     внедрения правил и валидатора.
5. **`measure_volume` с проверкой замкнутости и объём в `get_component_info` — запланировано (2027-01-01).**
   Проблема: `loft_profiles` возвращает `volume_mm3`, но для произвольных групп/компонентов
   объём и замкнутость получить нечем; валидатору solid-политики (closed solid, 0 мм³
   перекрытий) нужна проверяемая величина для любого объекта. План:
   - **Тул `measure_volume` (read-only, `handlers/geometry.rb`):** вход — один
     group/component instance; в MCP-обёртке использовать `id` по конвенции существующих
     `measure_area`/`measure_angle` (wire `id`, проверить маппинг с `entity_id` в задаче до
     реализации; массовый список id не принимать — `batch` сам повторит вызовы).
     Возврат: `{id, type: "group"|"component", volume_mm3|null, closed: bool, faces, edges}`.
   - **Замкнутость:** проверять только **собственную** геометрию контейнера
     (`entities.grep(Sketchup::Edge)`): каждое ребро должно иметь ровно 2 смежные грани
     (`edge.faces.length == 2`); рёбра с 0/1/>2 гранями, loose-рёбра и рёбра без граней дают
     `closed: false`. Без tolerance-мержа копланарных граней (считаем как есть). Вложенные
     группы/компоненты не обходить: родитель-сборка с дочерними объектами — не solid,
     `closed: false`/`volume_mm3: null` (объём детей измеряется отдельно). Учесть
     ограничение: несколько непересекающихся замкнутых оболочек в одной группе также
     проходят проверку «2 грани на ребро»; если политике нужен строго один solid, добавить
     отдельную проверку связности/`manifold?`, не смешивая с базовым `closed`.
   - **Объём:** `Sketchup::Group#volume` / `ComponentInstance#volume` (живьём в SketchUp
     2027 проверить через `ruby_api_lookup`/`describe_sketchup_type`; `Group#volume` на
     незамкнутой оболочке возвращает `-1`, это не объём); брать `abs`, переводить in³ → мм³
     (`25.4³`); при `closed == false` — строго `volume_mm3: null`. Если `closed == true`, но
     API вернул `<= 0`/sentinel — не отдавать отрицательный объём: fallback на signed volume
     по граням или `volume_mm3: null` с диагностикой; отдельно проверить масштабированный
     экземпляр компонента (учитывает ли `ComponentInstance#volume` трансформацию/scale).
   - **`get_component_info`:** добавить только `volume_mm3` и `closed` (аддитивно, без
     изменения существующих полей). **Не добавлять расчёт в общий `describe_component`/
     `describe_placed`**, потому что им пользуются `list_components`, `list_entities` и
     `get_selection` — объём на каждом ряду сломает ленивый `list_entities` и раздует
     ответы; вычислять поля только в `get_component_info` (после `describe_placed`).
   - **Wire/контракты:** `measure_volume` добавить в `READ_ONLY_TOOLS` и `ALLOWED_ARGS`/
     `call_handler` (`dispatch.rb`), в `annotations.py` — `_READ`, в `tools.py` — описание
     и `id`; обновить `tests/test_contract.py` (read-only ↔ Ruby), `tests/test_annotations.py`,
     `tests/test_tool_descriptions.py`, счётчики инструментов (108 → 109), README/KB и
     `docs/m7-full-checklist.md`; `knowledge_sync.py --write` обновит справочник.
   - **Тесты:** Ruby unit — куб 100 мм → `1_000_000 мм³` ±0.1%, `closed: true`;
     **исправить формулировку теста «куб со сквозным вырезом»:** корректный
     `boolean_operation(difference)` даёт замкнутый solid с тоннелем и должен быть
     `closed: true`, `volume = box − cutter`; для `closed: false` использовать открытую
     оболочку (снятая грань/ребро с одной гранью); reversed normals — тот же положительный
     объём; согласованность с `loft_profiles` (объём `measure_volume` == `volume_mm3` loft в
     пределах 0.1%); `get_component_info` сохраняет старые поля и добавляет новые только
     для group/component; live-smoke на реальной модели (куб, boolean-тоннель, открытая
     оболочка, reversed, loft); Python-контракты read-only/справочника.
   - **Дисциплина:** отдельный коммит `feat(mcp): measure_volume and volume in
     get_component_info`; VERSION bump (следующая версия после 0.18.0 — 0.19.0);
     `knowledge_sync.py --write`; QA — `pytest tests/ -q` и `ruby test/run_all.rb` в
     ASCII-копии; не делать массовый расчёт по списку id и не менять существующие контракты
     (новые поля `get_component_info` — только аддитивно).
6. **`mirror_entities` — зеркалирование по произвольной плоскости — запланировано (2027-01-01).**
   Проблема: существующий `transform_entities(mirror: "x"|"y"|"z")` умеет только отражать
   относительно оси через центр общего bbox и не гарантирует корректную ориентацию граней;
   для симметричных домов/конструкций нужно зеркало относительно произвольной плоскости с
   копированием или переносом. Новый тул не заменяет и не меняет контракт
   `transform_entities`; общую матричную/трансформационную логику можно вынести во внутренний
   helper, не трогая публичные аргументы. Новый обработчик — отдельный
   `handlers/mirror.rb` (не раздувать `geometry.rb`), подключить в `main.rb`/`dispatch.rb`.
   - **Вход:** `entity_ids` 1…500 уникальных id групп/компонентов (faces/edges — отказ
     -32602; родитель и потомок в одном вызове — отказ, чтобы не зеркалировать и не удалять
     дважды); `mode: "copy"` (по умолчанию) | `"move"`; `plane` — ровно один вариант:
     `{axis: "x"|"y"|"z", value: мм}`, `{point: [x,y,z], normal: [dx,dy,dz]}` (normal
     ненулевая, нормализуется; точка/координаты в world mm), либо
     `{through_ids: [id1,id2,id3]}` — три различные точки, за центроиды берутся центры
     world-bbox объектов; коллинеарность/совпадение точек → -32602. Лишние/смешанные формы
     плоскости и неизвестные аргументы отклонять. В MCP-схеме по возможности использовать
     `ids` по конвенции `copy_entities`/`transform_entities`; если требуется строго
     `entity_ids`, зафиксировать явный маппинг и тесты, не дублировать имена.
   - **Матрица:** отражение `p' = p - 2·((p−p0)·n)·n` (det = −1), а не `scale(-1)` только
     по оси; строить 4×4 `Geom::Transformation` с учётом порядка элементов API и проверять
     на точке: точки плоскости неподвижны, `p'` симметрична относительно плоскости, det −1.
     Переводить мм→дюймы на границе; для вложенных целей применять мировую матрицу через
     `F.conjugate`/parent placement, как в `copy_entities`/`transform_entities`.
   - **Копии и нормали:** создавать копии в контейнере источника, затем применять отражение.
     **Обязательно проверить живьём SketchUp 2027**, как ведёт себя отрицательный
     детерминант у Group/ComponentInstance и вложенных children: не делать безусловный
     `reverse!` всех граней, пока не подтверждено, что нормали действительно смотрят внутрь;
     для замкнутой оболочки критерий — положительный `volume`/`closed` (переиспользовать
     helper из `measure_volume`, п. 5; при его отсутствии — вынести общий helper объёма);
     для открытой оболочки сохранять согласованную ориентацию относительно исходной.
     **Компоненты:** `copy_entities` переиспользует определение компонента, поэтому
     переворачивать грани в общем определении нельзя — это испортит оригинал и другие
     экземпляры. Для зеркальной копии компонента (как и для групп) делать уникальное
     определение (`make_unique`/клон определения) и разворачивать грани только в нём; для
     вложенных компонентов с общим определением либо рекурсивно делать уникальные копии,
     либо отказать -32602 с понятным сообщением. Явно проверять
     `ComponentInstance` с `definition.instances.length > 1` и отказывать по правилу
     shared-редактирования (это строже, чем у `copy_entities`, где копии компонента делят
     определение — задокументировать).
   - **`mode="move"`:** сначала успешно создать все зеркала, затем удалить оригиналы
     (`delete_entities` с `ignore_missing=false`, в том же `Operation.run` — один undo-шаг);
     при любой ошибке откатывать всё. В `batch` запрещать `mirror_entities` с
     `mode="move"` (отдельная проверка аргументов в `Model.batch`, по аналогии с
     `BATCH_FORBIDDEN`/`eval_ruby`; код -32602), `mode="copy"` в batch разрешить; не
     полагаться на `$ref` к удалённым оригиналам.
   - **Возврат:** `{created: [id...], deleted: [id...] (пустой/отсутствует при copy),
     plane: нормализованное представление плоскости, mirrored_bbox_mm, closed_count,
     warnings}`; `closed_count` считает созданные зеркала с `closed == true`; `warnings`
     для открытых оболочек/неуникальных вложенных определений/прочих ограничений.
   - **Контракты/дисциплина:** `mirror_entities` — мутирующий тул (`annotations.py`
     destructive), `ALLOWED_ARGS`, `call_handler`, `tools.py`; обновить
     `tests/test_annotations.py`, `tests/test_tool_descriptions.py`, `tests/test_contract.py`,
     счётчики инструментов (108 → 111 после measure_volume и mirror или фактический
     следующий номер), README/KB, `knowledge_sync.py --write`, M7-чек-лист; VERSION bump
     (следующая версия после 0.18.0 — 0.19.0, либо следующая по очереди реализации после
     measure_volume); коммит `feat(mcp): mirror_entities tool`.
   - **Тесты:** Ruby: куб 0..100 зеркало по x=100 → копия 100..200, `closed=true`,
     `volume=1_000_000` ±0.1%; наклонная плоскость через `through_ids` с проверкой
     симметрии точки и det −1; `mode=move` — оригиналы удалены, один `undo` возвращает всё;
     shared-компонент → -32602; коллинеарные `through_ids` → -32602; face/edge и
     некорректная plane → -32602; `mode=move` в batch → -32602; `copy` в batch работает;
     вложенный/масштабированный/повёрнутый компонент; нормали и `closed` после зеркала;
     Python-контракты и smoke на живой модели. Не делать: зеркалирование face/edge
     напрямую, массовый список id сверх лимита, изменение старых контрактов и
     `transform_entities.mirror`.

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
