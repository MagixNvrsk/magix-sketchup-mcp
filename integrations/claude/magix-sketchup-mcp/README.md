# magix-sketchup-mcp — плагин Claude Code

MCP-сервер `magix-sketchup-mcp` и расширение SketchUp: 107 типизированных инструментов для
работы с запущенной моделью SketchUp (геометрия, материалы, теги, сцены, экспорт,
база знаний, валидатор).

## Установка

1. Установите расширение SketchUp из `mcp_for_sketchup/mcp_for_sketchup_v0.22.0-signed.rbz`
   (Extensions → Extension Manager) и запустите сервер: **Extensions → MCP Server → Start Server**.
2. Скопируйте MCP-токен: **Extensions → MCP Server → Settings... → Copy** и задайте его
   в переменной окружения `SKETCHUP_MCP_TOKEN`.
3. Подключите плагин из маркетплейса репозитория:
   `/plugin marketplace add MagixNvrsk/magix-sketchup-mcp`, затем установите плагин `magix-sketchup-mcp`.

Сервер запускается через `uvx --from magix-sketchup-mcp==0.22.0 magix-sketchup-mcp` (точный пин
версии; версия манифеста совпадает с версией пакета).

## Переменные окружения

- `SKETCHUP_MCP_TOKEN` — токен из Settings расширения (обязателен).
- `SKETCHUP_MCP_HOST` / `SKETCHUP_MCP_PORT` — адрес расширения (по умолчанию `127.0.0.1:9876`).
- `SKETCHUP_MCP_TIMEOUT` — таймаут вызова, секунды.
- `SKETCHUP_MCP_SAFE_MODE=1` — статическая проверка кода `eval_ruby`.
- `SKETCHUP_MCP_CONTEXT_LOG=1` — локальный JSONL-лог размеров запросов/ответов.
