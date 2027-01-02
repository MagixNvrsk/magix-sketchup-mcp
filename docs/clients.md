# Подключение MCP-клиентов к magix-sketchup-mcp

Этот документ — про путь «установленный плагин → рабочая сессия MCP».
Токен нигде не печатайте и не пересылайте: он лежит в файле
`%APPDATA%\MCPforSketchUp\auth_token` (Windows; на macOS —
`~/Library/Application Support/MCPforSketchUp/auth_token`, на Linux —
`~/.config/MCPforSketchUp/auth_token`).

## 1. Общий порядок

1. Установите плагин и Python-пакет командой
   `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1`.
   Повторный запуск безопасен: venv переиспользуется, установленная версия
   плагина сверяется, занятый порт диагностируется.
2. Сгенерируйте конфигурацию клиента:
   `\.venv\Scripts\python.exe scripts\client_config.py --client multitool --out sketchup-mcp.json`
   (доступны `multitool`, `opencode`, `claude`, `codex`, `manual`).
   Генератор пишет UTF-8 **без BOM**, путь к `.exe` — без кавычек, а
   `environment.SKETCHUP_MCP_TOKEN` содержит ссылку на файл токена, а не
   его значение. Замените placeholder значением из `auth_token` (или
   введите его в GUI клиента).
3. Перезапустите MCP-клиент, если он уже был открыт: работающий клиент
   подхватывает новый конфиг только после перезапуска.
4. Признак успеха — **ответ `get_model_info` через мост**, а не наличие
   процесса `magix-sketchup-mcp.exe`. Проверить мост напрямую:
   `\.venv\Scripts\python.exe scripts\dev_call.py --doctor --use-local-token`
   и
   `\.venv\Scripts\python.exe scripts\dev_call.py get_model_info --use-local-token`.
   В выводе `--doctor` должны быть версия клиента, версия живого плагина и
   `capabilities`.

## 2. Мультитул

**GUI — источник истины:** откройте «Настройки → Инструменты → MCP»,
нажмите «Добавить» → «Локальный» и заполните поля:

| Поле | Значение |
|---|---|
| Имя | `sketchup` |
| Команда | прямой путь `<репозиторий>\.venv\Scripts\magix-sketchup-mcp.exe` **без кавычек** |
| Аргументы | не нужны |
| `SKETCHUP_MCP_TOKEN` | значение из `%APPDATA%\MCPforSketchUp\auth_token` (не путь, а содержимое файла) |
| `SKETCHUP_MCP_HOST` | `127.0.0.1` |
| `SKETCHUP_MCP_PORT` | `9876` |
| `SKETCHUP_MCP_TIMEOUT` | `90` |
| Включён | да |

Ручной JSON-фрагмент для Мультитула использует схему `mcp.<имя>` с полями
`type: "local"`, `command: ["<путь>"]`, `environment`, `enabled`, `timeout`.
Записывайте его только как UTF-8 **без BOM** (`Python — encoding="utf-8"`,
PowerShell 5.1 — `[Text.UTF8Encoding]::new($false)`). Если вы правите
`opencode.json` вручную, приложение может не перечитать файл до сохранения
через GUI — используйте GUI как основной путь.

Проверка существующего конфига:

```powershell
.\.venv\Scripts\python.exe scripts\client_config.py --client multitool --check --config "$env:USERPROFILE\.config\gigatool\opencode.json"
```

Команда проверяет BOM, кавычки в `command`, существование `.exe`, токен
(без вывода значения) и совпадение версий клиента и установленного плагина.

## 3. OpenCode

Файл `opencode.json` в `~/.config/opencode/` (или `~/.config/gigatool/opencode.json`
для совместимого клиента):

```json
{
  "mcp": {
    "sketchup": {
      "type": "local",
      "command": ["C:\\path\\to\\magix-sketchup-mcp\\.venv\\Scripts\\magix-sketchup-mcp.exe"],
      "environment": {
        "SKETCHUP_MCP_TOKEN": "<token from %APPDATA%\\MCPforSketchUp\\auth_token>",
        "SKETCHUP_MCP_HOST": "127.0.0.1",
        "SKETCHUP_MCP_PORT": "9876",
        "SKETCHUP_MCP_TIMEOUT": "90"
      },
      "enabled": true,
      "timeout": 90000
    }
  }
}
```

## 4. Claude и Codex

Фрагмент `mcpServers`:

```json
{
  "mcpServers": {
    "sketchup": {
      "command": "C:\\path\\to\\magix-sketchup-mcp\\.venv\\Scripts\\magix-sketchup-mcp.exe",
      "args": [],
      "env": {
        "SKETCHUP_MCP_TOKEN": "<token from %APPDATA%\\MCPforSketchUp\\auth_token>",
        "SKETCHUP_MCP_HOST": "127.0.0.1",
        "SKETCHUP_MCP_PORT": "9876",
        "SKETCHUP_MCP_TIMEOUT": "90"
      },
      "enabled": true,
      "timeout": 90000
    }
  }
}
```

Для Claude положите его в `.mcp.json` проекта (UTF-8 без BOM). Для Codex
перенесите те же значения в его MCP-конфигурацию; действующие плагины
репозитория используют этот же блок `mcpServers` с `command`/`args`/`env`.

## 5. Типовые ошибки

- **`MCP error -32000: Connection closed`** — чаще всего в поле «Команда»
  попали кавычки или указан несуществующий путь. Команда должна быть прямым
  путём к `.venv\Scripts\magix-sketchup-mcp.exe` без кавычек и без `cmd /c`.
  Проверьте `--check` и `dev_call.py --doctor`.
- **Клиент не видит конфиг после ручной записи** — в файле BOM `EF BB BF`
  (так пишет PowerShell 5.1 `Set-Content -Encoding UTF8`). Перезапишите файл
  без BOM и перезапустите клиент.
- **`SKETCHUP_MCP_TOKEN is not set` / `does not know this token`** — токен не
  передан, устарел после перегенерации в настройках плагина или скопирован с
  другого компьютера. Возьмите значение из `auth_token` заново.
- **Версии не совпадают** — клиент и установленный плагин должны быть одной
  версии; обновите расширение через `scripts\bootstrap.ps1` и перезапустите
  SketchUp и MCP-клиент.

## 6. Несколько компьютеров и разные версии SketchUp

`get_model_info` и `dev_call.py --doctor` сообщают `capabilities` — список
возможностей текущей машины (например, `["hatching", "tag_folders"]`).
Штриховка (hatching) и папки тегов доступны только на SketchUp 2027+; на
SketchUp 2026 соответствующие инструменты вернут `-32602` с подсказкой.
Если `capabilities` не содержат нужную функцию — переключите сценарий на
доступную альтернативу или перейдите на машину с нужной версией SketchUp.
Подробная матрица совместимости — `knowledge/versions.md`.
