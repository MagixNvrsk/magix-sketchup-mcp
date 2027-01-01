<!-- kb-meta
{
  "id": "ruby_api",
  "title": "Writing Ruby that works on any SketchUp",
  "triggers": ["ruby", "api", "eval_ruby", "version", "start_operation", "commit_operation", "localization", "guide", "скрипт", "версия", "локализация"],
  "applies_to": ["demo", "normative"],
  "checked": false,
  "rules": {},
  "sources": [
    {"ref": "internal: facts checked against live SketchUp 2027 reflection (ruby_api_lookup / describe_sketchup_type) and docs/knowledge-base.md eval_ruby notes; re-verify on other SketchUp versions with get_version and ruby_api_lookup", "checked": false}
  ]
}
-->
# Writing Ruby that works on any SketchUp

Cross-version rules for code passed to `eval_ruby`. Prefer the typed MCP tools; use `eval_ruby` only when no typed tool fits. These notes are unchecked guidance, not pass/fail thresholds.

## Load this topic when

Writing or debugging Ruby for `eval_ruby`, or handling SketchUp Ruby API differences between versions.

## 1. Check the version first

- Call `get_version` (MCP) before version-sensitive code: it returns the Python and Ruby versions and the compatibility verdict.
- Inside Ruby, `Sketchup.version` gives the SketchUp version string and `RUBY_VERSION` the Ruby version.
- Newer SketchUp releases add methods and constants. Guard optional methods with `respond_to?(:name)` and fall back when they are missing instead of assuming one version everywhere.

## 2. Read constants and enums instead of hardcoding numbers

- Do not hardcode numeric enum values or option keys. Ask the running application: `describe_sketchup_type("Sketchup::Face")` lists the class constants and method signatures, and `ruby_api_lookup("pushpull")` finds which class owns a method.
- Values that must come from the API rather than memory: face orientation constants, rendering option keys (`get_rendering_options`), page/scene flags, dimension alignment values, material properties.
- Check `respond_to?` before calling methods that exist only in newer builds.

## 3. Wrap edits in one undo operation

- `eval_ruby` opens no undo step of its own. Wrap every mutation in `m.start_operation("Name", true)` ... `m.commit_operation`, and call `m.abort_operation` in the rescue path so a failed script does not leave a half-built model.
- Coordinates in the Ruby API are inches (MCP arguments and `bbox_mm` are millimetres): convert with `/ 25.4` or `.mm`.
- Typed MCP tools already give one undo step per call; a script that mutates must match that contract.

## 4. Treat names as data, not constants

- UI strings and file content can be localized: the default tag may be called "Untagged", "Без названия" or another translated name, and material, scene and style names come from the user's file.
- Never find objects by comparing display names to English literals; use entity IDs, tag/material objects (`model.layers`, `model.materials`) or attributes.
- Built-in default values can be localized too; compare against the API object, not the printed name.

## 5. Return data explicitly

- `eval_ruby` returns the `to_s` of the last evaluated expression and does not capture `puts`. End with `.to_json` (with `require "json"`) and build plain Hash/Array data for structured results.
- Errors carry the Ruby class, message and the first backtrace frames; read them before retrying.
- When `SKETCHUP_MCP_SAFE_MODE=1` the plugin statically refuses eval/system/backticks/require/file writes/sockets/exit/ObjectSpace; write plain SketchUp API code.
