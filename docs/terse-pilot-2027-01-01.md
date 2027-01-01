# Пилот `terse` на реальных payload'ах sketchup-mcp2 (2027-01-01)

Проверка lossless-прокси [`inth3shadows/terse`](https://github.com/inth3shadows/terse) на реальных ответах MCP-сервера `sketchup-mcp2` 0.16.0. Пункт 1 «Дополнительных пунктов» [`docs/roadmap.md`](roadmap.md).

## Установка и методика

- Установлен внешний CLI: `uv tool install terse-mcp` → **terse-mcp 0.52.2** (Python 3.11+, MIT), бинарь `~/.local/bin/terse`. В зависимости форка ничего не добавлялось, клиентские конфиги (включая OpenCode) не менялись.
- Источник payload'ов — живая копия `C:/skwork/plan-live-smoke/smoke.skp` под SketchUp Pro 2027 (27.0.267) с плагином `mcp_for_sketchup` 0.16.0, только read-only вызовы через MCP-соединение; модель не изменялась и не сохранялась. Скрипт сбора: `C:/skwork/terse_collect.py`, файлы — `C:/skwork/terse_pilot/payloads/`, сырые результаты — `C:/skwork/terse_pilot/gate_raw.json` и `verify.json`.
- Для каждого JSON-payload'а: `terse gate -` (cl100k-токены и lossless round-trip gate), плюс независимая проверка через API `terse.transforms`: `decompress(compress(obj))` и `values_equal(..., obj)` в Python-окружении terse. Сжатые образцы — `C:/skwork/terse_pilot/compressed/`.

## Результаты (`terse gate -`, cl100k, обработка по умолчанию)

| # | Payload (инструмент и аргументы) | Символы | Токены до | Токены после | Экономия | % | Форма | Lossless |
|---|---|---:|---:|---:|---:|---:|---|---|
| 1 | `list_components` (по умолчанию) | 10 938 | 4 126 | 3 201 | +925 | 22.4% | array-of-records | PASS |
| 2 | `list_components` `limit=200` | 41 544 | 15 981 | 12 063 | +3 918 | 24.5% | array-of-records | PASS |
| 3 | `summarize_scene` (по умолчанию) | 10 297 | 3 909 | 3 178 | +731 | 18.7% | array-of-records | PASS |
| 4 | `summarize_scene` (13 полей, `limit=200`) | 82 906 | 30 427 | 19 964 | +10 463 | 34.4% | array-of-records | PASS |
| 5 | `get_component_info` (id 239689) | 173 | 72 | 72 | 0 | 0.0% | compact-json | PASS (passthrough) |
| 6 | `find_components` (`name="wall"`, `limit=100`) | 11 173 | 4 548 | 3 373 | +1 175 | 25.8% | array-of-records | PASS |
| 7 | `list_entities` (id 240063, `limit=200`) | 2 270 | 985 | 522 | +463 | 47.0% | array-of-records | PASS |
| 8 | `list_materials` | 6 979 | 2 794 | 2 163 | +631 | 22.6% | array-of-records | PASS |
| 9 | `get_model_info` | 640 | 237 | 237 | 0 | 0.0% | compact-json | PASS (passthrough) |
| 10 | `state_snapshot` | 291 | 89 | 89 | 0 | 0.0% | compact-json | PASS (passthrough) |
| | **Итого (10 JSON)** | **167 211** | **63 168** | **44 862** | **+18 306** | **29.0%** | | **10/10 PASS** |

- 7 payload'ов формы «массив записей» дали **18.7–47.0%** экономии токенов (всего 62 770 → 44 464, +18 306, 29.2%); по символам сжатие 166 107 → 97 123 (−41.5%).
- 3 компактных одиночных JSON (`get_component_info`, `get_model_info`, `state_snapshot`) прошли без изменений (0%, passthrough) — terse не раздувает то, что не сжимается.
- Markdown-тема `get_guide(topic="roof")` (2 991 символ) не является JSON: `terse gate` к ней не применим (ошибка разбора JSON), в прокси текстовые блоки passer-through без изменений.

## Проверка точности

- `terse gate -`: `round-trip lossless: PASS` на всех 10 JSON-payload'ах.
- Независимо через `terse.transforms`: `decompress(compress(obj))` семантически равен исходному объекту (`values_equal == True`) для всех 10; сжатые строки — валидный JSON с ключами `__terse_dict__` / `data` / `legend` (или без обёртки для compact-json, когда сжатие не применялось).
- Чтение сжатого JSON агентом — пример `list_entities` (id 240063): в сжатом виде `legend` содержит `~1 = [-1350.0, 2006.0, 646.0]`, `~6 = [650.0, 2006.0, 646.0]`; таблица `data.entities` — `cols: ["id","type","bbox_mm","length_mm"]`, `n: 18`, первая строка `[157307,"edge",["~1","~6"],2000.0]`. Это читается без декодера как `id 157307, edge, bbox min [-1350,2006,646] / max [650,2006,646], length 2000.0` и совпадает с первым элементом исходного ответа.

## Выводы

- Для «массивов записей» (списки групп/компонентов, материалы, сущности, богатая сводка сцены) terse даёт реальную lossless-экономию ~19–47% токенов при полной обратимости.
- Компактные одиночные JSON и markdown-гайды смысла оборачивать нет — прокси их не трогает (0%).
- Замер — это потолок кодека на уровне payload'а (cl100k); в живой сессии экономия ниже: terse добавляет одноразовый праймер формата на сессию/сервер, а клиент может сам обрабатывать крупные результаты (>50k символов). Наши инструменты возвращают текстовый блок без `structuredContent`, поэтому кодек к ним применим.
- В ядро форка зависимость не вшита: используется только внешний `terse` (`terse proxy -- sketchup-mcp2` / `terse install-mcp <server>` с бэкапом конфига клиента). В этом пилоте клиентские конфиги, включая OpenCode, не изменялись (измерения офлайн на сохранённых payload'ах) — регрессий нет; живое подключение прокси к OpenCode не выполнялось.
- Критерии приёмки пункта 1 выполнены: `terse gate -` на 10 реальных payload'ах, сверка точности чтения сжатого JSON агентом и независимая проверка обратимости, конфиги не затронуты.
