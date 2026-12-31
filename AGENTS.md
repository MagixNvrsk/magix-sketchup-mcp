# AGENTS.md

Инструкции для ИИ-агентов, работающих с репозиторием `sketchup-mcp2`.

## Обязательный первый шаг

Перед любой задачей прочитай [`docs/knowledge-base.md`](docs/knowledge-base.md) — это **единственный канонический источник истины** по проекту: архитектура, ограничения, команды, конфигурация, практическая шпаргалка, Ruby cookbook, плейбуки, живое тестирование, troubleshooting, производительность и MCP-промпт.

Старые справочники (`docs/project-map.md`, `docs/mcp-extension-cheatsheet.md`, `docs/sketchup-ruby-cookbook.md`, `docs/live-testing.md`, `docs/troubleshooting.md`, `docs/playbooks/*.md`) — тонкие указатели на базу знаний. Исторические отчёты (`docs/roadmap.md`, `docs/bugs.md`, `docs/test-results-*.md`, бенчмарки) остаются архивом.

Если знания в базе расходятся с кодом и тестами, источник истины — код и тесты; исправь базу в том же изменении.

## Ключевые правила

- MCP-аргументы и результаты — в **миллиметрах**, углы — в **градусах**, координаты (`bbox_mm`, `transform_component.position`) — **мировые**; внутри SketchUp Ruby API — дюймы.
- Сначала типовые MCP-инструменты; `eval_ruby` — только когда типовых инструментов не хватает (он исполняется в дюймах и не создаёт undo-операцию).
- Каждая мутирующая операция — один undo-шаг через `Helpers::Operation.run`; проверяй `bbox_mm`/результат после изменения.
- Не логируй и не выводи токен; не сохраняй пользовательскую модель без явного согласия; рабочие `.skp`/PNG держи в ASCII-каталоге.
- MCP prompt `sketchup_modeling_strategy` генерируется из `docs/knowledge-base.md`; после правки базы выполни `python scripts/knowledge_sync.py --write`.
- Проверки: `python scripts/knowledge_sync.py --check`, `pytest tests/ -q`, `python scripts/preflight.py`; Ruby-тесты — `ruby test/run_all.rb` (в ASCII-копии при проблемах с кириллицей). Полный живой чек-лист 98 инструментов — [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).
