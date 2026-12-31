# MCP-сервер для SketchUp

[![test](https://github.com/zinin/sketchup-mcp2/actions/workflows/test.yml/badge.svg)](https://github.com/zinin/sketchup-mcp2/actions/workflows/test.yml)

> Подключите ИИ-клиент с поддержкой [Model Context Protocol](https://modelcontextprotocol.io/) к SketchUp для управления 3D-моделированием.

Этот репозиторий — **форк** проекта [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2) (который вырос из [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp)). Здесь расширены инструменты MCP, добавлены батч-транзакции, камера и сцены, экспорт/импорт, теги, штриховки, **ленивая база знаний**, **геометрический валидатор** и **единая библиотека процедурных текстур**.

Мост состоит из двух частей:

- **Python MCP-сервер** (`src/sketchup_mcp`, пакет `sketchup-mcp2`) — предоставляет ИИ-клиенту 98 типизированных инструментов по протоколу MCP.
- **Расширение SketchUp (Ruby)** в `mcp_for_sketchup/` — запускает TCP-сервер внутри SketchUp и применяет вызовы к живой модели.

## Витрина: беседка с мангальной печью — финальный тест по фото (31.12.2026)

<table>
<tr>
<td align="center" width="50%"><b>Референс</b><br><img src="benchmarks/gazebo-final/reference-gazebo.jpg" width="440" alt="Референсное фото беседки с мангальной печью"></td>
<td align="center" width="50%"><b>Результат в SketchUp</b><br><img src="benchmarks/gazebo-final/gazebo-reference-view.png" width="440" alt="Построенная беседка с ракурса референса"></td>
</tr>
</table>

Сквозной архитектурно-строительный тест: по прикреплённому фото через живой MCP-мост заново построена открытая деревянная беседка с мангальной печью — вальмовая кровля из дранки, каркас из бруса с подкосами и X-связями, планкен, ромбовидная решётка, кирпичная печь с клинчатой аркой, зонтом и нержавеющим дымоходом, стол со стульями, мощение, газон, туи, забор и садовые светильники.

- **1545 групп** (1504 по плану + 41 кастомная: 8 плит кровли, 7 клиновых камней, 4 накосных стропила, коньковый брус, 4 вальмовых колпака, 6 радиальных швов арки, 10 доборных кирпичей пазух, зонт), 20 батчей, 1783 внутренних вызова; геометрия **5.047 с** (**3.36 мс/деталь**), `save.ok: true`, `modified: false`, `errors: []`.
- **Кровля:** уклон 27°, свес 650 мм; 4 монолитных ската в два слоя (дранка 30 мм + настил 25 мм); накосные стропила и коньковый брус со скошенной верхней гранью в точности по низу кровли; 20 стропил + 18 боковых; вальмовые и коньковые колпаки; карнизные доски 40 × 240 мм; **булев вырез 450 × 450 мм** в двух слоях кровли под дымоход 360 × 360 мм; **4 оклада** в плоскости ската (угол 27°).
- **Кладка печи:** кирпич 250 × 120 × 65 мм, шов 10 мм, утоплен на 2 мм; **кирпичи — отдельные группы**, раствор только в швах (без сердечника); 3 кирпичных опоры 250 × 770 по 12 рядов, ниши с дровами (44 полена), полки и столешница из камня, 8 белокаменных кронштейнов; топка 760 мм с клинчатой аркой (7 камней `arch_voussoirs`, 6 радиальных швов 8 мм, 10 доборных кирпичей пазух); зонт-колпак 1470 × 790 → 400 × 400 мм; дымоход с бандажами и колпаком на 4 стойках.
- **Каркас:** 10 стоек 200 × 200 мм, ригели 200 × 240 мм; 20 угловых подкосов 90 × 90 мм; V-связь и X-связи; решётчатая панель из ромбовидных планок; полка с подвешенными инструментами.
- **Слои:** 27 логических слоёв + `Layer0`, назначены все 1545 групп (`missing: []`).
- **Валидатор `geometry_check.py`:** профиль `gazebo-final` — **6 PASS / 0 FAIL / 1 SKIP**: 16 стропил опираются на обвязку (±5 мм), конёк горизонтален (z-span 0.000), 4 накосных стропила в 4 квадрантах (разброс верха 0.000), 10 стоек на мощении (зазор 0.000), верх стоек и ригелей 2935.0 без разброса, стойки вертикальны; `openings` пропущен в демо-профиле.
- **Время:** от старта задания 19:23:12 до запуска финального прогона — **3662.9 с (61 мин 03 с)** (разбор фото, проектирование, два отладочных прогона и исправления), сам прогон — **24.2 с**.

**Файлы:** [`benchmarks/gazebo-final/`](benchmarks/gazebo-final/) · [`scripts/bench_gazebo_final.py`](scripts/bench_gazebo_final.py) · [отчёт](docs/gazebo-final-report-2026-12-31.md).

Дополнительные ракурсы: [печь крупным планом](benchmarks/gazebo-final/gazebo-bbq.png) · [кровля и дымоход](benchmarks/gazebo-final/gazebo-roof.png) · [общий вид](benchmarks/gazebo-final/gazebo-hero.png).

## Витрина: зимний павильон с мангальной печью — промежуточный бенчмарк (31.12.2026)

<table>
<tr>
<td align="center" width="50%"><b>Референс</b><br><img src="benchmarks/winter-pavilion/reference-winter-pavilion.png" width="440" alt="Референсное фото зимнего павильона"></td>
<td align="center" width="50%"><b>Результат в SketchUp</b><br><img src="benchmarks/winter-pavilion/winter-pavilion-reference-view.png" width="440" alt="Построенная модель с ракурса референса"></td>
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

Дополнительные ракурсы: [печь и интерьер](benchmarks/winter-pavilion/winter-pavilion-bbq.png) · [кровля и дымоходы](benchmarks/winter-pavilion/winter-pavilion-roof.png) · [общий вид](benchmarks/winter-pavilion/winter-pavilion-hero.png).

## Ленивая база знаний (без SQL)

Знания разнесены на короткое обязательное ядро и тематические файлы, которые агент читает **только по необходимости**:

- [`AGENTS.md`](AGENTS.md) — всегда загружаемое ядро (43 строки): единицы мм/градусы, undo, порядок приёмки, правило solid-моделирования, строительные инварианты и правило ленивой загрузки.
- [`knowledge/INDEX.md`](knowledge/INDEX.md) — маршрутизатор: задача/триггеры → нужная тема. Обычные задачи (геометрия, выбор, цвет, камера, экспорт) не требуют ни одной темы; конструктивные — 1–2 темы.
- Тематические файлы с метаданными `checked`, `rules`, `sources`: [solid_modeling](knowledge/solid_modeling.md), [roof](knowledge/roof.md), [walls](knowledge/walls.md), [openings](knowledge/openings.md), [foundation](knowledge/foundation.md), [site](knowledge/site.md), [floors](knowledge/floors.md), [heating](knowledge/heating.md), [loads](knowledge/loads.md), [textures](knowledge/textures.md).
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

- **Профили:** `gazebo-final` (demo: кровля беседки, стойки/ригели, проёмы), `winter-pavilion` (demo: кровля, стены, проёмы), `gazebo` (demo: опирание колонн на пол, балки, вертикальность), `normative` (проёмы включаются при наличии оконных групп).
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
- **Экспорт и импорт:** `export_scene` (skp/obj/dae/stl/png/jpg), `read_export_file`, импорт, открытие и сохранение.
- **Теги и метаданные:** слои/теги и папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки (SketchUp 2027).
- **Твердотельные операции:** булевы операции, фаски/скругления, «шип-паз», сглаживание криволинейных групп.
- **Инженерные улучшения:** `scripts/dev_call.py`, `scripts/mcp_probe.py`, `scripts/preflight.py`, `scripts/kb.py`, `scripts/geometry_check.py`, `scripts/texture_library.py`, `scripts/solid_model.py`, `rake plugin:build/install`, единый `VERSION` и база знаний с синхронизацией.
- **Всего 98 MCP-инструментов** — справочник и чек-лист в [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).

## Быстрый старт

### 1. Установить расширение SketchUp

1. Скачайте `.rbz` из **Releases** или возьмите `mcp_for_sketchup/mcp_for_sketchup_v0.11.0.rbz`.
2. **Window → Extension Manager → Install Extension**, выберите `.rbz`, перезапустите SketchUp.
3. **Extensions → MCP Server → Start Server** (`127.0.0.1:9876`).
4. **Extensions → MCP Server → Settings...** → **Copy** рядом с **MCP token**.

### 2. Установить Python-MCP-сервер

```bash
git clone https://github.com/MagixNvrsk/sketchup-mcp2.git
cd sketchup-mcp2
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
      "command": "C:\\path\\to\\sketchup-mcp2\\.venv\\Scripts\\sketchup-mcp2.exe",
      "env": { "SKETCHUP_MCP_TOKEN": "<токен из Settings>" }
    }
  }
}
```

Для Linux/macOS — `.venv/bin/sketchup-mcp2`. Вариант с `uv`:

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/sketchup-mcp2", "sketchup-mcp2"],
      "env": { "SKETCHUP_MCP_TOKEN": "<токен из Settings>" }
    }
  }
}
```

Примеры запросов: *«Создай стол 1200 × 800 × 760 мм, дуб»*, *«Покрась выбранный компонент в красный и подними на 100 мм»*, *«Экспортируй сцену в STL»*.

### 4. Сборка расширения из исходников

```bash
rake plugin:build     # -> mcp_for_sketchup/mcp_for_sketchup_v<version>.rbz
rake plugin:install   # сборка + установка в Plugins SketchUp, перезапустить SketchUp
```

`uv run python scripts/dev_call.py --doctor` покажет версии клиента/плагина и путь установки. Версия хранится в `VERSION`.

## Инструменты

| Категория | Инструменты |
|---|---|
| **Геометрия** | `create_component` (куб / цилиндр / конус / сфера), `delete_component`, `transform_component`, `transform_entities`, `offset`, `intersect`, направляющие |
| **Материалы** | `set_material`, `set_texture`, параметры рендера, стили |
| **Твердотельные операции** | `boolean_operation` (union / difference / intersection), `chamfer_edge`, `fillet_edge`, `create_mortise_tenon` |
| **Измерения** | расстояние, площадь грани, угол |
| **Камера и вид** | камеры, сцены, секущие плоскости, тени, `get_viewport_screenshot` |
| **Экспорт / импорт** | `export_scene` (skp / obj / dae / stl / png / jpg), `read_export_file`, импорт, открытие и сохранение |
| **Теги и модель** | слои/теги и папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки |
| **Инспекция** | `get_model_info`, `list_components`, `get_component_info`, `find_components`, `find_deep`, `list_entities`, `get_selection`, `get_version` |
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

**Расширение SketchUp** — **Extensions → MCP Server → Settings...**: Host/Port, MCP token (Copy/Regenerate), Log level (по умолчанию `WARN`), Enable Ruby evaluation (по умолчанию вкл.), Log to file (выкл.).

## Безопасность

- Доступ решает токен: 32 случайных байта в `MCPforSketchUp\auth_token` в `%APPDATA%` (macOS: `~/Library/Application Support/MCPforSketchUp/auth_token`); проверка через HMAC с nonce, токен не передаётся открытым текстом.
- Трафик не шифруется; между машинами используйте SSH-туннель, не открывайте порт в LAN.
- `eval_ruby` даёт полный доступ к файловой системе/сети/shell; включайте осознанно. При утечке токена нажмите **Regenerate**.
- После обновления проверьте **Enable Ruby evaluation** в Settings.
- Уязвимости — см. [SECURITY.md](SECURITY.md).

## Устранение неполадок

[Раздел Troubleshooting](docs/knowledge-base.md#troubleshooting): SketchUp недоступен, токен отсутствует/отклонён, `IncompatibleVersionError`, таймауты, зависание UI на больших запросах.

## Разработка и проверки

```bash
python scripts/kb.py check                 # ленивая база знаний и ядро AGENTS
python scripts/knowledge_sync.py --check   # база знаний, промпт, инструменты и каталог текстур
python scripts/preflight.py                # 5 проверок: версии, knowledge, kb, compile, dry-run
python scripts/preflight.py --tests        # + pytest
python scripts/preflight.py --live         # + живой probe SketchUp
python scripts/preflight.py --geometry     # + geometry_check (FAIL возможен на дефектной модели)
pytest tests/ -q                           # 354 passed, 1 skipped
ruby test/run_all.rb                       # Ruby-тесты; на Windows известный baseline 3 failures, 5 errors, 1 skip
```

- После правки `docs/knowledge-base.md`: `python scripts/knowledge_sync.py --write`.
- `scripts/preflight.py --help` — все режимы; `scripts/geometry_check.py --profile gazebo-final` — проверка итоговой беседки, `--profile winter-pavilion` — зимнего павильона.
- Карта развития: [`docs/roadmap.md`](docs/roadmap.md); правила для ИИ: [`AGENTS.md`](AGENTS.md), техническая база: [`docs/knowledge-base.md`](docs/knowledge-base.md).

## Лицензия

MIT — см. [`LICENSE`](LICENSE).

## Благодарности

- Форк создан от [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2), который основан на [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp) v0.0.1. Исходный проект переписан: новый протокол, токен-аутентификация, многоклиентский сервер, модульная архитектура, новые инструменты и тесты.
- Идея моста вдохновлена [**ahujasid/blender-mcp**](https://github.com/ahujasid/blender-mcp).
