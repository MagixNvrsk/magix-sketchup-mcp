# База знаний `sketchup-mcp2`

Канонический источник истины по проекту для ИИ-моделей и разработчиков.  
Актуально для версии **0.11.0** (сверено 2026-12-31).

## Как пользоваться базой

- **Точка входа для ИИ:** корневой [`AGENTS.md`](../AGENTS.md). Перед любой задачей прочитай его и этот файл.
- **Канонические разделы базы:** ниже — обзор проекта, ограничения, команды, конфигурация, архитектура, каталог инструментов, практическая шпаргалка, Ruby cookbook, карта проекта, плейбуки, живые проверки, troubleshooting, производительность и MCP-промпт.
- **Полный живой чек-лист 98 инструментов:** [`docs/m7-full-checklist.md`](m7-full-checklist.md).
- **Релизы:** [`docs/release.md`](release.md).
- **История изменений и отчёты:** `docs/roadmap.md`, `docs/bugs.md`, `docs/test-results-*.md`, отчёты бенчмарков.

> При изменении поведения проекта обновляй этот файл и связанные с ним документы. Не дублируй знания в нескольких файлах: здесь хранится каноническая версия, остальные документы дают ссылки на неё.



## What This Project Does

MCP Server for SketchUp bridges AI clients and SketchUp via the Model Context Protocol (MCP). Two components:

1. **Python MCP server** (`src/sketchup_mcp/`) — receives tool calls, forwards them over TCP.
2. **Ruby SketchUp extension** (`mcp_for_sketchup/mcp_for_sketchup/`) — TCP server inside SketchUp, executes commands against the live model.

## Non-Obvious Constraints

- **Units**: SketchUp's internal Ruby API uses **inches**; all MCP tools accept and return **mm**. Convert at the boundary via `MM = 25.4`.
- **`Group#subtract` is reversed**: `A.subtract(B)` returns `B - A`. To get «target minus tool», call `tool.subtract(target)`. Verified empirically against SketchUp 2026.
- **SketchUp is single-threaded**: the Ruby extension cannot use threads; all I/O runs in `UI.start_timer` callbacks.
- **Wire protocol** (v0.0.1+): 4-byte big-endian length-prefix framing, 64 MiB cap.
- **Persistent socket**: Python server holds one TCP connection; `asyncio.Lock` serializes tool-calls. Ruby reads non-blocking inside `UI.start_timer`, capped at 50 reads per tick (~3.2 MB) to keep SketchUp's UI responsive.
- **Ruby supports N concurrent TCP clients**: `core/server.rb` keeps `@clients` (sock → ClientState) + a global FIFO `@frame_queue`. Each timer tick: accept connections, drain reads into each client's `FrameReader`, dispatch frames in FIFO decode-arrival order (accept-order across clients, decode-order within a client — single shared queue, not round-robin). Operations still serialise on the single-threaded SketchUp UI thread. Per-client errors close only that client. **Logical races between clients on the model are the user's responsibility** (no server-side locking). Half-open sockets detected via `SO_KEEPALIVE` (OS default ~2h). Caps (M-15): a client is not read while 32 of its frames wait (`PER_CLIENT_QUEUE_MAX`), at most 16 connections are accepted per tick (`ACCEPTS_PER_TICK_MAX`), and before the handshake a frame is at most 4 KiB.
- **Strict tool arguments (M-29)**: `handlers/dispatch.rb::ALLOWED_ARGS` lists every tool's parameters; any other argument is refused with -32602 `unknown argument 'x' for tool`. A new tool parameter goes into that table too, or every call that passes it is refused.
- **Entity IDs**: SketchUp's `find_entity_by_id` requires Integer; incoming ids are parsed strictly with `Integer(id.to_s, 10)` — never `.to_i`, which silently mis-targets: `"12abc".to_i == 12` and `"12.9".to_i == 12` address entity 12 (`"abc".to_i == 0` at least fails loudly as "entity 0 not found").
- **Solid tools are unreliable on non-manifold geometry**: `boolean_operation` and edge ops use copy-based + sequential-per-edge workarounds.
- **`Sketchup::Model#undo` does not exist**: programmatic undo dispatches `Sketchup.send_action("editUndo:")`.
- **Request IDs round-trip**: both sides preserve the JSON-RPC `id` so async responses can be matched.
- **Mutating handlers run their edits through `Helpers::Operation.run(model, label) { … }`** — `start_operation`, the block (which builds the response, so it exists before the commit), `commit_operation`, and an abort on any exception — so `undo` rolls back atomically. No handler calls `start/commit/abort_operation` itself (`test/test_operation_names.rb` checks). Never leave the block with `return`, `break` or `throw`: that skips the commit, so `Operation.run` aborts and raises -32603 rather than let the handler report success for rolled-back edits; finish early with `next value`.
- **World coordinates and shared definitions** (block A): every `bbox_mm` and `transform_component.position` is in world coordinates. `Helpers::Frames.placement` walks up from `entity.parent` (a definition → its instance → …; of several, the copy open for editing, else the first one placed in the model, since an unplaced definition can hold a copy SketchUp lists first) and multiplies the instances' transformations into the matrix that maps the entity's frame to the world; while a group is open SketchUp reports the open path with identity transformations and its contents in world coordinates, so the walk gives the same answer open or closed. A box (`Frames.entity_box`) follows SketchUp's own rule — an instance is boxed as its definition's bounds through its transformation — so a group below the model is its definition's bounds through the whole matrix (not a box of its parent-frame box), a face or edge its vertices through the matrix; at the identity the entity's own bounds are already world. Matrices are 16 Floats, column-major as `Geom::Transformation#to_a`. An entity is **shared** when the walk meets a definition with more than one instance: every mutating tool refuses it (`Frames.require_unshared!`, -32602 with the number of copies), `create_component` refuses while a shared group is open (`Frames.require_open_path_unshared!`), and read-only rows carry `shared`. In `get_model_info.editing`, `shared` describes an open group's contents — it, or one holding it, is placed more than once — so it agrees with the rows of the entities inside it.
- **`.skp` export of an untitled model is refused on purpose** (-32602, before any file or directory is made). The old T-27 behaviour saved it to `%TEMP%/sketchup_exports/…` with `Model#save` and returned a `warning`, but `save` re-points the open document there: the user's next Ctrl+S wrote to `%TEMP%`, and a temp cleanup could delete the only copy. `Model#save_copy` would leave the document alone but raises on an untitled model. `save_skp` only ever calls `save_copy` — do not add a `save` branch. Other formats are unaffected.
- **eval gate**: `eval_ruby` is gated by the `eval_enabled` pref, which ships **on** (`Config::DEFAULTS[:eval_enabled] = true`) and is closed from `Extensions → MCP Server → Settings...`. An absent pref resolves to that default; a present-but-non-boolean pref fails **closed** — a corrupt value is no basis for enabling arbitrary code execution. Gate closed ⇒ `handlers/eval.rb::eval_ruby` raises JSON-RPC `-32010`, which `tools.py::eval_ruby` turns into a user-facing message (no `[code]` prefix) so the LLM repeats it verbatim. Arbitrary-code risk is guarded in two layers: (1) a **blocking enable-time security confirm** (`ui/settings_dialog.rb::confirm_eval_enable` — warns it grants full filesystem/network/shell access), shown on an off→on transition **inside the Settings dialog** — and only there. An upgrade does not pass through the dialog, so an install with no stored pref (never opened Settings) gets the new open default with no confirm, including one upgrading from a `-warehouse` build where the gate was closed; (2) **per-call review at the MCP client** — Claude Desktop / Claude Code show each `eval_ruby` call's code to approve or deny. It covers only calls made through that client; a direct TCP client that has the token bypasses it. Note this second layer is a client convention, not a protocol guarantee: MCP does not mandate an interaction model, and a client running pre-authorized (`--dangerously-skip-permissions`) shows nothing. The extension deliberately does NOT log or re-prompt the code — that would duplicate the client's permission UI and break autonomous operation.
- **Handshake (one-time on connect, block C)**: every TCP connection MUST begin with two JSON-RPC requests, both with id 0, and nothing else is accepted until they succeed (any other method is refused and the socket closed; the 30 s pre-handshake deadline covers both; a frame over 4 KiB is refused at its header until then):
  1. `hello {client_version, client_nonce}` → the version check first: a client older than `core/compat.rb`'s `MIN_PYTHON` gets `-32001`, and so does one that sends no `client_nonce` (it predates authentication; it must hear "upgrade", not "wrong token"). Then `{server_version, server_nonce, server_proof}`.
  2. The client checks `server_version` against `compat.py`'s `MIN_RUBY` (a reply without nonce and proof is a plugin that predates authentication: `IncompatibleVersionError`), then `server_proof` in constant time — a mismatch means the server does not know the token, and the client closes without proving anything. Then `auth {client_proof}` → `{client_id}`, or `-32003 authentication failed` (logged at WARN as `auth_failed`; socket closed). Python raises `AuthenticationError` (a `SketchUpError`, code -32003); its message, which says where to copy the token from, reaches the MCP client verbatim, like the eval-gate message.

  Proofs are `HMAC-SHA256(token, "sketchup-mcp/1/<server|client>" + client_nonce + server_nonce)`, all lowercase hex (`core/auth.rb`, `src/sketchup_mcp/auth.py`; both test suites pin one vector). The token — 32 random bytes, 64 hex — is made on the plugin's first load (`Config.load_token!`) and kept in a file of its own, `MCPforSketchUp/auth_token` under `%APPDATA%` / `~/Library/Application Support` (`Config.token_path`), written at once through a temporary file of its own and a rename, under a lock (SketchUp processes of one user share the file) — SketchUp writes its preferences to disk only on a clean exit, so a token kept there came back after a crash. Shown read-only in Settings (Copy, Regenerate — which disconnects every client), and given to the client as `SKETCHUP_MCP_TOKEN`; without a well-formed one the client opens no socket. It is never logged, sent, or put in an error. There is **no upper bound** on versions: the newer side of a pair knows what changed, so it rejects the older one, and a Python-only or plugin-only release talks to the installed counterpart. After the handshake, `tools/call` requests carry no `client_version` and responses no `server_version`. When to raise the floors: `docs/release.md` §1. Releases up to 0.3.1 still cap the counterpart at their own version. `get_version` remains a regular tool returning the verdict payload.
- **Literal source-guard tests**: `test/test_operation_names.rb` and `test/test_transform_absolute.rb` pin exact handler source text (down to indentation) to protect invariants like the reversed `Group#subtract`. Never run an auto-formatter over handlers or tests; when refactoring pinned code, update the pins deliberately.

## Development Commands

```bash
# Install Python package (editable)
uv pip install -e .

# Run the MCP server
python -m sketchup_mcp        # direct
uvx sketchup-mcp2             # production-style (from PyPI)

# Build .rbz extension package
cd mcp_for_sketchup && ruby package.rb && cd ..

# Unit tests
ruby test/run_all.rb           # Ruby (minitest; stdlib + rubyzip and a git checkout for the package test)
uv run pytest tests/ -q        # Python (pytest); the wire-contract test runs only with SKETCHUP_MCP_CONTRACT=1 (CI job `contract`)
#   tests that read the plugin's source or the docs (marker `checkout`, fixture `ruby_const`) skip in the sdist, which ships the Python side only

# Live integration smoke-check (requires SketchUp running + plugin started)
python examples/smoke_check.py # 28-step end-to-end on an empty model (core categories, not the full 98-tool checklist)
```

- At 2026-12-31: Python `326 passed, 1 skipped`; Ruby `986 runs, 4273 assertions, 3 failures, 5 errors, 1 skip` — только известная Windows-база (4× `TestLogger` EACCES, `TestPackageOutput`, `TestSettingsValidator`, 2× `TestApplicationFileUri`); новых падений быть не должно.
- Other example scripts in `examples/`: `smoke_multi_client.py` (multi-client load check).
- Unattended live checks on a Windows VM — installing a build over SSH, restarting SketchUp, real clicks in the Settings dialog, Regenerate and a crash after it — are described in [`docs/live-testing.md`](live-testing.md).
- Полный живой чек-лист по 98 инструментам на копии модели: [`docs/m7-full-checklist.md`](m7-full-checklist.md) (2026-12-31 — 98/98 PASS).

## Configuration

**Ruby (SketchUp extension)** — settings are edited through `Extensions → MCP Server → Settings...` (the API name stays `UI.menu("Plugins")`) and persisted in SketchUp preferences under section `MCPforSketchUp`. The plugin reads no settings from the environment; `handlers/export.rb` takes its temp directory from `TEMP` / `TMP`.

| Setting | Default | Notes |
|---|---|---|
| Host | `127.0.0.1` | bind address. **⚠ Security:** a LAN address or `0.0.0.0` lets every machine that can reach the port try to connect: a client still needs the token, but the traffic is **not encrypted** (readable, and changeable after the handshake). On networks you do not trust keep `127.0.0.1` and use the reverse SSH tunnel in README → Security model. Settings warns about any non-loopback host (`Core::Net.loopback?`, the check the server's bind WARN uses too). |
| Port | `9876` | 1..65535 |
| Token | made on first load | 64 hex characters (32 random bytes), in the file `MCPforSketchUp/auth_token` (not a preference; see the handshake bullet above). Shown read-only with **Copy** and **Regenerate**; Regenerate saves a new token, then disconnects every client. Never typed, logged or sent. |
| Log Level | `WARN` | `DEBUG` / `INFO` / `WARN` / `ERROR`. Default `WARN` so info/debug never clutter SketchUp's shared Ruby console; every emitted line is prefixed `[<UTC iso8601>] [MCPforSU] [LEVEL]`. |
| Enable Ruby evaluation | **on** | Gates `eval_ruby`. Ships enabled; uncheck to close the gate. Re-enabling it pops a blocking security confirm (arbitrary code ⇒ full filesystem/network/shell). |
| Log to file | `false` | Mirror every console line to a UTF-8 file (written in addition to the console, not instead of it). |
| Log file path | `<tmpdir>/mcp_for_sketchup.log` | Target for log-to-file; a leading `~` is expanded. Append-only — no automatic rotation or size cap; rotate/clean it up yourself. |

Log-level changes apply immediately. Enabling Ruby evaluation requires confirming the security warning. Host/port changes prompt the user to restart the server if it is running.

**Python (MCP server invoked by an AI client)** — configured through ENV in the client's MCP config:

- `SKETCHUP_MCP_HOST` (default `127.0.0.1`) — where to connect to the SketchUp extension
- `SKETCHUP_MCP_PORT` (default `9876`)
- `SKETCHUP_MCP_TIMEOUT` (default `60` seconds) — keep it well above 30 s: an edge op starts no new cut after 30 s inside SketchUp and then rolls back. SketchUp does not know the client gave up, so after a timed-out mutating call check the model (`get_component_info` / `list_components`) before retrying.
- `SKETCHUP_MCP_LOG_LEVEL` (`DEBUG` / `INFO` / `WARN` / `ERROR`; default `INFO`)
- `SKETCHUP_MCP_TOKEN` — the token from the plugin's Settings (Copy); whitespace around it is dropped. Required: without a well-formed one every tool and `get_version` answer with the instruction and no socket is opened. The eager connect at startup is bounded to 5 s apart from `SKETCHUP_MCP_TIMEOUT`; `sketchup-mcp2 --version` prints the version.

`examples/smoke_check.py` honors the same `SKETCHUP_MCP_HOST` / `SKETCHUP_MCP_PORT` / `SKETCHUP_MCP_TOKEN` (via `sketchup_mcp.config`) and stops before connecting without a token. For a split-host setup — Linux dev box + Windows SketchUp — there are two ways. **LAN address:** `SKETCHUP_MCP_HOST=192.168.x.y uv run python examples/smoke_check.py`; a non-loopback host counts as remote. **Reverse SSH tunnel** (README → Security model; the plugin stays on `127.0.0.1`): the host is loopback, so also set `SKETCHUP_MCP_SMOKE_REMOTE=1`, e.g. `SKETCHUP_MCP_SMOKE_REMOTE=1 uv run python examples/smoke_check.py`. Either way the `export_scene` file lands on the SketchUp host, so step 18 falls back to asserting Ruby returned a non-empty path (file existence cannot be verified across the network). Without the variable, a loopback host makes step 18 look for the file on this machine and fail; `_export_file_is_local` in the script decides.

## Architecture

```
AI client → Python MCP (FastMCP) → TCP socket :9876 → Ruby extension → SketchUp model
```

JSON-RPC 2.0 envelopes; each MCP tool is a thin Python wrapper that builds a JSON-RPC payload and sends it over the persistent socket. Ruby dispatches by method name to a handler module.

### Python side — `src/sketchup_mcp/`

| File | Role |
|---|---|
| `app.py`, `__main__.py` | FastMCP server entry point |
| `tools.py` | One MCP tool wrapper per Ruby handler (FastMCP definitions) |
| `annotations.py` | `TOOL_ANNOTATIONS` (read/destructive flags) and `WIRE_NAMES`; tool registry metadata |
| `prompts.py` | MCP prompt definitions (`sketchup_modeling_strategy`) |
| `connection.py` | Persistent TCP socket, length-prefix framing, `asyncio.Lock` |
| `config.py` | ENV-driven config |
| `errors.py` | `SketchUpError` parsed from JSON-RPC error envelopes |
| `server.py` | CLI entry point (`[project.scripts]` → `sketchup-mcp2`) |
| `compat.py` | Single source of truth for Python↔Ruby version compatibility (MIN_RUBY, check_ruby_version) |
| `auth.py` | Client side of the token handshake: the token check, nonces, HMAC proofs, the token messages |

`eval_ruby` is the escape hatch — passes arbitrary Ruby code straight through.

### Ruby side — `mcp_for_sketchup/mcp_for_sketchup/`

| Subtree | Role |
|---|---|
| `main.rb` (~75 lines) | Loads modules in order, loads the token, registers the Extensions → MCP Server menu (`UI.menu("Plugins")`) |
| `core/` | `application.rb`, `server.rb`, `client_state.rb`, `framing.rb`, `config.rb`, `compat.rb`, `auth.rb` (token, nonces, HMAC proofs), `net.rb` (the one loopback check), `logger.rb`, `errors.rb` |
| `handlers/` | One file per tool group: `dispatch.rb`, `geometry.rb`, `operations.rb`, `joints.rb`, `materials.rb`, `export.rb`, `files.rb`, `model.rb`, `scene.rb`, `m6.rb`, `eval.rb`, `view.rb`, `system.rb` |
| `helpers/` | Shared utilities: `units.rb`, `validation.rb`, `entities.rb`, `geometry.rb`, `operation.rb` (the one undo-step wrapper), `frames.rb` (world matrices, the walk up the parents, shared definitions) |
| `ui/` | Settings dialog: `settings_dialog.rb`, `settings_validator.rb`, `settings.html` |

All created geometry lives inside SketchUp **Groups** so it can be selected/moved/deleted as a unit.

### Tool categories

Полный перечень из **98** MCP-инструментов и отметок «живьём проверено» — в [`docs/m7-full-checklist.md`](m7-full-checklist.md); машиночитаемый источник — `src/sketchup_mcp/annotations.py::TOOL_ANNOTATIONS`.

- **Geometry / primitives:** `create_component`, `delete_component`, `transform_component`, `draw_entity`, `push_pull`, `follow_me`, `weld_edges`, `soften_smooth`, `outer_shell`, `offset_edges`, `intersect_entities`, `create_guide`, `delete_entities`, `transform_entities`, `copy_entities`, `rename_entity`, `make_unique`, `explode`.
- **Boolean / edge / joinery:** `boolean_operation`, `chamfer_edge`, `fillet_edge`, `create_mortise_tenon`.
- **Selection / contexts / introspection:** `get_model_info`, `list_components`, `get_component_info`, `find_components`, `list_layers`, `create_layer`, `get_selection`, `set_selection`, `open_context`, `close_context`, `list_entities`, `undo`, `redo`, `get_version`, `get_statistics`, `eval_ruby`, `batch`.
- **Measurement:** `measure_distance`, `measure_area`, `measure_angle`.
- **Materials / textures / rendering:** `list_materials`, `create_material`, `edit_material`, `set_material`, `unpaint`, `purge_materials`, `set_texture`, `position_texture`, `get_face_texture`, `get_rendering_options`, `set_rendering_options`, `list_styles`, `set_style`.
- **View / camera:** `get_viewport_screenshot`, `get_camera`, `set_camera`, `zoom_to`.
- **Scenes / sections / shadows (M4):** `list_scenes`, `create_scene`, `update_scene`, `select_scene`, `create_section_plane`, `set_section_plane`, `list_section_planes`, `shadow_info`.
- **Files / export / import (M5):** `export_scene`, `read_export_file`, `import_scene`, `save_model`, `save_as`, `open_model`.
- **Tags / attributes / annotations / settings / visibility / hatch (M6):** `rename_layer`, `delete_layer`, `set_layer_color`, `set_layer_visible`, `set_entity_layer`, `get_attribute`, `set_attribute`, `list_attributes`, `delete_attribute`, `add_text`, `add_3d_text`, `add_dimension_linear`, `add_dimension_radial`, `model_settings`, `purge_model`, `set_visibility`, `isolate`, `show_all`, `list_layer_folders`, `create_layer_folder`, `set_layer_folder`, `list_hatch_patterns`, `add_hatch_pattern`, `set_hatch_pattern`, `get_hatch_pattern`.

> **SketchUp version requirement (viewport screenshot only):** the `get_viewport_screenshot` tool was verified on SketchUp 2026 and SketchUp 2027. Only `Sketchup::Camera#is_2d?` is a hard floor (introduced in SU 2018); the behaviors of `view.camera=` (synchronous) and `Sketchup::RenderingOptions["RenderMode"]` (writable enum) were empirically confirmed on 2026/2027 and may differ on earlier versions. Older SketchUp builds are not tested and not officially supported by this tool. All other tools target the same baseline as the rest of the plugin.

All entity-returning handlers respond `{id, name, type, bbox_mm}`, with `bbox_mm` in world coordinates, so an AI client can re-locate entities by bounding box if their IDs become stale after destructive operations.

## Working with eval_ruby

For recipes that drive the SketchUp Ruby API directly — walls, roofs, framing, joist arrays, follow_me extrusions, transforms, world-space conversions, common pitfalls — see [`docs/sketchup-ruby-cookbook.md`](sketchup-ruby-cookbook.md). Use typed MCP tools first; `eval_ruby` is the escape hatch.

## MCP Prompts

The server exposes one MCP prompt — `sketchup_modeling_strategy` — defined in `src/sketchup_mcp/prompts.py`. It teaches the model the project conventions (pre-flight checks, typed-tools-vs-`eval_ruby`, millimeter/degree units, post-mutation `bbox_mm` verification, known traps). MCP-aware clients (e.g. Claude Desktop) surface it in the slash menu. Важно: это MCP-prompt, а не tool; прямой TCP-клиент (`dev_call.py`) его не получает, если явно не запросит prompt у MCP-клиента.

## Releasing

For the step-by-step PyPI + GitHub release workflow (version bump → build → sign and check live → TestPyPI → PyPI → tag → release), see [`docs/release.md`](release.md).


## Tool catalog (98 MCP tools)

Полный перечень MCP-инструментов (источник — `src/sketchup_mcp/annotations.py::TOOL_ANNOTATIONS`; на 2026-12-31 — 98 инструментов):

- `add_3d_text`
- `add_dimension_linear`
- `add_dimension_radial`
- `add_hatch_pattern`
- `add_text`
- `batch`
- `boolean_operation`
- `chamfer_edge`
- `close_context`
- `copy_entities`
- `create_component`
- `create_guide`
- `create_layer`
- `create_layer_folder`
- `create_material`
- `create_mortise_tenon`
- `create_scene`
- `create_section_plane`
- `delete_attribute`
- `delete_component`
- `delete_entities`
- `delete_layer`
- `draw_entity`
- `edit_material`
- `eval_ruby`
- `explode`
- `export_scene`
- `fillet_edge`
- `find_components`
- `follow_me`
- `get_attribute`
- `get_camera`
- `get_component_info`
- `get_face_texture`
- `get_hatch_pattern`
- `get_model_info`
- `get_rendering_options`
- `get_selection`
- `get_statistics`
- `get_version`
- `get_viewport_screenshot`
- `import_scene`
- `intersect_entities`
- `isolate`
- `list_attributes`
- `list_components`
- `list_entities`
- `list_hatch_patterns`
- `list_layer_folders`
- `list_layers`
- `list_materials`
- `list_scenes`
- `list_section_planes`
- `list_styles`
- `make_unique`
- `measure_angle`
- `measure_area`
- `measure_distance`
- `model_settings`
- `offset_edges`
- `open_context`
- `open_model`
- `outer_shell`
- `position_texture`
- `purge_materials`
- `purge_model`
- `push_pull`
- `read_export_file`
- `redo`
- `rename_entity`
- `rename_layer`
- `save_as`
- `save_model`
- `select_scene`
- `set_attribute`
- `set_camera`
- `set_entity_layer`
- `set_hatch_pattern`
- `set_layer_color`
- `set_layer_folder`
- `set_layer_visible`
- `set_material`
- `set_rendering_options`
- `set_section_plane`
- `set_selection`
- `set_style`
- `set_texture`
- `set_visibility`
- `shadow_info`
- `show_all`
- `soften_smooth`
- `transform_component`
- `transform_entities`
- `undo`
- `unpaint`
- `update_scene`
- `weld_edges`
- `zoom_to`


## Practical MCP cheatsheet

Одна страница для быстрой подготовки бенчмарков и скриптов. Проверено на `sketchup-mcp2` v0.11.0 / SketchUp 2027.

- Карта проекта и команды: [project-map.md](project-map.md)
- Плейбуки задач: [playbooks/README.md](playbooks/README.md)
- Общая MCP-обвязка: `scripts/mcp_common.py`; бенчмарк-хелперы: `scripts/mcp_bench_common.py`; единый префлайт: `scripts/preflight.py`.

### Подключение и запуск

- Мост: TCP `127.0.0.1:9876`; токен берётся из `%APPDATA%\MCPforSketchUp\auth_token` и передаётся в `SKETCHUP_MCP_TOKEN`.
- В Python: `src/sketchup_mcp/connection.py`, `get_connection()` / `close_connection()`; один постоянный connection на весь прогон.
- `python scripts/dev_call.py --list` — список инструментов.
- `python scripts/dev_call.py --doctor` — версии client/installed/live.
- `python scripts/mcp_probe.py` — один сводный `eval_ruby`-запрос о модели/API.
- `python scripts/bench_colosseum.py --dry-run` / `python scripts/bench_taj_mahal.py --dry-run` — офлайн-проверка плана без SketchUp (их же запускает `preflight.py`).

### Единицы и примитивы

- **Все аргументы MCP — в миллиметрах**; внутри SketchUp дюймы (конвертация в хендлерах).
- `create_component`:
  - `type`: `cube | cylinder | cone | sphere`;
  - `position` — **min corner** [x, y, z], не центр;
  - `cube`: `dimensions=[sx, sy, sz]`, каждое `>= 0.1`;
  - `cylinder`: `[diameter, 0, height]`, `>= 1.0` (dims[1] игнорируется);
  - `cone`: `[diameter, 0, height]`, `>= 1.0`;
  - `sphere`: `[diameter, 0, 0]`, диаметр `>= 1.0`;
  - `segments` 3..128; `name` — имя группы.
- `transform_entities`: `ids` (строки id или `{"$ref":"name.id"}`), плюс хотя бы одно из `move` (мм), `rotation` (градусы), `scale` (без нулей), `mirror`.
  - Порядок поворотов: `R = Rz(rz) · Ry(ry) · Rx(rx)` вокруг центра общего bbox.
  - Балка вдоль локальной X из p1 в p2: `ry = asin(-dz/L)`, `rz = atan2(dy, dx)`, поворот вокруг середины.
  - Ориентированный бокс: создать `cube` с центром в нужной точке и повернуть `rotation [0,0,rz]`.
- `ellipse` из цилиндра: `create_component cylinder` диаметром `2a`, затем `transform_entities scale [1, b/a, 1]` (масштаб вокруг центра bbox).

### Batch и ссылки

- `batch {calls:[{tool, arguments, as?}, ...]}` — одна undo-операция, всё-или-ничего.
- `as` даёт имя результату; ссылка `{"$ref":"name.id"}` или `${name.field}` работает в аргументах последующих вызовов того же batch.
- Вложенные `undo/redo/batch` запрещены.
- Рекомендуемый размер пакета: ~140 записей (create+transform считаются двумя).

### Материалы, слои, камера

- `create_material {name, color:"#rrggbb", alpha?, metallic?, roughness?}` — повторное имя с тем же именем отклоняется.
- `set_material {id, material}` — группа/компонент/грань/ребро; имя материала или цвет.
- Слои/теги: одиночное или небольшое назначение — `set_entity_layer {id, layer}` (M6, один undo-шаг), плюс `rename_layer`, `delete_layer`, `set_layer_color`, `set_layer_visible`.
- Массовое назначение слоёв в бенчмарке — `assign_layers_by_prefix` в `scripts/mcp_bench_common.py`: один `eval_ruby` по префиксу имени группы `<Layer>__<tag>__<номер>` (проверено на gazebo: 5208/5208, `missing=[]`). Это ускоряющий обходной путь для генератора, а не общий MCP-контракт; для обычной работы использовать `set_entity_layer`.
- `get_viewport_screenshot` / `eval_ruby` + `active_view.write_image(filename:, width:, height:, antialias:)` — PNG; для `eval_ruby` возвращать `.to_json`.
- Камера: `Sketchup::Camera.new(eye, target, up)`, `perspective=true`, `fov=35`; `eye = center + dir_normalized * diag * factor`.

### Lifecycle через `eval_ruby` (вне времени геометрии)

- Новая пустая модель: `Sketchup.file_new`; затем очистить шаблон:
  `m=Sketchup.active_model; m.start_operation("Clear template", true); m.entities.clear!; m.commit_operation`.
  Перед `file_new` активная модель должна быть сохранена (`modified? == false`), иначе возможен диалог сохранения и зависание автоматизации; при необходимости сохрани её в scratch-файл.
- Сохранение: `m.save("C:/path/file.skp")` возвращает `true/false`; после успеха `modified? == false`. **Всегда проверяй `ok == true` и совпадение `m.path` с целевым путём** — при попытке перезаписать `.skp`, открытый в другой вкладке, `save` вернёт `false` и путь может уйти в `Documents`.
- Рабочий каталог для `.skp` и PNG лучше ASCII (`C:/skwork/...`), затем копировать в репозиторий.
- `eval_ruby` возвращает `.to_s` последнего выражения; `puts` не перехватывается.

### Инварианты для бенчмарков

- Геометрия — только MCP-инструменты; `eval_ruby` — только новая модель/сохранение/камера.
- Перед живым запуском: `--dry-run` должен вернуть `ok: true`; затем один smoke-batch (create → rotate → get → delete) в пустой модели, потом полный прогон.
- В отчёте разделять: время геометрии, время сглаживания/материалов/текстур, lifecycle/save/screenshot.
- Известные особенности: у наклонных балок скошенные торцы, поэтому bbox может немного выходить ниже z=0; `eval_ruby`-код работает в дюймах, если использовать геометрию напрямую.

### Как не переделывать: общие правила проверки результата

Основано на разборе переделок при сборке Тадж-Махала (2026-12-31): сначала не было сглаживания сфер, затем повторный запуск не смог перезаписать `.skp`, открытые в старых вкладках.

1. **Сначала минимальный вертикальный срез, потом массовая сборка.** Для новых визуальных или lifecycle-особенностей (сферы, текстуры, сглаживание, сохранение) проверь один представительный объект или один уровень (обычно `low`), открой PNG и убедись в результате. Только после визуальной приёмки запускай `medium`/`high`. `--dry-run` проверяет только структуру (типы, размеры, `$ref`), но не визуал, не сохранение и не диалоги SketchUp.
2. **Криволинейные примитивы (`sphere`, `cylinder`, `cone`) сглаживай сразу.** Плотная сетка рёбер UV-сферы/цилиндра выглядит как чёрная сетка. После создания группы применяй `soften_smooth {id, angle_deg: 35–45, soft: true, smooth: true}` (или помечай часть `smooth: true` в общем раннере) до скриншота; проверяй на одном шаре.
3. **Новый запуск — новый каталог.** Не сохраняй `.skp` поверх путей, уже открытых в других вкладках SketchUp: `model.save(path)` вернёт `false`, а `path`/`title` могут уйти в `Documents`. Используй `C:/skwork/<task>-<run-id>/` (или timestamp), либо закрывай/сохраняй старую вкладку перед повторным запуском; финальные файлы копируй в репозиторий после успешного сохранения.
4. **Проверяй postconditions сохранения и не считай `errors: []` успехом.** После `m.save(path)` проверь `ok == true`, `model.path` совпадает с целевым, `modified? == false`, файл существует и имеет ненулевой размер. При `ok == false` немедленно останавливай прогон с ошибкой; отдельно проверяй `entities`, `parts_created == parts_planned` и наличие PNG.
5. **Материалы и текстуры — сначала на одном объекте.** До массового `set_texture` убедись, что файл текстуры существует (ASCII-путь), материал создаётся, и посмотри результат; в отчёте считай текстуры/сглаживание/материалы отдельными фазами.
6. **После любого изменения визуальных свойств пересобирай в чистый каталог и проверяй PNG.** Не полагайся на старый `.skp`/PNG: проверяй `save.ok`, время изменения и сам снимок.
7. **Порядок приёмки:** `--dry-run` → smoke (create/rotate/delete) → один уровень + PNG → визуальная проверка → все уровни → `preflight.py`/тесты → отчёт. Ошибки и переделки фиксируй в отчёте честно: что сломалось, почему, какой финальный запуск успешен.

## Project map and workflow

Версия **0.11.0**. Форк `MagixNvrsk/sketchup-mcp2`: MCP-сервер (Python) + расширение SketchUp (Ruby).

### Быстрая навигация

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

### Основные команды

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

### Инварианты и известные грабли

- **Единицы MCP — мм**, `create_component.position` — min corner; см. `docs/mcp-extension-cheatsheet.md`.
- **Повороты:** `R = Rz·Ry·Rx` вокруг центра bbox; балка вдоль локальной X: `ry = asin(-dz/L)`, `rz = atan2(dy,dx)`.
- **Batch:** `as` + `{"$ref":"name.id"}`; один пакет — одна undo-операция, всё-или-ничего; ~140 записей на пакет.
- **`eval_ruby`** — только lifecycle/камера/диагностика; он исполняется в дюймах, если работать с геометрией напрямую, и не создаёт undo-операцию.
- **Новая модель:** `Sketchup.file_new`, затем очистить шаблон (`start_operation` + `entities.clear!` + `commit_operation`).
- **Сохранение:** `m.save("C:/skwork/.../file.skp")`; рабочие `.skp`/PNG — в ASCII-каталоге (`C:/skwork/...`), затем копировать в репозиторий.
- **Не сохранять пользовательскую модель** без согласования; тестовые модели — отдельные файлы.
- **Версия** синхронно в `VERSION`, `pyproject.toml`, `src/sketchup_mcp/__init__.py`, loader/`package.rb`; `preflight.py` проверяет это.
- **Ruby-базовая линия на Windows:** `3 failures, 5 errors, 1 skip` (известные падения); новые падения недопустимы. При проблемах с кириллицей в пути использовать ASCII-копию `C:\skwork\sk_mcp2`.
- **Токен** не выводить в чат/логи; брать из `%APPDATA%\MCPforSketchUp\auth_token` или `SKETCHUP_MCP_TOKEN`.

### Рабочий процесс

1. Прочитать `docs/project-map.md` и релевантный плейбук из `docs/playbooks/`.
2. Разведка одним пакетом: `git status`, точечный `grep`, `mcp_probe.py` / `preflight.py`, без чтения всех хендлеров подряд.
3. Сделать минимальный вертикальный срез; сначала офлайн-проверка (`--dry-run`, unit-тесты), затем один живой smoke, затем полный прогон.
4. После задачи обновить шпаргалку/плейбук/тест и запустить `scripts/preflight.py` (при необходимости `--tests`, `--live`).
5. Зафиксировать результат в отчёте/README и закоммитить артефакты.

## SketchUp Ruby Cookbook (eval_ruby)

Reference snippets for driving the SketchUp Ruby API directly via the
`eval_ruby` MCP tool. Use this when the high-level handlers
(`create_component`, `transform_component`, `boolean_operation`, joints…)
don't cover what you need — full models with walls, roofs, framing,
joist arrays, follow_me extrusions, transforms, world-space queries.

> **eval_ruby gate.** Every recipe in this cookbook is delivered to
> SketchUp via the MCP `eval_ruby` tool. It ships enabled; if the gate has
> been closed, calls come back as a message instead of running — open
> `Extensions → MCP Server → Settings...` and check «Enable Ruby evaluation»
> (you will be asked to confirm a security warning).

### Units: always convert mm ↔ inches

SketchUp stores all coordinates internally in **inches**, regardless of
model settings. Always convert at the boundary:

```ruby
MM = 25.4
# mm → inches (for input to API)
val_in = 100.0 / MM   # 100 mm → inches

# inches → mm (for reading from API)
val_mm = bounds.max.x * MM
```

### Inspect the open model

```ruby
model = Sketchup.active_model
MM = 25.4

# File path and title
model.path    # => "C:/path/to/file.skp"
model.title   # => "mymodel"

# Overall bounding box in mm
bb = model.bounds
size = "#{((bb.max.x-bb.min.x)*MM).round(1)} x #{((bb.max.y-bb.min.y)*MM).round(1)} x #{((bb.max.z-bb.min.z)*MM).round(1)} mm"

# List layers/tags with group counts
model.entities.grep(Sketchup::Group)
  .group_by{|g| g.layer.name}
  .map{|name, gs| "#{name}: #{gs.count}"}

# List all layer names
model.layers.map(&:name)
```

### Find and select entities

```ruby
# All groups on a specific layer
grps = model.entities.grep(Sketchup::Group).select{|g| g.layer.name == "Стены"}

# Find by entity ID (model level, not entities level!)
grp = model.find_entity_by_id(12345)   # correct
# model.entities.find_entity_by_id(id)  # WRONG — method doesn't exist

# Select in UI
model.selection.clear
grps.each{|g| model.selection.add(g)}

# Bounding box of a group in mm
bb = grp.bounds
w = (bb.max.x - bb.min.x) * MM
d = (bb.max.y - bb.min.y) * MM
h = (bb.max.z - bb.min.z) * MM

# Combined bbox of multiple groups (BoundingBox has no + operator)
min_x = grps.map{|g| g.bounds.min.x}.min
max_x = grps.map{|g| g.bounds.max.x}.max
# same for y, z
```

### Create geometry — reliable make_box helper

**Critical:** `face.pushpull` direction follows the face normal, which SketchUp determines
automatically and is NOT always +Z. Always check `face.normal.z` before pushing.

```ruby
MM = 25.4

# Safe box: always extrudes upward (+Z) regardless of face normal direction
def make_box(parent_ents, x_mm, y_mm, z_mm, w_mm, d_mm, h_mm)
  mm = 25.4
  grp = parent_ents.add_group
  face = grp.entities.add_face(
    [x_mm/mm,            y_mm/mm,            z_mm/mm],
    [(x_mm + w_mm)/mm,   y_mm/mm,            z_mm/mm],
    [(x_mm + w_mm)/mm,   (y_mm + d_mm)/mm,   z_mm/mm],
    [x_mm/mm,            (y_mm + d_mm)/mm,   z_mm/mm]
  )
  sign = face.normal.z >= 0 ? 1 : -1
  face.pushpull(sign * h_mm / mm)
  grp
end

model = Sketchup.active_model
model.start_operation("Build", true)

grp = make_box(model.entities, 0, 0, 0, 150, 150, 75)   # bottom plate
grp.name  = "bottom_plate"
grp.layer = model.layers["Обвязка"]

model.commit_operation
# grp.entityID is the stable integer ID for future lookups
```

### Stack elements precisely

Use `bounds.max.z` of the lower object as the `z_mm` start of the next one:

```ruby
MM = 25.4
# bounds of a group are in parent's local space (= world space if group is top-level)
# For nested sub-groups, bounds are in the parent group's local space
top_z_mm = (some_group.bounds.max.z * MM).round(3)
next_grp = make_box(model.entities, x, y, top_z_mm, w, d, h)
```

### Framed wall (studs + plates)

```ruby
MM = 25.4
model.start_operation("Wall", true)

wall_l = 3000.0; wall_d = 150.0; stud_h = 2850.0; plate_h = 75.0; stud_w = 50.0

wall = model.entities.add_group
wall.name = "wall_section"
wall.layer = model.layers["Стены"]

make_box(wall.entities, 0, 0, 0,              wall_l, wall_d, plate_h).name = "bottom_plate"
make_box(wall.entities, 0, 0, plate_h+stud_h, wall_l, wall_d, plate_h).name = "top_plate"

x = 0.0; i = 0
while x <= wall_l - stud_w
  make_box(wall.entities, x, 0, plate_h, stud_w, wall_d, stud_h).name = "stud_#{i}"
  x += 600.0; i += 1
end

model.commit_operation
```

### Wall with opening (door / window)

SketchUp automatically creates a hole when two coplanar faces share a loop.
Create the outer face and the opening face in the same group's entities, then pushpull the outer face.

```ruby
MM = 25.4
model.start_operation("Wall with opening", true)

wall_l = 3000.0; wall_t = 150.0; wall_h = 3000.0
op_x = 1000.0; op_w = 1000.0; op_z = 800.0; op_h = 1200.0

grp = model.entities.add_group
grp.layer = model.layers["Стены"]
e = grp.entities

# Outer wall face
outer = e.add_face(
  [0,          0, 0          ].map{|v| v/MM},
  [wall_l/MM,  0, 0          ],
  [wall_l/MM,  0, wall_h/MM  ],
  [0,          0, wall_h/MM  ]
)
# Opening face (coplanar, same plane) — SketchUp cuts the hole automatically
e.add_face(
  [op_x/MM,         0, op_z/MM        ],
  [(op_x+op_w)/MM,  0, op_z/MM        ],
  [(op_x+op_w)/MM,  0, (op_z+op_h)/MM ],
  [op_x/MM,         0, (op_z+op_h)/MM ]
)
# The outer face now has loops=2 (hole punched); pushpull extrudes the frame
sign = outer.normal.y.abs > 0.5 ? (outer.normal.y > 0 ? 1 : -1) : 1
outer.pushpull(sign * wall_t / MM)

model.commit_operation
# Verify: outer face should have face.loops.count == 2
```

### Gable roof (двускатная)

```ruby
MM = 25.4
bld_w = 4000.0; bld_l = 6000.0; ridge_h = 1500.0; z0 = 3000.0

model.start_operation("Gable roof", true)
grp = model.entities.add_group
grp.layer = model.layers["Кровля"]
e = grp.entities

# Left slope
e.add_face(
  [0,           0,         z0/MM         ],
  [0,           bld_l/MM,  z0/MM         ],
  [(bld_w/2)/MM, bld_l/MM, (z0+ridge_h)/MM],
  [(bld_w/2)/MM, 0,        (z0+ridge_h)/MM]
)
# Right slope
e.add_face(
  [bld_w/MM,     0,        z0/MM         ],
  [(bld_w/2)/MM, 0,        (z0+ridge_h)/MM],
  [(bld_w/2)/MM, bld_l/MM, (z0+ridge_h)/MM],
  [bld_w/MM,     bld_l/MM, z0/MM         ]
)
# Gable ends (triangles)
e.add_face([0,            0,        z0/MM], [bld_w/MM, 0,       z0/MM], [(bld_w/2)/MM, 0,       (z0+ridge_h)/MM])
e.add_face([0,            bld_l/MM, z0/MM], [(bld_w/2)/MM, bld_l/MM, (z0+ridge_h)/MM], [bld_w/MM, bld_l/MM, z0/MM])

model.commit_operation
```

### Hip roof (вальмовая)

```ruby
MM = 25.4
bld_w = 6000.0; bld_l = 4000.0; ridge_h = 1200.0; z0 = 3000.0

# Ridge runs along the long axis, inset by bld_l/2 from each short end
rs_x = bld_l / 2.0; re_x = bld_w - bld_l / 2.0
ry   = bld_l / 2.0; rz   = z0 + ridge_h

model.start_operation("Hip roof", true)
grp = model.entities.add_group
grp.layer = model.layers["Кровля"]
e = grp.entities

e.add_face([0,       0,        z0/MM], [bld_w/MM,  0,       z0/MM], [re_x/MM, ry/MM, rz/MM], [rs_x/MM, ry/MM, rz/MM])  # front
e.add_face([0,       bld_l/MM, z0/MM], [rs_x/MM, ry/MM, rz/MM], [re_x/MM, ry/MM, rz/MM], [bld_w/MM, bld_l/MM, z0/MM])  # back
e.add_face([0,       0,        z0/MM], [rs_x/MM, ry/MM, rz/MM], [0, bld_l/MM, z0/MM])   # left (triangle)
e.add_face([bld_w/MM,0,        z0/MM], [bld_w/MM, bld_l/MM, z0/MM], [re_x/MM, ry/MM, rz/MM])  # right (triangle)

model.commit_operation
```

### Face orientation when you build a shell face by face

`add_face` picks the front side of a face itself, and a shell built face by face (the roofs above, a pyramid, a sphere) can come out **inside-out**, every normal pointing into the body. `volume` and `manifold?` do not show it, but anything that reads normals does: `pushpull`, a material painted on the front side, a convex-or-concave edge test. Measured in SketchUp 2026.1:

- A new face takes its normal from the **vertex order** (the front is the side from which the points run counterclockwise), except that a horizontal face lying on the ground plane (z = 0) is turned **down**.
- A face added **next to existing faces** is oriented like them, whatever its own vertex order says.

So the first face of a shell decides every face joined to it. Builds of the plugin up to 0.3.1 made every sphere, and every cone above the ground plane, inside-out this way.

Check one face of the finished shell against an interior point and reverse the whole shell if that face points inward. The mean of a convex body's vertices lies inside it; the centre of its bounds need not (for example, a tetrahedron cut from the corner of a cube). Work in the group's own frame, where the faces, their normals and their vertices live:

```ruby
faces  = grp.entities.grep(Sketchup::Face)
pts    = faces.flat_map(&:vertices).uniq.map(&:position)
centre = Geom::Point3d.new(pts.sum(&:x) / pts.size, pts.sum(&:y) / pts.size, pts.sum(&:z) / pts.size)
f      = faces.first
pts    = f.vertices.map(&:position)
middle = Geom::Point3d.new(pts.sum(&:x) / pts.size, pts.sum(&:y) / pts.size, pts.sum(&:z) / pts.size)
faces.each(&:reverse!) if f.normal.dot(middle - centre) < 0   # the normal points toward the centre
```

Decide once for the shell, never face by face: joined faces must keep agreeing. A shell with no inside, such as a roof, has no centre to check against; test the direction you want instead and fix the first face right after adding it, so that the faces added next to it follow: `face.reverse! if face.normal.z < 0` for a slope that should face up.

### Rafter at slope angle

```ruby
MM = 25.4
bld_w = 4000.0; ridge_h = 1500.0; z0 = 3000.0
rafter_t = 50.0; rafter_h = 150.0

slope_len = Math.sqrt((bld_w/2)**2 + ridge_h**2)
angle     = Math.atan2(ridge_h, bld_w / 2)   # radians

model.start_operation("Rafter", true)
grp = model.entities.add_group
grp.layer = model.layers["Стропила"]
e = grp.entities
face = e.add_face(
  [0,            0,            0],
  [rafter_t/MM,  0,            0],
  [rafter_t/MM,  rafter_h/MM,  0],
  [0,            rafter_h/MM,  0]
)
sign = face.normal.z >= 0 ? 1 : -1
face.pushpull(sign * slope_len / MM)

# Rotate to slope angle around Y, then translate to position
rot = Geom::Transformation.rotation(ORIGIN, Y_AXIS, angle)
pos = Geom::Transformation.translation([0, 1000/MM, z0/MM])
grp.transform!(pos * rot)
model.commit_operation
```

### Array of floor joists

```ruby
MM = 25.4
span = 6000.0; width = 4000.0; joist_w = 50.0; joist_h = 200.0; step = 600.0

model.start_operation("Floor joists", true)
parent = model.entities.add_group
parent.layer = model.layers["Лаги пола"]

y = 0.0; i = 0
while y <= width
  joist = make_box(parent.entities, 0, y, 0, span, joist_w, joist_h)
  joist.name = "joist_#{i}"
  y += step; i += 1
end
model.commit_operation
```

### follow_me — profile along a path (e.g. mauerlat around perimeter)

```ruby
MM = 25.4
bld_w = 6000.0; bld_l = 4000.0; beam_w = 150.0; beam_h = 100.0; z0 = 3000.0

model.start_operation("Mauerlat", true)
grp = model.entities.add_group
grp.layer = model.layers["Обвязка"]
e = grp.entities

path = e.add_edges(
  [0,        0,       z0/MM], [bld_w/MM, 0,       z0/MM],
  [bld_w/MM, 0,       z0/MM], [bld_w/MM, bld_l/MM, z0/MM],
  [bld_w/MM, bld_l/MM, z0/MM], [0,       bld_l/MM, z0/MM],
  [0,        bld_l/MM, z0/MM], [0,       0,        z0/MM]
)
profile = e.add_face(
  [0, 0,         z0/MM          ],
  [0, beam_w/MM, z0/MM          ],
  [0, beam_w/MM, (z0+beam_h)/MM ],
  [0, 0,         (z0+beam_h)/MM ]
)
profile.followme(path)
model.commit_operation
```

### Traverse nested groups recursively

```ruby
def each_face(entities, depth = 0, max_depth = 4, &block)
  return if depth > max_depth
  entities.each do |e|
    if e.is_a?(Sketchup::Face)
      block.call(e, depth)
    elsif e.is_a?(Sketchup::Group) || e.is_a?(Sketchup::ComponentInstance)
      sub = e.is_a?(Sketchup::Group) ? e.entities : e.definition.entities
      each_face(sub, depth + 1, max_depth, &block)
    end
  end
end

# Usage
each_face(model.entities) do |face, depth|
  puts "d#{depth}: area #{(face.area * MM**2).round(0)} mm2"
end
```

### Get world-space vertex positions from a nested group

`vertex.position` returns LOCAL coordinates inside the group.
Multiply by the group's transformation to get world coordinates:

```ruby
world_pt = grp.transformation * vertex.position
```

### Move / transform

```ruby
MM = 25.4
# Translate by [dx, dy, dz] in mm
t = Geom::Transformation.translation([dx/MM, dy/MM, dz/MM])
grp.transform!(t)

# Rotate 45° around Z through the group's own center
t = Geom::Transformation.rotation(grp.bounds.center, Z_AXIS, 45.degrees)
grp.transform!(t)

# Scale 2× along X from center
t = Geom::Transformation.scaling(grp.bounds.center, 2.0, 1.0, 1.0)
grp.transform!(t)
```

### Materials

```ruby
mat = model.materials.add("wood")
mat.color = Sketchup::Color.new(180, 120, 60)   # RGB
grp.material = mat
grp.material = nil   # remove
```

### Layers

```ruby
model.layers.add("NewLayer")             # create
model.layers["Кровля"].visible = false   # hide
grp.layer = model.layers["Стены"]        # assign group to layer
model.layers.purge_unused                # clean up after erasing objects
```

### Delete

```ruby
model.find_entity_by_id(id).erase!
```

### Nested components for movable parts

Furniture with doors, drawers, or other parts that should move independently
(e.g. swing open, slide out) needs each part as its own ComponentDefinition,
nested inside the parent. A Group cannot be reused; only ComponentInstance can
share a definition across multiple instances and animations.

```ruby
MM = 25.4
model = Sketchup.active_model
model.start_operation("Cabinet with door", true)

# ----- Cabinet body (Group — single instance) -----
cabinet = model.entities.add_group
cabinet.name = "cabinet_body"
make_box(cabinet.entities, 0, 0, 0, 600, 400, 800)  # 600×400×800 mm

# ----- Door (ComponentDefinition — reusable, can be transformed) -----
door_def = model.definitions.add("cabinet_door")
make_box(door_def.entities, 0, 0, 0, 600, 20, 800)

# Place the door at the front face of the cabinet, with hinge at left edge.
hinge_pos = Geom::Point3d.new(0, 400/MM, 0)  # front face
door_inst = model.entities.add_instance(door_def, Geom::Transformation.new(hinge_pos))
door_inst.name = "front_door"

# To "open" the door: rotate around its hinge axis.
hinge_axis = Geom::Vector3d.new(0, 0, 1)
open_angle = 90.degrees
door_inst.transform!(Geom::Transformation.rotation(hinge_pos, hinge_axis, open_angle))

model.commit_operation
```

Reuse the same `door_def` for multiple identical doors:

```ruby
right_door = model.entities.add_instance(door_def,
  Geom::Transformation.new(Geom::Point3d.new(600/MM, 400/MM, 0)))
```

### Viewport snapshot via `View#write_image`

For non-destructive screenshots, deep-copy the camera and snapshot the
rendering-options keys you intend to change, mutate, write the image,
then restore. `View#camera=` and `RenderingOptions[]=` are UI state —
they don't enter the undo stack — so you don't need `model.start_operation`.

**Two non-obvious behaviors** (last verified against SketchUp 2026/2027):

- `Sketchup.send_action("viewIso:")` is **asynchronous** — the camera does
  NOT change before the call returns. Use direct `view.camera =
  Sketchup::Camera.new(eye, target, up)` for synchronous, locale-independent
  preset switching.
- The boolean rendering-options keys `DisplayShaded`, `DrawEdges`, `DrawFaces`
  are **WRITE-REJECTED** (`ArgumentError`). For switching rendering style use
  the `RenderMode` integer enum (`0` Wireframe / `1` Hidden Line / `2` Shaded /
  `3` Textured Shaded / `4` Monochrome / `5` Sketchy / `6` X-Ray).

```ruby
view  = Sketchup.active_model.active_view
model = view.model

# --- snapshot (deep copy — protects against future API changes that might
# return live references; empirically `view.camera` returns a fresh
# wrapper today, but the deep copy is defence-in-depth) ---
c = view.camera
snap_camera = Sketchup::Camera.new(c.eye, c.target, c.up)
snap_camera.perspective = c.perspective?
if c.perspective?
  snap_camera.fov = c.fov
else
  snap_camera.height = c.height
end
ro_keys = ["RenderMode"]
snap_ro = ro_keys.map { |k| [k, model.rendering_options[k]] }.to_h

# --- mutate (direct camera assignment + RenderMode enum) ---
# Production handler uses Helpers::Geometry.visible_bounds(model) to skip hidden entities.
bb     = model.bounds
center = bb.center
diag   = bb.diagonal
dist   = (diag.nil? || diag.to_f <= 0 ? 1000.0 : diag.to_f) * 1.5
offset = Geom::Vector3d.new(1, -1, 1)
offset.length = dist
eye    = center + offset
new_cam = Sketchup::Camera.new(eye, center, Geom::Vector3d.new(0, 0, 1))
new_cam.perspective = c.perspective?   # don't silently flip ortho→perspective
view.camera = new_cam
model.rendering_options["RenderMode"] = 2  # 2 = Shaded
view.zoom_extents                              # fine-tune framing after the rough preset

require "tempfile"
Tempfile.create(["snap_", ".png"]) do |tmp|
  tmp.close
  ok = view.write_image(
    filename: tmp.path,
    width: 800, height: 450,
    antialias: true,
    compression: 1.0,             # JPEG-only quality factor (0.0=max compression, 1.0=best quality); ignored for PNG
    transparent: false,
  )
  raise "write_image failed" unless ok

  bytes = File.binread(tmp.path)
  # ... use bytes (e.g. Base64.strict_encode64 for transport) ...
  puts "captured #{bytes.bytesize} bytes"  # peek so eval_ruby has a return value
end                                 # Tempfile auto-deletes here

# --- restore ---
view.camera = snap_camera
snap_ro.each { |k, v| model.rendering_options[k] = v }
```

Used internally by `Handlers::View.viewport_screenshot` (see
`mcp_for_sketchup/mcp_for_sketchup/handlers/view.rb`).

### Common pitfalls

| Mistake | Fix |
|---|---|
| `model.entities.find_entity_by_id(id)` | Use `model.find_entity_by_id(id)` |
| Passing mm values to API without conversion | Divide by 25.4 |
| Reading API coords as mm without conversion | Multiply by 25.4 |
| `bounds1 + bounds2` | Manually collect min/max across groups |
| No `start_operation` wrapper | Changes can't be undone; always wrap edits |
| `face.pushpull(h/MM)` assuming +Z direction | Check `face.normal.z` sign first (see `make_box` helper) |
| `vertex.position` assumed to be world space | Multiply by `grp.transformation` to get world coords |
| `bounds` of nested sub-group assumed to be world space | Bounds of sub-group are in parent's local space; apply parent's transformation if needed |
| `A.subtract(B)` expecting `A - B` | `Group#subtract` is reversed: returns `B - A`. Call `tool.subtract(target)` to get «target - tool» |
| `Sketchup::Model#undo` | Doesn't exist — use `Sketchup.send_action("editUndo:")` |
| `copy.name = "..."` on a group copy sharing a definition | `Group#name=` silently makes a shared-definition group unique (definitions diverge; verified on SU 2026). `add_instance` itself shares the definition — name the original before copying, or don't name copies you want shared |

## Live checks on a Windows VM, unattended

How an agent (or a person at a terminal) runs the live checks of a release against SketchUp on a Windows VM without anyone at the VM: install a plugin build, restart SketchUp, drive the Settings dialog with real clicks, and test what only a running SketchUp shows (the handshake, the token, Regenerate, a crash). It complements [`examples/smoke_check.py`](../examples/smoke_check.py), which covers the tools.

Placeholders: `<vm>` is the VM's SSH host, `<year>` the SketchUp version (`2027`), `<probe>` a scratch folder on the VM such as `%LOCALAPPDATA%\Temp\live-check`. Nothing here needs a secret in a file of the repository.

### Ground rules

- **Ask the VM's owner first** before anything that changes the VM beyond the plugin: scheduled tasks, an antivirus exception, killing SketchUp. Undo all of it at the end ([Clean up](#clean-up)).
- **Nobody uses the VM's mouse or keyboard** while the checks run: the clicks are real and land wherever the cursor is.
- **The token never reaches output, a log or a commit.** Copy it over SSH into a file readable only by you (`umask 077`), compare it by length, format and equality, and delete the copies afterwards. Print `hex64=True`, never the value.
- **Leave the model as you found it.** Name probes `probe_*` and erase them; `examples/smoke_check.py` deletes its components but leaves the tag "MCP Test" and a material ([`release.md`](release.md) §3).

### Requirements

- Windows with SketchUp and the OpenSSH server; key login for the account that is **logged in at the console** (`query user` shows it `Active`). An administrator account is needed only for the antivirus step.
- On the dev box: this repository, `uv`, and `SKETCHUP_MCP_HOST=<vm>`.

### Reaching the desktop from SSH

An SSH session has no desktop: a window started from it is invisible, and nothing in it can take a screenshot or click. Run those steps as a **scheduled task with an interactive logon** for the same user; it runs in the console session.

```powershell
# Once, over SSH (the remote shell is PowerShell). wscript keeps a console window from flashing.
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name   # not $env:USERDOMAIN: it may not resolve over SSH
$p  = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
$s  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$a  = New-ScheduledTaskAction -Execute wscript.exe -Argument '"<probe>\run.vbs"'
Register-ScheduledTask -TaskName LiveCheckProbe -Action $a -Principal $p -Settings $s
```

- `run.vbs` runs `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <probe>\job.ps1` hidden and waits (`WScript.Shell.Run cmd, 0, True`).
- `job.ps1` dot-sources a helper library, runs `body.ps1` with every stream redirected to `out.txt` (`Out-File -Encoding utf8`: Windows PowerShell's `*>` writes UTF-16), and writes `done.txt` in `finally`.
- One step from the dev box: `scp` a new `body.ps1`, `Start-ScheduledTask LiveCheckProbe`, wait for `done.txt`, read `out.txt`. A step takes three to five seconds.

The helper library (keep it ASCII: Windows PowerShell reads a script without a BOM as ANSI):

| Need | How |
|---|---|
| Physical coordinates | call `SetProcessDPIAware()` (user32) first, before anything asks for screen sizes |
| Screenshot | `System.Drawing`: `Graphics.CopyFromScreen` into a bitmap, saved as PNG; `scp` it back and look at it |
| Click | `SetCursorPos(x, y)`, then `mouse_event` left down and up |
| Typing | `System.Windows.Forms.SendKeys.SendWait` |
| Windows, buttons | UI Automation (`UIAutomationClient`): find an element by name and `InvokePattern.Invoke()` it — the confirm's **Yes**, for instance. An `HtmlDialog`'s page shows up as an element named after the page `<title>`; its rectangle is the content area |
| Clipboard | `Get-Clipboard` (it is per session, so it runs in the task too) |

**Microsoft Defender** flags a screenshot script as `HackTool:PowerShell/EmpireGetScreenshot` and blocks it (AMSI). It is a false positive for this use; with the owner's consent allow that one detection, and remove the allowance at the end:

```powershell
$id = (Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending | Select-Object -First 1).ThreatID
Add-MpPreference -ThreatIDDefaultAction_Ids $id -ThreatIDDefaultAction_Actions Allow
# at the end
Remove-MpPreference -ThreatIDDefaultAction_Ids $id
```

A VNC server on the VM with `vncdotool` on the dev box does the same (screenshots, clicks, typing) faster and without the antivirus step, at the cost of installing it.

### Installing a build and restarting SketchUp

1. **Close SketchUp cleanly**, so it writes its preferences: through the session's `eval_ruby`, `UI.start_timer(0.5, false) { Sketchup.quit }`. Check `Sketchup.active_model.modified?` first; a modified model would ask to be saved.
2. **Unpack the `.rbz`** — what Extension Manager's *Install Extension* does — over SSH: copy it as `<probe>\build.zip`, then `Expand-Archive -Force` into `%APPDATA%\SketchUp\SketchUp <year>\SketchUp\Plugins`. Compare one file's hash with the checkout (`Get-FileHash` against `sha256sum`). Over a **signed** build, delete its `mcp_for_sketchup` folder and `mcp_for_sketchup.rb` first: its `.rbe` files and signature would stay beside the new files ([`release.md`](release.md) §3).
3. **Start SketchUp** through a second interactive task whose action is `SketchUp.exe -RubyStartup "<probe>\start_mcp.rb"`, with `start_mcp.rb` containing `UI.start_timer(2, false) { MCPforSketchUp::Core::Application.start }`. The server starts without a menu click.
4. **The Welcome screen** waits for a template: list the windows (UI Automation) until `Welcome to SketchUp` appears, take a screenshot, click the template the model used before.
5. **Wait for the port** (`bash -c 'exec 3<>/dev/tcp/<vm>/9876'` in a loop), then `get_version` through the MCP session.

### The checks

- **Protocol and token.** A short Python script on the dev box using `sketchup_mcp.connection.SketchUpConnection`: a wrong token (random 64 hex), no token, a raw socket that sends `hello` and then `auth` with a wrong proof (expect `-32003` and a closed socket), a `hello` with `client_version` `0.4.0` and no `client_nonce` (`-32001`, "pre-dates socket authentication"), a 5000-byte frame header before the handshake (refused at the header), and a fake server on the dev box that answers `hello` with a made-up proof (the client refuses it and never sends `auth`).
- **Tools.** `SKETCHUP_MCP_HOST=<vm> SKETCHUP_MCP_SMOKE_REMOTE=1 SKETCHUP_MCP_TOKEN=… uv run python examples/smoke_check.py`, with the token read from the MCP config inside the command, not echoed. Then an `eval_ruby` call over 4 KiB and `get_viewport_screenshot`.
- **The server log.** SketchUp's Ruby Console cannot be read from outside. For the checks, set `Config.log_to_file = true` and `Config.log_file_path` to a file in `%TEMP%` through `eval_ruby` — in memory only, the saved settings stay as they were — and read the file over SSH. Look for `auth_failed` and `handshake_rejected` at WARN, with no token or proof in the line.
- **The Settings dialog.**
  - Open it with `MCPforSketchUp::UI::SettingsDialog.show`. `get_size` and `get_content_size` give the window in logical pixels.
  - A screenshot may show an `HtmlDialog` blank: its page is drawn on the GPU, and the capture does not always see it. Check the page from inside instead. `execute_script` runs in the page, but a callback added after the page loaded is not visible to it. So answer through one the dialog already has: replace `on_check_host` for one call with `define_singleton_method`, keep the payload, and put the original back.
  - Read layout from the DOM (`getBoundingClientRect`, `clientHeight`, `scrollHeight`). For a real click, multiply the page coordinates by the display scale and add the content area's origin.
  - Type into a field from JavaScript (`value =` plus an `input` event) when the page's reaction is what is tested. Click for real when the click is.
- **Regenerate.**
  1. Click Regenerate twice quickly. The screenshot must show one confirm.
  2. Press **Yes** through UI Automation.
  3. Click **Copy** and read the clipboard into `<probe>`. `scp` it into a private file and delete it on the VM.
  4. The MCP session, still on the old token, must now answer "does not know this token".
- **A crash after Regenerate.**
  1. `Stop-Process -Name SketchUp -Force` (what *End task* does), then restart as above.
  2. Connect once with the old token and once with the new one. Only the new one may be accepted.
  
  The token lives in its own file, written at once, for this reason. SketchUp's preferences reach the disk only on a clean exit.

### Clean up

- `Unregister-ScheduledTask` both tasks; remove the Defender allowance (and only yours: list `ThreatIDDefaultAction_Ids` before and after); delete `<probe>` and the log file in `%TEMP%`.
- Put the token SketchUp now has into the MCP client's config, delete the local copies, and reconnect the client (`/mcp` in Claude Code).
- Check that the model holds nothing of the checks (`get_model_info`).

## Troubleshooting

### `SketchUp not running or extension not started: ...`

The Python MCP server connected to the configured host/port but found nothing listening. Either:

- SketchUp isn't running, or
- The extension is installed but not started — open `Extensions → MCP Server → Start Server`.

The Python server stays alive after this error; the next tool-call retries the connect.

### `SKETCHUP_MCP_TOKEN is not set`, `does not know this token`, `rejected the token`

The client has no token, a malformed one, or one the plugin does not know — it was regenerated, or copied from another SketchUp. Open `Extensions → MCP Server → Settings...`, press **Copy**, put the token into `SKETCHUP_MCP_TOKEN` in the MCP client's config, and restart the client. "Does not know this token" can also mean that something other than the plugin listens on that port.

### `IncompatibleVersionError`

One side is older than the other accepts. The message names the outdated side and the minimum version it needs:

- **Client too old** — upgrade the Python package: run `uvx sketchup-mcp2@latest` once (or `uv pip install -U sketchup-mcp2` for a pip install), then restart your MCP client. A plain `uvx sketchup-mcp2` keeps running its cached version.
- **Plugin too old** — install the latest `.rbz` from [GitHub Releases](https://github.com/zinin/sketchup-mcp2/releases).

A client or plugin that predates socket authentication counts as too old as well: the message says it "pre-dates socket authentication".

Each side declares only the oldest counterpart it works with, so being newer never fails the handshake. Releases up to 0.3.1 are the exception: they accept only a counterpart of their own version, so moving past 0.3.1 means upgrading both once. The floors live in `src/sketchup_mcp/compat.py` (`MIN_RUBY`) and `mcp_for_sketchup/mcp_for_sketchup/core/compat.rb` (`MIN_PYTHON`).

### Tool-call timeouts on long operations

Bump `SKETCHUP_MCP_TIMEOUT` in your `.mcp.json` env block. Default is 60 seconds. Keep it well above 30 s: a chamfer or fillet call starts no new cut after 30 s inside SketchUp and then rolls back, and a client that gives up sooner can walk away from an edit that still commits.

SketchUp does not learn that the client gave up. After a timed-out call that changes the model, check the model with `get_component_info` or `list_components` before retrying — a blind retry can apply the edit twice (a double chamfer). The error message says the same. Read-only calls are safe to repeat.

### SketchUp UI freezes during big requests

Frame-decoding is capped at 50 reads × 64 KiB per client per tick (~3.2 MB) to keep the UI responsive, but a very large `eval_ruby` body or a runaway loop inside it will still freeze SketchUp until it returns. Break the work into smaller calls if you can.

### MCP client reports `connection timed out after 30000ms` at startup

If the client can't connect **but SketchUp itself is reachable** (e.g. `telnet <host> 9876` succeeds), the bottleneck is the Python server's own startup, not the link to SketchUp.

The usual culprit is running the server from a source checkout whose virtual environment lives on a **slow filesystem** — VMware Shared Folders (`vmhgfs-fuse`), VirtualBox shared folders, NFS/CIFS network drives, or WSL's `/mnt/...`. Python touches hundreds of small files at startup, and importing the FastMCP dependency stack from such a filesystem can take 30 s+ — past the client's init timeout. (A quick check: `time uv run python -c "import sketchup_mcp.app"` — if that takes tens of seconds, the filesystem is the problem.)

Keep the **virtualenv on a local disk**. With `uv`, point it there via `UV_PROJECT_ENVIRONMENT` in the server's `.mcp.json` env block — the project source can stay on the shared folder (it's small, and editable installs pick up changes live); only the dependency-heavy venv needs to be local:

```json
"sketchup": {
  "command": "uv",
  "args": ["run", "--directory", "/path/to/sketchup-mcp2", "python", "-m", "sketchup_mcp"],
  "env": {
    "UV_PROJECT_ENVIRONMENT": "/home/you/.venvs/sketchup-mcp2",
    "SKETCHUP_MCP_HOST": "127.0.0.1"
  }
}
```

The `uvx sketchup-mcp2` setup from the README isn't affected — `uvx` already keeps its environment under uv's local cache.

> **Why is the venv on a shared folder at all?** This bridge is typically run in an isolated VM setup — both Claude Code launched with `--dangerously-skip-permissions` and `eval_ruby` (arbitrary Ruby, full filesystem/shell access) enabled are risky enough to want a disposable VM. Typical layout: a Linux VM (Claude Code + MCP server) ↔ a Windows VM (SketchUp) connected through the SSH tunnel described in [README → Security model](../README.md#security-model), project on a host-shared folder — which is exactly why the `UV_PROJECT_ENVIRONMENT` note above matters.

## Playbooks

### Индекс плейбуков

Короткие сценарии для типовых работ. Перед началом — `docs/project-map.md` и `docs/mcp-extension-cheatsheet.md`.

- [Новый или изменённый MCP-инструмент](playbooks/new-mcp-tool.md)
- [Правка геометрии/операции SketchUp](playbooks/geometry-operation.md)
- [Бенчмарк или исследование в живом SketchUp](playbooks/benchmark-research.md)
- [Отчёт и публикация результата](playbooks/report-document.md)

Общий принцип: сначала минимальный вертикальный срез и офлайн-проверка, потом один живой smoke, затем полный прогон и отчёт.

### Плейбук: бенчмарк или исследование в живом SketchUp

1. **Зафиксировать старт.** Записать время начала задачи (например, в `C:/skwork/<name>_task_start.txt`); в отчёт войдёт время от старта до запуска скрипта в SketchUp.
2. **Выбрать масштаб.** Объект, уровни детализации (low/medium/high), единицы (мм), ориентир габаритов, материалы, состав фаз (ноги/арки/трибуны/...).
3. **Использовать общие модули.**
   - `scripts/mcp_common.py` — соединение, таймированные вызовы, валидация batch, новая модель, сохранение, камера, smoke;
   - `scripts/mcp_bench_common.py` — части геометрии (`beam_part`, `oriented_box_part`, цилиндры/конусы, эллипсы), `plan_dry_run`, `build_scene_level`.
   - Не копировать `Bench`, подключение и lifecycle в новый скрипт.
4. **Офлайн-валидация.** Новый скрипт должен поддерживать `--dry-run`: проверить типы, размеры, `$ref`, количество батчей и оценить bbox без SketchUp. Без `ok: true` живой запуск не делать.
5. **Smoke.** Запустить `--smoke` или один batch create → rotate → delete в новой пустой модели; убедиться, что `entities_after = 0`.
6. **Живой прогон.** Одно постоянное соединение; каждая версия — в новой пустой модели, отдельный `.skp` и PNG в ASCII-каталоге (`C:/skwork/...`); время геометрии и материалов считать раздельно, lifecycle/save/screenshot в время геометрии не включать.
7. **Проверка.** Сверить `parts_created == parts_planned`, `entity_count`, bbox, отсутствие ошибок, визуально проверить PNG. При необходимости повторить только проблемный уровень.
8. **Публикация.** Скопировать `.skp`, `.png`, `results.json` в `benchmarks/<name>/`, написать отчёт в `docs/<name>-benchmark-<date>.md` по плейбуку отчёта; закоммитить и запушить.

### Плейбук: правка геометрии или операции SketchUp

1. **Определить инвариант.** Что именно должно измениться: геометрия, bbox, рёбра, материалы, статистика операции или поведение при отказе. Проверить соответствующий хендлер (`handlers/geometry.rb`, `operations.rb`, `materials.rb`) точечным поиском.
2. **Посчитать офлайн.** Размеры/координаты в мм перевести в дюймы для Ruby API при необходимости; проверить математику на Python или небольшом Ruby-тесте. Учесть, что `create_component.position` — min corner, а не центр.
3. **Подготовить тесты.**
   - Ruby-тест на успешный случай, граничный случай и ошибку;
   - Python-тест, если меняется MCP-обёртка или контракт.
4. **Smoke в изолированной модели.** Не работать в пользовательской модели: через `eval_ruby` создать новую `Sketchup.file_new`, очистить шаблон, построить минимальный объект, выполнить операцию, проверить `get_component_info`/bbox/`list_entities`; при необходимости вернуть `undo`.
5. **Полный сценарий.** Если нужен сложный объект — собрать его через `mcp_common.py`/`mcp_bench_common.py`, предварительно прогнав `--dry-run`. Сохранять только в ASCII-рабочий каталог (`C:/skwork/...`) и при необходимости делать скриншот через `render_png`.
6. **QA.** Python- и Ruby-тесты; после правки Ruby — собрать/установить `.rbz` и перезапустить SketchUp, затем `scripts/mcp_probe.py`.
7. **Отчёт.** Зафиксировать, что проверено, какие ограничения остались; приложить пути к скриншотам/файлам. Удалять/сохранять тестовые объекты только по согласованию.

### Плейбук: новый или изменённый MCP-инструмент

1. **Разведка одним пакетом.** `git status`, найти аналогичный инструмент в `src/sketchup_mcp/tools.py` и его Ruby-обработчик в `mcp_for_sketchup/mcp_for_sketchup/handlers/`; проверить `handlers/dispatch.rb` (имя wire-инструмента и `ALLOWED_ARGS`).
2. **Контракт.** Определить имя MCP-обёртки (`tools.py`), wire-имя, аргументы, единицы (мм наружу, внутри Ruby дюймы), коды ошибок (`-32602` — неверные параметры) и возвращаемую структуру.
3. **Минимальный срез.** Реализовать сначала основной успешный путь, затем отказы и граничные случаи. Не менять несвязанные хендлеры.
4. **Тесты.**
   - Python: `tests/test_*` на схему/валидацию аргументов обёртки.
   - Ruby: `test/test_*.rb` на логику хендлера (включая ошибки и откат операции).
   - Для контрактных изменений — проверить `test/test_dispatch_strict_args.rb` и wire-тесты.
5. **QA.**
   - `.venv\Scripts\python.exe scripts\preflight.py --tests`
   - Ruby: `C:\Ruby34-x64\bin\ruby.exe test/run_all.rb` — допустима только известная база `4 failures, 4 errors, 1 skips` на Windows; новых падений быть не должно.
   - Если менялся Ruby-плагин: `rake plugin:build plugin:install` и перезапуск SketchUp.
6. **Живой smoke.** `scripts\dev_call.py --doctor`, затем один вызов нового/изменённого инструмента на тестовой модели; проверить результат и откат/ошибку.
7. **Документация.** При изменении контракта обновить `docs/mcp-extension-cheatsheet.md` или профильную документацию; при необходимости — `CHANGELOG.md`.
8. **Коммит.** Только после зелёных проверок; запушить в `master` согласно правилам проекта.

### Плейбук: отчёт и публикация результата

### Структура отчёта

1. **Заголовок и дата**, объект/задача, версия плагина и SketchUp, ОС, единицы и масштаб.
2. **Цель и границы** — что именно проверялось и что не входило.
3. **Время** — если есть замер подготовки: старт задачи, запуск скрипта, готовность, длительность этапов.
4. **Методика** — какие инструменты использовались, что таймилось отдельно, что исключено (например, `eval_ruby` lifecycle).
5. **Результаты** — сводная таблица, таблица фаз, проверки (dry-run, smoke, entity_count, bbox, ошибки).
6. **Ограничения и примечания** — известные особенности, незакрытые вопросы.
7. **Изображения** — встроенные PNG из `benchmarks/<name>/` с относительными ссылками.
8. **Файлы** — ссылки на `.skp`, PNG, `results.json` и скрипты.

### Чек-лист перед финалом

- [ ] Все упомянутые файлы реально существуют в репозитории и имеют актуальные размеры.
- [ ] Ссылки в Markdown ведут на существующие пути; изображения открываются.
- [ ] Нет токенов, паролей и приватных ключей в тексте и логах.
- [ ] `scripts/preflight.py` (при необходимости `--tests`/`--live`) прошёл.
- [ ] Для изменений плагина выполнены сборка/установка и проверка `--doctor`, если это требовалось.
- [ ] Коммит с осмысленным сообщением; при публикации — `git status --short --branch` и `git log -2` подтверждают push.
- [ ] В финальном ответе — короткие итоги, абсолютные/репозиторные пути и реальные ограничения.

## Performance and call budget

- **Одно постоянное соединение на прогон:** `get_connection()` / `close_connection()`; не пересоздавать процесс/соединение на каждый вызов. Сервер отвечает по таймеру с шагом 0.1 с, поэтому лишние handshake-циклы заметны.
- **Один сводный probe вместо серии:** `scripts/mcp_probe.py` (один `eval_ruby`) для модели/API; короткий smoke-before-full на 1–2 вызова.
- **`batch` для нескольких мутаций:** одна RPC-операция и один undo-шаг, всё-или-ничего; `as` + `{"$ref":"name.id"}` / `${name.field}` работают внутри batch. Держи разумный размер пакета (~140 записей).
- **Лимиты дорогих вызовов:** `get_viewport_screenshot` — только по необходимости (для промежуточных проверок `max_size` 800–1200); `zoom_extents` — только когда нужно перекадрировать; `get_model_info` — в конце этапа; для рёбер использовать существующий `edge_indices`, а не перебирать все.
- **Контроль регрессий скорости:** периодически замерять 100 `get_model_info` на одном соединении (среднее), 20 `create_component` одним batch против 20 отдельных вызовов и полный эталонный сценарий; сравнивать с предыдущим замером.


## Knowledge base maintenance and sync

- **Единственный источник истины:** этот файл. Старые справочники (`project-map.md`, `mcp-extension-cheatsheet.md`, `sketchup-ruby-cookbook.md`, `live-testing.md`, `troubleshooting.md`, `playbooks/*.md`) оставлены тонкими указателями на соответствующие разделы; не дублируй в них знания.
- **MCP prompt `sketchup_modeling_strategy`** генерируется из секции с маркерами `<!-- BEGIN PROMPT:sketchup_modeling_strategy -->` / `<!-- END PROMPT:sketchup_modeling_strategy -->` в этом файле:
  - `python scripts/knowledge_sync.py --write` — обновить `src/sketchup_mcp/strategy_prompt.py`;
  - `python scripts/knowledge_sync.py --check` — проверить синхронизацию, версию, каталог инструментов и ссылки;
  - проверка также входит в `scripts/preflight.py` и `pytest`.
- **При изменении API/версии:** обновить разделы базы, сгенерировать prompt, обновить тесты и выполнить `scripts/preflight.py --tests`.
- **История и отчёты** (`roadmap.md`, `bugs.md`, `test-results-*.md`, бенчмарки) остаются вне ядра базы как архив; актуальные правила живут здесь.


## MCP Prompt: `sketchup_modeling_strategy`

Текст MCP-промпта (генерируется в `src/sketchup_mcp/strategy_prompt.py`; не редактировать сгенерированный файл вручную).

<!-- BEGIN PROMPT:sketchup_modeling_strategy -->
```text
You are working with a SketchUp model through the sketchup-mcp server.
Follow this strategy to be effective and avoid common pitfalls.

# 1. Pre-flight — ALWAYS start with
- get_model_info() — units, model bbox, layer list, the number of
  top-level entities, and the groups open for editing (editing).
- If the user references existing geometry: list_components or
  find_components(name=...) to locate IDs (paginated: check "truncated"
  and page with offset/limit).
- For visual context after major changes:
  get_viewport_screenshot(view_preset="iso", zoom_extents=true).

# 2. Tool priority
1. Typed tools first — create_component, transform_component,
   set_material, boolean_operation, chamfer_edge, fillet_edge,
   create_mortise_tenon, create_layer, delete_component. They handle
   units, transactions, and edge cases.
2. eval_ruby ONLY when typed tools cannot express the operation
   (custom curves, Follow Me, complex transformations,
   ComponentDefinition manipulation, layer attributes).
3. Never use eval_ruby for things a typed tool already does — you
   lose validation, mm-conversion, and atomic undo.

# 3. Conventions
- ALL linear dimensions are millimeters at the MCP boundary.
  SketchUp's Ruby API uses inches internally; the server converts.
- ALL angles are degrees.
- ALL coordinates — positions, bbox_mm, transform targets — are in
  world (model) coordinates, nested entities included, whether or not a
  group is open for editing.
- transform_component.position is an ABSOLUTE world target: the entity's
  bbox-min corner lands exactly there (same anchor as
  create_component.position), applied AFTER rotation/scale — the
  bbox-min promise holds for combined calls too. rotation/scale are
  relative, about the world axes through the world bbox center.
- When the user has a group or component open for editing in SketchUp,
  create_component puts the new object inside it, as SketchUp's own
  tools do; get_model_info.editing shows the open path.
- Entity IDs: pass them back exactly as returned — integer or string,
  both are accepted by every id parameter.
- New geometry lives inside SketchUp Groups so it can be moved/deleted
  as a unit.
- create_component minimum dimension: 0.1 mm for cube, 1.0 mm for
  curved types; defaults are a 100 mm cube.
- create_component accepts an optional name — set it so
  find_components can locate the part later.

# 4. After every mutation — verify
- Geometry, material, boolean, and edge tools return
  {id, name, type, bbox_mm} (edge tools add edges_*/stats). bbox_mm is null
  when the entity ended up with no geometry (e.g. a boolean difference
  consumed the whole body) — treat null as "inspect what happened", not as
  an error. When bbox_mm is present, read it to confirm the result matches
  the intent before the next step (and to relocate the entity if its id
  becomes stale after destructive operations).
- create_mortise_tenon returns {mortise, tenon}, each {id, name, type,
  bbox_mm}. Both boards come back with new ids and keep their names. The
  boards must touch face to face; a joint that cannot be built is
  refused, and nothing is half-built.
- Boolean, edge and joinery results come back as new groups with new
  ids. They keep the target's name when they replace it
  (boolean_operation only with delete_originals=true; otherwise the
  result is named Union, Difference or Intersection).
- Other tools — delete_component, create_layer, undo, list/find
  queries, get_model_info, get_selection — have their own response
  shapes; see the tool docs.
- For visual confirmation across multiple parts:
  get_viewport_screenshot(view_preset="iso", zoom_extents=true).

# 5. Error recovery
- If a mutation produced wrong geometry — call undo immediately, then
  retry with corrected parameters. Do not pile up bad geometry hoping
  to fix it later.
- boolean_operation, chamfer_edge, fillet_edge are unreliable on
  non-manifold meshes. If they fail, try with simpler input or use
  eval_ruby for a manual workaround.
- Edits inside a component or group placed more than once are refused
  (shared: true in list/find rows): changing one would change every
  copy. To change all copies, edit the definition through eval_ruby; to
  change one, make it unique first (instance.make_unique through
  eval_ruby) and use the new ids of the entities inside it.
- If a tool says SKETCHUP_MCP_TOKEN is not set or the token is wrong,
  repeat the message to the user verbatim: only they can copy the token
  from SketchUp.

# 6. Known traps
- Group#subtract is REVERSED: A.subtract(B) returns B - A. Inside
  eval_ruby, to get "target minus tool", call tool.subtract(target).
- Sketchup::Model#undo does not exist. The undo MCP tool uses
  Sketchup.send_action("editUndo:") internally. It undoes the last step
  of SketchUp's shared undo stack — possibly the user's own edit, not
  your last call — and answers before SketchUp has processed it: verify
  the model afterwards.
- eval_ruby works in inches, opens no undo operation of its own (wrap
  edits in model.start_operation / commit_operation), and its defs and
  constants become global in SketchUp's Ruby session.
- get_model_info.entity_count counts top-level entities only.
- Layers in SketchUp are visibility flags, not folders. Adding an
  entity to a layer doesn't move it in the hierarchy.

# 7. Joinery defaults
For mortise-and-tenon joints (create_mortise_tenon) and for joints
built with eval_ruby (dovetails, finger joints), when the user doesn't
specify:
- create_mortise_tenon needs boards aligned with the model's axes (a
  rotation of a multiple of 90° in total, theirs and their groups') and
  not open for editing; the joint follows the model's X, Y and Z;
- joint dimensions ≈ 0.3-0.5 × board thickness;
- number of fingers/tails: 3-5 for typical drawer-width boards
  (200-400 mm);
- if uncertain, ASK before generating — joints are hard to fix after
  the fact without scrapping the boards.

# 8. Newer tool groups (M4-M6)
- M4 view/scenes/sections/shadows: get_camera, set_camera, zoom_to, list_scenes, create_scene, update_scene, select_scene, create_section_plane, set_section_plane, list_section_planes, shadow_info.
- M5 files/export/import: export_scene (skp/obj/dae/stl/png/jpg/dwg/dxf/pdf), read_export_file, import_scene, save_model, save_as, open_model. An untitled model cannot be exported to skp; open_model refuses unsaved changes unless force=true.
- M6 tags/attributes/annotations/settings/visibility/hatch: rename_layer, delete_layer, set_layer_color, set_layer_visible, set_entity_layer; layer folders; get/set/list/delete_attribute; add_text, add_3d_text, add_dimension_linear, add_dimension_radial; model_settings, get_statistics, purge_model; set_visibility, isolate, show_all; list/add/set/get_hatch_pattern.
- Use typed tools first here too; verify each mutation (bbox_mm, ids, get_model_info at the end of a stage) and clean temporary objects.

# 9. eval_ruby gate
eval_ruby ships enabled, but the user can close the gate in the
SketchUp extension's Settings. If a call to eval_ruby returns an error
whose text starts with "eval_ruby is disabled.", it is not a fault in
your code: it is the extension's actionable instruction for the user.
Surface the full message to the user verbatim — do not paraphrase, do
not retry the same code, do not silently fall back to typed tools
without telling the user that eval was unavailable. The user can enable Ruby evaluation in
Extensions → MCP Server → Settings... — the checkbox is «Enable Ruby
evaluation».
```
<!-- END PROMPT:sketchup_modeling_strategy -->
