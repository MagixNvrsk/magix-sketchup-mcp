# Карта проекта `sketchup-mcp2`

Версия **0.11.0**. Форк `MagixNvrsk/sketchup-mcp2`: MCP-сервер (Python) + расширение SketchUp (Ruby).

## Быстрая навигация

- **Python MCP-сервер:** `src/sketchup_mcp/`
  - `tools.py` — MCP-обёртки, схемы аргументов, валидация;
  - `connection.py` — TCP JSON-RPC, handshake/auth; `auth.py`, `config.py`, `compat.py`, `errors.py`;
  - `server.py`, `app.py`, `prompts.py`, `annotations.py` (`WIRE_NAMES`, `TOOL_ANNOTATIONS`).
- **Ruby-расширение:** `mcp_for_sketchup/mcp_for_sketchup/`
  - `main.rb` — загрузка модулей и меню;
  - `handlers/` — `dispatch.rb`, `geometry.rb`, `operations.rb`, `model.rb`, `materials.rb`, `view.rb`, `eval.rb`, `system.rb`, `joints.rb`, `export.rb`;
  - `core/` — `server.rb`, `config.rb`, `compat.rb`, `application.rb`, `auth.rb`, `logger.rb`;
  - `helpers/`, `ui/`.
- **Сборка/версия:** `VERSION`, `Rakefile`, `mcp_for_sketchup/package.rb`, `mcp_for_sketchup/mcp_for_sketchup.rb`.
- **Тесты:** `tests/` (Python, pytest), `test/test_*.rb` + `test/run_all.rb` (Ruby).
- **Документация:** `AGENTS.md` (вход для ИИ), `docs/knowledge-base.md` (каноническая база знаний), `docs/roadmap.md`, `docs/mcp-extension-cheatsheet.md`, `docs/sketchup-ruby-cookbook.md`, `docs/live-testing.md`, `docs/troubleshooting.md`, `docs/test-results-2026-12-31.md`, отчёты бенчмарков.
- **Скрипты:** `scripts/dev_call.py`, `scripts/mcp_probe.py`, `scripts/preflight.py`, `scripts/mcp_common.py`, `scripts/mcp_bench_common.py`, `scripts/bench_scene.py`, `scripts/bench_landmark.py`, `scripts/bench_colosseum.py`.
- **Бенчмарки/артефакты:** `benchmarks/eiffel/`, `benchmarks/colosseum/`.
- **Плейбуки:** `docs/playbooks/`.

## Основные команды

Из корня репозитория (PowerShell):

```powershell
# Python-тесты (в этом окружении uv может отсутствовать в PATH)
.\.venv\Scripts\python.exe -m pytest tests/ -q
# или: uv run --no-sync pytest tests/ -q

# Ruby-тесты
C:\Ruby34-x64\bin\ruby.exe test/run_all.rb

# Сборка и установка плагина в SketchUp
C:\Ruby34-x64\bin\rake.bat plugin:build plugin:install
# затем перезапустить SketchUp

# Токен и проверка живого моста
$env:SKETCHUP_MCP_TOKEN = (Get-Content "$env:APPDATA\MCPforSketchUp\auth_token" -Raw).Trim()
.\.venv\Scripts\python.exe scripts\dev_call.py --doctor
.\.venv\Scripts\python.exe scripts\mcp_probe.py --active-model-only

# Единый префлайт
.\.venv\Scripts\python.exe scripts\preflight.py          # офлайн: версии, compile, dry-run
.\.venv\Scripts\python.exe scripts\preflight.py --tests  # + pytest
.\.venv\Scripts\python.exe scripts\preflight.py --live   # + живой probe
.\.venv\Scripts\python.exe scripts\preflight.py --full   # всё

# Офлайн-валидация бенчмарка
.\.venv\Scripts\python.exe scripts\bench_colosseum.py --dry-run

# Живой бенчмарк Колизея
.\.venv\Scripts\python.exe scripts\bench_colosseum.py --levels low,medium,high --smoke `
  --out-dir C:/skwork/colosseum --results C:/skwork/colosseum/results.json `
  --task-start-file C:/skwork/colosseum_task_start.txt
```

## Инварианты и известные грабли

- **Единицы MCP — мм**, `create_component.position` — min corner; см. `docs/mcp-extension-cheatsheet.md`.
- **Повороты:** `R = Rz·Ry·Rx` вокруг центра bbox; балка вдоль локальной X: `ry = asin(-dz/L)`, `rz = atan2(dy,dx)`.
- **Batch:** `as` + `{"$ref":"name.id"}`; один пакет — одна undo-операция, всё-или-ничего; ~140 записей на пакет.
- **`eval_ruby`** — только lifecycle/камера/диагностика; он исполняется в дюймах, если работать с геометрией напрямую, и не создаёт undo-операцию.
- **Новая модель:** `Sketchup.file_new`, затем очистить шаблон (`start_operation` + `entities.clear!` + `commit_operation`).
- **Сохранение:** `m.save("C:/skwork/.../file.skp")`; рабочие `.skp`/PNG — в ASCII-каталоге (`C:/skwork/...`), затем копировать в репозиторий.
- **Не сохранять пользовательскую модель** без согласования; тестовые модели — отдельные файлы.
- **Версия** синхронно в `VERSION`, `pyproject.toml`, `src/sketchup_mcp/__init__.py`, loader/`package.rb`; `preflight.py` проверяет это.
- **Ruby-базовая линия на Windows:** `4 failures, 4 errors, 1 skips` (известные падения); новые падения недопустимы. При проблемах с кириллицей в пути использовать ASCII-копию `C:\skwork\sk_mcp2`.
- **Токен** не выводить в чат/логи; брать из `%APPDATA%\MCPforSketchUp\auth_token` или `SKETCHUP_MCP_TOKEN`.

## Рабочий процесс

1. Прочитать `docs/project-map.md` и релевантный плейбук из `docs/playbooks/`.
2. Разведка одним пакетом: `git status`, точечный `grep`, `mcp_probe.py` / `preflight.py`, без чтения всех хендлеров подряд.
3. Сделать минимальный вертикальный срез; сначала офлайн-проверка (`--dry-run`, unit-тесты), затем один живой smoke, затем полный прогон.
4. После задачи обновить шпаргалку/плейбук/тест и запустить `scripts/preflight.py` (при необходимости `--tests`, `--live`).
5. Зафиксировать результат в отчёте/README и закоммитить артефакты.
