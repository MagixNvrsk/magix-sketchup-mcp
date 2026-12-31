# MCP-сервер для SketchUp

[![test](https://github.com/zinin/sketchup-mcp2/actions/workflows/test.yml/badge.svg)](https://github.com/zinin/sketchup-mcp2/actions/workflows/test.yml)

> Подключите ИИ-клиент с поддержкой [Model Context Protocol](https://modelcontextprotocol.io/) к SketchUp для управления 3D-моделированием.

Этот репозиторий — **форк** проекта [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2) (который, в свою очередь, вырос из [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp)). Здесь расширены инструменты MCP, добавлены батч-транзакции, камера и сцены, экспорт/импорт, теги, штриховки, проверки и бенчмарки.

Мост состоит из двух частей:

- **Python MCP-сервер** (`src/sketchup_mcp`, пакет `sketchup-mcp2`) — предоставляет ИИ-клиенту типизированные инструменты по протоколу MCP.
- **Расширение SketchUp (Ruby)** в `mcp_for_sketchup/` — запускает TCP-сервер внутри SketchUp и применяет вызовы к живой модели.

## Витрина: зимний павильон с мангальной печью (31.12.2026)

<table>
<tr>
<td align="center" width="50%"><b>Референс</b><br><img src="benchmarks/winter-pavilion/reference-winter-pavilion.png" width="440" alt="Референсное фото зимнего павильона"></td>
<td align="center" width="50%"><b>Результат в SketchUp</b><br><img src="benchmarks/winter-pavilion/winter-pavilion-reference-view.png" width="440" alt="Построенная модель с ракурса референса"></td>
</tr>
</table>

Сквозной архитектурный тест: по одному референсному фото через живой MCP-мост построен зимний павильон с мангальной печью — каменный цоколь, деревянный пол, каркас из бруса, панорамное остекление прозрачностью 90 %, вальмовая кровля с реальными вырезами под два дымохода, подшивка, стропила обоих скатов, обрешётка, отдельные слои и процедурные текстуры.

- **1679 деталей**, 17 батчей, 1846 внутренних вызовов; геометрия **4.180 с** (**2.49 мс/деталь**), сохранение `.skp` подтверждено (`ok: true`).
- **Булевы вырезы кровли:** два цельных каттера точно по габаритам труб (510 × 510 мм и 320 × 320 мм); `boolean_operation(difference)` выполнен для каждого пересекающегося слоя кровли — **8 вырезов**.
- **Кирпичная кладка:** кирпич 250 × 120 × 65 мм, шов 10 мм, каждый кирпич — отдельная группа; раствор утоплен, шов читается только между кирпичами.
- **Исправленные узлы:** стойки стоят на каменных подушках-фундаментах, доски пола с вырезами вокруг стоек; стол опирается на ножки; дверцы тумбы не пробивают столешницу; доски кровли обрезаны по коньку; кровля опирается на мауэрлаты и стропила; подшивка с четырёх сторон; в дровницах и топке — брёвна-цилиндры; решётки на стальной опорной раме; верхние ряды печи сплошные; арки выложены сегментными кирпичами без пересечения объёмов.
- **Слои:** 29 логических слоёв + `Layer0`, назначены все 1679 групп (`missing: []`).

**Файлы:** [`benchmarks/winter-pavilion/`](benchmarks/winter-pavilion/) · [`scripts/bench_winter_pavilion.py`](scripts/bench_winter_pavilion.py) · [полный отчёт](docs/winter-pavilion-benchmark-2026-12-31.md).

Дополнительные ракурсы: [печь и интерьер](benchmarks/winter-pavilion/winter-pavilion-bbq.png) · [кровля и дымоходы](benchmarks/winter-pavilion/winter-pavilion-roof.png) · [общий вид](benchmarks/winter-pavilion/winter-pavilion-hero.png).

## Что добавлено в форке

- **Батч-транзакции** `batch`: несколько вызовов в одном undo-шаге, ссылки `as` / `$ref` на созданные объекты, откат всего батча при ошибке.
- **Расширенное моделирование:** `transform_entities` с копированием, массивами и зеркалированием, `offset`, `intersect`, направляющие, работа с под-сущностями и контекстами, `make_unique`, `explode`, переименование и описания.
- **Измерения:** расстояние, площадь грани, угол.
- **Материалы и текстуры:** `set_texture`, параметры рендера, стили, прозрачность стекла.
- **Камера и сцены:** камеры, сцены, секущие плоскости, тени.
- **Экспорт и импорт:** `export_scene` (skp/obj/dae/stl/png/jpg), `read_export_file`, импорт, открытие и сохранение моделей.
- **Теги и метаданные:** слои/теги, папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки (включая SketchUp 2027).
- **Твердотельные операции:** булевы операции, фаски/скругления, соединение «шип-паз», сглаживание криволинейных групп.
- **Всего 98 MCP-инструментов** — полный справочник и чек-лист живых проверок в [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).
- **Инженерные улучшения:** `scripts/dev_call.py` для прямых вызовов без MCP-клиента, сборка/установка расширения через `rake plugin:build` / `rake plugin:install`, единый `VERSION`, офлайн-проверки `scripts/preflight.py`, бенчмарки скорости сборки и единая база знаний `docs/knowledge-base.md` с синхронизацией MCP-промпта.

## Быстрый старт

### 1. Установить расширение SketchUp

1. Скачайте готовый `.rbz` из раздела **Releases** или возьмите файл из репозитория: `mcp_for_sketchup/mcp_for_sketchup_v0.11.0.rbz`.
2. В SketchUp откройте **Window → Extension Manager → Install Extension**, выберите `.rbz` и перезапустите SketchUp.
3. Запустите сервер: **Extensions → MCP Server → Start Server**. Он слушает `127.0.0.1:9876`.
4. Откройте **Extensions → MCP Server → Settings...** и нажмите **Copy** рядом с **MCP token**.

### 2. Установить Python-MCP-сервер

Требуется Python 3.10+ (или [uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/MagixNvrsk/sketchup-mcp2.git
cd sketchup-mcp2
python -m venv .venv
# Windows:
.venv\Scripts\python -m pip install -e .
# Linux/macOS:
# .venv/bin/python -m pip install -e .
```

### 3. Подключить сервер к MCP-клиенту

Пример для `.mcp.json` (Claude Code / Claude Desktop или другой MCP-клиент). Укажите абсолютный путь к проекту и токен из Settings:

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "C:\\path\\to\\sketchup-mcp2\\.venv\\Scripts\\sketchup-mcp2.exe",
      "env": {
        "SKETCHUP_MCP_TOKEN": "<токен из Settings>"
      }
    }
  }
}
```

Для Linux/macOS используйте `.venv/bin/sketchup-mcp2`. Если установлен `uv`, можно запускать без ручной установки:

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

Перезапустите MCP-клиент и попросите, например:

- *«Создай обеденный стол 1200 × 800 мм высотой 760 мм, дуб»*
- *«Покажи все компоненты меньше 100 мм хотя бы по одному размеру»*
- *«Покрась выбранный компонент в красный и подними на 100 мм»*
- *«Экспортируй сцену в STL для 3D-печати»*
- *«Построй кухонный шкаф с ящиками и фасадами»*

### 4. Сборка расширения из исходников

Если вы меняете код в `mcp_for_sketchup/`:

```bash
rake plugin:build     # -> mcp_for_sketchup/mcp_for_sketchup_v<version>.rbz
rake plugin:install   # сборка + установка в Plugins SketchUp, затем перезапустите SketchUp
```

Версия хранится в файле `VERSION`. Команда `uv run python scripts/dev_call.py --doctor` показывает версии клиента/плагина и путь установленного расширения.

## Инструменты

| Категория | Инструменты |
|---|---|
| **Геометрия** | `create_component` (куб / цилиндр / конус / сфера), `delete_component`, `transform_component`, `transform_entities`, `offset`, `intersect`, направляющие |
| **Материалы** | `set_material`, `set_texture`, материалы и текстуры, параметры рендера, стили |
| **Твердотельные операции** | `boolean_operation` (union / difference / intersection), `chamfer_edge`, `fillet_edge`, `create_mortise_tenon` |
| **Измерения** | расстояние, площадь грани, угол |
| **Камера и вид** | камеры, сцены, секущие плоскости, тени, `get_viewport_screenshot` (SketchUp 2026+) |
| **Экспорт / импорт** | `export_scene` (skp / obj / dae / stl / png / jpg), `read_export_file`, импорт, открытие и сохранение |
| **Теги и модель** | слои/теги и папки тегов, атрибуты, аннотации, настройки модели, видимость, штриховки |
| **Инспекция** | `get_model_info`, `list_components`, `get_component_info`, `find_components`, `find_deep`, `list_entities`, `get_selection`, `get_version` |
| **Транзакции** | `batch`, `undo`, `redo` |
| **Escape hatch** | `eval_ruby` — произвольный Ruby внутри SketchUp для операций, не покрытых типизированными инструментами |

- Длины — в **миллиметрах**, углы — в **градусах**. Координаты и `bbox_mm` — мировые, в том числе для вложенных объектов.
- Каждый изменяющий вызов — один шаг Undo.
- Редактирование компонента/группы, размещённой более одного раза, запрещено: изменение затронуло бы все копии.
- Несколько MCP-клиентов могут подключаться одновременно; вызовы выполняются последовательно в потоке UI SketchUp.
- MCP-промпт `sketchup_modeling_strategy` в меню клиента знакомит модель с соглашениями проекта и известными ловушками.
- Рецепты Ruby для стен, крыш, стропил, `follow_me` и т. п. — в [базе знаний](docs/knowledge-base.md#sketchup-ruby-cookbook-eval_ruby).

## Настройка

**MCP-сервер** — переменные окружения в блоке `env`:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `SKETCHUP_MCP_TOKEN` | — | Токен из Settings расширения (**Copy**). Обязателен |
| `SKETCHUP_MCP_HOST` | `127.0.0.1` | Адрес, где слушает расширение |
| `SKETCHUP_MCP_PORT` | `9876` | TCP-порт |
| `SKETCHUP_MCP_TIMEOUT` | `60` | Таймаут одного вызова, секунды. Держите больше 30: chamfer/fillet откатывается через 30 с |
| `SKETCHUP_MCP_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARN` / `ERROR` |

**Расширение SketchUp** — **Extensions → MCP Server → Settings...**; значения сохраняются в настройках SketchUp.

| Настройка | По умолчанию | Примечание |
|---|---|---|
| Host, Port | `127.0.0.1`, `9876` | Смена требует перезапуска сервера |
| MCP token | создаётся при первом запуске | Только чтение, кнопки **Copy** и **Regenerate** |
| Log level | `WARN` | Применяется сразу; строки в Ruby Console начинаются с `[MCPforSU]` |
| Enable Ruby evaluation | вкл. | Управляет доступом к `eval_ruby` |
| Log to file | выкл. | Дублирует лог в файл (**Show Log**), без ротации |

## Безопасность

- **Доступ решает токен.** Расширение генерирует 32 случайных байта при первом запуске и хранит его в `MCPforSketchUp\auth_token` в `%APPDATA%` (macOS: `~/Library/Application Support/MCPforSketchUp/auth_token`). Каждый клиент подтверждает знание токена через HMAC с одноразовыми nonce; токен не передаётся по сети открытым текстом.
- **Трафик не шифруется.** Между клиентом и SketchUp его можно прочитать и изменить после рукопожатия. Для связи между машинами используйте SSH-туннель, не открывайте порт в LAN.
- **`eval_ruby` даёт полный доступ.** Пока включён **Enable Ruby evaluation** (по умолчанию), клиент с токеном может выполнять произвольный Ruby с доступом к файловой системе, сети и shell. Относитесь к токену как к паролю; при утечке нажмите **Regenerate**.
- **Проверьте настройку после обновления:** если вы не хотите Ruby-доступа, снимите **Enable Ruby evaluation** в Settings.
- Сообщения об уязвимостях — см. [SECURITY.md](SECURITY.md).

## Устранение неполадок

[Раздел Troubleshooting](docs/knowledge-base.md#troubleshooting) покрывает типовые проблемы: SketchUp недоступен, токен отсутствует или отклонён, `IncompatibleVersionError`, таймауты вызовов, зависание UI на больших запросах и таймаут клиента при старте.

## Разработка и проверки

```bash
python scripts/knowledge_sync.py --check   # синхронизация базы знаний и MCP-промпта
python scripts/preflight.py                # предполётные проверки, включая dry-run бенчмарков
pytest tests/ -q                           # Python-тесты
ruby test/run_all.rb                       # Ruby-тесты расширения (при желании в ASCII-каталоге)
python scripts/dev_call.py --doctor        # версии и путь установленного плагина
```

Правила для ИИ-агентов — в [`AGENTS.md`](AGENTS.md), полная база знаний — в [`docs/knowledge-base.md`](docs/knowledge-base.md), дорожная карта — в [`docs/roadmap.md`](docs/roadmap.md).

## Лицензия

MIT — см. [`LICENSE`](LICENSE).

## Благодарности

- Форк создан от [**zinin/sketchup-mcp2**](https://github.com/zinin/sketchup-mcp2), который, в свою очередь, основан на [**mhyrr/sketchup-mcp**](https://github.com/mhyrr/sketchup-mcp) v0.0.1. Исходный проект переписан: новый протокол, токен-аутентификация, многоклиентский сервер, модульная архитектура обработчиков, новые инструменты и тесты.
- Идея моста вдохновлена [**ahujasid/blender-mcp**](https://github.com/ahujasid/blender-mcp).
