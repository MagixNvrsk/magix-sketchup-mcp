# Роадмап переноса идей ahujasid/mcp-for-blender в sketchup-mcp2

Дата: 2026-01-01. Статус на 2027-01-01: P0 (R1, R2) и P1 (R3–R6) — в 0.13.0–0.14.0 (коммит bb08066); P2 (R7, R8: `pick_entity`, `state_snapshot`) и ресурсы R9 (`sketchup://model`, `sketchup://object/{id}`, `sketchup://material/{name}`, `sketchup://guide/{topic}`; mentions и MCP App отложены — зависят от клиента) — в 0.15.0; R6 follow-up (сокращение описаний) и гайд по Ruby API (`knowledge/ruby_api.md`) выполнены; R10b — dry-run `post_geometry` в `bench_pavilion_final.py`; **0.16.0** — хвост R8 (постоянные observers и `activity_log`), R10a/c/d/e закреплены в `AGENTS.md`; R9 mentions/MCP App ждут поддержки клиента; манифесты Claude Code/Codex (`plugin.json`/`.mcp.json`, маркетплейсы, тест синхронизации версий) — в 0.16.0.

### Остатки (реестр на 2027-01-01)

| Пункт | Статус | Что осталось |
|---|---|---|
| R8-хвост: observers, «что изменил пользователь» | **сделано в 0.16.0** | `activity_log` + постоянные наблюдатели; см. R8 ниже |
| R9: mentions и MCP App (живой вьюпорт) | **заблокировано клиентом** | делать только при появлении API поддержки в Multitool; ресурсы `model`/`object`/`material`/`guide` уже есть |
| R10a, R10c, R10d, R10e | **в `AGENTS.md` (0.16.0) и автоматически в MCP `instructions` + промпте (0.17.0)** | правила приходят агенту при подключении; отдельного кода не требуют |
| `plugin.json`/`.mcp.json` (Claude Code/Codex) | **сделано в 0.16.0** | манифесты в `integrations/`, маркетплейс `.claude-plugin/marketplace.json`, тест `tests/test_plugin_manifests.py` |
Источник: https://github.com/ahujasid/mcp-for-blender (ветка `main`; изучены `addon.py`, `src/blender_mcp/server.py`,
`blender_scripts.py`, `guides.py` и `guides/*.md`, `safe_mode.py`, `context_log.py`, `addon_manager.py`,
`setup_cli.py`, `update_cli.py`, README и ключевые тесты).
Наша сторона: sketchup-mcp2 0.12.0 — FastMCP, 99 типизированных инструментов, MIT.

> **Лицензия.** mcp-for-blender до версии 2.3.4 (commit `6105436`) выходил под MIT; начиная с 2.4.0 — GPL-3.0.
> Наш проект распространяется под MIT, поэтому из репозитория переносим **идеи, интерфейсы и приёмы**, а не
> GPL-код; код MIT-версий допустим с сохранением атрибуции.

## 1. Контекст: почему Blender-тест оказался быстрее

| | Blender (gazebo по фото) | SketchUp (gazebo-final) |
|---|---:|---:|
| Итог до результата | **544,7 с (9 мин 05 с)** | **6147 с (1 ч 42 мин 27 с)** |
| Активная работа | ~9 мин | ~53 мин (паузы после лимита шагов — 37:53, ещё 12:00 — ход-объяснение, закончившийся лимитом) |
| Живые прогоны | 1 цикл + правка кровли | 6 прогонов (r1–r3 до публикации, r4–r6 после замечаний) |
| Объектов в сцене | 68 объектов / 57 мешей, 18 коллекций; 1169 кирпичей внутри мешей | 1493 отдельные группы, 28 слоёв |
| Инструменты MCP | ~14 основных (ядро — `execute_blender_code` + `look`) | 99 типизированных |
| Помимо модели | `.blend`, 3 рендера, timing-лог | валидатор, pytest, preflight, knowledge_sync, отчёт, README, чек-лист, коммит, пуш |

Выводы: разрыв даёт не скорость обмена (у нас геометрия r6 — 6,79 с, весь прогон 28,5 с), а **организация
работы**: число шагов агента на этап, дешёвая визуальная проверка одним вызовом, отсутствие обрывов по
лимиту шагов, более крупная гранулярность сцены и меньший объём обязательных процедур вокруг модели.

## 2. Что можно позаимствовать: инвентаризация mcp-for-blender

| № | Приём | Где в репозитории | Суть | Что это даёт нам |
|---|---|---|---|---|
| 1 | `execute_blender_code` | `server.py:910`, `addon.py:2674` | Один универсальный инструмент исполнения кода в приложении: stdout + ошибка с `exception_type`/`message`/`traceback`, таймаут 180 с, защита от `SystemExit` и factory reset | Наш `eval_ruby` уже есть, но без backtrace и без статической проверки |
| 2 | `look` | `server.py:1697`, `blender_scripts.py:212` | Единый визуальный инструмент: режимы `viewport`/`camera`/`angles`/`frames`/`image`; `shading` (`rendered`/`material`/`solid`/`wireframe`/`xray`); `target`, до 6 ракурсов или `[x,y,z]`, `distance`, `max_size` 768 (clamp 200…2000); автокадр по bbox; все изменённые настройки восстанавливаются | Главный кандидат: сейчас визуальная проверка — отдельные вызовы `get_viewport_screenshot`/`render_png` с ручными ракурсами |
| 3 | `get_scene_info` | `server.py:779`, `blender_scripts.py:47` | Компактная сводка «одна строка на объект» с выбором полей (`fields`), `query`, `root`, `limit`; дефолтные поля — `location,size,children,hidden` | Наши `get_model_info`/`list_components`/`find_components` не дают выбрать поля и часто возвращают лишнее |
| 4 | Guides по запросу | `guides.py`, `guides/*.md` (7 тем: animation, bpy, level-design, materials, retopology, rigging, scene) | Знание лежит в файлах и грузится только при вызове `get_guide(topic)`; без темы — индекс с summary. В текущем `main` регистрация инструмента и `guide://`-ресурсов отключена комментарием (`server.py`, около строки 2946: «switched off while evals measure…») — берём модель, а не факт включённости | У нас 10 тем в `knowledge/` доступны только через CLI `kb.py` и один MCP-промпт `sketchup_modeling_strategy`; MCP-потребитель (Claude Desktop) знания по требованию не видит |
| 5 | `safe_mode.py` | `safe_mode.py` (46 КБ) | Опциональный AST-allowlist для кода (`BLENDER_MCP_SAFE_MODE=1`): запрет `eval/exec/open`, dunder-лестницы, `os/sys/subprocess/socket`, handlers/timers, `register_class`; threat model — prompt injection из метаданных ассетов; честно указано, что это защита MCP-пути, а не песочница | Наш `eval_ruby` имеет только вкл/выкл в настройках (гейт), но не проверяет код |
| 6 | Интроспекция API | `bpy_api_lookup` (`addon.py:2897`), `describe_node_type` (`addon.py:2778`) | Поиск по API и описание типа с дефолтами/свойствами — без угадывания и без версионных сюрпризов | Для SketchUp: `ruby_api_lookup`/`describe_sketchup_type` через Ruby reflection ( методы, арность, константы) |
| 7 | Наблюдение за пользователем и состоянием | `get_world_state_snapshot` (`addon.py:2310`), `drain_human_activity` (`2103`), `pick_viewport_object` (`2614`), `list_scene_items` (`2063`), `get_object_info` (`2466`) | Снимок мира, «что изменил человек с прошлого вызова», выбор объекта по координатам вьюпорта, компактный поиск по сцене | У нас пользователь может править модель между вызовами; сейчас есть только `get_selection`/`modified?` |
| 8 | Версии, установка, обновление | `addon_manager.py` (`EXPECTED_ADDON_PROTOCOL_VERSION = 23`), `setup_cli.py`, `update_cli.py` | Аддон вшит в пакет; `install-addon`; рукопожатие с проверкой протокола; понятные сообщения «аддон устарел / не умеет X»; `update` и фоновая проверка PyPI раз в 24 ч | У нас есть `compat.rb`/`IncompatibleVersionError`, `package.rb`, `preflight.py`, но нет автообновления и CLI-мастера установки |
| 9 | `context_log.py` | `context_log.py` | Опциональный локальный JSONL (`BLENDER_MCP_CONTEXT_LOG=1`): только имена и размеры `tools/list` и `tools/call`, без аргументов и содержимого | У нас 99 описаний инструментов и промпт 7992 символа — нужен замер, сколько это занимает у клиента |
| 10 | Тесты контрактов | `tests/test_tool_schemas.py`, `test_look_max_size_clamp.py`, `test_server_instructions.py`, `test_addon_compat.py` | Проверка, что `default=null` принимает `null`; clamp `max_size` на всех путях; инструкции сервера не разъехались; совместимость протоколов | Берём как идеи регрессионных тестов |
| 11 | MCP resources и mentions | `server.py:3004+`, `search_mentions` | `blender://object/{name}`, `material`, `collection`; `@`-упоминания объектов | Зависит от клиента; у нас ресурсов нет вообще |
| 12 | Мелкие приёмы | `server.py:116-121`, `_app_error`, `LOOK_RETIRED`, `_script_context` | Понятный текст таймаута («Blender didn't answer within 180 s — likely still busy»), подсказки для устаревших режимов, аккуратные ошибки валидации параметров | Дешёвые улучшения UX |

## 3. Gap-анализ sketchup-mcp2

| Направление | Уже есть | Чего нет / что улучшить |
|---|---|---|
| Исполнение кода | `eval_ruby` с гейтом в настройках; конвертация `SystemExit` в ошибку `-32603` (`handlers/eval.rb`) | Нет backtrace в ошибке (только `Класс: сообщение`), нет опционального статического валидатора |
| Визуальная проверка | `get_viewport_screenshot` (`max_size` 64…2000, default 800; `view_preset` current/front/back/left/right/top/bottom/iso; `zoom_extents`; `style` default/shaded/hidden_line/wireframe; `restore_view`); `export_plan_projection` PNG (ортогональный вид сверху) | Нет одного вызова на несколько ракурсов (contact sheet / несколько изображений), кадрирования по `target`, `distance`, `xray`/`rendered`-режимов, режима `image` |
| Сводка и поиск | `get_model_info`, `list_components`, `find_components` (пагинация, `truncated`), `list_entities`, `get_selection` | Нет выбора полей (`fields`), `root`/`query`/`limit` в одной компактной сводке |
| Знания | `knowledge/` 10 тем + `docs/knowledge-base.md`, CLI `scripts/kb.py`, MCP-промпт `sketchup_modeling_strategy` | Нет MCP-инструмента `get_guide` и ресурсов `sketchup://guide/{topic}` |
| Интроспекция API | `eval_ruby` (гатед) | Нет `ruby_api_lookup` / `describe_sketchup_type` |
| Безопасность | Вкл/выкл `eval_ruby` в настройках плагина | Нет статической проверки кода (safe mode) |
| Контекст | FastMCP, `strategy_prompt.py` | Нет замера размера tools/list и результатов (context log) |
| Установка/версии | `compat.rb`, `IncompatibleVersionError`, `package.rb`, `preflight.py`, `get_version` | Нет CLI doctor/update, авто-проверки обновлений, сообщений «плагин не умеет X» |
| Ресурсы MCP | Только tools + 1 prompt | Нет resources (`object`/`material`/`guide`), mentions, MCP Apps-вьюпорта |

## 4. Роадмап

### P0 — первая волна (максимальный эффект на скорость)

#### R1. `look` для SketchUp: визуальная проверка одним вызовом (оценка 3–5 дней)
- **Заимствуем:** инструмент `look` (`server.py:1697`, `blender_scripts.py:212`).
- **Что сделать:** read-only инструмент `look` в `src/sketchup_mcp/tools.py` + `handlers/look.rb` (подключение в
  `main.rb`, `dispatch.rb`: `ALLOWED_ARGS`, `READ_ONLY_TOOLS`).
  Параметры MVP: `mode` (`viewport|camera|angles|plan`), `views` (до 6: `front/back/left/right/top/three_quarter`
  или `[x,y,z]`), `target` (id/имя/группа), `distance`, `shading` (`rendered|shaded|hidden_line|wireframe|xray`
  через `RenderMode` 0–6), `max_size` (768 по умолчанию, clamp 200…2000).
- **Реализация:** автокадр по мировому bbox видимого/выбранного; для `angles` — временная камера на каждый
  ракурс, `view.write_image`; вернуть все ракурсы одним `CallToolResult` (несколько `ImageContent` + текстовый
  блок с именами), «склейку» в один лист добавить позже (Python-зависимостей не добавляем).
  Восстановление камеры/RenderMode/стиля в `ensure` — учесть найденный баг `Camera#height` (см. `restore_camera`
  в `handlers/plan.rb`). `model.modified?` не меняется.
- **Критерии приёмки:** один вызов даёт N ракурсов; камера до/после совпадает (как в smoke `export_plan_projection`);
  неизвестный `mode` → `-32602` со списком; clamp `max_size`; Python-тест, Ruby-тест, живой smoke.

#### R2. Диагностика `eval_ruby` и таймаутов (оценка 0,5–1 день)
- **Заимствуем:** формат ошибки `execute_blender_code` (тип/сообщение/traceback текстом) и `RESPONSE_TIMEOUT`-сообщение.
- **Что сделать:** в `handlers/eval.rb` к сообщению об ошибке добавлять `e.backtrace.first(15)`; сохранить
  конвертацию `SystemExit` в `-32603` (уже есть); тест «ошибка содержит backtrace и класс», «`exit` не убивает
  SketchUp». В `connection.py` — понятный текст таймаута («SketchUp не ответил за N с — возможно, занят;
  проверьте зависший диалог или увеличьте SKETCHUP_MCP_TIMEOUT»), если сейчас он менее информативный.
- **Критерии приёмки:** тесты зелёные; сообщение об ошибке читается без JSON-обёрток.

### P1 — знания по запросу, сводка, безопасность

#### R3. Guides/knowledge on demand (оценка 1–2 дня)
- **Заимствуем:** `guides.py` + `guides/*.md` + ресурсы `guide://` (модель «знание грузится по требованию»).
- **Что сделать:** инструмент `get_guide(topic=None)` — без темы возвращает индекс 10 тем `knowledge/` с
  summary, с темой — тело файла, неизвестная тема — список доступных. Плюс MCP-ресурс
  `sketchup://guide/{topic}`. Единый источник — `knowledge/*.md`; `kb.py` и `knowledge_sync.py` не ломать.
  В `strategy_prompt` добавить одну строку про `get_guide` вместо разрастания текста.
- **Критерии приёмки:** `get_guide()` → 10 тем; `get_guide("roof")` → текст темы; `pytest`/`preflight`/
  `knowledge_sync --check` зелёные.

#### R4. Компактная сводка модели с выбором полей (оценка 1–2 дня)
- **Заимствуем:** `get_scene_info` (`fields`, `query`, `root`, `limit`, одна строка на объект).
- **Что сделать:** расширить `get_model_info`/`find_components` или добавить `summarize_scene(fields=…,
  query=…, root=…, limit=…)`; дефолтные поля — минимальные (`name,type,bbox,hidden,tag`); выбор полей
  `location/size/children/children_count/materials/topology`, `root` — id контейнера, `query` — подстрока.
- **Критерии приёмки:** ответ на 1493 группы не раздувает контекст (лимит строк, `truncated`); drill-down
  через `get_component_info`/`list_entities` работает по id из сводки.

#### R5. Опциональный safe-mode для `eval_ruby` (оценка 3–5 дней)
- **Заимствуем:** `safe_mode.py` (allowlist/deny-by-default, честная граница «только MCP-путь»).
- **Что сделать:** флаг `SKETCHUP_MCP_SAFE_MODE=1` (env или настройка плагина). Проверка Ruby-кода: если в
  встроенном Ruby SketchUp доступен `Ripper` — разбор AST, иначе deny-list по токенам. Запрещать:
  `eval/instance_eval/class_eval/module_eval`, `system`/`exec`/`spawn`/обратные кавычки/`%x`/`IO.popen`,
  `require/load` внешних файлов, запись/удаление файлов, `Socket`/`Net::HTTP`, `exit/exit!/abort/at_exit`,
  `ObjectSpace`. Разрешить обычный код SketchUp API. Сообщение об отказе — с причиной и что переписать.
- **Критерии приёмки:** тесты: опасные сниппеты отклоняются, геометрия/материалы/камера проходят; по умолчанию
  режим выключен; в документации прямо указано, что это защита от prompt-injection в MCP-пути, а не песочница.

#### R6. Context log и экономия контекста (оценка 0,5 дня)
- **Заимствуем:** `context_log.py` (`BLENDER_MCP_CONTEXT_LOG=1`, JSONL, только имена и размеры, без содержимого).
- **Что сделать:** тот же принцип для sketchup-mcp2: писать в локальный файл размеры `tools/list` и результатов
  вызовов; замерить, сколько занимают 99 описаний и `strategy_prompt` (7992 символа), и по результатам сократить
  дубли и длинные описания.
- **Критерии приёмки:** лог пишется только при включённом env; аргументы/содержимое не попадают.

### P2 — интроспекция API и наблюдаемость

#### R7. `ruby_api_lookup` / `describe_sketchup_type` (оценка 2–3 дня)
- **Заимствуем:** `bpy_api_lookup`, `describe_node_type`.
- **Что сделать:** плагинный reflection-индекс (`instance_methods`, `arity`, `parameters`, константы
  `Sketchup::*`) + поиск по имени/подстроке: `ruby_api_lookup("pushpull")` → сигнатура и класс;
  `describe_sketchup_type("Sketchup::Face")` → методы/константы/родитель. Без сети и без `eval_ruby`.
- **Критерии приёмки:** не менее 30 ключевых классов в индексе; неизвестное имя → подсказки; read-only.

#### R8. Снимок состояния и «что изменил пользователь» (оценка 3–5 дней, по необходимости)
- **Заимствуем:** `get_world_state_snapshot`, `drain_human_activity`, `pick_viewport_object`.
- **Что сделать:** `pick_entity(x_mm, y_mm, …)` через `View#pick_helper`; лёгкий снимок состояния модели
  (entities, modified?, активные правки) и сравнение «до/после» между вызовами; полноценные observers —
  отдельным тикетом.
- **Сделано в 0.15.0:** `pick_entity`, `state_snapshot` (снимок + diff «до/после»).
- **R8-хвост (сделано в 0.16.0):** постоянные наблюдатели SketchUp (`ModelObserver`, `EntitiesObserver`,
  `SelectionObserver`, `AppObserver`) пишут события в кольцевой буфер в памяти с происхождением `mcp`/`user`
  (вызовы MCP помечаются в `Dispatch`); read-only инструмент `activity_log(origin, since_seq, limit)` отдаёт
  счётчики и события после курсора `since_seq` (без сброса состояния, повтор с тем же курсором возвращает ту же страницу). Ошибка в наблюдателе не выходит в UI.
- **Критерии приёмки:** снимок не меняет модель; pick возвращает id/имя/тип; `activity_log` видит правки
  пользователя отдельно от вызовов MCP, наблюдатели не ломают UI при ошибках, буфер ограничен.

### P3 — ресурсы MCP и интеграции (зависит от клиента)

#### R9. Resources, mentions, MCP Apps (оценка 2–4 дня, при поддержке клиента)
- Ресурсы `sketchup://model`, `sketchup://object/{id}`, `sketchup://material/{name}`, `sketchup://guide/{topic}`;
  поиск упоминаний; живой вьюпорт как MCP App — только если это поддерживает Multitool-клиент.
- **Сделано в 0.15.0:** четыре ресурса (`model`, `object`, `material`, `guide`).
- **Осталось (ждёт поддержки клиента):** mentions (`search_mentions`/`@`-упоминания) и MCP App вьюпорта.
  Начинать только при появлении соответствующего API в клиенте Multitool; до этого не реализовывать.

### P0 (процесс) — не из репозитория, но без этого скорость не вырастет

- **R10a. Не упираться в лимит шагов.** В нашем тесте два обрыва дали 37:53 паузы и ещё 12:00 хода-объяснения
  (~49% времени). Дробить работу на компактные ходы, не смешивать моделирование, объяснение и публикацию в одном ходе,
  стремиться к автопродолжению после лимита на уровне платформы.
- **R10b. Dry-run должен покрывать `post_geometry`.** `NameError: tex_mortar` (r1) живой прогон ловил только после
  старта; добавить прогон кастомной геометрии в dry-run/юнит-тест.
- **R10c. Разделить моделирование и публикацию.** Отчёт, README, чек-лист и коммит — отдельный этап после приёмки
  модели; в Blender-задаче repo-этапа не было вовсе.
- **R10d. Гранулярность.** Там, где не нужна пер-групповая разметка, объединять кирпичи/раствор/дрова в меши
  (в Blender 1169 кирпичей — внутри 57 мешей, у нас 1493 отдельные группы).
- **R10e. Проверка по фото до публикации.** Ориентация печи/мойки и состав узлов сверяются с фото до запуска
  публикации; в нашем тесте это дало цикл r4–r6.
- **Статус R10 на 2027-01-01:** R10b выполнен (dry-run `post_geometry`); R10a, R10c, R10d, R10e закреплены
  как процессные правила в `AGENTS.md` (раздел «Process (R10)») и с 0.17.0 автоматически передаются агенту
  в MCP `instructions` (1171 символ) и в секции `# 10. Process rules` промпта `sketchup_modeling_strategy` (9507 символов).

## 5. Сводка приоритетов

| # | Инициатива | Приоритет | Оценка | Зависимости |
|---|---|---|---|---|
| R1 | `look`: один вызов — несколько ракурсов | P0 | 3–5 д | reuse `handlers/view.rb`, `restore_camera` |
| R2 | Backtrace в `eval_ruby`, текст таймаута | P0 | 0,5–1 д | — |
| R10 | Процессные меры (лимиты шагов, dry-run, гранулярность) | P0 | орг. | платформа/регламент |
| R3 | `get_guide` + ресурсы `sketchup://guide/{topic}` | P1 | 1–2 д | `knowledge/*.md` |
| R4 | Компактная сводка с `fields/query/root/limit` | P1 | 1–2 д | Ruby-хендлеры |
| R5 | Safe-mode для `eval_ruby` | P1 | 3–5 д | проверить `Ripper` в Ruby SketchUp |
| R6 | Context log | P1 | 0,5 д | — |
| R7 | `ruby_api_lookup` / `describe_sketchup_type` | P2 | 2–3 д | плагин, reflection |
| R8 | Снимок состояния, pick, human activity | P2 | 3–5 д | сделано в 0.15.0 (`pick_entity`, `state_snapshot`) |
| R8-хвост | Observers и `activity_log` | P2 | 1–2 д | сделано в 0.16.0 |
| R9 | Resources/mentions/MCP Apps | P3 | 2–4 д | ресурсы — 0.15.0; mentions/MCP App — поддержка клиента (Multitool) |

## 6. Риски и ограничения

- **Лицензия:** GPL-3.0 в mcp-for-blender с 2.4.0 — только идеи/интерфейсы, независимая реализация; MIT-код
  версий ≤ 2.3.4 допустим с атрибуцией.
- **Зависимости:** Python-сторона sketchup-mcp2 — stdlib + mcp/pydantic; PIL/numpy не вводить. Возврат
  нескольких изображений делаем через несколько `ImageContent` в одном `CallToolResult`.
- **Совместимость FastMCP:** в `tools.py` есть примечание, что `list[Image | str]` ломал регистрацию на
  mcp 1.27/1.30 — новый `look` проверить на обоих floor-клиентах.
- **Восстановление камеры:** `Camera#height` перспективной камеры сбрасывается при подмене камеры (уже
  исправлено в `handlers/plan.rb::restore_camera`); в `look` использовать тот же подход.
- **Ruby в SketchUp:** наличие `Ripper` не проверялось — при отсутствии fallback на deny-list по токенам с
  пометкой «эвристика».
- **Версионный пол:** любой новый инструмент поднимает минорную версию на обеих сторонах (см. `docs/roadmap.md`).

## 7. Что не переносить

- Telemetry/trajectory в Supabase (`telemetry.py`, `trajectory.py`) — внешняя инфраструктура и приватность;
  достаточно локального opt-in context log.
- Платные генераторы и внешние каталоги (Poly Haven, Sketchfab, Poly Pizza, Tripo, Meshy, Hyper3D, World Labs,
  Nano Banana, MiniMax, RenderBoy) — не относятся к ядру SketchUp-MCP.
- Произвольное исполнение кода как основной режим по умолчанию — у нас приоритет типизированных инструментов и
  гейт `eval_ruby`; Blender-подход берём только как дополнительные удобства (safe mode, traceback, `look`).

## 8. Агентские файлы и инструкции mcp-for-blender: что переносить

В ahujasid/mcp-for-blender нет `AGENTS.md`/`CLAUDE.md`/`SKILL.md`. Агентские материалы там такие:

- **`SERVER_INSTRUCTIONS`** (`server.py:355–383`) — короткая инструкция модели при подключении: начинать с
  `get_addon_status` и `get_scene_info`; не искать шейдер-ноды по имени (локализация) — по типу; не хардкодить
  enum-значения — читать их; цвет материала — на входах шейдера, а не в `diffuse_color`; «`look` — это как ты
  видишь работу, используй сколько нужно; изображения остаются в разговоре, поэтому меньший `max_size` экономит
  контекст»; активы/генерация — только по запросу; `render_cloud` — сначала спросить пользователя.
- **`guides.py` + `guides/*.md`** — 7 тем (animation, bpy, level-design, materials, retopology, rigging, scene) с
  front-matter `title`/`summary`; индекс с summary; загрузка по требованию (`get_guide(topic)`) и ресурсы
  `guide://`; в текущем `main` регистрация выключена комментарием «switched off while evals measure…» — берём
  механику, не тексты. Тематика и код — Blender (`bpy`/`bmesh`), для SketchUp нерелевантны; лицензия GPL-3.0 —
  тексты не копировать.
- **Плагинные манифесты** (`.claude-plugin/marketplace.json`, `integrations/claude/…/plugin.json` + `.mcp.json`,
  `integrations/codex/…`, `tests/test_claude_plugin.py`) — упаковка дистрибутива для Claude Code/Codex (пин
  колеса, `uvx --from`, `tool_timeout_sec: 600`), а не инструкции агенту.

**Что перенести:**

1. **P0, в `strategy_prompt`/`INSTRUCTIONS`** — отдельные правила-идеи (переформулировать под SketchUp, не
   копировать текст): «изображения остаются в разговоре → меньший `max_size` дешевле» (в описание
   `get_viewport_screenshot`/будущего `look` и в стратегию); «не угадывать имена и enum — читать через
   `list_*`/`get_rendering_options`/`list_styles`/`get_version`» (частично уже есть в «Known traps»); «все
   временно изменённые настройки камеры/стиля восстанавливаются» — писать в описании инструмента.
2. **P1, R3** — перенести интерфейс «знания по требованию»: `get_guide(topic)` + ресурсы
   `sketchup://guide/{topic}` и front-matter `summary`-индекс (как в `guides.py`), источник — наши
   `knowledge/*.md` (10 тем). Содержимое Blender-гайдов не переносить.
3. **P2** — по образцу `guides/bpy.md` (версионная совместимость, introspection, контекст операций) написать
   собственный гайд «Writing Ruby that works on any SketchUp»: проверять версию через `get_version`, читать
   константы/энумы вместо хардкода, оборачивать правки в `model.start_operation`/`commit_operation`, помнить о
   локализации имён. Факты сверить с Ruby API SketchUp перед публикацией.
4. **Поставка в Claude Code/Codex (сделано в 0.16.0)** — формат `plugin.json`/`.mcp.json` (запуск через
   `uvx --from magix-sketchup-mcp==<версия>`) и тест синхронизации версий манифестов с версией пакета:
   `.claude-plugin/marketplace.json`, `integrations/claude/magix-sketchup-mcp/`, `integrations/codex/`,
   `tests/test_plugin_manifests.py`. `.mcp.json` в `integrations/` исключены из правила `.gitignore` для
   локальных манифестов.

**Что не переносить:** тексты 7 Blender-гайдов и `SERVER_INSTRUCTIONS` целиком (Blender-специфика, GPL-3.0);
плагинные манифесты/маркетплейс/relay; privacy/telemetry/terms. `AGENTS.md` и `knowledge/INDEX.md` у нас уже
свои (43 строки + 10 тем), их структура ближе к задаче, чем блендеровские гайды.
