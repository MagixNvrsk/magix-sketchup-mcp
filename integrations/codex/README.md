# magix-sketchup-mcp — плагин Codex

MCP-сервер `magix-sketchup-mcp` и расширение SketchUp: 107 типизированных инструментов для
работы с запущенной моделью SketchUp.

## Установка

1. Установите расширение SketchUp из `mcp_for_sketchup/mcp_for_sketchup_v0.18.0-signed.rbz`
   и запустите сервер: **Extensions → MCP Server → Start Server**.
2. Скопируйте MCP-токен: **Extensions → MCP Server → Settings... → Copy** и задайте его
   в переменной окружения `SKETCHUP_MCP_TOKEN`.
3. Подключите локальный маркетплейс из `integrations/codex` (`.agents/plugins/marketplace.json`):
   плагин `magix-sketchup-mcp` лежит в `plugins/magix-sketchup-mcp`.

Сервер запускается через `uvx --from magix-sketchup-mcp==0.18.0 magix-sketchup-mcp` (точный пин
версии; таймаут инструмента 600 с). Плагин передаёт переменные окружения
`SKETCHUP_MCP_TOKEN`, `SKETCHUP_MCP_HOST`, `SKETCHUP_MCP_PORT`, `SKETCHUP_MCP_TIMEOUT`,
`SKETCHUP_MCP_SAFE_MODE`, `SKETCHUP_MCP_CONTEXT_LOG` (см. README репозитория).
