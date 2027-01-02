# Changelog

Both parts of the project share one version line: the MCP server (`magix-sketchup-mcp` on PyPI) and the SketchUp plugin (`mcp_for_sketchup_vX.Y.Z-signed.rbz` on the [GitHub Releases](https://github.com/MagixNvrsk/magix-sketchup-mcp/releases) page). A release that ships one side leaves the other's version as it was; [`docs/release.md`](docs/release.md) describes how releases are made.

## 0.25.0 — 2027-01-02

- **Scene compiler (`build_scene` v1):** declarative `scene-spec-v1` (`docs/scene-spec-v1.md`), deterministic archetypes, group/array containers, materials, transforms, offline validator `scripts/scene_check.py`, limits (depth 8, 5000 expanded nodes, 256 array count), `mode=replace` only for previously compiled roots; accepted live in SketchUp 2027 (2 groups, 6 faces, `build_ms=2.2`).
- **Solid modeling tools:** `shell_entities` v2 (`caps`/`ends=rings|open`, `algorithm=extrusion|sections`, `levels`, `bottom_mm`, `open_z`), `lathe_profile` (solid of revolution), `sweep_profile` variable `scale`; `geometry_check.py` profiles `loft`, `lathe`, `shell`, `structure`, `scene`.
- **Scene acceptance and tooling:** read-only `look(mode="scene_views")` (iso/front/right + orthographic plan in one call), explicit camera saving via `create_scene`/`update_scene`, CI release workflow, unsigned/signed `.rbz` build and install scripts, diagnostics, lightweight clone guidance; KB and tool reference synced for 114 tools and 13 topics (including `knowledge/archetypes.md`).
- **Release 0.25.0:** GitHub Release `v0.25.0` with Trimble-signed plugin `mcp_for_sketchup_v0.25.0-signed.rbz` (44 `.rbe` + `mcp_for_sketchup.susig`, 703 356 bytes, SHA-256 `F092908BD234C1D945175326EA448F78F4DD16F77A0B6AAF513FC8B93A634D12`), PyPI `magix-sketchup-mcp==0.25.0` wheel/sdist. Live smoke in SketchUp 2027: `examples/smoke_check.py` 28/28 PASS (`python=0.25.0`, `ruby=0.25.0`, compatible=true) plus live checks of `build_scene`, `look scene_views`, `lathe_profile`, `shell_entities ends=rings` and `sweep_profile scale`; test model cleaned up afterwards.

## 0.19.0 — 2027-01-01

- **New tools (108 → 112):** `measure_volume` (read-only closed/volume check), `mirror_entities` (arbitrary-plane copy/move mirroring), `shell_entities` (uniform-wall hollowing MVP), `sweep_profile` (profile sweep along a polyline with parallel-transport frames MVP), and `summarize_scene` filters `{layer, layer_glob, material, visible, bbox}` with `matched_total`.
- **Object hierarchy and rule delivery:** `knowledge/hierarchy.md` (`checked: true`, 12 topics total), hierarchy rule in MCP `INSTRUCTIONS`, the strategy prompt and `AGENTS.md`, README section «После установки агент должен…», `get_guide("hierarchy")`, and `geometry_check --profile structure` with `evaluate_hierarchy`; preflight checks the profile and `tests/test_geometry_check.py` covers PASS/FAIL and the `Loft_*`/`Pavilion_*`/`Roof_*`/`Gazebo_*` allowlist.
- **Docs/KB:** KB, strategy prompt, guides and tool reference regenerated for 112 tools; roadmap items 4–9 marked done; README/checklist counts and Claude/Codex manifests pinned to 0.19.0. Release build artifacts: Python wheel/sdist and `.rbz` for 0.19.0.
- **Live smoke 0.19.0 (SketchUp 2027):** 11/11 PASS on an untitled test model — `measure_volume` 1 000 000 mm³ closed; `mirror_entities` copy bbox 100..200 mm with `closed_count=1`, batch `mode=move` refused, `mode=move` + `undo` restores the original; `summarize_scene` bbox/layer/visible filters; `shell_entities` 848 000 mm³ closed; `sweep_profile` rect 20×10 mm over 100 mm path = 20 000 mm³ closed. Fixes found by smoke: reflection matrix passed as an array to `conjugate`; `shell_entities` now builds the outer shell and inward-facing inner shell directly in one manifold group (SketchUp `subtract` does not hollow fully enclosed bodies) with phase-aligned cap rings and wall thickness on all six sides.
- **Signed plugin 0.19.0:** `mcp_for_sketchup_v0.19.0-signed.rbz` obtained from the Trimble signing service (42 `.rbe` + `mcp_for_sketchup.susig`, 608 926 bytes; composition check PASS against unsigned). Installed in SketchUp 2027: `examples/smoke_check.py` 28/28 PASS (`python=0.19.0`, `ruby=0.19.0`, compatible=true) and the new-tools smoke 11/11 PASS against the signed package.

## 0.18.0 — 2027-01-01

- **Metadata/attribution:** the plugin `ext.creator` and Python package `authors` now credit **Magix**; upstream copyright and attribution remain in `LICENSE`, `NOTICE` and README. Release build for 0.18.0 (wheel, sdist, `.rbz`) and README release/build notes updated.
- **New `loft_profiles` tool:** closed solid transitions between 2–16 profiles (points in world mm or entity_id loops), optional superellipse morphing for two circles/ellipses/rectangles, twist ±300° with linear/ease distribution, caps, and closed volume validation. Non-planar side panels are triangulated internally; `faces` reports logical panels (`segments*(levels-1)+caps`). One undo step, group `Loft_<stamp>`, KB policy and `geometry_check --profile loft` added.
- **Lazy `list_entities`:** filtering and exact `total` are computed from lightweight `[entity, type]` pairs; `bbox_mm`, `length_mm` and placement are computed only for the returned page (order/offset/truncated/concise/types unchanged).
- **Opt-in auto-start for the SketchUp plugin:** Settings checkbox `Start MCP server automatically when SketchUp opens` (default off), `SKETCHUP_MCP_AUTOSTART=1/0` one-launch override, scheduled via `UI.start_timer`.
- **DX for Windows:** `scripts/quickstart.ps1` (venv, editable install, plugin install, visible SketchUp launch, token/port wait, doctor + `get_model_info` smoke, optional client config backup/update), `scripts/diagnose-sketchup.ps1` (plugin version, token presence, `IsWindowVisible`, port, live doctor), `scripts/dev_call.py` now configures UTF-8 itself and supports `--timeout`, `--token-file`, `--use-local-token`, extended `--doctor`; `examples/ruby/primitives.rb` starter helpers; README/KB troubleshooting for hidden SketchUp windows, previews via `look`/`View#write_image`, camera/style persistence and graceful shutdown.
- **Docs/KB:** README/KB/checklist counts updated to 108 tools and 0.18.0; methodology notes for `loft_profiles`, `list_entities`, auto-start and Windows quickstart; `docs/roadmap.md` marks the `list_entities` optimization done.

## 0.17.0 — 2027-01-01

- **Process rules R10a/c/d/e are delivered automatically over MCP:** the server `instructions` sent at `initialize` now include the R10 process rules — compact turns (R10a), split modeling and publication (R10c), prefer coarser scene granularity unless per-group tagging is needed or individual bricks are requested (R10d), verify photo-based models against the reference before publication (R10e). The `sketchup_modeling_strategy` prompt (now 9 507 chars) gained section `# 10. Process rules (R10 — work faster)`. No tool or protocol contract changed; the tool count stays 107. Ships both sides: Python `magix-sketchup-mcp` 0.17.0 (PyPI + release wheel/sdist) and rebuilt signed plugin `.rbz` 0.17.0; Claude/Codex manifests pin `magix-sketchup-mcp==0.17.0`.
- **Tests/docs:** `tests/test_app.py` pins the R10 rules in the server instructions (`instructions` is 1 171 chars) and `tests/test_prompts.py` pins them in the strategy prompt; `AGENTS.md` keeps the same rules for repository work; KB prompt regenerated; R10 adoption-roadmap status updated.

## 0.16.1 — 2027-01-01

- **Plugin compatibility messages use the fork name:** `core/compat.rb` now names `magix-sketchup-mcp` in the too-old, unauthenticated and missing-version handshake errors and suggests `uvx magix-sketchup-mcp@latest` / `uv pip install --upgrade magix-sketchup-mcp`; `test/test_compat.rb` pins the new hint. No contract change: floors stay `MIN_RUBY` 0.7.0 and `MIN_PYTHON` 0.8.0. Ships both sides: Python 0.16.1 (PyPI + release wheel/sdist) and a rebuilt, newly signed plugin `.rbz` 0.16.1; Claude/Codex manifests pin `magix-sketchup-mcp==0.16.1`.
- **CI fixes (tests/generator only, no runtime changes):** `scripts/knowledge_sync.py` formats annotations itself so the generated KB tool reference is identical on Python 3.10–3.14; `tests/test_plugin_manifests.py` falls back to `tomli` on Python 3.10; the wire contract test skips local-only tools and builds valid minimal arguments for every required field; the Ruby backtrace assertion accepts both Ruby 3.2 and 3.4 eval frame formats.

## 0.16.0 — 2027-01-01

- **Repository moved:** the fork now lives at `https://github.com/MagixNvrsk/magix-sketchup-mcp`; package metadata (Homepage, Issues), plugin manifests, README, release docs and knowledge-base links point to the new repository (upstream links keep `zinin/sketchup-mcp2`).
- **Own PyPI name for the fork:** the distribution and console script are renamed from `sketchup-mcp2` to `magix-sketchup-mcp` (import package stays `sketchup_mcp`; version stays 0.16.0 and the plugin `.rbz` is unchanged). Plugin manifests, tests, README and release docs use the new name; historical benchmark reports and the plugin's own compatibility messages keep the old name.
- **New read-only tool `activity_log`** (R8 tail): resident SketchUp observers (`ModelObserver`, `EntitiesObserver`, `SelectionObserver`, plus an `AppObserver` that re-attaches them on `onNewModel`/`onOpenModel`/`onActivateModel`) record lightweight events into an in-memory 200-event ring buffer. `Dispatch` wraps MCP handler calls in `Activity.with_mcp_origin`, so events caused by tool calls carry origin `mcp` and edits made in the SketchUp UI carry origin `user`. `activity_log(origin, since_seq, limit)` returns counters and the events after the cursor `since_seq` (page with `next_since_seq` while `truncated` is true); it never changes the model and is cursor-based, so a retry returns the same page. Observer callbacks are guarded and never raise into the UI. Ruby handler `handlers/activity.rb`, installed from `main.rb`.
- **Plugin manifests for Claude Code and Codex** (optional item): `.claude-plugin/marketplace.json`, `integrations/claude/magix-sketchup-mcp/{.claude-plugin/plugin.json,.mcp.json,README.md}`, `integrations/codex/{.agents/plugins/marketplace.json,plugins/magix-sketchup-mcp/{.codex-plugin/plugin.json,.mcp.json},README.md}`. Both launch `uvx --from magix-sketchup-mcp==0.16.0 magix-sketchup-mcp` and pass `SKETCHUP_MCP_TOKEN`; `tests/test_plugin_manifests.py` pins the manifest versions, launch arguments, marketplaces and README pins to the package version.
- **Process rules R10a/c/d/e** recorded in `AGENTS.md` ("Process (roadmap R10 — model faster)"); the leftovers registry in the roadmap is updated (R9 mentions and the MCP App viewport still wait for client support).
- **Context size on 0.16.0:** `tools/list` is 128 518 serialized chars for 107 tools (37 103 docstrings + 61 006 schema); the strategy prompt stays 8 875 chars.

## 0.15.0 — 2027-01-01

- **New read-only reflection tools `ruby_api_lookup` / `describe_sketchup_type`** (R7): a plugin-side index of 37 key SketchUp/Geom classes (instance_methods, `Method#arity`, `Method#parameters`, constants). `ruby_api_lookup("pushpull")` tells where the method lives and its signature; `describe_sketchup_type("Sketchup::Face")` returns kind, superclass, ancestors, methods and constants; unknown names return up to 5 suggestions instead of an error. No network, no eval_ruby. Ruby handler `handlers/introspection.rb`.
- **New read-only tools `pick_entity` / `state_snapshot`** (R8): `pick_entity(x, y)` uses `View#pick_helper` at viewport pixels (top-left origin) and returns the leaf entity `{id, name, type}` (plus tag/shared for containers) and the pick path; coordinates outside the viewport are refused (-32602). `state_snapshot(compare=true)` fingerprints top-level containers, hidden layers, selection, edit path and `modified?`, and reports added/removed/renamed containers and changed flags against the previous snapshot of the same model (full observers remain a separate ticket). Ruby handler `handlers/state.rb`.
- **MCP resources** (R9): `sketchup://model` (get_model_info), `sketchup://object/{id}` (get_component_info), `sketchup://material/{name}` (a list_materials row by exact name, with hints on a miss) on top of `sketchup://guide/{topic}`. Mentions and an MCP App viewport depend on client support and are not included.
- **`get_guide` now serves 11 topics**: added `knowledge/ruby_api.md` "Writing Ruby that works on any SketchUp" (version check, reflection instead of hardcoded enums, start_operation/commit_operation, localized names, explicit return).
- **Context size pass** (R6 follow-up): the 5 longest tool descriptions were trimmed (~3.7k chars). On 0.15.0 `tools/list` is 126 722 serialized chars for 106 tools (36 258 docstrings + 60 348 schema); the strategy prompt is 8 875 chars. The context log re-measures this.
- **Dry-run covers `post_geometry`** (R10b): `scripts/bench_pavilion_final.py --dry-run` now runs the pure roof/arch builders and texture lookups of the custom geometry and reports `post_geometry` (4 roof faces, 14 arch voussoirs, 18 jobs, `ok`).

## 0.14.0 — 2027-01-01

- **New tool `get_guide` and MCP resource `sketchup://guide/{topic}`** (R3): lazy knowledge on demand. Without a topic returns the index of all 10 `knowledge/*.md` topics (title, summary, checked flag, triggers); with a topic (name or name.md, case-insensitive) returns that topic's Markdown; an unknown topic is an error result listing the available ones. The text is generated into `src/sketchup_mcp/guides_data.py` by `scripts/knowledge_sync.py --write` (single source stays `knowledge/*.md`; `scripts/kb.py` unchanged), so the tool works from an installed wheel and needs no SketchUp connection. `sketchup_modeling_strategy` gained one line about `get_guide`.
- **New read-only tool `summarize_scene`** (R4): compact one-row-per-object summary of the model root or of one container's direct objects (`root=id`), selectable `fields` (default minimal: name, type, tag, hidden, bbox; also location, size, children, children_count, materials, topology, shared, depth, definition; `id` is always present), case-insensitive `query` (name or definition name), `limit` (default 50, max 500) and `offset`, returning `{root, fields, rows, total, offset, returned, truncated}`. Expensive fields are computed only for the returned page. Ruby handler `Model.summarize_scene`, read-only and retry-safe, routed and listed in `Dispatch::ALLOWED_ARGS`.
- **Opt-in safe mode for `eval_ruby`** (R5): `SKETCHUP_MCP_SAFE_MODE=1` makes the Python wrapper send `safe_mode=true`; the plugin statically checks the Ruby code before evaluating (`core/safe_mode.rb`): Ripper AST when available, otherwise a token deny-list heuristic (the refusal says which). Refused with -32602: eval / instance_eval / class_eval / module_eval, system / exec / spawn, backticks and %x, IO.popen, require / load, file writes and deletes (File / IO / Dir), Socket / Net::HTTP, exit / exit! / abort / at_exit, ObjectSpace. Ordinary SketchUp API code passes. Safe mode guards the MCP eval_ruby path against prompt-injected code; it is not a sandbox. Default: off.
- **Opt-in local context log** (R6): `SKETCHUP_MCP_CONTEXT_LOG=1` appends one JSONL line per `tools/list` and tool call to `<tempdir>/sketchup_mcp_context.jsonl` (override `SKETCHUP_MCP_CONTEXT_LOG_FILE`) with only event/tool names and sizes (tool count, serialized chars, prompt chars, text chars, image bytes, error code) — never arguments or result content. Measured on 0.14.0: 102 tools, `tools/list` 125 824 serialized chars (37 719 docstrings + 59 089 schema), strategy prompt 8 743 chars.

## 0.13.0 — 2027-01-01

- **New read-only tool `look`** — one visual call returning PNG images: `mode: viewport` (the current viewport, camera untouched), `mode: angles` (up to six auto-framed views around `target_ids` or all visibly shown geometry; preset names or `[x, y, z]` directions, optional `distance`), or `mode: plan` (orthographic top view, 4% margin, min 10 mm). `shading` temporarily sets RenderMode (rendered / shaded / hidden_line / wireframe / xray), `max_size` caps each PNG's largest side (200..2000, default 768). Camera, a perspective camera's stored height and RenderMode are restored in `ensure`; the model is never modified (no save, `modified?` unchanged, tags/selection/scenes untouched); a 2D / match-photo camera is refused for modes `angles` / `plan` (-32602).
- **`eval_ruby` errors carry backtrace frames** in the JSON-RPC error message (first 15 frames; Ruby syntax errors keep their short excerpt).
- **Timeout message** names the busy-SketchUp cause and suggests raising `SKETCHUP_MCP_TIMEOUT` for long calls.
- Ruby handler `handlers/look.rb` (loaded after `handlers/view`), Python wrapper in `tools.py`, read-only and retry-safe annotation, `Dispatch::ALLOWED_ARGS` entry; tests `tests/test_look.py` and `test/test_look.rb`.

## 0.12.0 — 2026-12-31

- **New read-only tool `export_plan_projection`** (JSON / PNG / both): canonical orthographic top-view plan geometry of the active model in world millimetres. The walk starts at `model.entities` (open editing context ignored), honours `hidden?`, tag visibility and tag-folder hierarchy (`LayerFolder#visible?` down every ancestor), full nested transformation chains (rotation, scale, mirroring), shared component instances one by one, faces with holes normalised CCW outer / CW holes, degenerate-in-projection items counted and omitted. Filters: `z_range_mm` (inclusive world-Z interval intersection, never clipping geometry), `tag_filter` (tags and/or tag folders; never revives hidden tags or entities), `include_hidden` (adds explicit visibility flags and `hidden_reasons`), `max_entities` (partial JSON marked `truncated: true` with `containers_omitted` and a warning). `format: png` renders the current style with a parallel top-view camera framed on effectively visible geometry, restores the camera in `ensure` and warns about active section cuts; no `eval_ruby`, no model edits.
- `read_export_file` now also reads `.json` exports (same size limit and extension checks).
- Unknown tool arguments are refused on the Python boundary too (`extra="forbid"`), matching Ruby's `Dispatch::ALLOWED_ARGS` refusal.
- Schema: `sketchup-plan-projection/1`; Ruby handler `handlers/plan.rb`, Python wrapper in `tools.py`, read-only and retry-safe classification.

## 0.5.0 — 2026-11-21

Ships both sides. Each rejects a 0.4.x counterpart, so upgrade both once:

1. In SketchUp's Extension Manager, uninstall the old plugin, restart SketchUp, install `mcp_for_sketchup_v0.5.0-signed.rbz`, and restart again.
2. Run `uvx sketchup-mcp2@latest` once (or `uv pip install --upgrade sketchup-mcp2` for a pip install).
3. Start the server, open `Extensions → MCP Server → Settings...`, press **Copy** next to **MCP token**, and put the token into `SKETCHUP_MCP_TOKEN` in the MCP client's config. Restart the MCP client.

### Breaking

- **A token on every connection.** The plugin makes a token on its first start and accepts only clients that know it, on every address, loopback included. In the handshake each side proves it knows the token with an HMAC over fresh nonces; the token itself never crosses the wire, and the client refuses a server that cannot prove it. Without `SKETCHUP_MCP_TOKEN` every tool answers with the instruction above. See [README → Security model](README.md#security-model).
- **World coordinates everywhere.** Every `bbox_mm` and the `transform_component.position` target are in world (model) coordinates, for entities nested in groups and components too, and the same whether or not a group is open for editing. `rotation` and `scale` turn and scale about the world axes through the world box centre.
- **Edits inside shared components are refused.** A mutating tool refuses an entity inside a component or group placed more than once (`-32602`, with the number of copies and what to do), and `create_component` refuses while such a group is open. Read-only rows carry `shared`.
- **`create_dovetail` and `create_finger_joint` are withdrawn**: they built the wrong geometry. `create_mortise_tenon` builds a joint that fits two solid boards touching face to face, or refuses and says why; it never commits a half-built joint.
- **Tool arguments are strict**: an unknown argument is refused with `-32602`.
- **Tool errors are MCP error results** (`isError: true`, the same `[code] message` text) instead of exceptions.

### Added

- Settings shows the token read-only, with **Copy** and **Regenerate** (which disconnects every client). The token lives in `MCPforSketchUp/auth_token` under `%APPDATA%` (macOS: `~/Library/Application Support`), written at once, so a crash cannot bring back a token you regenerated.
- Settings and the server log warn about any host that is not loopback: other machines can connect (they need the token), and the traffic is not encrypted.
- `get_model_info.editing` lists the groups open for editing; `find_components(name=…)` also matches a component's definition name.
- `sketchup-mcp2 --version`; [`SECURITY.md`](SECURITY.md) for reporting vulnerabilities privately.

### Changed

- A compact Settings window: the server state first, Host and Port in one row, one-line warnings with **(?)** for the details, Cancel and Save always in view.
- Boolean, edge and joinery results keep the target's name, tag and material; ids still change.
- Every mutating tool is one undo step; the menu is named **Extensions** in all texts.
- The startup connect gives up after 5 s, so an MCP client starts even when SketchUp is not running.
- `get_viewport_screenshot.max_size` is at most 2000.

### Fixed

- The server stays responsive under floods and broken peers: small frames only before the handshake, per-client queue and accept caps, a write deadline that closes only a client whose socket makes no progress, and an error reply for a response that cannot be encoded.
- Log lines cannot be forged by control characters in a message, and keep only an excerpt of a peer's text.
- A server that is not the plugin cannot crash the client with a malformed handshake reply.
