# AGENTS.md

Instructions for AI agents working in the `sketchup-mcp2` repository.

## Mandatory first step

Before any task, read [`docs/knowledge-base.md`](docs/knowledge-base.md) — the single canonical source of truth for the project: architecture, constraints, commands, configuration, complete tool reference, practical cheatsheet, Ruby cookbook, playbooks, live testing, troubleshooting, performance and MCP prompt.

Old reference docs (`docs/project-map.md`, `docs/mcp-extension-cheatsheet.md`, `docs/sketchup-ruby-cookbook.md`, `docs/live-testing.md`, `docs/troubleshooting.md`, `docs/playbooks/*.md`) are thin pointers to the knowledge base. Historical reports (`docs/roadmap.md`, `docs/bugs.md`, `docs/test-results-*.md`, benchmark reports) stay as archive.

If the knowledge base disagrees with code and tests, the source of truth is code and tests; fix the base in the same change.

## Key rules

- MCP arguments and results are in **millimeters**, angles in **degrees**, coordinates (`bbox_mm`, `transform_component.position`) are **world coordinates**; SketchUp's internal Ruby API uses inches.
- Typed MCP tools first; `eval_ruby` only when typed tools cannot express the operation (it runs in inches and creates no undo operation).
- Every mutating call is one undo step via `Helpers::Operation.run`; verify `bbox_mm`/the result after mutation.
- Never log or print the token; never save the user's model without explicit consent; keep working `.skp`/PNG files in an ASCII directory.
- MCP prompt `sketchup_modeling_strategy` is generated from `docs/knowledge-base.md`; after editing the base run `python scripts/knowledge_sync.py --write`.
- Checks: `python scripts/knowledge_sync.py --check`, `pytest tests/ -q`, `python scripts/preflight.py`; Ruby tests: `ruby test/run_all.rb` (use an ASCII copy if Cyrillic paths cause issues). Full live checklist for all 98 tools: [`docs/m7-full-checklist.md`](docs/m7-full-checklist.md).
