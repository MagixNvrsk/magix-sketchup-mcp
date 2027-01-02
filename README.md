# MCP-сервер для SketchUp

[![test](https://github.com/MagixNvrsk/magix-sketchup-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/MagixNvrsk/magix-sketchup-mcp/actions/workflows/test.yml)

> Подключите ИИ-клиент с поддержкой [Model Context Protocol](https://modelcontextprotocol.io/) к SketchUp для управления 3D-моделированием.

Этот репозиторий — **форк** проекта [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2) (который вырос из [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp)). Здесь расширены инструменты MCP, добавлены батч-транзакции, камера и сцены, экспорт/импорт, теги, штриховки, **ленивая база знаний**, **геометрический валидатор**, **единая библиотека процедурных текстур**, DX-bootstrap и клиентский конфигуратор, маркерная геометрия контейнеров, capabilities-гейтинг по версиям SketchUp и инкрементальный `build_scene` v2.

Мост состоит из двух частей:

- **Python MCP-сервер** (`src/sketchup_mcp`, пакет `magix-sketchup-mcp`) — предоставляет ИИ-клиенту 114 типизированных инструментов по протоколу MCP.
- **Расширение SketchUp (Ruby)** в `mcp_for_sketchup/` — запускает TCP-сервер внутри SketchUp и применяет вызовы к живой модели.

> Полные артефакты бенчмарков (`.skp`, исходные PNG и текстуры) вынесены в архив [benchmarks-archive-2027-01-02.zip](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases/download/v0.25.0/benchmarks-archive-2027-01-02.zip); в репозитории оставлены облегчённые JPEG-превью, `results.json` и отчёты.

## Витрина: беседка с мангальной печью — финальный тест по фото (31.12.2026)

<table>
<tr>
<td align="center" width="50%"><b>Референс</b><br><img src="benchmarks/gazebo-final/reference-gazebo.jpg" width="440" alt="Референсное фото беседки с мангальной печью"></td>
<td align="center" width="50%"><b>Результат в SketchUp</b><br><img src="benchmarks/gazebo-final/gazebo-reference-view.jpg" width="440" alt="Построенная беседка с ракурса референса"></td>
</tr>
</table>

Сквозной архитектурно-строительный тест: по прикреплённому фото через живой MCP-мост заново построена открытая деревянная беседка с мангальной печью — вальмовая кровля из дранки, каркас из бруса с подкосами и X-связями, планкен, ромбовидная решётка, кирпичная печь с клинчатой аркой, зонтом и нержавеющим дымоходом, **мойка с рабочей зоной** (врезная чаша, гусиный смеситель, подвесные инструменты), стол со стульями, мощение, газон, туи, забор и садовые светильники. По замечаниям заказчика печь **развёрнута на 90° влево** вдоль левой стены (лицом в интерьер), дымоход выведен через левый скат, высота каркаса понижена до пропорций фото (верх обвязки 2435).

- **1493 группы** (1454 по плану + 39 кастомных: 8 плит кровли, 7 клиновых камней, 4 накосных стропила, коньковый брус, 4 вальмовых колпака, 6 радиальных швов арки, 8 доборных кирпичей пазух, зонт), 21 батч, 1816 внутренних вызовов; геометрия **6.791 с** (**4.67 мс/деталь**), `post_geometry` 1.218 с, `save.ok: true`, `modified: false`, `errors: []`.
- **Кровля:** уклон 27°, свес 650 мм; 4 монолитных ската в два слоя (дранка 30 мм + настил 25 мм); накосные стропила и коньковый брус со скошенной верхней гранью в точности по низу кровли; 22 лобовых + 16 боковых стропил; вальмовые и коньковые колпаки; карнизные доски 40 × 240 мм; **булев вырез 450 × 450 мм** в двух слоях левого ската под дымоход 360 × 360 мм; **4 оклада** в плоскости левого ската (−27° вокруг оси Y).
- **Кладка печи и мойка (вдоль левой стены):** кирпич 250 × 120 × 65 мм, шов 10 мм, утоплен на 2 мм; **кирпичи — отдельные группы**, раствор только в швах (без сердечника); стойка 750 × 2750 мм с 3 кирпичными опорами 250 × 640 по 13 рядов, ниши с дровами (**157 поленьев**), каменные полки и столешница 90 мм (верх 1100), 10 белокаменных кронштейнов и импостов; тело печи 600 × 1230 мм, 10 рядов, топка 580 мм со смещением (центр `y = 195`) с клинчатой аркой (7 камней `arch_voussoirs`, 6 радиальных швов 8 мм, 8 доборных кирпичей пазух); зонт-колпак 1220 × 590 → 380 × 380 мм (отм. 1905…2749.2); дымоход 360 × 360 мм до отм. 3350.3 с колпаком 500 × 500; **мойка:** проём 400 × 560 мм, врезная нержавеющая чаша глубиной 180 мм со сливом Ø90, гусиный смеситель (стойка, излив 300 мм, наконечник, рычаг), разделочная доска, 3 подвесных инструмента на левой стене (10 деталей).
- **Каркас:** 10 стоек 200 × 200 мм (верх 2435), ригели 200 × 240 мм; 20 угловых подкосов 90 × 90 мм; X-связи в обоих фронтальных пролётах и боковые X-связи; слева сплошной фартук из планкена до 2150, справа решётчатая панель из ромбовидных планок.
- **Слои:** 27 логических слоёв + `Layer0`, назначены все 1493 группы (`missing: []`).
- **Валидатор `geometry_check.py`:** профиль `gazebo-final` — **6 PASS / 0 FAIL / 1 SKIP**: 18 стропил опираются на обвязку (±5 мм), конёк горизонтален (z-span 0.000), 4 накосных стропила в 4 квадрантах (разброс верха 0.000), 10 стоек на мощении (зазор 0.000), верх стоек и ригелей 2435.0 без разброса, стойки вертикальны; `openings` пропущен в демо-профиле.
- **Время:** от старта задания 19:23:12 до запуска финального прогона r6 — **6118.6 с (1 ч 41 мин 59 с)** (разбор фото, проектирование, отладочные прогоны r1–r3, доработка r4–r6 по замечаниям), сам прогон — **28.5 с**.

**Файлы:** [`benchmarks/gazebo-final/`](benchmarks/gazebo-final/) · [`scripts/bench_gazebo_final.py`](scripts/bench_gazebo_final.py) · [отчёт](docs/gazebo-final-report-2026-12-31.md).

Дополнительные ракурсы: [печь крупным планом](benchmarks/gazebo-final/gazebo-bbq.jpg) · [кровля и дымоход](benchmarks/gazebo-final/gazebo-roof.jpg) · [общий вид](benchmarks/gazebo-final/gazebo-hero.jpg).

## Витрина: зимний павильон с мангальной печью — промежуточный бенчмарк (31.12.2026)

<table>
<tr>
<td align="center" width="50%"><b>Референс</b><br><img src="benchmarks/winter-pavilion/reference-winter-pavilion.jpg" width="440" alt="Референсное фото зимнего павильона"></td>
<td align="center" width="50%"><b>Результат в SketchUp</b><br><img src="benchmarks/winter-pavilion/winter-pavilion-reference-view.jpg" width="440" alt="Построенная модель с ракурса референса"></td>
</tr>
</table>

Сквозной архитектурный тест: по одному референсному фото через живой MCP-мост построен зимний павильон с мангальной печью — каменный цоколь, деревянный пол, каркас из бруса, панорамное остекление прозрачностью 90 %, вальмовая кровля с реальными вырезами под два дымохода, подшивка, стропила обоих скатов, отдельные слои и процедурные текстуры.

- **2693 детали**, 23 батча, 2864 внутренних вызова; геометрия **9.350 с** (**3.47 мс/деталь**), `save.ok: true`, `modified: false`, `errors: []`.
- **Рендер без X-ray:** `MaterialTransparency: true` оставляет прозрачным только стекло, `ModelTransparency: false` отключает общую прозрачность всей модели.
- **Булевы вырезы кровли:** два цельных каттера точно по габаритам труб (510 × 510 мм и 320 × 320 мм); `boolean_operation(difference)` выполнен для каждого пересекающегося слоя кровли — **8 вырезов**; оклады `Roof_Flashing` наклонены по уклону кровли (поворот `180° − 26°`) и огибают трубы по наружному габариту.
- **Кирпичная кладка:** кирпич 250 × 120 × 65 мм, шов 10 мм; кирпичи — отдельные группы, раствор `BBQ_Mortar__joint__…` заполняет **только швы** (без сплошного сердечника), утоплен на 2 мм от лица; монолитный каменный фундамент `Pavilion_Plinth__monolith` вместо пересекающихся полос и подушек.
- **Слои:** 29 логических слоёв + `Layer0`, назначены все 2693 группы (`missing: []`).
- **Валидатор `geometry_check.py`:** **7 PASS / 0 FAIL / 1 SKIP** — 26 стропил опираются на мауэрлаты (допуск ±5 мм, макс. заглубление кромки 3.94 мм), конёк горизонтален, 4 накосных стропила в 4 квадрантах, 4 стойки на монолитном фундаменте, верх стен и мауэрлаты без зазора, стойки вертикальны; `openings` пропущен в демо-профиле.
- **Снег:** убраны две неестественные белые полосы-заплатки на скатах; оставлены снег у карниза и на коньке.

**Файлы:** [`benchmarks/winter-pavilion/`](benchmarks/winter-pavilion/) · [`scripts/bench_winter_pavilion.py`](scripts/bench_winter_pavilion.py) · [итоговый отчёт](docs/final-pavilion-report-2026-12-31.md).

Дополнительные ракурсы: [печь и интерьер](benchmarks/winter-pavilion/winter-pavilion-bbq.jpg) · [кровля и дымоходы](benchmarks/winter-pavilion/winter-pavilion-roof.jpg) · [общий вид](benchmarks/winter-pavilion/winter-pavilion-hero.jpg).

## Ленивая база знаний (без SQL)

Знания разнесены на короткое обязательное ядро и тематические файлы, которые агент читает **только по необходимости**:

- [`AGENTS.md`](AGENTS.md) — всегда загружаемое ядро (52 строки): единицы мм/градусы, undo, порядок приёмки, правило solid-моделирования, строительные инварианты и правило ленивой загрузки.
- [`knowledge/INDEX.md`](knowledge/INDEX.md) — маршрутизатор: задача/триггеры → нужная тема. Обычные задачи (геометрия, выбор, цвет, камера, экспорт) не требуют ни одной темы; конструктивные — 1–2 темы.
- Тематические файлы (13 тем) с метаданными `checked`, `rules`, `sources`: [solid_modeling](knowledge/solid_modeling.md), [roof](knowledge/roof.md), [walls](knowledge/walls.md), [openings](knowledge/openings.md), [foundation](knowledge/foundation.md), [site](knowledge/site.md), [floors](knowledge/floors.md), [heating](knowledge/heating.md), [loads](knowledge/loads.md), [textures](knowledge/textures.md), [hierarchy](knowledge/hierarchy.md), [ruby_api](knowledge/ruby_api.md), [archetypes](knowledge/archetypes.md).
- `checked: true` — проверенные машинные правила (допуски геометрии); `checked: false` — черновики-заметки, которые **нельзя** использовать как пороги PASS/FAIL. Нормативные ссылки без проверки помечены в тексте как unverified.
- CLI без SQL: `python scripts/kb.py topics`, `get <topic>`, `rules <topic>`, `search <query>`, `check`.
- `docs/knowledge-base.md` остаётся техническим справочником по MCP/архитектуре/инструментам, а не обязательным чтением перед каждой задачей.

## Solid-моделирование и CSG

В ядро и [`knowledge/solid_modeling.md`](knowledge/solid_modeling.md) добавлены правила для сложных сборок из многих объёмов:

- **Монолитные объёмы по умолчанию**: фундаменты, стены, скаты кровли, оконные блоки, декор и арки — один замкнутый solid на функциональный компонент. Отдельные кирпичи — только по явному запросу.
- **Без пересечений объёмов**: объединение (`union`) для монолитов, вычитание (`difference`) для проёмов/вырезов, пересечение (`intersection`) для обрезки; временные cutters удаляются после операции.
- **Швы кладки — только в пустотах**: никакого сплошного растворного сердечника внутри кирпичей; раствор заполняет только швы или получается как `wall_envelope − bricks`.
- **Кровля из точных полигонов**: четыре плоскости вальмовой кровли, обрезка рядов и обрешётки по полигонам скатов, коньковые/hip-колпаки с посадкой на покрытие (без коэффициентов `1.03/0.98` и щелей).
- **Кирпичная арка**: настоящие клиновые камни (кольцевые сектора) с радиальными швами 8 мм на средней линии, нечётное число камней и замковый камень.
- **Монолитный фундамент**: кольцевая экструзия + union подушек, без перекрывающихся коробок.

Чистые геометрические примитивы для этих правил — в [`scripts/solid_model.py`](scripts/solid_model.py): `roof_plan_faces`, `roof_face_polygons_3d`, `roof_surface_z`, `clip_polygon_to_convex`, `roof_clipped_courses`, `arch_voussoirs`, `running_bond_layout`, `monolith_ring_spec`. Они покрыты тестами `tests/test_solid_model.py`.

> В итоговом прогоне павильона уже применены: монолитный фундамент, кладка с отдельными швами без сердечника и оклады дымоходов по уклону кровли. Полная перестройка на точные полигоны скатов и клиновые камни арки (через `solid_model.py`) — следующий этап.

## Геометрический валидатор

`scripts/geometry_check.py` проверяет **результат на живой модели** только типизированными MCP-вызовами (`find_components`, `list_entities`), без `eval_ruby`. Пороги берутся из проверенных тем `knowledge/` (`checked: true`). FAIL останавливает приёмку.

```bash
python scripts/geometry_check.py --profile winter-pavilion --phases roof,walls,openings
python scripts/geometry_check.py --profile winter-pavilion --json-out C:/skwork/geometry.json
# через preflight (опционально; на модели с дефектом может вернуть FAIL):
python scripts/preflight.py --geometry --geometry-profile winter-pavilion
```

- **Профили:** `gazebo-final` (demo: кровля беседки, стойки/ригели, проёмы), `winter-pavilion` (demo: кровля, стены, проёмы), `gazebo` (demo: опирание колонн на пол, балки, вертикальность), `loft`, `lathe`, `shell`, `structure`, `scene` (проверка закрытых тел / иерархии сцены), `normative` (проёмы включаются при наличии оконных групп).
- **Проверки:** опирание стропил на мауэрлат по нижней кромке (±5 мм; контакт ищется хотя бы с одним мауэрлатом в пролёте), горизонтальность конька, 4 накосных стропила в 4 квадрантах, стойки на фундаментах, верх стен/мауэрлаты без зазора, вертикальность стоек, посадка окон и отлив (нормативный профиль).
- **Ограничение:** точная осевая проверка накосных стропил в углах требует геометрии уровня граней; текущий MVP проверяет квадранты и разброс высот.
- **Негативные фикстуры:** `tests/test_geometry_check.py` проверяет, что заведомо парящее стропило/кривая стойка/проём с наложением дают FAIL.

## Единая библиотека текстур

- [`scripts/texture_library.py`](scripts/texture_library.py) — один stdlib-only модуль генераторов (PNG через `zlib`/`struct`, **без Pillow** и внешних ассетов) и каталог из **30 записей** с категорией, генератором, `repeat_mm`, назначением и параметрами.
- Зимний набор генерирует 23 файла, gazebo — 19, taj — 7; совпадающие имена (`grass.png`, `water.png`, `foliage.png`) имеют разные namespace-id в каталоге.
- `gazebo_textures.py`, `taj_textures.py`, `winter_textures.py` оставлены тонкими обёртками для совместимости с существующими бенчмарками — импорты не сломаны.
- `knowledge/textures.md` экспортируется из реестра; `knowledge_sync.py --write/--check` синхронизирует каталог, а тесты проверяют существование каждого генератора и детерминированность PNG.

## Что добавлено в форке

- **Батч-транзакции** `batch`: несколько вызовов в одном undo-шаге, ссылки `as` / `$ref`, откат всего батча при ошибке.
- **Расширенное моделирование:** `transform_entities` с копированием, массивами и зеркалированием, `offset`, `intersect`, направляющие, под-сущности и контексты, `make_unique`, `explode`, переименование и описания.
- **Измерения и проверки:** расстояние, площадь грани, угол; геометрический валидатор postconditions.
- **Материалы и текстуры:** `set_texture`, параметры рендера, стили, прозрачность, единая процедурная библиотека.
- **Камера и сцены:** камеры, сцены, секущие плоскости, тени, `get_viewport_screenshot`.
- **Обзор модели одним вызовом (`look`):** `viewport` (текущий вид), `angles` (до 6 авто-кадрированных ракурсов по `target_ids` или всей видимой геометрии), `plan` (ортографический вид сверху) или `scene_views` (read-only приёмка: `iso`, `front`, `right` + план одним вызовом); PNG-изображения, временный `shading`/RenderMode, камера восстанавливается, модель не изменяется.
- **Знания по запросу (`get_guide`, ресурс `sketchup://guide/{topic}`):** индекс 13 тем `knowledge/` и markdown-текст темы по требованию; генерируется из `knowledge/*.md` через `knowledge_sync.py --write`, работает без подключения к SketchUp.
- **Ruby API по требованию (`ruby_api_lookup`, `describe_sketchup_type`):** reflection-индекс 37 ключевых классов SketchUp/Geom (методы, `arity`, `parameters`, константы, суперкласс/наследование); неизвестное имя — подсказки; без сети и `eval_ruby`.
- **Pick и снимок состояния (`pick_entity`, `state_snapshot`):** выбор сущности в пикселях вьюпорта через `View#pick_helper` (id/имя/тип и путь) и лёгкий read-only снимок модели с diff «до/после» между вызовами.
- **Журнал активности (`activity_log`):** постоянные observers SketchUp (транзакции, сущности, выделение) пишут события в кольцевой буфер; правки через MCP помечаются `origin: "mcp"`, правки пользователя в UI — `origin: "user"`; курсор `since_seq`, read-only, повтор безопасен.
- **Плагины Claude Code и Codex:** манифесты в `integrations/claude/magix-sketchup-mcp/` и `integrations/codex/` (запуск `uvx --from magix-sketchup-mcp==<версия>`), маркетплейс `.claude-plugin/marketplace.json`; тест синхронизации `tests/test_plugin_manifests.py`.
- **MCP-ресурсы:** `sketchup://model`, `sketchup://object/{id}`, `sketchup://material/{name}` и `sketchup://guide/{topic}`.
- **Компактная сводка сцены (`summarize_scene`):** одна строка на объект с выбором `fields`, фильтром `query`, `root=id` для спуска в контейнер, `limit`/`offset` и `truncated`; тяжёлые поля (`bbox`, `children`, `materials`, `topology`) считаются только для возвращаемой страницы.
- **Опциональный safe-mode для `eval_ruby`:** `SKETCHUP_MCP_SAFE_MODE=1` — статическая проверка кода (Ripper AST, иначе deny-list по токенам): запрещены eval/system/обратные кавычки/require/запись файлов/сеть/exit/ObjectSpace; это защита MCP-пути от prompt injection, не песочница (по умолчанию выкл.).
- **Context log:** `SKETCHUP_MCP_CONTEXT_LOG=1` — локальный JSONL только с именами и размерами `tools/list` и вызовов (без аргументов и содержимого).
- **Автоматические процессные правила R10a/c/d/e:** MCP `instructions` сервера и промпт `sketchup_modeling_strategy` передают агенту правила компактных ходов, разделения моделирования и публикации, укрупнённой гранулярности сцены и сверки с фото до публикации.
- **Экспорт и импорт:** `export_scene` (skp/obj/dae/stl/png/jpg), `read_export_file` (включая `.json`), импорт, открытие и сохранение.
- **Ортогональный план (`export_plan_projection`):** read-only JSON-геометрия плана сверху (мировые мм, эффективная видимость тегов и папок тегов, полные цепочки трансформаций, отверстия граней, контуры CCW/CW, фильтры `z_range_mm` / `tag_filter` / `include_hidden` / `max_entities`) и/или параллельный PNG вида сверху без `eval_ruby` и без изменения модели.
- **Теги и метаданные:** слои/теги и папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки (SketchUp 2027).
- **Твердотельные операции:** булевы операции, фаски/скругления, «шип-паз», сглаживание криволинейных групп; `shell_entities` v2 (сечения, кольцевые/открытые крышки, `ends=rings|open`), `lathe_profile` (тело вращения), `sweep_profile` с переменным `scale` вдоль пути.
- **Декларативная сборка сцен (`build_scene` v2):** спецификация `scene-spec-v1` (`docs/scene-spec-v1.md`), универсальные архетипы, группы/массивы, материалы и детерминированная сборка; атрибуты узлов `spec_node_id/spec_name/spec_type/build_seq`, `node_map` (лимит 5000), `spec_state`/`spec_hash`, режим `mode="increment"` по `node_id` (`added/updated_transform/updated_params/removed/unchanged`), offline-валидатор и прогноз `scripts/scene_check.py --predict --previous old.json`, профиль `geometry_check.py --profile scene`; лимиты глубины и узлов проверяются до мутаций модели.
- **DX и надёжность контракта (0.26.0):** `scripts/bootstrap.ps1` (обследование SketchUp, установка `.rbz`, `uv`-окружение, запуск, doctor/smoke, `-Check`), `scripts/client_config.py` (`multitool|opencode|claude|codex|manual`, `--check`, UTF-8 без BOM), маркерные рёбра контейнеров (`marker: false` отключает, `marker_edge` возвращается), Python-валидаторы входа с `-32602` и `hint`, `capabilities`/version-gating (`hatching` и `tag_folders` — SketchUp 2027+; см. `knowledge/versions.md` и `docs/clients.md`), 16 тем ленивой базы знаний.
- **Инженерные улучшения:** `scripts/dev_call.py`, `scripts/bootstrap.ps1`, `scripts/client_config.py`, `scripts/quickstart.ps1`, `scripts/install_plugin.ps1`, `scripts/build_plugin.py`, `scripts/diagnose-sketchup.ps1`, `scripts/mcp_probe.py`, `scripts/preflight.py`, `scripts/kb.py`, `scripts/geometry_check.py`, `scripts/scene_check.py`, `scripts/texture_library.py`, `scripts/solid_model.py`, CI-релиз `.github/workflows/release.yml`, `rake plugin:build/install` (legacy), единый `VERSION` и база знаний с синхронизацией.
- **Ленивый `list_entities`:** фильтрация и `total` считаются по лёгким парам сущность/тип, а `bbox_mm`, `length_mm` и `describe_placed` вычисляются только для строк возвращаемой страницы (`test/test_model_list_entities.rb`).
- **Всего 114 MCP-инструментов** — справочник и чек-лист в [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md); подключение клиентов — [`docs/clients.md`](docs/clients.md).

## Быстрый старт

### 0. Bootstrap одной командой (Windows, рекомендуется)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Check   # только диагностика
.\.venv\Scripts\python.exe scripts\client_config.py --client multitool --out sketchup-mcp.json
.\.venv\Scripts\python.exe scripts\client_config.py --client multitool --check --config путь\к\конфигу.json
```

Bootstrap находит рабочую версию SketchUp с реальным `SketchUp.exe`, скачивает последний `.rbz` из GitHub Releases (signed, иначе unsigned с предупреждением), ставит расширение, создаёт `.venv` через `uv` по `.python-version`, запускает SketchUp с `SKETCHUP_MCP_AUTOSTART=1`, ждёт порт 9876 и выполняет `dev_call.py --doctor` + smoke `get_model_info`. Генератор конфигурации пишет UTF-8 без BOM и не встраивает значение токена; рецепты для Мультитула и других клиентов — в [`docs/clients.md`](docs/clients.md).

### 1. Установить расширение SketchUp

1. Скачайте `.rbz` из **Releases** (подписанный — основной; неподписанный CI-артефакт помечается `-unsigned`) или соберите его без Ruby командой `python scripts/build_plugin.py` → `mcp_for_sketchup/mcp_for_sketchup_v<version>.rbz`.
2. **Window → Extension Manager → Install Extension**, выберите `.rbz`, перезапустите SketchUp.
3. **Extensions → MCP Server → Start Server** (`127.0.0.1:9876`) или включите **Settings... → Start MCP server automatically when SketchUp opens** (по умолчанию выключено).
4. **Extensions → MCP Server → Settings...** → **Copy** рядом с **MCP token**.

### 2. Установить Python-MCP-сервер

```bash
git clone https://github.com/MagixNvrsk/magix-sketchup-mcp.git
cd magix-sketchup-mcp
python -m venv .venv
# Windows:
.venv\Scripts\python -m pip install -e .
# Linux/macOS:
# .venv/bin/python -m pip install -e .
```

### 3. Подключить к MCP-клиенту

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "C:\\path\\to\\magix-sketchup-mcp\\.venv\\Scripts\\magix-sketchup-mcp.exe",
      "env": { "SKETCHUP_MCP_TOKEN": "<токен из Settings>" }
    }
  }
}
```

Для Linux/macOS — `.venv/bin/magix-sketchup-mcp`. Вариант с `uv`:

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/magix-sketchup-mcp", "magix-sketchup-mcp"],
      "env": { "SKETCHUP_MCP_TOKEN": "<токен из Settings>" }
    }
  }
}
```

Примеры запросов: *«Создай стол 1200 × 800 × 760 мм, дуб»*, *«Покрась выбранный компонент в красный и подними на 100 мм»*, *«Экспортируй сцену в STL»*.

### После установки агент должен…

Сервер передаёт краткое правило иерархии объектов в MCP `instructions`: один логический объект (печь, стул, стол, шкаф, диван) — одна родительская группа или компонент с вложенными деталями; имя и тег на родителе, дети на `Layer0`; повторяющиеся объекты — компоненты, уникальные — группы. Некоторые клиенты не показывают `INSTRUCTIONS`, поэтому в промпте можно явно попросить: *«Перед сборкой мебели вызови get_guide("hierarchy") или прочитай промпт sketchup_modeling_strategy»*. Пример стартового промпта: *«Спроектируй стол 1200 × 800 × 760 мм как один объект с ножками и столешницей; сначала вызови get_guide("hierarchy")»*.

### 4. Сборка расширения из исходников

```bash
python scripts/build_plugin.py        # -> mcp_for_sketchup/mcp_for_sketchup_v<version>.rbz (без Ruby)
powershell -File scripts\install_plugin.ps1  # установка в активную версию SketchUp + бэкап, затем перезапуск
```

`uv run python scripts/dev_call.py --doctor` покажет версии клиента/плагина и путь установки. Версия хранится в `VERSION`.

### 5. Быстрый старт на Windows одним скриптом

```powershell
powershell -ExecutionPolicy Bypass -File scripts\quickstart.ps1
```

Скрипт создаёт/переиспользует `.venv`, ставит пакет `pip install -e .`, собирает `.rbz` через `scripts/build_plugin.py` и устанавливает его через `scripts/install_plugin.ps1` (без rake), запускает SketchUp **видимым окном** (`Start-Process -WindowStyle Normal`) с автозапуском сервера для этого запуска (`SKETCHUP_MCP_AUTOSTART=1`), ждёт токен и порт `9876`, затем выполняет `dev_call.py --doctor` и smoke `get_model_info`. Токен нигде не печатается. Полезные параметры: `-NoLaunch` (только установка и проверка уже запущенного SketchUp), `-SkipInstall`, `-SketchUpPath`, `-Port`, `-TimeoutSec`, `-ClientConfig <path>` (с бэкапом обновить блок `mcpServers.sketchup` в JSON-конфиге клиента; без него конфиг не трогается).

**Видимое окно обязательно для вьюпорта.** Не запускайте SketchUp из скрытой фоновой консоли или сервиса: процесс унаследует `SW_HIDE`, MCP может отвечать, но окно останется скрытым, а вьюпорт после показа — белым/чёрным (OpenGL-контекст создан для скрытого окна; `ShowWindow` задним числом не помогает). Запускайте из интерактивного рабочего стола, например `Start-Process "C:\Program Files\SketchUp\SketchUp 2027\SketchUp\SketchUp.exe" -WindowStyle Normal`. Проверка окружения:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\diagnose-sketchup.ps1 -RunDoctor
```

Диагностика проверяет версию установленного плагина, наличие `%APPDATA%\MCPforSketchUp\auth_token`, видимость окна SketchUp (`IsWindowVisible`), порт `9876` и по флагу `-RunDoctor` — живой `dev_call.py --doctor`.

### 6. Прямой вызов без MCP-клиента (`dev_call.py`)

```powershell
.\.venv\Scripts\python.exe scripts\dev_call.py --list
.\.venv\Scripts\python.exe scripts\dev_call.py --doctor --use-local-token
.\.venv\Scripts\python.exe scripts\dev_call.py get_model_info --use-local-token
.\.venv\Scripts\python.exe scripts\dev_call.py eval_ruby --args-file args.json --use-local-token --timeout 600
```

- `--use-local-token` читает токен из `%APPDATA%\MCPforSketchUp\auth_token` (Windows; на macOS/Linux — `Application Support`/`~/.config`), `--token-file FILE` — из явного файла; токен не выводится. Можно и по-старому задать `SKETCHUP_MCP_TOKEN`.
- `--timeout` перекрывает `SKETCHUP_MCP_TIMEOUT` на один запуск; для массовых `eval_ruby` удобно 600 с.
- Скрипт сам настраивает UTF-8 для stdout/stderr на Windows, поэтому `PYTHONIOENCODING=utf-8` больше не нужен.
- `dev_call.py` принимает MCP-имена (`get_model_info`, `eval_ruby`) и wire-имена; сложные аргументы на Windows надёжнее передавать через `--args-file` в UTF-8.

### 7. Имена инструментов и регистрация в MCP-клиенте

В сервере нет префикса `sketchup_` у имён инструментов: это `get_model_info`, `list_components`, `loft_profiles`, `eval_ruby` и т. д.; `sketchup` — имя сервера в `mcpServers`. Для Мультитула сервер подключается в разделе [Настройки → Инструменты → MCP](multitool-settings://connectors?find=MCP); `opencode.json` — конфиг OpenCode с другой схемой, это не то же самое место. Если инструменты не появились: проверьте, что сервер запущен (`diagnose-sketchup.ps1`), токен передан в `SKETCHUP_MCP_TOKEN`, команда запуска указывает на установленный `.venv\Scripts\magix-sketchup-mcp.exe` (или `uvx magix-sketchup-mcp==<версия>`), клиент перезапущен. Фактический список имён: `scripts\dev_call.py --list`.

### 8. Открыть существующий `.skp`, камера, стиль и сохранение

- Открытие: типизированный `open_model(path=..., force=false)` отказывается при несохранённых изменениях; `force=true` — только осознанно. Сохранение: `save_model` / `save_as`.
- Камера: `set_camera` или прямой `Sketchup::Camera.new(eye, target, up)` + `view.camera = ...`, `view.refresh`; `Sketchup.send_action('viewIso:')` асинхронен и возвращает старую камеру сразу.
- Стиль: после изменения `rendering_options`/стиля вызовите `m.styles.update_selected_style` перед сохранением, иначе изменения не попадут в `.skp`.
- Превью: только `look`, `get_viewport_screenshot` или `View#write_image`; скриншоты рабочего стола/`PrintWindow` для скрытого или проблемного окна могут быть пустыми.
- Завершение: сохраните/закройте модель и завершите SketchUp штатно (`UI.start_timer(0.5, false) { Sketchup.quit }`), а не `Stop-Process -Force`: принудительное завершение может оставить диалог ошибки лицензии.

Шаблон Ruby-примитивов для `eval_ruby`/бенчмарков: [`examples/ruby/primitives.rb`](examples/ruby/primitives.rb) (`ensure_tag`, `ensure_material`, `box`, `slab`, `prism`, `cyl_z`; входные размеры в мм).

## Инструменты

| Категория | Инструменты |
|---|---|
| **Геометрия** | `create_component` (куб / цилиндр / конус / сфера), `delete_component`, `transform_component`, `transform_entities`, `offset`, `intersect`, направляющие |
| **Материалы** | `set_material`, `set_texture`, параметры рендера, стили |
| **Твердотельные операции** | `boolean_operation` (union / difference / intersection), `chamfer_edge`, `fillet_edge`, `create_mortise_tenon` |
| **Измерения** | расстояние, площадь грани, угол |
| **Камера и вид** | камеры, сцены, секущие плоскости, тени, `get_viewport_screenshot`, `look` (viewport / angles / plan / scene_views одним вызовом) |
| **Экспорт / импорт** | `export_scene` (skp / obj / dae / stl / png / jpg), `read_export_file`, импорт, открытие и сохранение |
| **Теги и модель** | слои/теги и папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки |
| **Инспекция** | `get_model_info`, `list_components`, `get_component_info`, `find_components`, `summarize_scene`, `pick_entity`, `state_snapshot`, `ruby_api_lookup`, `describe_sketchup_type`, `find_deep`, `list_entities`, `get_selection`, `get_version` |
| **Знания и ресурсы** | `get_guide` (индекс 13 тем / текст темы), MCP-ресурсы `sketchup://guide/{topic}`, `sketchup://model`, `sketchup://object/{id}`, `sketchup://material/{name}` |
| **Транзакции** | `batch`, `undo`, `redo` |
| **Escape hatch** | `eval_ruby` — только когда типизированных инструментов недостаточно; в валидаторе не используется |

- Длины — в **мм**, углы — в **градусах**, координаты и `bbox_mm` — мировые.
- Каждый изменяющий вызов — один шаг Undo; редактирование общего компонента/группы запрещено.
- MCP-промпт `sketchup_modeling_strategy` знакомит клиента с соглашениями проекта.
- Ruby-рецепты — в [базе знаний](docs/knowledge-base.md#sketchup-ruby-cookbook-eval_ruby).

## Настройка

**MCP-сервер** — переменные окружения:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `SKETCHUP_MCP_TOKEN` | — | Токен из Settings расширения (**Copy**). Обязателен |
| `SKETCHUP_MCP_HOST` | `127.0.0.1` | Адрес расширения |
| `SKETCHUP_MCP_PORT` | `9876` | TCP-порт |
| `SKETCHUP_MCP_TIMEOUT` | `60` | Таймаут вызова, с; держите больше 30 с (chamfer/fillet откатывается через 30 с) |
| `SKETCHUP_MCP_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARN` / `ERROR` |
| `SKETCHUP_MCP_SAFE_MODE` | `0` | `1` — статическая проверка кода `eval_ruby` на стороне плагина (не песочница) |
| `SKETCHUP_MCP_CONTEXT_LOG` | `0` | `1` — локальный JSONL с размерами `tools/list` и вызовов, без аргументов и содержимого |
| `SKETCHUP_MCP_CONTEXT_LOG_FILE` | `<tempdir>/sketchup_mcp_context.jsonl` | Путь файла context log |

**Расширение SketchUp** — **Extensions → MCP Server → Settings...**: Host/Port, MCP token (Copy/Regenerate), Log level (по умолчанию `WARN`), Enable Ruby evaluation (по умолчанию вкл.), Start MCP server automatically when SketchUp opens (по умолчанию выкл.; переменная `SKETCHUP_MCP_AUTOSTART=1/true` или `0/false` перекрывает на один запуск), Log to file (выкл.).

## Безопасность

- Доступ решает токен: 32 случайных байта в `MCPforSketchUp\auth_token` в `%APPDATA%` (macOS: `~/Library/Application Support/MCPforSketchUp/auth_token`); проверка через HMAC с nonce, токен не передаётся открытым текстом.
- Трафик не шифруется; между машинами используйте SSH-туннель, не открывайте порт в LAN.
- `eval_ruby` даёт полный доступ к файловой системе/сети/shell; включайте осознанно. При утечке токена нажмите **Regenerate**.
- `SKETCHUP_MCP_SAFE_MODE=1` включает статическую проверку кода `eval_ruby` (Ripper AST или deny-list по токенам): она сдерживает prompt-injected код в MCP-пути, но **не является песочницей** — динамический вызов и непредусмотренные конструкции проверку обходят.
- После обновления проверьте **Enable Ruby evaluation** в Settings.
- Уязвимости — см. [SECURITY.md](SECURITY.md).

## Устранение неполадок

[Раздел Troubleshooting](docs/knowledge-base.md#troubleshooting): SketchUp недоступен, токен отсутствует/отклонён, `IncompatibleVersionError`, таймауты, зависание UI на больших запросах.

## Разработка и проверки

```bash
python scripts/kb.py check                 # ленивая база знаний и ядро AGENTS
python scripts/knowledge_sync.py --check   # база знаний, промпт, инструменты и каталог текстур
python scripts/preflight.py                # 6 проверок: версии, knowledge, kb, structure, compile, dry-run
python scripts/preflight.py --tests        # + pytest
python scripts/preflight.py --live         # + живой probe SketchUp
python scripts/preflight.py --geometry     # + geometry_check (FAIL возможен на дефектной модели)
pytest tests/ -q                           # 483 passed, 1 skipped (0.26.0)
ruby test/run_all.rb                       # Ruby-тесты; на Windows 1161 runs, 5859 assertions, 0 failures, 0 errors, 1 skip (POSIX modes)
```

- После правки `docs/knowledge-base.md`: `python scripts/knowledge_sync.py --write`.
- `scripts/preflight.py --help` — все режимы; `scripts/geometry_check.py --profile gazebo-final` — проверка итоговой беседки, `--profile winter-pavilion` — зимнего павильона.
- Карта развития: [`docs/roadmap.md`](docs/roadmap.md); правила для ИИ: [`AGENTS.md`](AGENTS.md), техническая база: [`docs/knowledge-base.md`](docs/knowledge-base.md).

## Релизная сборка

Текущая версия — `0.26.0` (единый `VERSION` для Python-пакета и плагина; версия продублирована в `pyproject.toml`, `src/sketchup_mcp/__init__.py`, `mcp_for_sketchup/mcp_for_sketchup.rb`, `mcp_for_sketchup/mcp_for_sketchup/core/compat.rb`, интеграционных манифестах и `uv.lock`).

Опубликованный релиз: [GitHub Releases v0.26.0](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases/tag/v0.26.0) и [PyPI magix-sketchup-mcp 0.26.0](https://pypi.org/project/magix-sketchup-mcp/0.26.0/). В релизе: `mcp_for_sketchup_v0.26.0-signed.rbz` (Trimble-signed, 46 `.rbe` + `mcp_for_sketchup.susig`, 731 254 байта, SHA-256 `2C6A7D3B4B9AFDF88112962D9DC350222EFAC41300A7A50C33D621268393D39D`), wheel и sdist 0.26.0.

```powershell
# Python: wheel + sdist в dist/
uv build --out-dir dist
uvx twine check dist/*

# SketchUp-плагин: .rbz в mcp_for_sketchup/ (без Ruby)
python scripts/build_plugin.py
```

Ожидаемые артефакты 0.26.0: `dist/magix_sketchup_mcp-0.26.0-py3-none-any.whl`, `dist/magix_sketchup_mcp-0.26.0.tar.gz`, `mcp_for_sketchup/mcp_for_sketchup_v0.26.0-signed.rbz`. Для публикации в Releases `.rbz` подписывается через Trimble signing service (неподписанный файл не публикуется) — см. [`docs/release.md`](docs/release.md). Перед публикацией прогоняются `pytest tests/ -q`, `ruby test/run_all.rb`, `preflight.py` и живой smoke. Live smoke 0.25.0 (SketchUp 2027): `examples/smoke_check.py` 28/28 PASS плюс адресные проверки `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings` и `sweep_profile scale`; для 0.26.0 пройдены pytest/Ruby/preflight и CI release, подписанный Trimble `.rbz` приложен к релизу; живой smoke 0.26.0 не перепрогонялся.

## Метаданные

- Автор/издатель форка в метаданных MCP-сервера и плагина: **Magix** (`pyproject.toml` → `authors`, `mcp_for_sketchup/mcp_for_sketchup.rb` → `ext.creator`).
- Исходный проект и обязательные копирайты/атрибуция сохранены в [`LICENSE`](LICENSE), [`NOTICE`](NOTICE) и разделе «Благодарности».

## Лицензия

MIT — см. [`LICENSE`](LICENSE).

## Благодарности

- Форк создан от [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2), который основан на [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp) v0.0.1. Исходный проект переписан: новый протокол, токен-аутентификация, многоклиентский сервер, модульная архитектура, новые инструменты и тесты.
- Идея моста вдохновлена [**ahujasid/blender-mcp**](https://github.com/ahujasid/blender-mcp).
