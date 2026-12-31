# AGENTS.md

Инструкции для ИИ-агентов, работающих с репозиторием `sketchup-mcp2`.

## Обязательный первый шаг

Перед любой задачей прочитай [`docs/knowledge-base.md`](docs/knowledge-base.md) — это канонический источник истины по проекту, конвенциям, ограничениям, командам и известным ловушкам. Затем открой:

- [`docs/project-map.md`](docs/project-map.md) — карта проекта и команды;
- [`docs/playbooks/README.md`](docs/playbooks/README.md) — плейбук подходящего типа задачи;
- [`docs/mcp-extension-cheatsheet.md`](docs/mcp-extension-cheatsheet.md) и [`docs/sketchup-ruby-cookbook.md`](docs/sketchup-ruby-cookbook.md) — практические рецепты.

Если знания в документах расходятся с кодом, источник истины — код и тесты; исправь документацию в том же изменении.

## Ключевые правила

- MCP-аргументы и результаты — в **миллиметрах**, углы — в **градусах**, координаты (`bbox_mm`, `transform_component.position`) — **мировые**; внутри SketchUp Ruby API — дюймы.
- Сначала типовые MCP-инструменты; `eval_ruby` — только когда типовых инструментов не хватает (и помни: он исполняется в дюймах и не создаёт undo-операцию).
- Каждая мутирующая операция — один undo-шаг через `Helpers::Operation.run`; проверяй `bbox_mm`/результат после изменения.
- Не логируй и не выводи в чат токен; не сохраняй пользовательскую модель без явного согласия; рабочие `.skp`/PNG держи в ASCII-каталоге.
- При изменении поведения обновляй `docs/knowledge-base.md` и затронутые тесты/плейбуки.
- Проверки: Python `pytest tests/ -q`, Ruby `ruby test/run_all.rb` (в ASCII-копии при проблемах с кириллицей), `scripts/preflight.py`. Полный живой чек-лист 98 инструментов — [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).
