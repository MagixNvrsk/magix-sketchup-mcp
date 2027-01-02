# magix-sketchup-mcp Knowledge Base

Canonical source of truth for AI agents and developers.  
Current for version **0.26.0** (verified 2027-01-02).

## How to use this base

- **AI entry point:** root [`AGENTS.md`](../AGENTS.md). Read it and this file before any task.
- **Canonical sections below:** project overview, constraints, commands, configuration, architecture, complete tool reference, practical MCP cheatsheet, project map, Ruby cookbook, playbooks, live checks, troubleshooting, performance and maintenance.
- **Excel/JSON-friendly per-tool reference:** see **Tool reference (all 114 MCP tools)** below — generated from `src/sketchup_mcp/tools.py`, `TOOL_ANNOTATIONS`, and the live checklist.
- **Full live acceptance:** [`docs/m7-full-checklist.md`](m7-full-checklist.md) — 98/98 PASS on 2026-12-31; `export_plan_projection` (0.12.0) 2026-12-31; `look` (0.13.0), `get_guide`, `summarize_scene`, safe mode, context log (0.14.0), Ruby API/pick/state/resources (0.15.0), `activity_log` (0.16.0) — 2027-01-01; `loft_profiles` (0.18.0) 2027-01-01; live smoke 0.25.0 (2027-01-02): `examples/smoke_check.py` 28/28 PASS plus targeted `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings`, `sweep_profile scale`. 0.26.0: pytest 483 passed/1 skipped, Ruby 1161 runs/0 failures/1 skip, preflight 6/6; Trimble-signed `mcp_for_sketchup_v0.26.0-signed.rbz` published in GitHub Release v0.26.0 and PyPI 0.26.0 (CI release run 53254476134); live smoke 0.26.0 was not re-run.
- **Release process:** [`docs/release.md`](release.md).
- **History and reports:** `docs/roadmap.md`, `docs/bugs.md`, `docs/test-results-*.md`, benchmark reports.
- **Lazy domain knowledge (no SQL):** [`knowledge/INDEX.md`](../knowledge/INDEX.md) is the routing table; open only triggered topic files (solid_modeling, roof, walls, openings, foundation, site, floors, heating, loads, textures, hierarchy, ruby_api, archetypes, transactions, versions, look — 16 topics). `scripts/kb.py topics|get|rules|search|check` is the CLI; `AGENTS.md` stays a short always-loaded core (<= 80 lines). Checked machine rules live in topic metadata (`checked: true`); unchecked topics are notes only.
- **Solid modeling policy:** [`knowledge/solid_modeling.md`](../knowledge/solid_modeling.md) — monolithic solids by functional role by default, no overlapping volumes, CSG union/difference/intersection, disjoint mortar joints, exact roof polygons and true wedge arch voussoirs, and closed lofted transitions (`loft_profiles`). Pure geometry helpers live in `scripts/solid_model.py` (`roof_plan_faces`, `roof_face_polygons_3d`, `roof_clipped_courses`, `arch_voussoirs`, `running_bond_layout`, `monolith_ring_spec`) and are unit-tested; existing benchmark generators/models are not rebuilt yet.
- **Geometry postconditions:** `scripts/geometry_check.py` reads checked thresholds from `knowledge/` and validates the live model with typed MCP tools only (no `eval_ruby`). Profiles: `winter-pavilion`, `gazebo`, `gazebo-final`, `loft`, `lathe`, `shell`, `structure`, `scene`, `normative`. Run `python scripts/geometry_check.py --profile winter-pavilion --phases roof,walls,openings`; `--profile loft --phases loft` checks `Loft_*` groups are closed with positive volume (self-intersection is not checked automatically); `--profile scene` checks scene compiler geometry hierarchy/structure and, in 0.26.0, `scene.attributes` consistency (`spec_node_id`/`spec_type`/`build_seq` with tags and parent structure).
- **Texture library:** `scripts/texture_library.py` is the single stdlib-only procedural generator/catalog (30 entries, no Pillow); `gazebo_textures.py`, `taj_textures.py`, `winter_textures.py` are thin compatibility wrappers; `knowledge/textures.md` is synced by `knowledge_sync.py`.

> Update this file and related docs whenever behavior changes. Keep the canonical version here; other reference files are thin pointers. The knowledge base is kept in English: English is cheaper and faster for AI models; code identifiers and API names stay as-is.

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
- **Strict tool arguments (M-29)**: `handlers/dispatch.rb::ALLOWED_ARGS` lists every tool's parameters; any other argument is refused with -32602 `unknown argument 'x' for tool`. A new tool parameter goes into that table too, or every call that passes it is refused. On the Python boundary `src/sketchup_mcp/app.py` sets FastMCP's `ArgModelBase` to `extra="forbid"`, so an undeclared MCP argument fails validation before any wire call too.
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
uvx magix-sketchup-mcp        # production-style (from PyPI)

# Build .rbz extension package
cd mcp_for_sketchup && ruby package.rb && cd ..

# Unit tests
ruby test/run_all.rb           # Ruby (minitest; stdlib + rubyzip and a git checkout for the package test)
uv run pytest tests/ -q        # Python (pytest); the wire-contract test runs only with SKETCHUP_MCP_CONTRACT=1 (CI job `contract`)
#   tests that read the plugin's source or the docs (marker `checkout`, fixture `ruby_const`) skip in the sdist, which ships the Python side only

# Live integration smoke-check (requires SketchUp running + plugin started)
python examples/smoke_check.py # 28-step end-to-end on an empty model (core categories, not the full 114-tool checklist)

# Lazy knowledge base, geometry postconditions and texture catalog
python scripts/kb.py check
python scripts/kb.py topics
python scripts/kb.py get roof
python scripts/geometry_check.py --profile winter-pavilion --phases roof,walls,openings
python scripts/texture_library.py --write-catalog
```

- Test baseline at 2027-01-02: Python `461 passed, 1 skipped`; Ruby `1143 runs, 5784 assertions, 0 failures, 0 errors, 1 skip` (the skip is the POSIX file-modes test on Windows); no new failures are acceptable.
- Other example scripts in `examples/`: `smoke_multi_client.py` (multi-client load check).
- Unattended live checks on a Windows VM are described in **Live checks on a Windows VM, unattended** below.
- Full live checklist for all 114 tools on a model copy: [`docs/m7-full-checklist.md`](m7-full-checklist.md) (2026-12-31 — 98/98 PASS full checklist; `export_plan_projection` live smoke 2026-12-31; `look` live smoke 2027-01-01; `get_guide` and `summarize_scene` live smoke 2027-01-01; `ruby_api_lookup`, `describe_sketchup_type`, `pick_entity`, `state_snapshot` and the SketchUp-backed resources live smoke 2027-01-01; `activity_log` live smoke 2027-01-01; `loft_profiles` live smoke 2027-01-01; live smoke 0.25.0 on 2027-01-02 — `examples/smoke_check.py` 28/28 PASS plus `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings`, `sweep_profile scale`).
- Generate/check the knowledge base: `python scripts/knowledge_sync.py --write` / `--check`; preflight includes this check.

## Configuration

**Ruby (SketchUp extension)** — settings are edited through `Extensions → MCP Server → Settings...` (the API name stays `UI.menu("Plugins")`) and persisted in SketchUp preferences under section `MCPforSketchUp`. The only launch-time environment override is `SKETCHUP_MCP_AUTOSTART` (`1`/`true`/`yes`/`on` enables auto-start, `0`/`false`/`no`/`off` disables it for that process; other values fall back to the saved pref); `handlers/export.rb` takes its temp directory from `TEMP` / `TMP`.

| Setting | Default | Notes |
|---|---|---|
| Host | `127.0.0.1` | bind address. **⚠ Security:** a LAN address or `0.0.0.0` lets every machine that can reach the port try to connect: a client still needs the token, but the traffic is **not encrypted** (readable, and changeable after the handshake). On networks you do not trust keep `127.0.0.1` and use the reverse SSH tunnel in README → Security model. Settings warns about any non-loopback host (`Core::Net.loopback?`, the check the server's bind WARN uses too). |
| Port | `9876` | 1..65535 |
| Token | made on first load | 64 hex characters (32 random bytes), in the file `MCPforSketchUp/auth_token` (not a preference; see the handshake bullet above). Shown read-only with **Copy** and **Regenerate**; Regenerate saves a new token, then disconnects every client. Never typed, logged or sent. |
| Log Level | `WARN` | `DEBUG` / `INFO` / `WARN` / `ERROR`. Default `WARN` so info/debug never clutter SketchUp's shared Ruby console; every emitted line is prefixed `[<UTC iso8601>] [MCPforSU] [LEVEL]`. |
| Enable Ruby evaluation | **on** | Gates `eval_ruby`. Ships enabled; uncheck to close the gate. Re-enabling it pops a blocking security confirm (arbitrary code ⇒ full filesystem/network/shell). |
| Start MCP server automatically when SketchUp opens | `false` | Opt-in auto-start: after plugin load `Core::Application.schedule_auto_start` arms a `UI.start_timer` that calls `Application.start`. Off by default so a local TCP server is not opened without the user asking; `SKETCHUP_MCP_AUTOSTART=1`/`0` overrides for one launch (e.g. `scripts/quickstart.ps1`). A corrupt non-boolean pref falls back to `false`. |
| Log to file | `false` | Mirror every console line to a UTF-8 file (written in addition to the console, not instead of it). |
| Log file path | `<tmpdir>/mcp_for_sketchup.log` | Target for log-to-file; a leading `~` is expanded. Append-only — no automatic rotation or size cap; rotate/clean it up yourself. |

Log-level changes apply immediately. Enabling Ruby evaluation requires confirming the security warning. Host/port changes prompt the user to restart the server if it is running. The auto-start checkbox takes effect on the next SketchUp launch (the current session can still use `Extensions → MCP Server → Start Server`).

**Python (MCP server invoked by an AI client)** — configured through ENV in the client's MCP config:

- `SKETCHUP_MCP_HOST` (default `127.0.0.1`) — where to connect to the SketchUp extension
- `SKETCHUP_MCP_PORT` (default `9876`)
- `SKETCHUP_MCP_TIMEOUT` (default `60` seconds) — keep it well above 30 s: an edge op starts no new cut after 30 s inside SketchUp and then rolls back. SketchUp does not know the client gave up, so after a timed-out mutating call check the model (`get_component_info` / `list_components`) before retrying.
- `SKETCHUP_MCP_LOG_LEVEL` (`DEBUG` / `INFO` / `WARN` / `ERROR`; default `INFO`)
- `SKETCHUP_MCP_SAFE_MODE` (`0` default; `1`/`true`/`yes`/`on` enables) — the `eval_ruby` wrapper sends `safe_mode=true`, so the plugin statically checks the code before evaluating it (Ripper AST, else a token deny-list heuristic). Refused constructs: eval/instance_eval/class_eval/module_eval, system/exec/spawn, backticks/%x, IO.popen, require/load, file writes/deletes (File/IO/Dir), Socket/Net::HTTP, exit/exit!/abort/at_exit, ObjectSpace (-32602 with the reason). This guards the MCP path against prompt-injected code; it is **not a sandbox**.
- `SKETCHUP_MCP_CONTEXT_LOG` (`0` default; `1` enables) — append one JSONL line per `tools/list` and tool call with event/tool names and sizes only (tool count, serialized chars, prompt chars, text chars, image bytes, error code); arguments and result content are never written. `SKETCHUP_MCP_CONTEXT_LOG_FILE` overrides the path (default `<tempdir>/sketchup_mcp_context.jsonl`).
- `SKETCHUP_MCP_TOKEN` — the token from the plugin's Settings (Copy); whitespace around it is dropped. Required: without a well-formed one every tool and `get_version` answer with the instruction and no socket is opened. The eager connect at startup is bounded to 5 s apart from `SKETCHUP_MCP_TIMEOUT`; `magix-sketchup-mcp --version` prints the version.

`examples/smoke_check.py` honors the same `SKETCHUP_MCP_HOST` / `SKETCHUP_MCP_PORT` / `SKETCHUP_MCP_TOKEN` (via `sketchup_mcp.config`) and stops before connecting without a token. For a split-host setup — Linux dev box + Windows SketchUp — there are two ways. **LAN address:** `SKETCHUP_MCP_HOST=192.168.x.y uv run python examples/smoke_check.py`; a non-loopback host counts as remote. **Reverse SSH tunnel** (README → Security model; the plugin stays on `127.0.0.1`): the host is loopback, so also set `SKETCHUP_MCP_SMOKE_REMOTE=1`, e.g. `SKETCHUP_MCP_SMOKE_REMOTE=1 uv run python examples/smoke_check.py`. Either way the `export_scene` file lands on the SketchUp host, so step 18 falls back to asserting Ruby returned a non-empty path (file existence cannot be verified across the network). Without the variable, a loopback host makes step 18 look for the file on this machine and fail; `_export_file_is_local` in the script decides.

## Architecture

```
AI client -> Python MCP (FastMCP) -> TCP socket :9876 -> Ruby extension -> SketchUp model
```

JSON-RPC 2.0 envelopes; each MCP tool is a thin Python wrapper that builds a JSON-RPC payload and sends it over the persistent socket. Ruby dispatches by method name to a handler module.

### Python side — `src/sketchup_mcp/`

| File | Role |
|---|---|
| `app.py`, `__main__.py` | FastMCP server entry point |
| `tools.py` | One MCP tool wrapper per Ruby handler (FastMCP definitions) |
| `annotations.py` | `TOOL_ANNOTATIONS` (read/destructive flags) and `WIRE_NAMES`; tool registry metadata |
| `prompts.py` | MCP prompt definitions (`sketchup_modeling_strategy`; imports generated text) |
| `strategy_prompt.py` | Generated prompt text from this knowledge base (update with `scripts/knowledge_sync.py --write`) |
| `connection.py` | Persistent TCP socket, length-prefix framing, `asyncio.Lock` |
| `config.py` | ENV-driven config |
| `errors.py` | `SketchUpError` parsed from JSON-RPC error envelopes |
| `server.py` | CLI entry point (`[project.scripts]` -> `magix-sketchup-mcp`) |
| `compat.py` | Single source of truth for Python<->Ruby version compatibility (`MIN_RUBY`, `check_ruby_version`) |
| `auth.py` | Client side of the token handshake: token check, nonces, HMAC proofs, token messages |
| `guides.py`, `guides_data.py` | Lazy knowledge guides: `get_guide` logic and the `sketchup://guide/{topic}` resource; `guides_data.py` is generated from `knowledge/*.md` by `scripts/knowledge_sync.py --write` |
| `context_log.py` | Opt-in local JSONL context log (`SKETCHUP_MCP_CONTEXT_LOG=1`): event/tool names and sizes only, plus the `tools/list` hook |
| `resources.py` | SketchUp-backed MCP resources: `sketchup://model`, `sketchup://object/{entity_id}`, `sketchup://material/{name}` |

`eval_ruby` is the escape hatch — passes arbitrary Ruby code straight through.

### Ruby side — `mcp_for_sketchup/mcp_for_sketchup/`

| Subtree | Role |
|---|---|
| `main.rb` (~75 lines) | Loads modules in order, loads the token, registers the Extensions -> MCP Server menu (`UI.menu("Plugins")`) |
| `core/` | `application.rb`, `server.rb`, `client_state.rb`, `framing.rb`, `config.rb`, `compat.rb`, `auth.rb` (token, nonces, HMAC proofs), `net.rb` (the one loopback check), `logger.rb`, `errors.rb`, `safe_mode.rb` (static check of `eval_ruby` code: Ripper AST or token deny-list) |
| `handlers/` | One file per tool group: `dispatch.rb`, `geometry.rb`, `operations.rb`, `joints.rb`, `materials.rb`, `export.rb`, `plan.rb`, \`look.rb\`, \`files.rb\`, \`model.rb\`, \`introspection.rb\`, \`state.rb\`, \`scene.rb\`, \`m6.rb\`, \`eval.rb\`, \`view.rb\`, \`system.rb\` |
| `helpers/` | Shared utilities: `units.rb`, `validation.rb`, `entities.rb`, `geometry.rb`, `operation.rb` (the one undo-step wrapper), `frames.rb` (world matrices, the walk up the parents, shared definitions) |
| `ui/` | Settings dialog: `settings_dialog.rb`, `settings_validator.rb`, `settings.html` |

All created geometry lives inside SketchUp **Groups** so it can be selected/moved/deleted as a unit.

The complete per-tool reference (all 114 MCP tools, generated from `tools.py`) is in **Tool reference (all 114 MCP tools)** below. All entity-returning handlers respond `{id, name, type, bbox_mm}`, with `bbox_mm` in world coordinates, so an AI client can re-locate entities by bounding box if their IDs become stale after destructive operations.

> **SketchUp version requirement (viewport screenshot only):** `get_viewport_screenshot` was verified on SketchUp 2026 and 2027. Only `Sketchup::Camera#is_2d?` is a hard floor (introduced in SU 2018); the behaviors of `view.camera=` (synchronous) and `Sketchup::RenderingOptions["RenderMode"]` (writable enum) were empirically confirmed on 2026/2027 and may differ on earlier versions. Older SketchUp builds are not tested and not officially supported by this tool. All other tools target the same baseline as the rest of the plugin.

## Working with eval_ruby

For recipes that drive the SketchUp Ruby API directly — walls, roofs, framing, joist arrays, follow_me extrusions, transforms, world-space conversions, common pitfalls — see [`docs/sketchup-ruby-cookbook.md`](sketchup-ruby-cookbook.md). Use typed MCP tools first; `eval_ruby` is the escape hatch.

## MCP Prompts

The server exposes one MCP prompt — `sketchup_modeling_strategy` — defined in `src/sketchup_mcp/prompts.py`, which imports the generated text from `src/sketchup_mcp/strategy_prompt.py`. It teaches the model the project conventions (pre-flight checks, typed-tools-vs-`eval_ruby`, millimeter/degree units, post-mutation `bbox_mm` verification, known traps). MCP-aware clients (e.g. Claude Desktop) surface it in the slash menu. Important: this is an MCP prompt, not a tool; a direct TCP client (`dev_call.py`) does not receive it unless the MCP client explicitly requests the prompt.

## Releasing

For the step-by-step PyPI + GitHub release workflow (version bump → build → sign and check live → TestPyPI → PyPI → tag → release), see [`docs/release.md`](release.md).


### Plan projection export — schema `sketchup-plan-projection/1`

`export_plan_projection` writes a plan export file (json, png, or both) into the SketchUp host's temp directory `%TEMP%/sketchup_exports/sketchup_plan_<timestamp>.{json,png}` and returns a compact summary. It is read-only for the model, needs no `eval_ruby`, and is listed in `Dispatch::READ_ONLY_TOOLS`.

- **Walk and visibility.** Traversal starts at `model.entities` (an open editing context is ignored). A container is effectively visible when the entity is not `hidden?`, its tag's own `visible?` flag is true, every ancestor tag folder's `visible?` is true (nested `LayerFolder` chains are computed in Ruby; `Layer#visible?` alone is not trusted), and every ancestor container is visible. Hidden parents hide the whole subtree. `locked` is reported as a flag, not treated as hidden. `include_hidden=true` adds hidden entities/tags with `hidden`, `visible`, `hidden_reasons` (`entity`, `tag`, `tag_folder`, `ancestor`) and root `tags.folders[]` / `tags.tags[]` entries carrying `name`, `path`, `own_visible`, `effective_visible`.
- **Coordinates and transforms.** Every coordinate is world millimetres after the full parent chain of `Geom::Transformation`s (rotation, scale, mirroring). `world_matrix` is 16 floats column-major with the translation column (elements 12..14) in mm. Shared component definitions are emitted once per instance with its own `path`, `path_ids`, `entityID`, `persistent_id` and matrix. `world_bbox_mm` and `projected_bbox_mm` come from transformed vertices (never a transformed AABB).
- **Projection.** Top view: `view: "top"`, `normal: [0,0,-1]`, `right: [1,0,0]`, `up: [0,1,0]`, `units: "mm"`, `handedness: "right-handed"`; Z is dropped, Y is not mirrored. Faces carry `normal` (world unit vector) and `facing` (`up`/`down`/`vertical`), `outer_world`/`holes_world` and `outer`/`holes`; outer loops are counter-clockwise (positive signed area) and holes clockwise (negative signed area) in projected XY, and world loops keep the same vertex order. Faces/edges collapsed in projection are omitted and counted in `stats.degenerate_faces` / `degenerate_edges`; `degenerate_holes` counts collapsed holes. Other entity types (texts, dimensions, guides, section planes, images) are counted in `stats.ignored_entities`.
- **Detail levels.** `detail: "containers"` emits containers with bounds only (`geometry_extracted: false`, `faces`/`edges` absent); `detail: "geometry"` (default) adds face and edge records. Container `world_bbox_mm` covers the geometry included under it (after visibility and filters); empty visible containers have `null` bounds.
- **Filters.** `z_range_mm: [min, max]` keeps elements whose world Z interval intersects the range inclusively (`zmax >= min && zmin <= max`); elements are listed whole, never clipped — this is an attribute filter, not a section cut. In `containers` detail a container is kept when its included geometry intersects the range (empty containers are omitted and counted in `containers_skipped_z_range`). `tag_filter` accepts tag names and/or tag folder names (a folder selects all descendants, nested too); a selected container carries its whole effectively visible subtree, non-matching ancestors stay in `path`/`path_ids`, and the filter never revives hidden tags or hidden entities. Unknown names are refused with -32602. `max_entities` caps container records; when hit, the JSON root carries `truncated: true`, `stats.containers_omitted`, a warning, and the MCP summary repeats `truncated: true`.
- **Order and determinism.** Children are walked sorted by `entityID`; JSON has no timestamp, so two calls on an unchanged model write byte-identical JSON (only file names differ by microsecond stamp).
- **Limits.** The JSON is geometry with effective visibility, not a rendered drawing: it does not perform hidden-line removal. Only the temporary export file is written; the model, its `modified?`, tags, scenes, selection and camera are untouched on the JSON path.
- **PNG.** `format: "png"` renders the viewport with a parallel top-view camera (`perspective = false`, up `[0,1,0]`) framed on the effectively visible geometry with a 4% margin (min 10 mm; never `model.bounds`), keeps the current style/RenderMode, restores the camera in `ensure` (also on failure, including a perspective camera's stored height so a later switch to Parallel Projection keeps the user's zoom), and validates the PNG signature and IHDR dimensions. `tag_filter`, `z_range_mm` and `include_hidden` affect the JSON only and add explicit warnings because tags/visibility are never toggled. An active section plane adds a warning (the PNG may show a section-clipped view); a 2D / match-photo camera is refused (-32602). PNG metadata in the reply: camera eye/target/up/height, frame visible bbox, margin, view size, pixels per mm, render mode, visible counts.
- **Reading JSON back.** `read_export_file` accepts `.json` in addition to the export formats (same 5 MiB default / 20 MiB cap, extension checked from the path).

### Declarative scene compiler, DX and capabilities (0.20.0–0.26.0)

`build_scene` compiles scene-spec-v1 ([`docs/scene-spec-v1.md`](scene-spec-v1.md)) into SketchUp groups deterministically. Specs are validated before any mutation (`-32602`): one root node, unique IDs, depth ≤ 8, expanded nodes ≤ 5000, array count ≤ 256, tag on parents, materials/transforms checked. Nodes are `group`, `array` and universal archetypes (`box`, `rect_box`, `cylinder`, `ellipsoid`, `panel`, `board_deck`, `stone_blocks`, `glazing`, `tree`, `bush`, `rock`, `pot_plant`, `slab`; see [`knowledge/archetypes.md`](../knowledge/archetypes.md)); `mode=append` creates a new root, `mode=replace` removes only a previously compiled root with the same `root_name`. The reply includes `root_id`, type counts, groups, faces/edges, materials, build timing, warnings and stats. `scripts/scene_check.py` validates specs offline.

**`build_scene` v2 (0.26.0):** every compiled group carries local attributes `spec_node_id`, `spec_name`, `spec_type`, `build_seq`; the reply adds `entity_id`, `node_map` (limit 5000 with `node_map_total`/`node_map_truncated`/`node_map_pages`) and `array_expanded` (counts only, expanded array elements are not individually listed). Root `spec_state` JSON and the model dictionary `MCPforSketchUp_Scene_Builds` keep `spec_hash` (sha256 of nodes without transform deltas) and node hashes. `mode="increment"` (optional `root_id`) diffs by `node_id`: new nodes are added, changed params/type/parent replace the node subtree (`updated_params`), changed transform/material/tag is applied in place (`updated_transform`), missing nodes are erased (`removed`), matching nodes untouched (`unchanged`); one `Operation.run`. `scene_check.py new.json --predict --previous old.json` prints the offline diff. `mode=append`/`replace` remain; container markers default to true and report `marker_edge`.

**DX and contract hardening (0.26.0):** `scripts/bootstrap.ps1` performs one-command Windows bootstrap (working `SketchUp.exe` selection, release `.rbz` install with signed/unsigned fallback, `uv` venv by `.python-version`, visible launch, port wait, doctor + smoke, `-Check` diagnostics); `scripts/client_config.py` emits client configs (`multitool|opencode|claude|codex|manual`, UTF-8 without BOM, unquoted executable, token-file placeholder, `--check`); recipes in [`docs/clients.md`](clients.md). `helpers/marker.rb` adds an idempotent 1 mm marker edge on `MCPforSketchUp_Marker` to containers created in transactions (`marker: false` opts out, `marker_edge` returned), see [`knowledge/transactions.md`](../knowledge/transactions.md). `src/sketchup_mcp/validators.py` rejects bad `lathe_profile.prof_segments`, smooth sweep radius and non-planar closed sweep paths with `-32602` + `hint` before the wire and normalises `mirror_entities.created` to dicts. `core/capabilities.rb` gates hatching and tag folders to SketchUp 2027+ with honest `-32602` hints; unknown versions are conservative; `get_model_info`, `get_version` and `dev_call --doctor` expose `capabilities`; matrix in [`knowledge/versions.md`](../knowledge/versions.md). `knowledge/look.md` documents `views[].png_base64` and `dev_call --out`; R10f/g/h cover materials in `build_scene` params, separate optional elements, and incremental scene edits.

Solid updates: `shell_entities` v2 accepts `caps {top,bottom}` (`closed`/`ring`/`open`), `ends` preset (`caps`/`rings`/`open`), `algorithm` (`auto`/`extrusion`/`sections`), `levels`, `bottom_mm` and `open_z`; `lathe_profile` revolves a planar `[r,z]` or `points3d` profile (`segments`, `prof_segments`, `arc_deg`, twist); `sweep_profile` supports variable `scale` (scalar or `{t,scale}` nodes). Geometry profiles `loft`, `lathe`, `shell`, `structure` and `scene` validate these results.

### Look — one visual call (0.13.0)

`look` answers "what does this look like?" with PNG images in a single call. Ruby returns `{mode, shading_used, bounds_mm, views: [{view, width, height, bytes, png_base64}]}`; the Python wrapper turns each `png_base64` into an MCP `image` content block and adds one JSON text block `{mode, shading_used, bounds_mm, views: [{view, width, height}]}` (the base64 stays on the wire only). It is read-only for the model and listed in `Dispatch::READ_ONLY_TOOLS`: no save, `modified?` unchanged, tags/selection/scenes untouched; everything it changes (camera, a perspective camera's stored height, `RenderMode`) is snapshotted before the first change and restored in `ensure`, including on failure.

- **Modes.** `viewport` (default) captures the current viewport without touching the camera. `angles` frames `target_ids` (union of `world_bbox_mm`) or `Geometry.visible_bounds(model)` and shoots up to 6 views: preset names (`front`, `back`, `left`, `right`, `top`, `bottom`, `three_quarter`, `iso`) or `[x, y, z]` directions from the target towards the eye (default `front, right, top, three_quarter`); `distance` (mm) overrides the default eye distance `diag * 1.5`. `plan` uses a parallel top-view camera (up `[0, 1, 0]`) framed on the target/visible geometry with a 4% margin (min 10 mm). `scene_views` is the read-only acceptance preset: it returns four PNGs (`iso`, `front`, `right`, plus orthographic `plan`) framed on `target_ids`/visible geometry; `distance` applies to the three perspective views; it never saves camera or scenes. A 2D / match-photo camera is refused (-32602) for `angles`, `plan` and `scene_views`; an empty visible bbox or `target_ids` with no bounding box gives -32602 `nothing to frame`.
- **Shading and size.** `shading` temporarily sets RenderMode (`rendered` = textured shaded 3, `shaded` 2, `hidden_line` 1, `wireframe` 0, `xray` 6); `default` leaves rendering options alone. `max_size` caps the largest side of each PNG (200..2000, default 768) keeping the viewport aspect ratio; total raw image bytes over 32 MiB are refused (-32000).
- **Bounds.** `bounds_mm` is `{min, max}` in world mm (an inverted/empty bbox is treated as empty); it is `null` for `mode: viewport`.
- **Parity.** `look` and `export_plan_projection(format: "png")` share the same perspective-height restore handling; the `plan` mode framing mirrors the plan projection PNG.

### Lazy guides — `get_guide` and `sketchup://guide/{topic}` (0.14.0)

`get_guide(topic=None)` serves the lazy knowledge base on demand and runs inside the Python server (no SketchUp connection, not a wire command — listed in `annotations.LOCAL_TOOLS`, so it is not in the retry set or Ruby's `Dispatch` tables). Without a topic it returns JSON `{count, topics: [{topic, title, summary, checked, triggers}]}` (13 topics); with a topic (`roof` or `roof.md`, case-insensitive) it returns the Markdown of `knowledge/<topic>.md`; an unknown topic is an error result `[-32602] unknown guide topic ...; available: ...`. The MCP resource `sketchup://guide/{topic}` (`mime_type: text/markdown`) serves the same text. The single source is `knowledge/*.md` (the `scripts/kb.py` CLI is unchanged); `scripts/knowledge_sync.py --write` generates `src/sketchup_mcp/guides_data.py` (title, summary, triggers, checked, body) and `--check` verifies it is in sync, so an installed wheel works without a repo checkout.

### Compact scene summary — `summarize_scene` (0.14.0)

`summarize_scene(fields=…, query=…, root=…, limit=50, offset=0)` lists the direct child groups and component instances of the model root (default) or of one container (`root=id`) — one compact row per object, not the whole hierarchy. Each row always has `id` (drill down with `get_component_info`, `list_entities` or `summarize_scene(root=id)`); `fields` selects the rest from `name`, `type`, `tag`, `hidden`, `bbox`, `location`, `size`, `children`, `children_count`, `materials`, `topology`, `shared`, `depth`, `definition` (default minimal: `name, type, tag, hidden, bbox`). `location` is the world bbox min `[x,y,z]` mm, `size` the world extents `[dx,dy,dz]` mm, `children` the direct child containers `[{id,name,type}]` (first 100), `children_count` the direct child entity count, `materials` the distinct material names in the subtree (first 50 sorted), `topology` `{faces, edges}` in the subtree, `hidden` true when the entity or its tag is hidden. `query` is a case-insensitive substring of the entity name or a component definition name. Expensive fields are computed only for the returned page; the reply is `{root: {id|null, name, type}, fields[], rows[], total, offset, returned, truncated}` with `truncated: true` while more rows match. Unknown fields are refused (-32602). Read-only and retry-safe (`Dispatch::READ_ONLY_TOOLS`).

### Safe mode for `eval_ruby` (0.14.0)

With `SKETCHUP_MCP_SAFE_MODE=1` the `eval_ruby` wrapper adds `safe_mode=true` (a Ruby-only argument in `Dispatch::ALLOWED_ARGS`, not an MCP parameter); `handlers/eval.rb` calls `Core::SafeMode.check!(code)` before `eval`. When `Ripper` is loadable the code is parsed and the AST walked; otherwise a token deny-list heuristic runs and the refusal says so. Refused with -32602 (message names the violation and says what to rewrite): forbidden methods `eval`, `instance_eval`, `class_eval`, `module_eval`, `system`, `exec`, `spawn`, `popen`, `fork`, `syscall`, `require`, `require_relative`, `load`, `autoload`, `exit`, `exit!`, `abort`, `at_exit`; backtick / `%x` command literals; file write/delete through `File`/`IO`/`Dir`/`Pathname` (`write`, `binwrite`, `open`, `new`, `delete`, `unlink`, `rename`, `truncate`, `mkdir`, `rmdir`, `symlink`, `link`, `chmod`, `chown`; reads such as `File.read` stay allowed); forbidden constants `Socket`, `TCPSocket`, `UDPSocket`, `ObjectSpace`, `FileUtils`, `Net`, `OpenURI`. Ordinary SketchUp API code (geometry, materials, camera, `write_image`, JSON) passes. **This is a guard for the MCP `eval_ruby` path against prompt-injected code, not a sandbox** — dynamic dispatch and unmodelled constructs can evade it; default off.

### Context log (0.14.0)

`SKETCHUP_MCP_CONTEXT_LOG=1` appends one JSON line per `tools/list` (`event`, `tools`, `serialized_chars`, `prompt_chars`) and per tool call (`event`, `tool`, `blocks`, `text_chars`, `image_bytes`, `is_error`, plus `error_code` on a SketchUp error) to `<tempdir>/sketchup_mcp_context.jsonl` (`SKETCHUP_MCP_CONTEXT_LOG_FILE` overrides). Arguments and result content are never logged, and a logging failure never breaks a call. Measured on 0.15.0: 106 tools, `tools/list` 126 722 serialized chars (36 258 in docstrings + 60 348 in schemas; about 32k tokens), `sketchup_modeling_strategy` prompt 8 875 chars. The 0.15.0 pass trimmed the 5 longest tool descriptions (~3.7k chars); the log is how to re-measure after description changes. Measured on 0.16.0: 107 tools, `tools/list` 128 518 serialized chars (37 103 in docstrings + 61 006 in schemas), prompt 8 875 chars (the new tool adds ~1.8k chars).

### Ruby API introspection — `ruby_api_lookup`, `describe_sketchup_type` (0.15.0)

`ruby_api_lookup(query, limit=20)` searches a reflection index built inside the plugin at call time from 37 key SketchUp/Geom classes (`API_CLASS_NAMES`): class names, method names and constants — real `instance_methods`, `Method#arity` and `Method#parameters`. `describe_sketchup_type(type)` returns `{type, found, kind, superclass, ancestors[], methods: [{name, arity, parameters, own}], constants[]}` for a full name (`Sketchup::Face`) or a unique short name (`Face`, case-insensitive). Unknown names return up to 5 suggestions (`suggestions[]`) instead of an error; a blank query or type is refused (-32602). Read-only, no network, no `eval_ruby`; handler `handlers/introspection.rb`.

### Viewport pick and state snapshot — `pick_entity`, `state_snapshot` (0.15.0)

`pick_entity(x, y)` calls `View#pick_helper(x, y)` with viewport pixels from the top-left corner (checked against `vpwidth`/`vpheight`, -32602 outside) and returns `{x, y, viewport, count, picked, entity|null, path[]}`: the best leaf entity `{id, name, type}` (containers also carry `tag` and `shared`) and the top-level-to-leaf path when `path_at` provides one. `state_snapshot(compare=true)` fingerprints top-level groups/components (ids and names), hidden layers, selection, active edit path and `modified?` and returns `{snapshot, compared_to_previous, changes}`; with compare and a previous snapshot of the same path/title, `changes` reports added/removed/renamed containers (counts and first 50 each) and changed modified?, selection, active path and hidden layers. Read-only; handler `handlers/state.rb`. Observer-recorded changes (including edits made in the SketchUp UI) are served by `activity_log` (0.16.0).

### SketchUp-backed MCP resources (0.15.0)

Besides `sketchup://guide/{topic}`, the Python server registers `sketchup://model` (get_model_info payload), `sketchup://object/{entity_id}` (get_component_info; a non-numeric id is rejected) and `sketchup://material/{name}` (exact-name row from list_materials; an unknown name lists up to 10 hints). All are `application/json` text and call the read-only SketchUp tools over the existing bridge (`resources.py`). Mention search and an MCP App viewport need client support and are not provided. The lazy guide `knowledge/ruby_api.md` "Writing Ruby that works on any SketchUp" (version check, reflection instead of hardcoded enums, start_operation/commit_operation, localized names, explicit return) is served by `get_guide` and `sketchup://guide/ruby_api`.

### Observers and activity log — `activity_log` (0.16.0)

`handlers/activity.rb` keeps resident SketchUp observers attached to the active model: a `ModelObserver` (transactions start/commit/abort/undo/redo, active path, explode, place component, post-save), an `EntitiesObserver` on `model.entities` (element added/modified/removed, erase entities) and a `SelectionObserver` on `model.selection` (added/removed/bulk change/cleared, including the `onSelectedRemoved` alias SketchUp fires). An `AppObserver` registered via `Sketchup.add_observer` (`expectsStartupModelNotifications` true) attaches the three observers to models opened or created later (`onNewModel`, `onOpenModel`, `onActivateModel`) and detaches on `onCloseModel`; `main.rb` calls `Handlers::Activity.install!` at plugin load. Every observer callback is wrapped in `Activity.guard` — an error is swallowed and never reaches the SketchUp UI.

Events are recorded in an in-memory ring buffer of `MAX_EVENTS = 200` entries (`dropped` counts evicted events); per-kind and per-origin counters keep aggregates even after eviction. `Dispatch.call_handler` wraps every handler call in `Activity.with_mcp_origin`, so events caused by MCP tool calls are tagged `origin: "mcp"` and edits made by the user in the SketchUp UI are tagged `origin: "user"` (`ModelObserver` transaction events fire at `commit_operation`, inside the wrapper for tool calls). `activity_log(origin="all", since_seq=0, limit=50)` is read-only for the model and cursor-based: it returns events with `seq > since_seq` (filtered by origin `all`/`user`/`mcp`), the first `limit` of them in order, with `truncated`, `latest_seq` and `next_since_seq` for paging; no state is cleared, so a retry with the same `since_seq` returns the same page. Invalid `origin`, negative `since_seq` or `limit` outside 1..200 are refused with -32602. Reply: `{tracked, origin, since_seq, latest_seq, next_since_seq, buffered, buffer_limit, dropped, total_matching, returned, truncated, counts, origins{user, mcp}, last_event_at, model{title, modified}, events[]}`; an event is `{seq, kind, origin, at, ...}` (entity events add `entity{id, name, type}` or `entity_id`; transaction events add `model` and `modified`). Read-only and retry-safe (`Dispatch::READ_ONLY_TOOLS`, `annotations.py`).

### Claude Code / Codex plugin manifests (0.16.0)

Optional distribution manifests: `.claude-plugin/marketplace.json` lists the Claude plugin at `integrations/claude/magix-sketchup-mcp/` (`.claude-plugin/plugin.json`, `.mcp.json`, `README.md`); `integrations/codex/.agents/plugins/marketplace.json` lists the Codex plugin at `integrations/codex/plugins/magix-sketchup-mcp/` (`.codex-plugin/plugin.json`, `.mcp.json`; `integrations/codex/README.md`). Both `.mcp.json` files launch `uvx --from magix-sketchup-mcp==<version> magix-sketchup-mcp` pinned to the package version; Claude passes `SKETCHUP_MCP_TOKEN` via `env`, Codex passes `SKETCHUP_MCP_TOKEN`, `SKETCHUP_MCP_HOST`, `SKETCHUP_MCP_PORT`, `SKETCHUP_MCP_TIMEOUT`, `SKETCHUP_MCP_SAFE_MODE`, `SKETCHUP_MCP_CONTEXT_LOG` via `env_vars` and sets `tool_timeout_sec: 600`. `tests/test_plugin_manifests.py` pins both manifest versions, launch args, marketplaces and README version pins to `pyproject.toml`; `.gitignore` re-includes the two integration `.mcp.json` files (the global rule ignores local `.mcp.json`).

## Tool reference (all 114 MCP tools)

Complete reference for every MCP tool: purpose, arguments, returns, notes/limits, example payload shape, and live-check status. Generated from `src/sketchup_mcp/tools.py`, `TOOL_ANNOTATIONS`, and `docs/m7-full-checklist.md`; refresh with `python scripts/knowledge_sync.py --write`.

<!-- BEGIN TOOL REFERENCE -->
### `activity_log`

- **Purpose:** Read what changed in the model since a previous call, without changing the model.
- **Arguments:** `origin` (Literal['all', 'user', 'mcp']), default `'all'` — Origin filter: user (SketchUp UI edits), mcp (tool calls), or all (default); `since_seq` (int), default `0` — Cursor: return events with seq greater than this (default 0; pass next_since_seq from the previous reply); `limit` (int), default `50` — Maximum events to return (default 50, max 200)
- **Returns:** JSON {tracked, origin, since_seq, latest_seq, next_since_seq, buffered, buffer_limit, dropped, total_matching, returned, truncated, counts, origins, last_event_at, model{title, modified}, events[]}; each event is {seq, kind, origin, at, ...}.
- **Notes / limits:** Resident SketchUp observers (model transactions, entities, selection) record lightweight events in an in-memory 200-event ring buffer. Events caused by MCP tool calls are tagged origin "mcp"; edits the user makes in the SketchUp UI are tagged origin "user". Read-only and cursor-based: the model is not touched and repeating the call with the same since_seq returns the same page. Page forward with next_since_seq while truncated is true.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.16.0) (2027-01-01)

### `add_3d_text`

- **Purpose:** Create filled 3D text in the active editing context (one undo step).
- **Arguments:** `text` (str), required — 3D text string; `height_mm` (float), required — Letter height in mm; `depth_mm` (float), default `0.0` — Extrusion depth in mm; `alignment` (Literal['left', 'center', 'right']), default `'center'` — Text alignment; `font` (str), default `'Arial'` — Font name; `bold` (bool), default `False` — Bold text; `italic` (bool), default `False` — Italic text
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"text": "Text", "height_mm": 0.0}`
- **Live check:** PASS (2026-12-31)

### `add_dimension_linear`

- **Purpose:** Add a linear dimension between two points (one undo step).
- **Arguments:** `p1` (list[float]), required — First measured point [x, y, z] in world mm; `p2` (list[float]), required — Second measured point [x, y, z] in world mm; `offset` (list[float]), required — Dimension line offset vector [x, y, z] in mm
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"p1": [0.0, 0.0, 0.0], "p2": [0.0, 0.0, 0.0], "offset": [0.0, 0.0, 0.0]}`
- **Live check:** PASS (2026-12-31)

### `add_dimension_radial`

- **Purpose:** Add a radial dimension to an ArcCurve (one undo step).
- **Arguments:** `arc_id` (int | str), required — Entity ID from a previous response (integer or its string form); `leader_break_point` (list[float]), required — Radial dimension leader break point [x, y, z] in mm
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"arc_id": "<id>", "leader_break_point": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `add_hatch_pattern`

- **Purpose:** Load a .skh hatch pattern into the model (one undo step).
- **Arguments:** `name` (str), required — Unique hatch pattern name; `path` (str), required — Path to a .skh hatch pattern file on the SketchUp host
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value", "path": "Value"}`
- **Live check:** PASS (2026-12-31)

### `add_text`

- **Purpose:** Add a text annotation to the active editing context (one undo step).
- **Arguments:** `text` (str), required — Annotation text; `position` (list[float]), required — Text anchor [x, y, z] in world mm
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"text": "Text", "position": [0.0, 0.0, 0.0]}`
- **Live check:** PASS (2026-12-31)

### `batch`

- **Purpose:** Run several tool calls in ONE undo step, all-or-nothing.
- **Arguments:** `calls` (list[dict]), required — Ordered calls: [{tool: '<MCP tool name>', arguments: {...}}, ...]; undo/redo/batch are refused inside
- **Returns:** JSON {ok: true, count, results: [{tool, ok: true, result}]}.
- **Notes / limits:** Each entry names a tool (an MCP tool name such as create_component or set_material) and its arguments object. The whole list runs inside one SketchUp operation: if any call fails, the earlier calls of the batch are rolled back too. undo, redo and batch itself are refused inside. Calls run in order; an id created by an earlier call is not known when writing the later arguments.
- **Example payload (shape; replace placeholders with real values):** `{"calls": [{"tool": "get_version", "arguments": {}}]}`
- **Live check:** PASS (2026-12-31)

### `boolean_operation`

- **Purpose:** Perform a boolean operation (union / difference / intersection) on two solids.
- **Arguments:** `target_id` (int | str), required — Entity ID from a previous response (integer or its string form); `tool_id` (int | str), required — Entity ID from a previous response (integer or its string form); `operation` (Literal['union', 'difference', 'intersection']), default `'union'` — union, difference (target minus tool), or intersection; `delete_originals` (bool), default `False` — erase the two source bodies after a successful operation
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to verify the result; it is null for empty geometry (e.g. a difference that consumed the whole body).
- **Notes / limits:** difference = target minus tool. Operating on an instance of a shared definition consumes only that instance — the result is a new group, sibling instances are untouched. Unreliable on non-manifold geometry. The result is a new group with a new id. With delete_originals=true it takes the target's name, tag and material; otherwise the target stays and the result keeps SketchUp's name (Union, Difference or Intersection). An operand inside a component or group that is placed more than once is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"target_id": "<id>", "tool_id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `build_scene`

- **Purpose:** Compile a declarative scene spec (spec_version 1) into SketchUp groups.
- **Arguments:** `spec` (dict[str, Any] | None), default `None` — Inline scene-spec-v1 JSON object (hierarchy/archetypes/materials/transforms); `spec_path` (str | None), default `None` — Path to a scene-spec-v1 JSON file inside the allowed workspace root; `mode` (Literal['append', 'replace', 'increment']), default `'append'` — append (default) creates a new root; replace removes only a previously compiled root with the same root_name; increment diffs node_id against the existing root; `root_name` (str | None), default `None` — Root group name; defaults to scene.name; `root_id` (int | None), default `None` — Existing compiled root entity id for mode=increment; `marker` (bool), default `True` — Add a 1 mm marker edge to the compiled root (default true)
- **Returns:** See handler response and tests.
- **Notes / limits:** Provide exactly one of spec (inline object) or spec_path (file inside the workspace root). Validation happens before any mutation; errors are -32602. Uses deterministic archetypes (box, cylinder, ellipsoid, panel, board_deck, stone_blocks, glazing, tree, bush, rock, pot_plant, slab), group/array containers, materials and local transforms (position mm, rotation degrees XYZ, scale). Returns JSON {root_id, root_name, counts_by_type, groups, components, faces, edges, materials, parse_ms, validate_ms, build_ms, warnings, stats}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.25.0) (2027-01-02)

### `chamfer_edge`

- **Purpose:** Chamfer (bevel) every feature edge of a group/component by ``distance`` mm.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `distance` (float), default `5.0` — Chamfer distance in mm
- **Returns:** JSON {id, name, type, bbox_mm|null, edges_chamfered, stats{attempted, succeeded, subtract_failed, skipped_no_match, skipped_seam, skipped_concave, skipped_curved}} — check stats.subtract_failed == 0 (failed cuts) and stats.skipped_no_match == 0 (edges consumed by earlier cuts).
- **Notes / limits:** Seams of curved surfaces — edges where the surface bends by less than 25° (the two face normals differ by under 25°), such as a cylinder's vertical facet edges or every edge of a sphere — are skipped; the rims of curved surfaces are chamfered segment by segment. Concave (inside-corner) edges, such as the base of a post or the inner corner of an L-shaped block, are skipped too: chamfering them would need added material. A body with no feature edges fails with -32602, as does an inside-out body (faces pointing inward): reverse its faces first. A call starts no new cut after 30 s inside SketchUp and then rolls back, changing nothing. Unreliable on non-manifold geometry. The body comes back as a new group with a new id and keeps its name, tag and material. A body inside a component or group that is placed more than once is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `close_context`

- **Purpose:** Close one level of the open edit context (a no-op at the model root).
- **Arguments:** none
- **Returns:** JSON {editing[]}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `copy_entities`

- **Purpose:** Copy groups and component instances: a linear or a circular array.
- **Arguments:** `ids` (list[int | str]), required — Group or component instance IDs to copy; `count` (int), default `1` — Number of copies to create (1..100); `offset` (list[float] | None), default `None` — Linear array step [dx, dy, dz] in mm between copies; copy k is shifted k*offset from its source; `angle_deg` (float | None), default `None` — Circular array angle in degrees between adjacent copies about axis through pivot; `axis` (Literal['x', 'y', 'z']), default `'z'` — Rotation axis for a circular array; `pivot` (list[float] | None), default `None` — Circular array center [x, y, z] in mm world coordinates; default: combined world bbox center of the sources; `marker` (bool), default `True` — Add marker edges to created copies (default true)
- **Returns:** JSON {created: [{id, name, type, bbox_mm|null}], count}.
- **Notes / limits:** Use offset (world mm step, linear array) or angle_deg (degrees between copies, circular array about axis through pivot) — not both. The whole call is one undo step. A group copy is made unique; component copies share their definition. A source inside a component/group placed more than once is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `create_component`

- **Purpose:** Create a primitive (cube / cylinder / cone / sphere) in SketchUp.
- **Arguments:** `type` (Literal['cube', 'cylinder', 'cone', 'sphere']), default `'cube'` — Primitive type to create; `position` (list[float]), default `[0, 0, 0]` — Bounding-box MIN corner [x, y, z] in mm (not the center); `dimensions` (list[float]), default `[100, 100, 100]` — Sizes [x, y, z] in mm; cube uses all three (>=0.1 each); cylinder/cone use [0]=diameter, [2]=height (>=1.0 each; [1] is ignored and may be 0); sphere uses [0]=diameter (>=1.0; [1]/[2] ignored and may be 0); `name` (str | None), default `None` — Optional name for the new group so find_components can locate it later; `marker` (bool), default `True` — Add a 1 mm marker edge on the marker layer so the container survives commit_operation; the response includes marker_edge (default true)
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to verify the result before the next step.
- **Notes / limits:** All linear values are millimeters (mm). Minimum size per dimension: 0.1 mm for cube (thin stock like veneer is fine), 1.0 mm for sphere / cylinder / cone (tessellated types degenerate earlier). position is the bounding-box MIN corner (not the center), in world (model) coordinates; the same anchor is used by transform_component.position. Per-type dimensions: cube uses [x, y, z]; cylinder and cone use [0]=diameter, [2]=height ([1] is ignored); sphere uses [0]=diameter only. New geometry is wrapped in a SketchUp Group. When the user has a group or component open for editing in SketchUp, the new object goes inside it, as with SketchUp's own tools (get_model_info.editing shows the open path). If that group or component, or one holding it, is placed more than once in the model, the call is refused with -32602: the object would appear in every copy.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `create_guide`

- **Purpose:** Create a construction line (type=line: start/end) or point (type=point: position).
- **Arguments:** `type` (Literal['line', 'point']), required — line: infinite construction line through start→end; point: construction point at position; `start` (list[float] | None), default `None` — Construction line first point [x, y, z] in mm; `end` (list[float] | None), default `None` — Construction line second point [x, y, z] in mm; `position` (list[float] | None), default `None` — Construction point position [x, y, z] in mm
- **Returns:** JSON {ok: true, id, type: "cline"|"cpoint"}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"type": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `create_layer`

- **Purpose:** Create a new layer (tag) with the given name.
- **Arguments:** `name` (str), required — Name for the new layer
- **Returns:** JSON {id, name, visible}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `create_layer_folder`

- **Purpose:** Create a tag/layer folder, optionally inside a parent folder (one undo step).
- **Arguments:** `name` (str), required — Folder name; `parent` (str | None), default `None` — Optional parent folder name
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `create_material`

- **Purpose:** Create a material with optional color, opacity and PBR factors.
- **Arguments:** `name` (str), required — Unique material name (use edit_material if it exists); `color` (str | None), default `None` — Hex color '#rrggbb' (optional, default white); `alpha` (float | None), default `None` — Opacity 0..1 (optional); `metallic` (float | None), default `None` — PBR metallic factor 0..1 (optional); `roughness` (float | None), default `None` — PBR roughness factor 0..1 (optional)
- **Returns:** JSON {name, color, rgb[3], alpha, texture|null, metallic|null, roughness|null}.
- **Notes / limits:** One undo step. An existing material name is refused with -32602 (use edit_material). PBR factors need SketchUp support for metallic_factor / roughness_factor.
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `create_mortise_tenon`

- **Purpose:** Create a mortise-and-tenon joint between two boards that touch face to face.
- **Arguments:** `mortise_id` (int | str), required — Entity ID from a previous response (integer or its string form); `tenon_id` (int | str), required — Entity ID from a previous response (integer or its string form); `width` (float), default `50.0` — Joint width in mm; `height` (float), default `25.0` — Joint height in mm; `depth` (float), default `10.0` — Joint depth in mm; `offset_x` (float), default `0.0` — Joint offset from the center of the contact area along X, mm; `offset_y` (float), default `0.0` — Joint offset from the center of the contact area along Y, mm; `offset_z` (float), default `0.0` — Joint offset from the center of the contact area along Z, mm
- **Returns:** JSON {mortise: {id, name, type, bbox_mm|null}, tenon: {...}}.
- **Notes / limits:** All dimensions in millimeters. The boards must be solid groups or component instances in the same parent, touching along one face (no gap, no overlap), with rotation a multiple of 90°; a board open for editing, or inside a group/component placed more than once, is refused. The joint is centred on the contact area; offsets move it across the joint. width and height follow the two cross axes (X joint: width Y, height Z; Y: width X, height Z; Z: width X, height Y); depth reaches into the mortise board and may pass through, leaving the tenon sticking out. A depth equal to the board thickness or a joint reaching the contact edge puts a cut face on a board face and can fail (-32603); avoid both. Defaults fit ~100 mm boards. The mortise is cut into the mortise board and the tenon joined to the tenon board as one solid. Both come back as new groups with new ids, keeping their names, tags and material; added faces carry no material. Unsuitable boards are refused (-32602), solid-operation failures give -32603. Nothing is half-built.
- **Example payload (shape; replace placeholders with real values):** `{"mortise_id": "<id>", "tenon_id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `create_scene`

- **Purpose:** Create a scene capturing the current view and style (one undo step).
- **Arguments:** `name` (str), required — New scene name (must be unique); `description` (str | None), default `None` — Optional scene description; `select` (bool), default `True` — Select the new scene after creating it
- **Returns:** JSON {ok: true, scene{index, name, description, selected}}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `create_section_plane`

- **Purpose:** Create a section plane through origin with the given normal (one undo step).
- **Arguments:** `origin` (list[float]), required — A point on the section plane [x, y, z] in world mm; `normal` (list[float]), required — Section plane normal direction [x, y, z] (non-zero); `name` (str | None), default `None` — Optional section plane name; `activate` (bool), default `True` — Make the new section plane active
- **Returns:** JSON {ok: true, section_plane{id, name, active, origin[3], normal[3]}}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"origin": [0.0, 0.0, 0.0], "normal": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `delete_attribute`

- **Purpose:** Delete one attribute or a whole dictionary (one undo step).
- **Arguments:** `dictionary` (str), required — Attribute dictionary name; `key` (str | None), default `None` — Attribute key; omit to clear the whole dictionary; `entity_id` (int | str | None), default `None` — Entity ID; omit for the model
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"dictionary": "Value"}`
- **Live check:** PASS (2026-12-31)

### `delete_component`

- **Purpose:** Delete a group or component instance by entity ID. Raw faces, edges and other entities fail with -32602.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {ok: true}.
- **Notes / limits:** An entity inside a component or group that is placed more than once is refused with -32602: deleting it would delete it from every copy. A top-level copy itself can be deleted.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `delete_entities`

- **Purpose:** Delete entities by id (SketchUp erase!).
- **Arguments:** `ids` (list[int | str]), required — Entity ids to delete (groups, components, faces, edges); `ignore_missing` (bool), default `False` — Skip ids that no longer exist and return them in missing[] (default false: any missing id refuses the whole call)
- **Returns:** JSON {ok: true, deleted, missing[]}.
- **Notes / limits:** Faces and edges that belong to a shared definition are refused with -32602. With ignore_missing=true, absent ids are skipped and reported in missing[].
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `delete_layer`

- **Purpose:** Delete a layer/tag except the default Untagged layer (one undo step).
- **Arguments:** `name` (str), required — Layer/tag name to delete
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `describe_sketchup_type`

- **Purpose:** List methods (arity, parameters), constants and superclass of a SketchUp Ruby type.
- **Arguments:** `type` (str), required — SketchUp Ruby type name, e.g. Sketchup::Face or short Face
- **Returns:** JSON {type, found, kind, superclass, ancestors[], methods: [{name, arity, parameters, own}], constants[]}.
- **Notes / limits:** Accepts the full name (Sketchup::Face) or a unique short name (Face, case-insensitive). Unknown types return {found: false, suggestions[]} with up to 5 nearest type names, not an error. Read-only reflection inside the plugin; no network, no eval_ruby.
- **Example payload (shape; replace placeholders with real values):** `{"type": "<value>"}`
- **Live check:** PASS (smoke 0.15.0) (2027-01-01)

### `draw_entity`

- **Purpose:** Draw a shape as a new group in the current edit context (mm, world coordinates).
- **Arguments:** `type` (Literal['line', 'polyline', 'rectangle', 'circle', 'arc', 'polygon']), required — Shape to draw: line (start/end), polyline (points), rectangle (origin/width/height), circle/arc (center/radius), polygon (center/radius/sides); `start` (list[float] | None), default `None` — Line start point [x, y, z] in mm, world coordinates; `end` (list[float] | None), default `None` — Line end point [x, y, z] in mm, world coordinates; `points` (list[list[float]] | None), default `None` — Polyline vertices: at least 2 [x, y, z] points in mm; `origin` (list[float] | None), default `None` — Rectangle lower-left corner [x, y, z] in mm (default [0, 0, 0]); `width` (float | None), default `None` — Rectangle width in mm along the first in-plane axis; `height` (float | None), default `None` — Rectangle height in mm along the second in-plane axis; `center` (list[float] | None), default `None` — Circle / arc / polygon center [x, y, z] in mm; `radius` (float | None), default `None` — Circle / arc / polygon radius in mm; `sides` (int | None), default `None` — Polygon number of sides (3..64, default 6); `segments` (int | None), default `None` — Circle/arc segment count (3..128); `start_angle_deg` (float | None), default `None` — Arc start angle in degrees (default 0); `end_angle_deg` (float | None), default `None` — Arc end angle in degrees (default 90); `axis` (Literal['x', 'y', 'z']), default `...
- **Returns:** JSON {id, name, type: "group", bbox_mm{min,max}|null}.
- **Notes / limits:** Types: line (start, end), polyline (points), rectangle (origin, width, height), circle (center, radius, segments), arc (center, radius, start_angle_deg, end_angle_deg, segments), polygon (center, radius, sides). rectangle, circle and polygon add a face; line/polyline/arc add edges. axis selects the plane for the in-plane shapes (default z → XY plane). Everything is created in one undo step inside a new group named `name` when given.
- **Example payload (shape; replace placeholders with real values):** `{"type": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `edit_material`

- **Purpose:** Edit color, opacity and/or PBR factors of an existing material.
- **Arguments:** `name` (str), required — Name of an existing material; `color` (str | None), default `None` — New hex color '#rrggbb' (optional); `alpha` (float | None), default `None` — New opacity 0..1 (optional); `metallic` (float | None), default `None` — New PBR metallic factor 0..1 (optional); `roughness` (float | None), default `None` — New PBR roughness factor 0..1 (optional)
- **Returns:** JSON {name, color, rgb[3], alpha, texture|null, metallic|null, roughness|null}.
- **Notes / limits:** Only the given fields change. One undo step. -32602 when the material does not exist or a value is out of range.
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `eval_ruby`

- **Purpose:** Evaluate arbitrary Ruby code in SketchUp.
- **Arguments:** `code` (str), required — Ruby code to evaluate inside SketchUp
- **Returns:** See handler response and tests.
- **Notes / limits:** Enabled by default; the user can close the gate in the SketchUp extension's Settings. When closed, the SketchUp side returns JSON-RPC code -32010 with a user-facing message explaining how to re-enable it. This tool returns that message as an error result, verbatim — without the `[code]` prefix that other errors carry — so the LLM can repeat it to the user. Code works in inches (SketchUp's internal unit), not mm, and opens no undo operation of its own: wrap edits in model.start_operation(...) / model.commit_operation to make them one undo step. Its def and constant definitions become global in SketchUp's Ruby session and stay there. With SKETCHUP_MCP_SAFE_MODE=1 the plugin first statically checks the code (Ripper AST, else token deny-list) and refuses eval/system/backticks/ require/file writes/sockets/exit/ObjectSpace with -32602; it guards the MCP path against prompt-injected code, not a sandbox. Default: off. Returns the .to_s of the LAST evaluated expression; stdout (puts) is NOT captured. End scripts with an explicit expression — e.g. a final `result.to_json` — to get structured data back. Other errors come back as error results with the text "[code] message", carrying the Ruby exception class and message.
- **Example payload (shape; replace placeholders with real values):** `{"code": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `explode`

- **Purpose:** Explode (ungroup) a group or component instance into its contents.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {ok: true, id, type, name, new_entity_ids[]}.
- **Notes / limits:** The instance is removed and its children are moved into its parent. An entity inside a component/group placed more than once is refused (-32602).
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `export_plan_projection`

- **Purpose:** Export a reproducible orthographic top-view plan projection of the active model.
- **Arguments:** `format` (Literal['json', 'png', 'both']), default `'json'` — json = canonical plan geometry (default), png = orthographic top view (parallel projection), both = one JSON file and one PNG per call; `detail` (Literal['containers', 'geometry']), default `'geometry'` — containers = container tree with bounds only; geometry (default) adds faces and edges; `z_range_mm` (list[float] | None), default `None` — Optional [min, max] world-Z filter in mm: keeps elements whose world Z interval intersects it inclusively; geometry is listed whole and never clipped; `tag_filter` (list[str] | None), default `None` — Optional tag and/or tag folder names; a tag folder includes all descendant tags; never includes hidden tags or hidden entities; `include_hidden` (bool), default `False` — If true, include hidden entities and tags with explicit visibility flags and hidden_reasons; `max_entities` (int | None), default `None` — Optional cap on exported container records; when hit the JSON is marked truncated=true with containers_omitted and a warning; `width` (int), default `1600` — PNG width in pixels for format png/both (default 1600); `height` (int), default `1200` — PNG height in pixels for format png/both (default 1200)
- **Returns:** JSON {ok, format, schema: "sketchup-plan-projection/1", units, projection, filters, files[], stats, truncated, warnings, containers_preview}; files land in the host temp sketchup_exports dir and are read with read_export_file.
- **Notes / limits:** Read-only: never saves, never changes editing context, selection, tags, scenes, style or camera (temporary camera is restored in ensure), no eval_ruby. The walk starts at model.entities (an open group is ignored); JSON coordinates are world millimetres (view along -Z: X right, Y up); outer face contours CCW, holes CW. Effective visibility combines hidden?, tag visibility, all ancestor tag folders and containers; shared definitions are emitted per instance with their own world matrix. detail=containers keeps container bounds only; detail=geometry adds faces and edges (degenerate-in-projection items omitted and counted). z_range_mm is an attribute filter, not a section cut; the other filters follow their Fields; truncated JSON carries truncated=true and stats.containers_omitted. No hidden-line removal. format=png renders a parallel top-view PNG (perspective=false) framed on effectively visible geometry with a 4% margin (filters affect JSON only and add warnings; an active section plane warns; a 2D/match-photo camera is refused -32602).
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.12.0) (2026-12-31)

### `export_scene`

- **Purpose:** Export the current scene to a temp file on the SketchUp host.
- **Arguments:** `format` (Literal['skp', 'obj', 'dae', 'stl', 'png', 'jpg', 'dwg', 'dxf', 'pdf']), default `'skp'` — skp (native), obj / dae / stl (geometry), dwg / dxf / pdf (CAD and 2D CAD/PDF), png / jpg (viewport render); `scope` (Literal['all', 'selection']), default `'all'` — all (default) or selection (obj, dae, stl, dwg, dxf, pdf only)
- **Returns:** JSON {path, format}.
- **Notes / limits:** Formats: skp (native), obj / dae / stl (geometry), dwg / dxf / pdf (CAD and 2D), png / jpg (viewport render, default 1920×1080). scope=selection exports only selected entities and is supported for obj, dae, stl, dwg, dxf and pdf; it is refused for skp, png and jpg (-32602). The file is written on the machine running SketchUp — on a split-host setup the path is not directly readable here (use read_export_file). An untitled model cannot be exported to skp (-32602) — the user must save it first; other formats work.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `fillet_edge`

- **Purpose:** Round (fillet) every straight feature edge of a group/component by ``radius`` mm with ``segments`` arc segments.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `radius` (float), default `5.0` — Fillet radius in mm; `segments` (int), default `8` — Arc segments per rounded edge, 1–32
- **Returns:** JSON {id, name, type, bbox_mm|null, edges_filleted, stats{attempted, succeeded, subtract_failed, skipped_no_match, skipped_seam, skipped_concave, skipped_curved}} — check stats.subtract_failed == 0 (failed cuts) and stats.skipped_no_match == 0 (edges consumed by earlier cuts).
- **Notes / limits:** Skips seams of curved surfaces (edges where the surface bends by less than 25°: the two face normals differ by under 25°) and the rims of curved surfaces, such as a cylinder's top and bottom circles: fillet cannot round a tessellated curve. Also skips concave (inside-corner) edges, such as the base of a post or the inner corner of an L-shaped block: rounding them would need added material. A body with no straight feature edges (cylinder, cone, sphere) fails with -32602, as does an inside-out body (faces pointing inward): reverse its faces first. A call starts no new cut after 30 s inside SketchUp and then rolls back, changing nothing. Unreliable on non-manifold geometry. The body comes back as a new group with a new id and keeps its name, tag and material. A body inside a component or group that is placed more than once is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `find_components`

- **Purpose:** Find components matching name substring, layer, and/or type.
- **Arguments:** `name` (str | None), default `None` — Case-insensitive substring to match against the instance name or a component's definition name; `layer` (str | None), default `None` — Exact layer (tag) name to filter by; `type` (Literal['group', 'component'] | None), default `None` — Restrict results to groups or component instances; `max_depth` (int), default `3` — Maximum nesting depth to search; `limit` (int), default `50` — Page size — maximum components per response; `offset` (int), default `0` — How many components to skip (pagination); `response_format` (Literal['concise', 'detailed']), default `'detailed'` — detailed includes bbox_mm per component; concise omits it
- **Returns:** JSON {components[], total, offset, truncated} — if truncated, request the next page with offset += limit.
- **Notes / limits:** Name matching is a case-insensitive substring of the instance name or, for component instances, the definition name — the name the Outliner shows for components from the 3D Warehouse or an import; layer must match exactly. Searches recursively (bounded by max_depth). With no filters it returns all components up to max_depth (paginated) — same traversal and rows as list_components: world-coordinate bounds, shared, definition.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `follow_me`

- **Purpose:** Follow Me: extrude a profile face along a path of edges (SketchUp Follow Me).
- **Arguments:** `face_id` (int | str), required — Entity ID from a previous response (integer or its string form); `edge_ids` (list[int | str]), required — Path edge ids (from list_entities) the profile face is extruded along
- **Returns:** JSON {id, type: "face", valid, bbox_mm{min,max}|null}.
- **Notes / limits:** The face and every path edge must be in the same group/definition; shared definitions are refused with -32602. One undo step.
- **Example payload (shape; replace placeholders with real values):** `{"face_id": "<id>", "edge_ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `get_attribute`

- **Purpose:** Read one attribute value (read-only). Returns JSON {dictionary, key, found, value}.
- **Arguments:** `dictionary` (str), required — Attribute dictionary name; `key` (str), required — Attribute key; `entity_id` (int | str | None), default `None` — Entity ID; omit to read the model's own attribute dictionary
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"dictionary": "Value", "key": "Value"}`
- **Live check:** PASS (2026-12-31)

### `get_camera`

- **Purpose:** Read the active view camera (read-only).
- **Arguments:** none
- **Returns:** JSON {camera: {eye[3], target[3], up[3], perspective, fov|null, height_mm|null}}. Eye and target are world millimetres; fov is degrees; height_mm is the visible vertical extent for an orthographic camera.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_component_info`

- **Purpose:** Detailed info for a single group or component instance by entity ID.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, name, type, layer, depth, shared, definition (components only), bbox_mm|null}.
- **Notes / limits:** bbox_mm is in world coordinates, worked out through the entity's parents, whether or not a group is open for editing. For an entity inside a component or group placed more than once, shared is true and bbox_mm is that of the copy open for editing when there is one, else of the first placed copy (list_components lists every copy).
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `get_face_texture`

- **Purpose:** Read the front material and texture mapping of a face (read-only).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, type: "face", material|null, texture|null, positioned, projected}; texture is {filename, width_mm, height_mm, image_width, image_height}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `get_guide`

- **Purpose:** Load one lazy knowledge-base topic on demand, or list all topics.
- **Arguments:** `topic` (str | None), default `None` — Knowledge topic id (e.g. roof, walls, openings, textures); omit for the index of all topics
- **Returns:** JSON {count, topics[]} without a topic; the topic's Markdown text with a topic.
- **Notes / limits:** Without topic: the index of the 11 knowledge topics — {count, topics: [{topic, title, summary, checked, triggers}]}. With topic: the Markdown text of knowledge/<topic>.md (accepts "roof" or "roof.md", case-insensitive). Load a topic only when the task matches its triggers; use its checked=true rules as acceptance thresholds. An unknown topic returns an error result listing the available topics. This tool runs inside the MCP server and needs no SketchUp connection.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.14.0) (2027-01-01)

### `get_hatch_pattern`

- **Purpose:** Read the hatch pattern assigned to a material (read-only).
- **Arguments:** `material` (str), required — Existing material name
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"material": "Value"}`
- **Live check:** PASS (2026-12-31)

### `get_model_info`

- **Purpose:** Get current SketchUp model info: file path, title, units, bounding box, entity count, layer list, open edit path.
- **Arguments:** none
- **Returns:** JSON {path, title, units: "mm", bounding_box_mm|null, entity_count, layers[], editing[]}.
- **Notes / limits:** entity_count counts top-level entities only. editing lists the groups and components open for editing in SketchUp, outermost first, as [{id, name, shared}]; create_component puts new objects into the last one. shared is true when the contents of that group or component are shared — it, or one holding it, is placed more than once — so the entities inside it are listed with shared: true as well, and create_component refuses while the last one is shared: the new object would appear in every copy.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_rendering_options`

- **Purpose:** Read SketchUp rendering_options (read-only).
- **Arguments:** `keys` (list[str] | None), default `None` — Optional list of rendering_options keys; all keys when omitted
- **Returns:** JSON {options: {key: value, ...}}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_selection`

- **Purpose:** Get the entities currently selected in the SketchUp UI.
- **Arguments:** none
- **Returns:** JSON {entities: [...]} — groups/components are {id, name, type, layer, depth, shared, definition (components only), bbox_mm|null}, as get_component_info reports them, with bbox_mm in world coordinates; other selected entities (edges, faces, ...) are {id, type} only.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_statistics`

- **Purpose:** Count entities, definitions, materials, layers and scenes (read-only).
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_version`

- **Purpose:** Return the server version and Python↔Ruby compatibility verdict.
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** Useful as a runtime sanity probe — always returns a payload, even when the connection or other tools surface errors. The result is a JSON string with fields: python_version, ruby_version, min_compatible_ruby, ruby_min_compatible_python, compatible (bool), error (string | null).
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `get_viewport_screenshot`

- **Purpose:** Capture the current SketchUp viewport; returns the PNG image plus a JSON text block {width, height, preset_used, style_used}.
- **Arguments:** `max_size` (int), default `800` — Largest side of the returned PNG in pixels (at most 2000); the other side follows the viewport aspect ratio; `view_preset` (Literal['current', 'front', 'back', 'left', 'right', 'top', 'bottom', 'iso']), default `'current'` — Camera preset to switch to before snapping; 'current' leaves the camera alone; `zoom_extents` (bool), default `False` — Zoom to fit the whole model before snapping; `style` (Literal['default', 'shaded', 'hidden_line', 'wireframe']), default `'default'` — Temporary rendering style for the shot; 'default' leaves rendering options alone; `restore_view` (bool), default `True` — Restore the camera and rendering options after the shot, leaving the user's viewport unchanged
- **Returns:** See handler response and tests.
- **Notes / limits:** Useful for letting Claude visually verify the scene between steps. Parameters - max_size: largest side of the returned PNG (64..2000). Aspect ratio is taken from the current viewport; the smaller side is scaled proportionally. - view_preset: switch the camera to a standard view before snapping. ``current`` leaves the camera alone. - zoom_extents: call view.zoom_extents before snapping. - style: temporarily flip a small set of rendering_options keys. ``default`` leaves them alone. - restore_view: when true (default), camera and rendering_options are snapshotted before mutation and restored after the snapshot, so the user's viewport is unchanged. If the connection drops mid-response the call is retried automatically; the viewport may briefly flicker in that rare case. Errors come back as error results with the text "[code] message", as for every tool.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `import_scene`

- **Purpose:** Import a model or image into the active model as one undo step.
- **Arguments:** `path` (str), required — Path to a file to import on the SketchUp host; `options` (dict | None), default `None` — Optional SketchUp import options object (provider-specific)
- **Returns:** JSON {ok: true, path, format}.
- **Notes / limits:** Allowed extensions: skp, dae, dwg, dxf, stl, obj, png, jpg, jpeg. The file must exist on the SketchUp host.
- **Example payload (shape; replace placeholders with real values):** `{"path": "Value"}`
- **Live check:** PASS (2026-12-31)

### `intersect_entities`

- **Purpose:** Solid Tools → Intersect of two overlapping manifold solid groups.
- **Arguments:** `target_id` (int | str), required — Entity ID from a previous response (integer or its string form); `tool_id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null, originals_deleted: true, consumed_ids[2]}.
- **Notes / limits:** Consumes target and tool: the original groups are removed (originals_deleted: true, consumed_ids lists both input ids).
- **Example payload (shape; replace placeholders with real values):** `{"target_id": "<id>", "tool_id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `isolate`

- **Purpose:** Hide all top-level entities except the given ones or current selection (one undo step).
- **Arguments:** `ids` (list[int | str] | None), default `None` — Top-level entities to keep visible; omit to use the current selection
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `lathe_profile`

- **Purpose:** Revolve a planar profile around an axis into a lathe solid (vase, column, cup, torus).
- **Arguments:** `profile` (dict[str, Any]), required — Profile object: {points:[[r,z],...]} or {points3d:[[x,y,z],...]} (planar, >=2 points); `axis` (dict[str, Any] | None), default `None` — Axis {point:[x,y,z], dir:[x,y,z]}; required for points3d, default vertical Z through origin for points; `arc_deg` (float), default `360.0` — Revolve arc in degrees (clamped 10..360, default 360); `segments` (int), default `32` — Angular segment budget (clamped 6..128, default 32); `prof_segments` (int), default `24` — Profile resampling intervals (clamped 4..128, default 24); `close_to_axis` (Literal['auto', 'fan', 'open']), default `'auto'` — End closure: auto/fan closes open profiles through the axis; open leaves an open shell; `twist_deg` (float), default `0.0` — Twist around the axis along the profile (clamped -300..300, default 0); `twist_distribution` (Literal['linear', 'ease']), default `'linear'` — Twist distribution: linear (default) or cubic ease; `name` (str | None), default `None` — Optional group name; `marker` (bool), default `True` — Add a 1 mm marker edge to the new group (default true)
- **Returns:** See handler response and tests.
- **Notes / limits:** Points profiles are [r, z] around the axis; points3d profiles are planar with the axis lying in the profile plane. Full 360-degree auto/fan lathes are closed positive-volume solids with disk/fan caps at open ends (poles where r=0 need no cap). Partial arcs return closed=false and volume null; close_to_axis=open leaves an open shell excluded from solid policy. Returns JSON {id, name, type, volume_mm3, bbox_mm, faces, edges, logical_faces, segments, prof_segments, arc_deg, closed, self_intersection_risk, twist_deg, twist_distribution, warnings}.
- **Example payload (shape; replace placeholders with real values):** `{"profile": "<value>"}`
- **Live check:** PASS (smoke 0.25.0) (2027-01-02)

### `list_attributes`

- **Purpose:** List attribute dictionaries and values (read-only). Returns JSON {dictionaries}.
- **Arguments:** `entity_id` (int | str | None), default `None` — Entity ID; omit to list the model's dictionaries; `dictionary` (str | None), default `None` — Optional dictionary name filter
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_components`

- **Purpose:** List groups and component instances in the model (paginated).
- **Arguments:** `recursive` (bool), default `False` — Descend into nested groups/components; `max_depth` (int), default `3` — Maximum nesting depth to descend when recursive; `limit` (int), default `50` — Page size — maximum components per response; `offset` (int), default `0` — How many components to skip (pagination); `response_format` (Literal['concise', 'detailed']), default `'detailed'` — detailed includes bbox_mm per component; concise omits it
- **Returns:** JSON {components[], total, offset, truncated} — if truncated, request the next page with offset += limit.
- **Notes / limits:** Each component is {id, name, type, layer, depth, shared, definition, bbox_mm} (detailed) or the same without bbox_mm (concise); bounds are world-coordinate mm. shared is true for an entity inside a component or group placed more than once: typed edits to it are refused. definition, on component rows only, is the component's definition name. Set recursive=true to descend into nested components (bounded by max_depth, default 3); a component placed several times lists its contents once per placement.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_entities`

- **Purpose:** List the entities inside a container: faces, edges, vertices, groups, components.
- **Arguments:** `entity_id` (int | str | None), default `None` — Group or component instance whose contents to list; omit to list the current edit context (model root or open group); `types` (list[Literal['face', 'edge', 'vertex', 'group', 'component']] | None), default `None` — Only these entity types; omit for all five; `limit` (int), default `100` — Max rows per page (1..500); `offset` (int), default `0` — Row offset for pagination; `response_format` (Literal['concise', 'detailed']), default `'detailed'` — concise: id/type/name/bbox_mm; detailed adds length_mm, depth, shared, definition
- **Returns:** JSON {entities[], total, offset, truncated} — if truncated, request the next page with offset += limit.
- **Notes / limits:** Read-only. With entity_id (a group or component instance) lists that container's contents; without it lists the current edit context (the model root, or the group/component open for editing). Rows are in WORLD coordinates: bbox_mm is the world bounding box, edges also have length_mm, groups/components carry the same row as get_component_info (depth, shared, definition, bbox_mm); vertices are {id, type} only. Use the ids with set_selection, transform_entities and set_material.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_hatch_patterns`

- **Purpose:** List hatch patterns in the model (read-only). Returns JSON {patterns, selected}.
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_layer_folders`

- **Purpose:** List tag/layer folders as a tree (read-only). Returns JSON {folders}.
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_layers`

- **Purpose:** List all model layers (tags).
- **Arguments:** none
- **Returns:** JSON {layers: [{name, visible, color, id}]}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_materials`

- **Purpose:** List all materials in the model (read-only).
- **Arguments:** none
- **Returns:** JSON {materials: [{name, color, rgb[3], alpha, texture|null, metallic|null, roughness|null}]}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_scenes`

- **Purpose:** List model scenes/pages (read-only).
- **Arguments:** none
- **Returns:** JSON {scenes: [{index, name, description, selected}], selected: name|null}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_section_planes`

- **Purpose:** List section planes in the model (read-only).
- **Arguments:** none
- **Returns:** JSON {section_planes: [{id, name, active, origin[3], normal[3]}], active_id: id|null}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `list_styles`

- **Purpose:** List styles in the model and the selected one (read-only).
- **Arguments:** none
- **Returns:** JSON {styles: [{index, name, description, selected}], selected: name|null}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `loft_profiles`

- **Purpose:** Loft closed profiles into a solid group with an optional twist.
- **Arguments:** `profiles` (list[dict]), required — 2..16 closed contours in world mm: each is {points: [[x,y,z], ...]} (>=3 points) or {entity_id} of a closed edge loop; profiles are sorted along the loft axis; `segments` (int), default `32` — Points per ring (clamped to 8..256; default 32); `morphing` (Literal['linear', 'superellipse'] | None), default `None` — linear (any profile count) or superellipse (exactly two circle/ellipse/rectangle/square profiles); omit to choose automatically; `superellipse_power_start` (float), default `2.0` — Superellipse exponent of the first profile (default 2, circle/ellipse); `superellipse_power_end` (float), default `6.0` — Superellipse exponent of the last profile (default 6, rounded rectangle); `twist_deg` (float), default `0.0` — Total twist of the last ring relative to the first, degrees (default 0; |twist_deg| <= 300); `twist_distribution` (Literal['linear', 'ease']), default `'linear'` — Twist distribution along the loft: linear or ease (cubic smoothstep); `caps` (list[bool] | None), default `None` — [first, last] cap flags (default [true, true]); false leaves the corresponding end open; `marker` (bool), default `True` — Add a 1 mm marker edge to the new group (default true)
- **Returns:** JSON {id, type: "group", volume_mm3, bbox_mm, faces, edges, segments, morphing, twist_deg_applied, twist_axis: [[x,y,z],[x,y,z]], closed: true/false, self_intersection_risk}.
- **Notes / limits:** All profile coordinates and results are in millimetres in WORLD coordinates. profiles holds 2..16 contours, each either {points: [[x,y,z], ...]} (>=3 points) or {entity_id} of a closed loop of edges; contours are resampled uniformly by arc length to segments points, sorted by centroid projection on the loft axis and phase-aligned by minimal total point distance before twist. morphing=linear builds bands between every neighbouring pair (any profile count); morphing=superellipse (only two circle/ellipse/rectangle/square profiles) interpolates the superellipse power and inscribed semi-axes, combining the morph with twist. twist_deg rotates the ring at level t around the centroid axis by twist_deg * distribution(t); |twist_deg| > 90 with segments < 48 reports self_intersection_risk=true and a warning (it is still built). Both caps default true; one loft call is one undo step and creates one group named Loft_<stamp> without changing layers. A closed result must have positive volume, otherwise -32603; invalid profiles or parameters give -32602.
- **Example payload (shape; replace placeholders with real values):** `{"profiles": "<value>"}`
- **Live check:** PASS (smoke 0.18.0) (2027-01-01)

### `look`

- **Purpose:** See the model as images in one call: viewport, auto-framed angles, top plan, or scene_views.
- **Arguments:** `mode` (Literal['viewport', 'angles', 'plan', 'scene_views']), default `'viewport'` — What to show: viewport = the current viewport (default); angles = auto-framed views around the target/visible geometry (see views); plan = orthographic top view framed on the target; scene_views = read-only 3 bbox-framed views (iso, front, right) plus plan in one call; `views` (list[str | list[float]] | None), default `None` — For mode=angles: up to 6 views, each a name (front, back, left, right, top, bottom, three_quarter, iso) or an [x, y, z] direction from the target towards the eye; default front, right, top, three_quarter; `target_ids` (list[int | str] | None), default `None` — Entity IDs to frame (mode=angles, plan or scene_views); default: all visibly shown geometry; `distance` (float | None), default `None` — Mode=angles or scene_views: eye distance from the target centre in mm; default: far enough to fit the target; `shading` (Literal['default', 'rendered', 'shaded', 'hidden_line', 'wireframe', 'xray']), default `'default'` — Temporary rendering style for the shots: 'default' leaves rendering options alone; rendered = textured shaded, then shaded, hidden_line, wireframe, xray; `max_size` (int), default `768` — Largest side of each returned PNG in pixels (200..2000); smaller keeps long sessions cheap
- **Returns:** PNG images (one per view) and a JSON text block {mode, shading_used, bounds_mm, views: [{view, width, height}]}.
- **Notes / limits:** scene_views is a read-only acceptance preset returning iso/front/right plus orthographic plan framed on target_ids or visible geometry; it never saves the camera or scenes (use create_scene/update_scene explicitly). Other modes: viewport (camera untouched), angles (target_ids or all visibly shown geometry; preset names or [x, y, z] directions from target to eye; distance in mm), or plan (parallel top view, up [0,1,0], 4% margin). shading changes RenderMode for the shots only; camera, perspective height and RenderMode are restored in ensure. The model is never modified. A 2D/match-photo camera is refused for angles/plan (-32602).
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.13.0) (2027-01-01)

### `make_unique`

- **Purpose:** Make this group/component instance independent of its copies.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, name, type, layer, depth, shared, definition?, bbox_mm|null}.
- **Notes / limits:** The instance gets its own definition (SketchUp's Make Unique); edits to it no longer affect the other instances. Refused (-32602) for entities inside a shared definition (make the outer copy unique first) and non-group ids.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `measure_angle`

- **Purpose:** Measure an angle in degrees (0..180), read-only (no undo step).
- **Arguments:** `p1` (list[float] | None), default `None` — First ray point [x, y, z] in world mm (apex mode); `apex` (list[float] | None), default `None` — Vertex point [x, y, z] in world mm (apex mode); `p2` (list[float] | None), default `None` — Second ray point [x, y, z] in world mm (apex mode); `edge_id1` (int | str | None), default `None` — First edge id (edge mode); `edge_id2` (int | str | None), default `None` — Second edge id (edge mode)
- **Returns:** angle in degrees as a JSON number.
- **Notes / limits:** Two modes, not combinable: - Points p1, apex, p2 (world mm): angle at apex between the rays to p1 and p2. - Two edges edge_id1, edge_id2: angle between their world directions.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `measure_area`

- **Purpose:** Measure the area of a face, in world mm².
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** area in mm² as a JSON number.
- **Notes / limits:** Read-only: changes nothing and adds no undo step. id must be a face (from list_entities or get_selection); any other entity fails with -32602. The area is computed in world coordinates from the face's loops mapped through its parents' transformations; inner loops (holes) are subtracted.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `measure_distance`

- **Purpose:** Measure the straight-line distance between two world points, in mm.
- **Arguments:** `p1` (list[float]), required — First point [x, y, z] in world (model) coordinates, mm; `p2` (list[float]), required — Second point [x, y, z] in world (model) coordinates, mm
- **Returns:** distance in mm as a JSON number.
- **Notes / limits:** Read-only: changes nothing and adds no undo step. Points are [x, y, z] in world (model) coordinates, in mm — the same frame as bbox_mm from get_component_info / list_entities.
- **Example payload (shape; replace placeholders with real values):** `{"p1": [0.0, 0.0, 0.0], "p2": [0.0, 0.0, 0.0]}`
- **Live check:** PASS (2026-12-31)

### `measure_volume`

- **Purpose:** Measure the volume of a closed group or component instance, in mm³.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, type, volume_mm3|null, closed, faces, edges}.
- **Notes / limits:** Read-only: changes nothing and adds no undo step. The entity must be a group or component instance. `closed` is true only when every direct edge belongs to exactly two faces (nested children are not traversed). When the shell is open, volume_mm3 is null.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (smoke 0.19.0) (2027-01-01)

### `mirror_entities`

- **Purpose:** Mirror groups/component instances across an arbitrary world plane.
- **Arguments:** `entity_ids` (list[int | str]), required — Group or component instance IDs to mirror (1..500, unique); `plane` (dict[str, Any]), required — World plane: {axis:'x'|'y'|'z', value:mm}, {point:[x,y,z], normal:[dx,dy,dz]} or {through_ids:[id1,id2,id3]}; `mode` (Literal['copy', 'move']), default `'copy'` — copy (default) or move originals; `marker` (bool), default `True` — Add marker edges to created copies (default true)
- **Returns:** See handler response and tests.
- **Notes / limits:** mode=copy (default) creates mirrored copies; mode=move creates them and deletes the originals, all in one undo step. Shared component instances are refused with -32602. mode=move is refused inside batch. Returns JSON {created, deleted, plane, mirrored_bbox_mm, closed_count, warnings}.
- **Example payload (shape; replace placeholders with real values):** `{"entity_ids": "<value>", "plane": "<value>"}`
- **Live check:** PASS (smoke 0.19.0) (2027-01-01)

### `model_settings`

- **Purpose:** Read or update model units, precision, geolocation, north angle and axes.
- **Arguments:** `units` (Literal['inches', 'cm', 'mm', 'm', 'feet'] | None), default `None` — Length unit to set; `precision` (int | None), default `None` — Length display precision 0..6; `latitude` (float | None), default `None` — Georeference latitude in degrees (pass with longitude); `longitude` (float | None), default `None` — Georeference longitude in degrees (pass with latitude); `north_angle` (float | None), default `None` — North angle in degrees; `axes` (dict | None), default `None` — Axes object {origin, x_axis, y_axis, z_axis} in mm/vectors
- **Returns:** See handler response and tests.
- **Notes / limits:** With no arguments returns JSON {settings}. Otherwise applies the given fields in one undo step and returns {ok, settings}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `offset_edges`

- **Purpose:** Offset a closed planar loop of straight edges by distance mm (spike).
- **Arguments:** `ids` (list[int | str]), required — Edge ids forming one closed planar loop (from list_entities); `distance` (float), required — Offset in mm: positive grows the loop outward, negative shrinks it; non-zero
- **Returns:** JSON {ok: true, edge_ids[]}.
- **Notes / limits:** The edges must form a single simple closed loop in one group/definition. Positive distance grows the loop outward, negative shrinks it. Curved edges, non-planar loops and non-closed sets are refused. One undo step; the new loop is added to the same entities collection.
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"], "distance": 10.0}`
- **Live check:** PASS (2026-12-31)

### `open_context`

- **Purpose:** Open a group or component instance for editing (Model#active_path=).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {editing[], opened_id}.
- **Notes / limits:** The entity becomes the open edit context, as double-clicking it in SketchUp does; get_model_info.editing then lists it. A shared instance can be opened; mutating tools still refuse edits shared by several copies.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `open_model`

- **Purpose:** Open a .skp model in SketchUp with protection for unsaved changes.
- **Arguments:** `path` (str), required — Path to an existing .skp model on the SketchUp host; `force` (bool), default `False` — Open even when the active model has unsaved changes
- **Returns:** JSON {ok: true, path, note}.
- **Notes / limits:** Refused with -32602 when the active model has unsaved changes unless force=true. Entity IDs change after opening; re-read the model.
- **Example payload (shape; replace placeholders with real values):** `{"path": "Value"}`
- **Live check:** PASS (2026-12-31)

### `outer_shell`

- **Purpose:** Outer Shell of two groups: the union of their shells as a new group.
- **Arguments:** `target_id` (int | str), required — Entity ID from a previous response (integer or its string form); `tool_id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null, originals_deleted: true, consumed_ids[2]}.
- **Notes / limits:** Both entities must be manifold solid Groups and not shared; otherwise -32602 / -32603. Consumes target and tool: the original groups are removed (originals_deleted: true, consumed_ids lists both input ids).
- **Example payload (shape; replace placeholders with real values):** `{"target_id": "<id>", "tool_id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `pick_entity`

- **Purpose:** Pick the entity at a viewport pixel position without changing the model.
- **Arguments:** `x` (float), required — Viewport x in pixels from the top-left corner; `y` (float), required — Viewport y in pixels from the top-left corner
- **Returns:** JSON {x, y, viewport, count, picked, entity|null, path[]}.
- **Notes / limits:** Uses View#pick_helper at (x, y) in viewport pixels (top-left origin; the current viewport size is returned). Read-only: selection, camera and modified? stay unchanged. Coordinates outside the viewport are refused (-32602). The reply carries the best leaf entity {id, name, type} (a group/component row also has tag and shared) and the pick path from the top level down to the leaf when the helper provides one.
- **Example payload (shape; replace placeholders with real values):** `{"x": "<value>", "y": "<value>"}`
- **Live check:** PASS (smoke 0.15.0) (2027-01-01)

### `position_texture`

- **Purpose:** Place a textured material on a face with a flat projection (one undo step).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `material` (str | None), default `None` — Textured material name (default: the face's front material); `origin` (list[float] | None), default `None` — World [x, y, z] mm where the texture origin (UV 0,0) sits (optional); `rotation_deg` (float), default `0.0` — Texture rotation in degrees in the face plane about the face normal; `front` (bool), default `True` — Position the texture on the front side (true) or the back side (false)
- **Returns:** JSON {id, type: "face", material, texture|null, positioned, projected}.
- **Notes / limits:** Uses the face plane and its first outer edge as the texture U axis; V is the normal cross U. Textures are tiled at the material's physical tile size (see set_texture width_mm/height_mm).
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `purge_materials`

- **Purpose:** Remove unused materials from the model (Materials#purge_unused).
- **Arguments:** none
- **Returns:** JSON {ok: true, removed, remaining}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `purge_model`

- **Purpose:** Purge unused definitions, materials and layers (one undo step).
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `push_pull`

- **Purpose:** Push/pull a face along its normal by distance mm (SketchUp Push/Pull).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `distance` (float), required — Extrusion distance in mm along the face normal; negative cuts inward, non-zero
- **Returns:** JSON {id, type: "face", valid, bbox_mm{min,max}|null}.
- **Notes / limits:** `id` is a face id from list_entities; a face inside a component/group placed more than once is refused with -32602. One undo step.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>", "distance": 10.0}`
- **Live check:** PASS (2026-12-31)

### `read_export_file`

- **Purpose:** Read an exported file from the SketchUp host as base64 (read-only).
- **Arguments:** `path` (str), required — Path to an exported file on the SketchUp host; `max_bytes` (int | None), default `None` — Maximum bytes to read (default 5 MiB, cap 20 MiB)
- **Returns:** JSON {path, format, size, encoding: "base64", base64}.
- **Notes / limits:** Only files with an export extension (skp, obj, dae, stl, png, jpg, jpeg, dwg, dxf, pdf, json - json is written by export_plan_projection) and up to max_bytes are readable; the extension is checked from the path and the size limit applies to every format. For split-host setups.
- **Example payload (shape; replace placeholders with real values):** `{"path": "Value"}`
- **Live check:** PASS (2026-12-31)

### `redo`

- **Purpose:** Redo the last undone step of SketchUp's shared undo stack.
- **Arguments:** none
- **Returns:** JSON {ok: true}.
- **Notes / limits:** Runs Edit → Redo through Sketchup.send_action("editRedo:"); like undo it answers before SketchUp processes it, so check the model afterwards.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `rename_entity`

- **Purpose:** Rename a group/component and/or set its description.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `name` (str | None), default `None` — New name for the group/component instance; `description` (str | None), default `None` — New description; for a component instance it belongs to the definition and is refused when that definition has other copies
- **Returns:** JSON {id, name, type, layer, depth, shared, definition?, bbox_mm|null, description}.
- **Notes / limits:** For a component instance the description lives on the ComponentDefinition; a definition placed more than once is refused with -32602 — make the copy unique first (make_unique). Groups have no description, so setting one on a group fails with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `rename_layer`

- **Purpose:** Rename a layer/tag (one undo step). Returns JSON {ok, name}.
- **Arguments:** `name` (str), required — Existing layer/tag name; `new_name` (str), required — New layer/tag name
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value", "new_name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `ruby_api_lookup`

- **Purpose:** Search the SketchUp Ruby API reflection index built inside the plugin.
- **Arguments:** `query` (str), required — Class, method or constant name to search (e.g. pushpull, Sketchup::Face); `limit` (int), default `20` — Maximum results
- **Returns:** JSON {query, indexed_classes, total, returned, truncated, results[] (kind/name/class/arity/parameters/own), suggestions[]}.
- **Notes / limits:** Read-only and offline: real reflection (instance_methods, arity, parameters, constants) across 37 key SketchUp/Geom classes; no network, no eval_ruby. A class, method or constant name or substring can be searched. Unknown names return an empty results list plus up to 5 suggestions instead of an error. For a type's full method list use describe_sketchup_type.
- **Example payload (shape; replace placeholders with real values):** `{"query": "<value>"}`
- **Live check:** PASS (smoke 0.15.0) (2027-01-01)

### `save_as`

- **Purpose:** Save the active model under a new explicit path, without overwriting.
- **Arguments:** `path` (str), required — Explicit destination path ending with .skp
- **Returns:** JSON {ok: true, path}.
- **Notes / limits:** Refused with -32602 when the file already exists, the directory is missing, or the path does not end with .skp.
- **Example payload (shape; replace placeholders with real values):** `{"path": "Value"}`
- **Live check:** PASS (2026-12-31)

### `save_model`

- **Purpose:** Save the active model to its current path (no overwrite prompt).
- **Arguments:** none
- **Returns:** JSON {ok: true, path}.
- **Notes / limits:** Refused with -32602 when the model has never been saved (no path); use save_as for an untitled model.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `select_scene`

- **Purpose:** Make an existing scene the selected scene (no undo step; UI state).
- **Arguments:** `index` (int | None), default `None` — Scene index from list_scenes; `name` (str | None), default `None` — Scene name
- **Returns:** See handler response and tests.
- **Notes / limits:** Pass exactly one of index or name. Returns: JSON {ok: true, scene{...}}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `set_attribute`

- **Purpose:** Set an attribute on an entity or the model (one undo step).
- **Arguments:** `dictionary` (str), required — Attribute dictionary name; `key` (str), required — Attribute key; `value` (Any), required — Attribute value: string, number, boolean, time or array; objects must be stored as a JSON string; `entity_id` (int | str | None), default `None` — Entity ID; omit to write to the model
- **Returns:** See handler response and tests.
- **Notes / limits:** SketchUp attribute dictionaries do not support Hash values; such values are refused with -32602 instead of being silently ignored.
- **Example payload (shape; replace placeholders with real values):** `{"dictionary": "Value", "key": "Value", "value": "value"}`
- **Live check:** PASS (2026-12-31)

### `set_camera`

- **Purpose:** Change the active view camera (no undo step; UI state).
- **Arguments:** `eye` (list[float] | None), default `None` — Camera eye position [x, y, z] in world mm; `target` (list[float] | None), default `None` — Camera look-at target [x, y, z] in world mm; `up` (list[float] | None), default `None` — Camera up direction vector [x, y, z], not parallel to eye-target; `perspective` (bool | None), default `None` — true for perspective camera, false for orthographic; `fov` (float | None), default `None` — Field of view in degrees for a perspective camera; `height_mm` (float | None), default `None` — Visible vertical extent in mm for an orthographic camera
- **Returns:** See handler response and tests.
- **Notes / limits:** Only the given fields change; the rest are kept from the current camera. At least one field is required. Returns: JSON {ok: true, camera{...}}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `set_entity_layer`

- **Purpose:** Assign an entity to an existing layer/tag (one undo step).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `layer` (str), required — Existing target layer/tag name
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>", "layer": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_hatch_pattern`

- **Purpose:** Assign or clear a hatch pattern on a material (one undo step).
- **Arguments:** `material` (str), required — Existing material name; `pattern` (str | None), default `None` — Hatch pattern name; omit or null to clear
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"material": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_layer_color`

- **Purpose:** Set a layer/tag color (one undo step). Returns JSON {ok, name, color}.
- **Arguments:** `name` (str), required — Layer/tag name; `color` (str), required — Hex color '#rrggbb'
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value", "color": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_layer_folder`

- **Purpose:** Put a tag/layer into a folder or remove it from one (one undo step).
- **Arguments:** `name` (str), required — Layer/tag name; `folder` (str | None), default `None` — Folder name; omit or null to move the layer to the root
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_layer_visible`

- **Purpose:** Show or hide a layer/tag (one undo step). Returns JSON {ok, name, visible}.
- **Arguments:** `name` (str), required — Layer/tag name; `visible` (bool), required — Show or hide the layer/tag
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"name": "Value", "visible": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `set_material`

- **Purpose:** Assign a material (color) to a group, component instance, face or edge.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `material` (str), required — Name of a material already in the model, named color, or 6-digit hex string like #a05030
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null}, bbox_mm in world coordinates. For a face or edge, type is "face" or "edge" and name is null.
- **Notes / limits:** material: a material already in the model, matched by name without regard to case, is used as is (so an existing "Red" is used for "red"). Otherwise a named color — red, green, blue, yellow, cyan, turquoise, magenta, purple, white, black, brown, wood, orange, gray, grey — or a 6-digit hex string like "#a05030" (#rrggbb), in any case, maps to one lower-case material, found or created. Anything else fails with -32602. Painting a group/component affects only this instance (it is made unique first). A face or edge (an id from get_selection) is painted where it is; one inside a component or group that is placed more than once is refused with -32602, since every copy would change.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>", "material": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_rendering_options`

- **Purpose:** Set SketchUp rendering_options keys (no undo step; UI state).
- **Arguments:** `options` (dict), required — Object of rendering_options key -> value pairs, e.g. {"RenderMode": 3}
- **Returns:** JSON {ok: true, options: {key: applied_value, ...}}.
- **Notes / limits:** Unknown keys and read-only options are refused with -32602; a failure leaves the earlier keys of the same call restored.
- **Example payload (shape; replace placeholders with real values):** `{"options": "<value>"}`
- **Live check:** PASS (2026-12-31)

### `set_section_plane`

- **Purpose:** Update a section plane's plane, name or active state (one undo step).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `origin` (list[float] | None), default `None` — New point on the section plane [x, y, z] in world mm; `normal` (list[float] | None), default `None` — New section plane normal direction [x, y, z]; `name` (str | None), default `None` — New section plane name; `active` (bool | None), default `None` — Activate or deactivate the section plane
- **Returns:** JSON {ok: true, section_plane{id, name, active, origin, normal}}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `set_selection`

- **Purpose:** Change the SketchUp UI selection to the given entity IDs.
- **Arguments:** `ids` (list[int | str] | None), default `None` — Entity IDs to select (from list_entities / get_selection / list_components); omit or empty with mode=replace to clear; `mode` (Literal['replace', 'add', 'remove', 'toggle']), default `'replace'` — How to apply ids to the current selection
- **Returns:** JSON {count, ids[]}.
- **Notes / limits:** Accepts any entity ID: groups, components, faces, edges. mode=replace clears first; add, remove and toggle update the existing selection. Works in the current edit context only. Not a model edit, so it adds no undo step.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `set_style`

- **Purpose:** Select an existing style in the model (no undo step; UI state).
- **Arguments:** `name` (str | None), default `None` — Style name to select (case-insensitive); `index` (int | None), default `None` — Style index from list_styles (0-based)
- **Returns:** See handler response and tests.
- **Notes / limits:** Pass exactly one of name or index. Returns: JSON {ok: true, selected{index, name, description, selected}}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `set_texture`

- **Purpose:** Load an image as a material texture and paint a face, group or component.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `texture` (str), required — Path to an image file on the SketchUp host (png/jpg/bmp/tif...); `material` (str | None), default `None` — Material name to create or reuse (default: image file name without extension); `width_mm` (float | None), default `None` — Physical tile width in mm (optional; height keeps aspect ratio if omitted); `height_mm` (float | None), default `None` — Physical tile height in mm (optional; width keeps aspect ratio if omitted)
- **Returns:** JSON {entity{id,name,type,bbox_mm|null}, material{name,color,rgb, alpha,texture,metallic,roughness}, texture{filename,width_mm,height_mm, image_width,image_height}|null}.
- **Notes / limits:** One undo step. The texture file must exist on the SketchUp host. Without material, the material is named after the image file (without extension). width_mm/height_mm set the physical tile size in millimetres.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>", "texture": "Value"}`
- **Live check:** PASS (2026-12-31)

### `set_visibility`

- **Purpose:** Set hidden and/or locked flags on entities (one undo step).
- **Arguments:** `ids` (list[int | str]), required — Entity IDs to change; `hidden` (bool | None), default `None` — Hide (true) or show (false); `locked` (bool | None), default `None` — Lock (true) or unlock (false)
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `shadow_info`

- **Purpose:** Read or update SketchUp shadow info (no undo step; UI state).
- **Arguments:** `options` (dict | None), default `None` — Optional shadow_info key -> value map to update; omit to read all
- **Returns:** JSON {options: {key: value, ...}} (read) or {ok: true, options: {key: applied_value, ...}} (write).
- **Notes / limits:** Unknown keys are refused with -32602; a failure restores earlier keys set by the same call. ShadowTime accepts an ISO 8601 string.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `shell_entities`

- **Purpose:** Hollow a closed solid with a uniform wall thickness (v2).
- **Arguments:** `entity_id` (str), required — Entity ID of the closed Group solid; `thickness_mm` (float | None), default `None` — Wall thickness in mm (> 0); alias wall_mm; `wall_mm` (float | None), default `None` — Wall thickness in mm (> 0); alias thickness_mm; `caps` (dict[str, Literal['closed', 'ring', 'open']] | None), default `None` — Cap modes {top, bottom}: closed (default), ring (annular wall cut), open (no cap; opt-in non-solid); `ends` (Literal['caps', 'rings', 'open'] | None), default `None` — Preset over both caps: caps=closed/closed (default), rings=ring/ring through tube, open=open/open open shell; `bottom_mm` (float | None), default `None` — Bottom wall thickness in mm (> 0); default = wall thickness; `algorithm` (Literal['auto', 'extrusion', 'sections']), default `'auto'` — Hollowing algorithm: auto (default), extrusion (vertical Z extrusion), sections (horizontal cross-sections); `levels` (int), default `16` — Number of section intervals for algorithm=sections (6..64, default 16); `open_z` (float | None), default `None` — World Z cut plane in mm for caps.top=ring/open; default: top planar face; `marker` (bool), default `True` — Add a 1 mm marker edge to the new shell group (default true)
- **Returns:** See handler response and tests.
- **Notes / limits:** Uses the vertical-extrusion fast path when possible and horizontal cross-sections otherwise. caps {top,bottom} may be closed, ring (annular wall section: vase/tube end) or open (no end face; opt-in non-manifold shell with closed=false and a warning). ends is a preset over both caps: caps=closed/closed, rings=ring/ring (through tube, genus 1), open=open/open (warning "open shell is not a solid"). thickness_mm and wall_mm are aliases; bottom_mm defaults to wall thickness. open_z is valid only for caps.top=ring/open. Returns JSON {id, type, volume_mm3, wall_volume_mm3, thickness_mm, bbox_mm, closed, warnings, algorithm, levels, ends, caps, ring_ends, genus, cavity_volume_mm3, volume_outer_mm3, stepped}.
- **Example payload (shape; replace placeholders with real values):** `{"entity_id": "<id>"}`
- **Live check:** PASS (smoke 0.19.0; v2 0.25.0) (2027-01-01)

### `show_all`

- **Purpose:** Unhide all hidden top-level entities (one undo step). Returns JSON {ok, shown}.
- **Arguments:** none
- **Returns:** See handler response and tests.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `soften_smooth`

- **Purpose:** Soften and/or smooth edges of a group/component by dihedral angle.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `angle_deg` (float), default `20.0` — Soften/smooth edges whose adjacent faces bend by at most this many degrees; `soft` (bool), default `True` — Set edge soft flag; `smooth` (bool), default `True` — Set edge smooth flag
- **Returns:** JSON {ok: true, edges}.
- **Notes / limits:** Edges with exactly two adjacent faces whose normals differ by at most angle_deg get soft = soft and smooth = smooth. A shared copy is made unique first; an entity inside a shared definition is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `state_snapshot`

- **Purpose:** Lightweight model state snapshot with a before/after diff between calls.
- **Arguments:** `compare` (bool), default `True` — Compare with the previous snapshot from this session (default true)
- **Returns:** JSON {snapshot: {fingerprint, title, path, modified, entity_count, top_level_containers, layers, selection_count, active_path}, compared_to_previous, changes|null}.
- **Notes / limits:** Read-only: the model is not changed. Fingerprints top-level groups and components (ids and names), hidden layers, selection, active edit path and modified?. With compare=true the reply also carries `changes` against the previous snapshot of the same model path/title: added/removed/renamed container counts and the first 50 entries each, plus changed modified?, selection, active path and hidden layers. This compares call snapshots; for observer-recorded changes between calls (including edits made in the SketchUp UI) use activity_log.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.15.0) (2027-01-01)

### `summarize_scene`

- **Purpose:** Compact one-row-per-object summary of groups/components (direct children of the model or of root=id).
- **Arguments:** `fields` (list[str] | None), default `None` — Row fields besides id: name, type, tag, hidden, bbox, location, size, children, children_count, materials, topology, shared, depth, definition; default name, type, tag, hidden, bbox; `query` (str | dict[str, Any] | None), default `None` — String: case-insensitive substring match on the entity name or a component definition name. Object: filters {layer, layer_glob, material, visible, bbox}; combined by AND with each other; `filters` (dict[str, Any] | None), default `None` — Optional filter object {layer, layer_glob, material, visible, bbox} (alternative to query object); `root` (int | str | None), default `None` — Container (group or component) id whose direct child objects to summarize; default: the model's top-level objects; `limit` (int), default `50` — Maximum rows in the response; `offset` (int), default `0` — Rows to skip (pagination)
- **Returns:** JSON {root: {id|null, name, type}, fields[], rows[], total, offset, returned, truncated}.
- **Notes / limits:** id is always present (drill down with get_component_info, list_entities or summarize_scene(root=id)); fields adds the other columns (default name, type, tag, hidden, bbox; location/size are world mm; children, children_count, materials, topology, shared, depth, definition are opt-in). query matches name or definition name, case-insensitive; limit/offset paginate and truncated=true says more rows match.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (smoke 0.14.0) (2027-01-01)

### `sweep_profile`

- **Purpose:** Sweep a closed profile along a path with parallel-transport frames.
- **Arguments:** `path` (dict[str, Any]), required — Path object: {points:[[x,y,z],...]} (>=2) or {entity_id: id}; `profile` (dict[str, Any]), required — Profile object: {type:'circle', radius_mm} | {type:'rect', width_mm, height_mm, angle_deg?} | {points:[[u,v],...]}; `closed_path` (bool), default `False` — Connect the last path point back to the first; `corner` (Literal['miter', 'smooth']), default `'miter'` — Corner treatment: miter (default) or smooth; `corner_radius_mm` (float | None), default `None` — Bend radius for smooth corners (> 0); `segments` (int), default `32` — Interval budget along the path; `profile_segments` (int | None), default `None` — Segments for a circle profile; `scale` (float | list[dict[str, float]] | None), default `None` — Section scale: scalar end scale 1.0->value, or 2..16 nodes {t,scale} with t=0 and t=1, scales 0.01..10; linear/piecewise-linear along path length; `name` (str | None), default `None` — Optional group name; `marker` (bool), default `True` — Add a 1 mm marker edge to the new group (default true)
- **Returns:** See handler response and tests.
- **Notes / limits:** scale optionally varies the section in its local plane along normalized path length: a scalar gives 1.0->value, an array of {t, scale} nodes gives piecewise-linear interpolation (first t=0, last t=1, scales 0.01..10). Returns JSON {id, type, volume_mm3, bbox_mm, faces, edges, path_length_mm, sections, scale, closed, self_intersection_risk, warnings}.
- **Example payload (shape; replace placeholders with real values):** `{"path": "Value", "profile": "<value>"}`
- **Live check:** PASS (smoke 0.19.0; scale 0.25.0) (2027-01-01)

### `transform_component`

- **Purpose:** Move, rotate and/or scale a group or component (mm / degrees).
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form); `position` (list[float] | None), default `None` — ABSOLUTE world target for the bbox-min corner, mm; `rotation` (list[float] | None), default `None` — relative degrees about the world axes through the world bbox center, applied X then Y then Z; `scale` (list[float] | None), default `None` — relative factors along the world axes about the world bbox center, each |s| > 1e-9
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to verify the result; it is null for empty geometry.
- **Notes / limits:** Groups and component instances only; other entities fail with -32602. - position: ABSOLUTE target for the entity's bounding-box MIN corner, in world (model) coordinates, in mm — the same anchor create_component uses and the same frame bbox_mm reports, for nested entities too. Applied LAST (after rotation/scale), so the final bbox-min lands exactly at [x, y, z] even in combined calls. It is NOT a relative offset: repeating the same position is idempotent. - rotation: RELATIVE rotation in degrees about the world X, then Y, then Z axis, through the center of the world bbox. - scale: RELATIVE scale factors along the world axes, about the center of the world bbox. An entity inside a component or group that is placed more than once is refused with -32602: moving it would move it in every copy. These validations (3-element lists, non-zero scale) apply only to this typed tool — raw Ruby driven through eval_ruby bypasses them.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `transform_entities`

- **Purpose:** Move, rotate, scale or mirror entities — whole objects or raw faces and edges.
- **Arguments:** `ids` (list[int | str]), required — Entity IDs: groups, components, faces or edges (from list_entities / get_selection); `move` (list[float] | None), default `None` — World translation [dx, dy, dz] in mm, relative; `rotation` (list[float] | None), default `None` — Relative degrees about world X, then Y, then Z axes through the combined world bbox center; `scale` (list[float] | None), default `None` — Relative scale factors along world axes about the combined world bbox center, each |s| > 1e-9; `mirror` (Literal['x', 'y', 'z'] | None), default `None` — Mirror about the world X, Y or Z axis through the combined world bbox center (equivalent to scale -1 on that axis)
- **Returns:** JSON {entities: [{id, name, type, bbox_mm|null}]} in world coordinates; read bbox_mm to verify the result.
- **Notes / limits:** Targets: groups and component instances, faces and edges (ids from list_entities). The action is one world-space transform about the combined world bbox center of the targets, in mm and degrees: rotation first, then scale/mirror, then move. Vertices cannot be transformed on their own — transform the edge or face that owns them. Editing a face or edge inside a component/group placed more than once is refused with -32602 (it would change every copy); moving a shared instance itself is allowed.
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `undo`

- **Purpose:** Undo the last step of SketchUp's shared undo stack.
- **Arguments:** none
- **Returns:** JSON {ok: true}.
- **Notes / limits:** One MCP tool-call is one undo step, but the stack is shared with the user: the last step may be the user's own edit rather than the last MCP call. undo answers before SketchUp has processed it, so check the model afterwards (get_component_info / list_components).
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `unpaint`

- **Purpose:** Remove the material from a group, component instance, face or edge.
- **Arguments:** `id` (int | str), required — Entity ID from a previous response (integer or its string form)
- **Returns:** JSON {id, name, type, bbox_mm{min,max}|null}.
- **Notes / limits:** Direct faces of a group/component are cleared too (the copy is made unique first); an entity inside a shared definition is refused with -32602.
- **Example payload (shape; replace placeholders with real values):** `{"id": "<id>"}`
- **Live check:** PASS (2026-12-31)

### `update_scene`

- **Purpose:** Rename, describe or recapture an existing scene (one undo step).
- **Arguments:** `index` (int | None), default `None` — Scene index from list_scenes; `name` (str | None), default `None` — Existing scene name; `new_name` (str | None), default `None` — New scene name; `description` (str | None), default `None` — New scene description; `recapture` (bool), default `True` — Update the scene snapshot from the current view
- **Returns:** See handler response and tests.
- **Notes / limits:** Identify the scene by index or current name (not both). Returns: JSON {ok: true, scene{index, name, description, selected}}.
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)

### `weld_edges`

- **Purpose:** Weld edges into curves (SketchUp Entities#weld).
- **Arguments:** `ids` (list[int | str]), required — At least 2 edge ids from the same group/definition to weld into curves
- **Returns:** JSON {ok: true, curves}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{"ids": ["<id>"]}`
- **Live check:** PASS (2026-12-31)

### `zoom_to`

- **Purpose:** Frame given entities, the current selection, or the whole model (no undo step).
- **Arguments:** `ids` (list[int | str] | None), default `None` — Entity IDs to frame; when omitted, frames the selection or whole model
- **Returns:** JSON {ok: true, mode: "entities"|"selection"|"extents", count, camera{...}}.
- **Notes / limits:** —
- **Example payload (shape; replace placeholders with real values):** `{}`
- **Live check:** PASS (2026-12-31)
<!-- END TOOL REFERENCE -->

## Practical MCP cheatsheet

### Connection and launch

- Bridge: TCP `127.0.0.1:9876`; token from `%APPDATA%\MCPforSketchUp\auth_token` passed via `SKETCHUP_MCP_TOKEN`.
- Python: `src/sketchup_mcp/connection.py`, `get_connection()` / `close_connection()`; one persistent connection per run.
- `python scripts/dev_call.py --list` — list MCP tools.
- `python scripts/dev_call.py --doctor --use-local-token` — client/installed/live versions, target, timeout and token status (never the token). `--use-local-token` reads the local `auth_token`; `--token-file FILE` reads an explicit file; `--timeout N` overrides `SKETCHUP_MCP_TIMEOUT` for this call. The script configures UTF-8 output itself.
- `python scripts/mcp_probe.py` — one summary `eval_ruby` probe about the model/API.
- `python scripts/bench_colosseum.py --dry-run` / `python scripts/bench_taj_mahal.py --dry-run` — offline plan validation without SketchUp (also run by `preflight.py`).

### Units and primitives

- **All MCP arguments are millimeters**; inside SketchUp Ruby API uses inches (handlers convert).
- `create_component`:
  - `type`: `cube | cylinder | cone | sphere`;
  - `position`: **min corner** `[x, y, z]`, not the center;
  - `cube`: `dimensions=[sx, sy, sz]`, each `>= 0.1`;
  - `cylinder`: `[diameter, 0, height]`, `>= 1.0` (`dims[1]` ignored);
  - `cone`: `[diameter, 0, height]`, `>= 1.0`;
  - `sphere`: `[diameter, 0, 0]`, diameter `>= 1.0`;
  - `segments` 3..128; `name` — group name.
- `transform_entities`: `ids` (string ids or `{"$ref":"name.id"}`), plus at least one of `move` (mm), `rotation` (degrees), `scale` (no zeros), `mirror`.
  - Rotation order: `R = Rz(rz) · Ry(ry) · Rx(rx)` around the combined bbox center.
  - Beam along local X from p1 to p2: `ry = asin(-dz/L)`, `rz = atan2(dy, dx)`, rotate around the midpoint.
  - Oriented box: create a `cube` centered at the target point and rotate with `rotation [0, 0, rz]`.
- Ellipse from a cylinder: `create_component cylinder` with diameter `2a`, then `transform_entities scale [1, b/a, 1]` (scale around bbox center).

### Batch and references

- `batch {calls:[{tool, arguments, as?}, ...]}` — one undo operation, all-or-nothing.
- `as` names a result; `{"$ref":"name.id"}` or `${name.field}` works in arguments of later calls in the same batch.
- Nested `undo`/`redo`/`batch` are refused.
- Recommended batch size: ~140 entries (`create` + `transform` counts as two).

### Materials, layers, camera

- `create_material {name, color:"#rrggbb", alpha?, metallic?, roughness?}` — reusing an existing name is refused.
- `set_material {id, material}` — group/component/face/edge; material name or color.
- Layers/tags: single or small assignment via `set_entity_layer {id, layer}` (M6, one undo step), plus `rename_layer`, `delete_layer`, `set_layer_color`, `set_layer_visible`.
- Mass layer assignment in benchmarks: `assign_layers_by_prefix` in `scripts/mcp_bench_common.py` — one `eval_ruby` by group-name prefix `<Layer>__<tag>__<number>` (verified on gazebo: 5208/5208, `missing=[]`). This is a benchmark-only shortcut, not the general MCP contract; use `set_entity_layer` for normal work.
- `get_viewport_screenshot` / `eval_ruby` + `active_view.write_image(filename:, width:, height:, antialias:)` — PNG; for `eval_ruby` return `.to_json`.
- Camera: `Sketchup::Camera.new(eye, target, up)`, `perspective=true`, `fov=35`; `eye = center + dir_normalized * diag * factor`.

### Lifecycle via eval_ruby (outside geometry timing)

- New empty model: `Sketchup.file_new`; then clear the template: `m=Sketchup.active_model; m.start_operation("Clear template", true); m.entities.clear!; m.commit_operation`. Before `file_new` the active model must be saved (`modified? == false`), otherwise a save dialog may block automation; save it to a scratch file if needed.
- Open an existing `.skp`: prefer typed `open_model(path=..., force=false)`; it refuses unsaved changes unless `force=true` (only with consent). After opening, set the camera explicitly — `set_camera` or `Sketchup::Camera.new(eye, target, up)` + `view.camera = camera; view.refresh`; `Sketchup.send_action('viewIso:')` is asynchronous and returns before the camera changes.
- Style in saved files: after changing `model.rendering_options`/style, call `model.styles.update_selected_style` before `save_model`/`m.save`; otherwise the `.skp` keeps the old style. Verify `save.ok == true`, `model.path` and `modified? == false`.
- Preview: use `look` / `get_viewport_screenshot` / `View#write_image`; desktop screenshots and `PrintWindow` can be blank for hidden/offscreen windows. Launch SketchUp visibly (`Start-Process ... -WindowStyle Normal`) — a hidden-window OpenGL context does not repaint after `ShowWindow`.
- Exit SketchUp gracefully (`UI.start_timer(0.5, false) { Sketchup.quit }`) rather than `Stop-Process -Force`; a forced kill may leave a license-error dialog on the next start.
- Starter Ruby primitives (all mm): `examples/ruby/primitives.rb` (`ensure_tag`, `ensure_material`, `box`, `slab`, `prism`, `cyl_z`).
- Saving: `m.save("C:/path/file.skp")` returns `true/false`; after success `modified? == false`. **Always check `ok == true` and that `m.path` matches the target path** — trying to overwrite a `.skp` already open in another SketchUp tab returns `false` and the path may fall back to `Documents`.
- Use an ASCII working directory for `.skp` and PNG (`C:/skwork/...`), then copy into the repository.
- `eval_ruby` returns `.to_s` of the last expression; `puts` is not captured.

### Benchmark invariants

- Geometry only through MCP tools; `eval_ruby` only for new model/save/camera.
- Before a live run: `--dry-run` must return `ok: true`; then one smoke batch (`create -> rotate -> get -> delete`) in an empty model, then the full run.
- Report separately: geometry time, smoothing/materials/textures time, lifecycle/save/screenshot time.
- Known details: oblique-cut beams can have bbox slightly below z=0; direct `eval_ruby` geometry works in inches unless converted.

### How not to redo work: general verification rules

Based on the Taj Mahal rebuild analysis (2026-12-31): spheres were not smoothed first, then a rerun could not overwrite `.skp` files open in old tabs.

1. **Minimal vertical slice first, then bulk build.** For new visual or lifecycle behavior (spheres, textures, smoothing, saving), test one representative object or one level (usually `low`), open the PNG and verify visually. Only then run `medium`/`high`. `--dry-run` checks structure (types, sizes, `$ref`) but not visuals, saving, or SketchUp dialogs.
2. **Smooth curved primitives (`sphere`, `cylinder`, `cone`) immediately.** Dense UV-sphere/cylinder wireframes look like a black mesh. After creating a group apply `soften_smooth {id, angle_deg: 35-45, soft: true, smooth: true}` (or mark smooth during creation) before the screenshot; verify on one sphere.
3. **New run — new directory.** Do not overwrite `.skp` files open in other SketchUp tabs: `model.save(path)` returns `false`, and `path`/`title` may fall back to `Documents`. Use `C:/skwork/<task>-<run-id>/` (or a timestamp), or close/save the old tab before rerunning; copy final files into the repository after a successful save.
4. **Check save postconditions; do not treat `errors: []` as success.** After `m.save(path)` verify `ok == true`, `model.path` matches the target, `modified? == false`, the file exists and has non-zero size. On `ok == false` stop the run immediately with an error; also check `entities`, `parts_created == parts_planned`, and PNG presence.
5. **Materials and textures first on one object.** Before bulk `set_texture`, ensure the texture file exists (ASCII path), the material is created, and inspect the result; report textures/smoothing/materials as separate phases.
6. **After any visual change rebuild in a clean directory and verify the PNG.** Do not rely on old `.skp`/PNG; verify `save.ok`, file modification time, and the screenshot itself.
7. **Acceptance order:** `--dry-run` -> smoke (create/rotate/delete) -> one level + PNG -> visual verification -> all levels -> `preflight.py`/tests -> report. Record failures and rework honestly: what broke, why, and which final run succeeded.

## Project map and workflow

Version **0.26.0**. Repository `MagixNvrsk/magix-sketchup-mcp` (fork of `zinin/sketchup-mcp2`; PyPI distribution `magix-sketchup-mcp`): MCP server (Python) + SketchUp extension (Ruby).

### Quick navigation

- **Python MCP server:** `src/sketchup_mcp/`
  - `tools.py` — MCP wrappers, argument schemas, validation;
  - `connection.py` — TCP JSON-RPC, handshake/auth; `auth.py`, `config.py`, `compat.py`, `errors.py`;
  - `server.py`, `app.py`, `prompts.py`, `strategy_prompt.py`, `annotations.py` (`WIRE_NAMES`, `TOOL_ANNOTATIONS`).
- **Ruby extension:** `mcp_for_sketchup/mcp_for_sketchup/`
  - `main.rb` — module loading and menu;
  - `handlers/` — `dispatch.rb`, `geometry.rb`, `operations.rb`, `model.rb`, `materials.rb`, `view.rb`, `eval.rb`, `system.rb`, `joints.rb`, `export.rb`, `plan.rb`, `look.rb`, `files.rb`, `introspection.rb`, `state.rb`, `activity.rb`, `scene.rb`, `m6.rb`;
  - `integrations/claude/magix-sketchup-mcp/`, `integrations/codex/`, `.claude-plugin/marketplace.json` — plugin manifests for Claude Code and Codex;
  - `core/` — `server.rb`, `config.rb`, `compat.rb`, `application.rb`, `auth.rb`, `logger.rb`;
  - `helpers/`, `ui/`.
- **Build/version:** `VERSION`, `Rakefile`, `mcp_for_sketchup/package.rb`, `mcp_for_sketchup/mcp_for_sketchup.rb`.
- **Tests:** `tests/` (Python, pytest), `test/test_*.rb` + `test/run_all.rb` (Ruby).
- **Documentation:** `AGENTS.md` (AI entry point), `docs/knowledge-base.md` (this canonical base), `docs/roadmap.md`, `docs/release.md`, `docs/test-results-2026-12-31.md`, benchmark reports; old docs are thin pointers to this base.
- **Scripts:** `scripts/dev_call.py`, `scripts/quickstart.ps1`, `scripts/diagnose-sketchup.ps1`, `scripts/mcp_probe.py`, `scripts/preflight.py`, `scripts/knowledge_sync.py`, `scripts/mcp_common.py`, `scripts/mcp_bench_common.py`, `scripts/bench_scene.py`, `scripts/bench_landmark.py`, `scripts/bench_colosseum.py`; examples in `examples/` (`smoke_check.py`, `smoke_multi_client.py`, `ruby/primitives.rb`).
- **Benchmarks/artifacts:** `benchmarks/eiffel/`, `benchmarks/colosseum/`.
- **Playbooks:** see **Playbooks** below (old files are thin pointers).

### Core commands

From the repository root (PowerShell):

```powershell
# Python tests (uv may not be on PATH in this environment)
.\.venv\Scripts\python.exe -m pytest tests/ -q
# or: uv run --no-sync pytest tests/ -q

# Ruby tests
C:\Ruby34-x64\bin\ruby.exe test/run_all.rb

# Build and install the plugin into SketchUp
C:\Ruby34-x64\bin\rake.bat plugin:build plugin:install
# then restart SketchUp

# One-step Windows setup (venv -> install -> plugin -> visible SketchUp -> smoke)
powershell -ExecutionPolicy Bypass -File scripts\quickstart.ps1

# Windows diagnostics: plugin version, token file presence, visible window, port, live doctor
powershell -ExecutionPolicy Bypass -File scripts\diagnose-sketchup.ps1 -RunDoctor

# Token and live bridge check (dev_call configures UTF-8 itself; --use-local-token never prints the token)
.\.venv\Scripts\python.exe scripts\dev_call.py --doctor --use-local-token
.\.venv\Scripts\python.exe scripts\dev_call.py get_model_info --use-local-token
.\.venv\Scripts\python.exe scripts\dev_call.py eval_ruby --args-file args.json --use-local-token --timeout 600
# legacy env form also works: $env:SKETCHUP_MCP_TOKEN = (Get-Content "$env:APPDATA\MCPforSketchUp\auth_token" -Raw).Trim()
.\.venv\Scripts\python.exe scripts\mcp_probe.py --active-model-only

# Unified preflight
.\.venv\Scripts\python.exe scripts\preflight.py          # offline: versions, knowledge sync, compile, dry-run
.\.venv\Scripts\python.exe scripts\preflight.py --tests  # + pytest
.\.venv\Scripts\python.exe scripts\preflight.py --live   # + live probe
.\.venv\Scripts\python.exe scripts\preflight.py --full   # everything

# Offline benchmark validation
.\.venv\Scripts\python.exe scripts\bench_colosseum.py --dry-run

# Live Colosseum benchmark
.\.venv\Scripts\python.exe scripts\bench_colosseum.py --levels low,medium,high --smoke `
  --out-dir C:/skwork/colosseum --results C:/skwork/colosseum/results.json `
  --task-start-file C:/skwork/colosseum_task_start.txt
```

### Invariants and known pitfalls

- **MCP units are mm**; `create_component.position` is the min corner; see **Practical MCP cheatsheet**.
- **Rotations:** `R = Rz·Ry·Rx` around bbox center; beam along local X: `ry = asin(-dz/L)`, `rz = atan2(dy, dx)`.
- **Batch:** `as` + `{"$ref":"name.id"}`; one batch is one undo step, all-or-nothing; ~140 entries per batch.
- **`eval_ruby`** — only lifecycle/camera/diagnostics; it works in inches when using geometry directly and does not create an undo operation.
- **New model:** `Sketchup.file_new`, then clear the template (`start_operation` + `entities.clear!` + `commit_operation`).
- **Saving:** `m.save("C:/skwork/.../file.skp")`; work `.skp`/PNG files live in an ASCII directory (`C:/skwork/...`), then copy to the repository.
- **Do not save the user's model** without consent; test models are separate files.
- **Version** is synchronized in `VERSION`, `pyproject.toml`, `src/sketchup_mcp/__init__.py`, loader/`package.rb`; `preflight.py` checks this.
- **Ruby suite on Windows:** `1143 runs, 5784 assertions, 0 failures, 0 errors, 1 skip` (POSIX file-modes test skipped on Windows) as of 2027-01-01; new failures are not acceptable. If Cyrillic paths cause problems, use an ASCII copy `C:\skwork\sk_mcp2`.
- **Token** must never be printed to chat/logs; take it from `%APPDATA%\MCPforSketchUp\auth_token` or `SKETCHUP_MCP_TOKEN`.

### Workflow

1. Read `docs/knowledge-base.md` (this canonical base) and the relevant playbook section below.
2. Reconnaissance in one batch: `git status`, targeted `grep`, `mcp_probe.py` / `preflight.py`; avoid reading all handlers.
3. Build a minimal vertical slice; start with offline checks (`--dry-run`, unit tests), then one live smoke, then a full run.
4. After the task, update this knowledge base/tests and run `scripts/preflight.py` (with `--tests`/`--live` as needed).
5. Record the result in a report/README and commit artifacts.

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
grps = model.entities.grep(Sketchup::Group).select{|g| g.layer.name == "Walls"}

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
grp.layer = model.layers["Mauerlat"]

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
wall.layer = model.layers["Walls"]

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
grp.layer = model.layers["Walls"]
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

### Gable roof

```ruby
MM = 25.4
bld_w = 4000.0; bld_l = 6000.0; ridge_h = 1500.0; z0 = 3000.0

model.start_operation("Gable roof", true)
grp = model.entities.add_group
grp.layer = model.layers["Roof"]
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

### Hip roof

```ruby
MM = 25.4
bld_w = 6000.0; bld_l = 4000.0; ridge_h = 1200.0; z0 = 3000.0

# Ridge runs along the long axis, inset by bld_l/2 from each short end
rs_x = bld_l / 2.0; re_x = bld_w - bld_l / 2.0
ry   = bld_l / 2.0; rz   = z0 + ridge_h

model.start_operation("Hip roof", true)
grp = model.entities.add_group
grp.layer = model.layers["Roof"]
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
grp.layer = model.layers["Rafters"]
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
parent.layer = model.layers["FloorJoists"]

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
grp.layer = model.layers["Mauerlat"]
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
model.layers["Roof"].visible = false   # hide
grp.layer = model.layers["Walls"]        # assign group to layer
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

**Three non-obvious behaviors** (last verified against SketchUp 2026/2027):

- `Sketchup.send_action("viewIso:")` is **asynchronous** — the camera does
  NOT change before the call returns. Use direct `view.camera =
  Sketchup::Camera.new(eye, target, up)` for synchronous, locale-independent
  preset switching.
- The boolean rendering-options keys `DisplayShaded`, `DrawEdges`, `DrawFaces`
  are **WRITE-REJECTED** (`ArgumentError`). For switching rendering style use
  the `RenderMode` integer enum (`0` Wireframe / `1` Hidden Line / `2` Shaded /
  `3` Textured Shaded / `4` Monochrome / `5` Sketchy / `6` X-Ray).
- A newly assigned perspective camera reports `height` 1.0 and ignores
  `height=` (a fresh `Sketchup::Camera` cannot carry the user's stored
  height). To restore that height, toggle the live `view.camera` to
  `perspective = false`, set `height`, toggle back to `true`, then call
  `set(eye, target, up)` — the toggle recalculates `eye`, so re-apply the
  original eye/target/up afterwards.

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

### Windows install and packaging gotchas (P0)

- `Group#name = nil` raises `TypeError` in SketchUp Ruby; always assign a string or omit the setter.
- `Compress-Archive` does not reliably produce `.rbz`; build the archive with `python scripts/build_plugin.py` (stdlib `zipfile`) or the legacy `package.rb`.
- PowerShell 5.1 lacks `ZipFile.ExtractToDirectory(path, dir, overwrite)`; `scripts/install_plugin.ps1` extracts entries with `ExtractToFile(..., overwrite)` instead.
- `eval_ruby --args` breaks JSON quoting on Windows; pass complex arguments through `--args-file` (UTF-8).
- `scripts/diagnose-sketchup.ps1` and `scripts/install_plugin.ps1` prefer the running SketchUp process and only valid `SketchUp.exe` installs; an incomplete version folder (for example SketchUp 2027 with LayOut/DLLs but no `SketchUp.exe`) is reported as a warning instead of being selected.
- For a light checkout use `git clone --depth 1 --filter=blob:none --sparse <url>` plus `git sparse-checkout set` without `benchmarks/`; `--filter=blob:none` alone still fetches current HEAD blobs.

### `SketchUp not running or extension not started: ...`

The Python MCP server connected to the configured host/port but found nothing listening. Either:

- SketchUp isn't running, or
- The extension is installed but not started — open `Extensions → MCP Server → Start Server`, or enable **Settings... → Start MCP server automatically when SketchUp opens** (or launch with `SKETCHUP_MCP_AUTOSTART=1`).

The Python server stays alive after this error; the next tool-call retries the connect.

### MCP client shows no `sketchup` tools / hidden SketchUp window / blank viewport

- **Tool names have no `sketchup_` prefix.** The server key in the client config is `sketchup`, but tools are `get_model_info`, `list_components`, `loft_profiles`, etc. Run `scripts\dev_call.py --list` for the true list. In the Multitool desktop app the server is configured under Settings → Tools → MCP; `opencode.json` is a different client's config. Check the client was restarted, the command path points to `.venv\Scripts\magix-sketchup-mcp.exe` (or `uvx ...`), `SKETCHUP_MCP_TOKEN` is set, and the plugin server is running.
- **Hidden SketchUp from background PowerShell:** launching from a hidden console/service inherits `SW_HIDE`; MCP can answer while `IsWindowVisible=false` and `MainWindowHandle=0`, and the viewport stays white/black after a late `ShowWindow` because the OpenGL context belongs to the hidden window. Close it and relaunch visibly from the interactive desktop: `Start-Process "...\SketchUp.exe" -WindowStyle Normal`. Run `scripts\diagnose-sketchup.ps1` to check `IsWindowVisible`, plugin version, token file and port.
- **Previews:** use `look`, `get_viewport_screenshot` or `View#write_image`; do not rely on desktop screenshots or `PrintWindow`.
- **License error after a forced kill:** avoid `Stop-Process -Force`; save/check `modified?` and quit via `UI.start_timer(0.5, false) { Sketchup.quit }`. If the license dialog is already on screen, dismiss it (OK) and start SketchUp normally.

### `SKETCHUP_MCP_TOKEN is not set`, `does not know this token`, `rejected the token`

The client has no token, a malformed one, or one the plugin does not know — it was regenerated, or copied from another SketchUp. Open `Extensions → MCP Server → Settings...`, press **Copy**, put the token into `SKETCHUP_MCP_TOKEN` in the MCP client's config, and restart the client. "Does not know this token" can also mean that something other than the plugin listens on that port.

### `IncompatibleVersionError`

One side is older than the other accepts. The message names the outdated side and the minimum version it needs:

- **Client too old** — upgrade the Python package: run `uvx magix-sketchup-mcp@latest` once (or `uv pip install -U magix-sketchup-mcp` for a pip install), then restart your MCP client. A plain `uvx magix-sketchup-mcp` keeps running its cached version.
- **Plugin too old** — install the latest `.rbz` from [GitHub Releases](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases).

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
  "args": ["run", "--directory", "/path/to/magix-sketchup-mcp", "python", "-m", "sketchup_mcp"],
  "env": {
    "UV_PROJECT_ENVIRONMENT": "/home/you/.venvs/magix-sketchup-mcp",
    "SKETCHUP_MCP_HOST": "127.0.0.1"
  }
}
```

The `uvx magix-sketchup-mcp` setup from the README isn't affected — `uvx` already keeps its environment under uv's local cache.

> **Why is the venv on a shared folder at all?** This bridge is typically run in an isolated VM setup — both Claude Code launched with `--dangerously-skip-permissions` and `eval_ruby` (arbitrary Ruby, full filesystem/shell access) enabled are risky enough to want a disposable VM. Typical layout: a Linux VM (Claude Code + MCP server) ↔ a Windows VM (SketchUp) connected through the SSH tunnel described in [README → Security model](../README.md#security-model), project on a host-shared folder — which is exactly why the `UV_PROJECT_ENVIRONMENT` note above matters.

## Playbooks

### Playbook index

Short scenarios for common work. Before starting — `docs/knowledge-base.md` (canonical base).

- **New or changed MCP tool** — see below.
- **Geometry / SketchUp operation fix** — see below.
- **Benchmark or research in live SketchUp** — see below.
- **Report and publication** — see below.

Common principle: first a minimal vertical slice and offline check, then one live smoke, then the full run and report.

### Playbook: new or changed MCP tool

1. **Reconnaissance in one batch.** `git status`; find an analogous tool in `src/sketchup_mcp/tools.py` and its Ruby handler in `mcp_for_sketchup/mcp_for_sketchup/handlers/`; check `handlers/dispatch.rb` (wire name and `ALLOWED_ARGS`).
2. **Contract.** Define the MCP wrapper name (`tools.py`), wire name, arguments, units (mm outside, inches inside Ruby), error codes (`-32602` for invalid arguments), and return structure.
3. **Minimal slice.** Implement the main success path first, then refusals and edge cases. Do not change unrelated handlers.
4. **Tests.**
   - Python: `tests/test_*` for schema/validation of the wrapper.
   - Ruby: `test/test_*.rb` for handler logic (including errors and operation rollback).
   - For contract changes, verify `test/test_dispatch_strict_args.rb` and wire tests.
5. **QA.**
   - `.venv\Scripts\python.exe scripts\preflight.py --tests`
   - Ruby: `C:\Ruby34-x64\bin\ruby.exe test/run_all.rb` — Windows `1143 runs, 5784 assertions, 0 failures, 0 errors, 1 skip` (POSIX modes) as of 2027-01-01; no new failures.
   - If the Ruby plugin changed: `rake plugin:build plugin:install` and restart SketchUp.
6. **Live smoke.** `scripts\dev_call.py --doctor`, then one call of the new/changed tool on a test model; check result and rollback/error.
7. **Documentation.** On contract changes update `docs/knowledge-base.md` (and `docs/m7-full-checklist.md` when acceptance coverage changes); update `CHANGELOG.md` if needed.
8. **Commit.** Only after green checks; push to `master` according to project rules.

### Playbook: geometry or SketchUp operation fix

1. **Define the invariant.** What exactly must change: geometry, bbox, edges, materials, operation statistics, or refusal behavior. Find the corresponding handler (`handlers/geometry.rb`, `operations.rb`, `materials.rb`) with a targeted search.
2. **Offline math.** Convert dimensions/coordinates from mm to inches for Ruby API when needed; verify math in Python or a small Ruby test. Remember `create_component.position` is the min corner, not the center.
3. **Prepare tests.**
   - Ruby test for success, boundary case, and error;
   - Python test if the MCP wrapper or contract changes.
4. **Smoke in an isolated model.** Do not work in the user's model: through `eval_ruby` create a new `Sketchup.file_new`, clear the template, build a minimal object, run the operation, verify `get_component_info`/bbox/`list_entities`; call `undo` if needed.
5. **Full scenario.** If a complex object is needed, build it via `mcp_common.py`/`mcp_bench_common.py`, after `--dry-run`. Save only in an ASCII working directory (`C:/skwork/...`) and take a screenshot via `render_png` when needed.
6. **QA.** Python and Ruby tests; after Ruby changes build/install `.rbz` and restart SketchUp, then `scripts/mcp_probe.py`.
7. **Report.** Record what was verified and what limitations remain; attach screenshot/file paths. Remove/save test objects only with consent.

### Playbook: benchmark or research in live SketchUp

1. **Record start.** Write the task start time (e.g. `C:/skwork/<name>_task_start.txt`); the report includes time from start until the script runs in SketchUp.
2. **Choose scale.** Object, detail levels (`low/medium/high`), units (mm), approximate dimensions, materials, part list (legs/arches/trusses/...).
3. **Use shared modules.** `scripts/mcp_common.py` — connection, timed calls, batch validation, new model, saving, camera, smoke; `scripts/mcp_bench_common.py` — geometry parts (`beam_part`, `oriented_box_part`, cylinders/cones, ellipses), `plan_dry_run`, `build_scene_level`. Do not copy `Bench`, connection, or lifecycle into a new script.
4. **Offline validation.** New script must support `--dry-run`: check types, sizes, `$ref`, batch counts, and estimate bbox without SketchUp. Do not run live without `ok: true`.
5. **Smoke.** Run `--smoke` or one batch `create -> rotate -> delete` in a new empty model; ensure `entities_after = 0`.
6. **Live run.** One persistent connection; each version in a new empty model, separate `.skp` and PNG in an ASCII directory (`C:/skwork/...`); time geometry and materials separately; exclude lifecycle/save/screenshot from geometry time.
7. **Verify.** Check `parts_created == parts_planned`, `entity_count`, bbox, no errors, inspect PNG visually. Rerun only the failing level if needed.
8. **Publish.** Copy `.skp`, `.png`, `results.json` into `benchmarks/<name>/`, write report in `docs/<name>-benchmark-<date>.md` per the report playbook; commit and push.

### Playbook: report and publication

#### Report structure

1. **Title and date**, object/task, plugin version and SketchUp version, OS, units and scale.
2. **Goal and scope** — what was checked and what was not included.
3. **Timing** — if preparation was measured: task start, script launch, ready, phase durations.
4. **Method** — which tools were used, what was timed separately, what was excluded (e.g. `eval_ruby` lifecycle).
5. **Results** — summary table, phase table, checks (`dry-run`, smoke, `entity_count`, bbox, errors).
6. **Limitations and notes** — known specifics, open questions.
7. **Images** — embedded PNGs from `benchmarks/<name>/` with relative links.
8. **Files** — links to `.skp`, PNG, `results.json`, and scripts.

#### Pre-final checklist

- [ ] All referenced files exist in the repository with actual sizes.
- [ ] Markdown links resolve; images open.
- [ ] No tokens, passwords, or private keys in text or logs.
- [ ] `scripts/preflight.py` (with `--tests`/`--live` if needed) passed.
- [ ] For plugin changes, build/install and `--doctor` check were done if required.
- [ ] Commit has a meaningful message; for publication `git status --short --branch` and `git log -2` confirm the push.
- [ ] Final reply contains short results, absolute/repository paths, and real limitations.

## Performance and call budget

- **One persistent connection per run:** `get_connection()` / `close_connection()`; do not recreate the process/connection on every call. The Ruby server ticks on a 0.1 s timer, so extra handshake cycles are noticeable.
- **One summary probe instead of a series:** `scripts/mcp_probe.py` (one `eval_ruby`) for model/API facts; a short smoke check (1-2 calls) before the full run.
- **`batch` for multiple mutations:** one RPC call and one undo step, all-or-nothing; `as` + `{"$ref":"name.id"}` / `${name.field}` work inside the same batch. Keep batches reasonable (~140 entries).
- **Limit expensive calls:** `get_viewport_screenshot` only when needed (intermediate checks: `max_size` 800-1200); `zoom_extents` only when reframing is really needed; `get_model_info` at the end of a stage; use existing `edge_indices` instead of scanning all edges.
- **Speed regression control:** periodically measure 100 `get_model_info` calls on one connection (average), 20 `create_component` calls in one batch vs 20 separate calls, and the full reference scenario; compare with the previous measurement.

## Knowledge base maintenance and sync

- **Single source of truth:** this file. Old reference docs are thin pointers to the corresponding sections here; do not duplicate knowledge there.
- **MCP prompt `sketchup_modeling_strategy`** is generated from the section with markers `<!-- BEGIN PROMPT:sketchup_modeling_strategy -->` / `<!-- END PROMPT:sketchup_modeling_strategy -->` in this file:
  - `python scripts/knowledge_sync.py --write` — update `src/sketchup_mcp/strategy_prompt.py` and the generated tool reference;
  - `python scripts/knowledge_sync.py --check` — verify prompt sync, tool reference, version, tool catalog, English-only language and links;
  - the check is also part of `scripts/preflight.py` and `pytest`.
- **Tool reference** is generated from `src/sketchup_mcp/tools.py`, `src/sketchup_mcp/annotations.py::TOOL_ANNOTATIONS`, and live status from `docs/m7-full-checklist.md`; never edit the generated section by hand.
- **Language:** this knowledge base is kept in English — cheaper and faster for AI models; API names and code identifiers are unchanged.
- **On API/version changes:** update this base, run `python scripts/knowledge_sync.py --write`, update tests, and run `scripts/preflight.py --tests`.
- **History and reports** (`roadmap.md`, `bugs.md`, `test-results-*.md`, benchmarks) stay outside the core base as an archive; current rules live here.

## MCP Prompt: `sketchup_modeling_strategy`

Generated MCP prompt text (written to `src/sketchup_mcp/strategy_prompt.py`; do not edit the generated file by hand).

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
- To see the model from several sides or as a top plan in one call:
  look(mode="angles", views=["front", "right", "top", "three_quarter"])
  or look(mode="plan"); mode="viewport" captures the current view.
  look returns PNG images and is read-only (camera and RenderMode are
  restored after the call).
- Load domain rules on demand: get_guide() lists the 11 knowledge topics;
  get_guide("roof") returns one topic (its checked=true rules are the
  acceptance thresholds). Read only the topics the task triggers.
- For a compact overview of many objects: summarize_scene(query="...",
  root=<id>, fields=[...], limit=50) — one row per object with id, and
  truncated=true when more rows match; feed row ids to get_component_info
  or list_entities.
- For SketchUp Ruby API signatures and constants use ruby_api_lookup
  (query) or describe_sketchup_type(type) instead of guessing.
- For an exact plan of walls, partitions and openings:
  export_plan_projection (json/png/both; world mm, top view, effective
  tag and tag-folder visibility, optional z_range_mm/tag_filter/
  include_hidden/max_entities) instead of eval_ruby; read the JSON file
  with read_export_file.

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
- M5 files/export/import: export_scene (skp/obj/dae/stl/png/jpg/dwg/dxf/pdf), export_plan_projection (read-only top-view plan JSON/PNG/both in world mm with effective tag/folder visibility, filters and truncated marker; no eval_ruby), read_export_file (json included), import_scene, save_model, save_as, open_model. An untitled model cannot be exported to skp; open_model refuses unsaved changes unless force=true.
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

# 9. Object hierarchy
- A multi-part logical object (stove, chair, table, cabinet, sofa) is one
  parent group or component with nested detail parts, not a flat list of
  top-level groups.
- Name and tag go on the parent; children stay on Layer0. Repeated objects
  are components (`ComponentDefinition` + instances), unique ones are groups.
- Do not wrap an isolated single solid; keep deliberately flat level sets
  (`Loft_*`, `Pavilion_*`, `Roof_*`, `Gazebo_*`) as they are.
- For assemblies or furniture call `get_guide("hierarchy")` before building.

# 10. Process rules (R10 — work faster)
- R10a — keep turns compact. Do not mix modeling, explanation and
  publication in one turn: long mixed turns hit step limits.
- R10c — split modeling and publication. Report, README, checklist and
  commit are a separate step after the model is accepted.
- R10d — prefer coarser scene granularity when per-group tagging is not
  needed: merge repeated bricks, mortar or wood into monolithic
  solids/meshes; individual bricks only when explicitly requested.
- R10e — for photo-based models, verify orientation and node composition
against the reference photo before starting publication.
- R10f — pass materials in build_scene node params, not a post-hoc
eval_ruby repaint loop (painting 1601 trees took 11.52 s in AURELIA).
- R10g — build and verify optional scene elements separately; never rebuild
an entire phase because an optional element failed.
- R10h — scene edits use build_scene(mode="increment") by spec node_id, not
a full phase rebuild; predict the diff with scene_check.py --predict first.
```
<!-- END PROMPT:sketchup_modeling_strategy -->
