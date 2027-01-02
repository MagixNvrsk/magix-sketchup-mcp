<!-- kb-meta
{
  "id": "versions",
  "title": "SketchUp version compatibility matrix and capabilities",
  "triggers": ["version", "capabilities", "sketchup 2026", "sketchup 2027", "hatching", "tag folders", "версия", "совместимость", "штриховка", "папки тегов"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "min_year_hatching": 2027,
    "min_year_tag_folders": 2027
  },
  "sources": [
    {"ref": "internal: checked stands SketchUp 2026 (machine A) and SketchUp 2027 (machine B); capability gating in core/capabilities.rb and tests test/test_capabilities.rb", "checked": true}
  ]
}
-->
# SketchUp version compatibility matrix and capabilities

## Load this topic when

You work on several computers with different SketchUp versions, a tool
returns a capability error, or you need to know whether hatching/tag folders
are available before calling them.

## Verified stands

- SketchUp 2026 (machine A): core solid modeling, transactions, markers,
  look/geometry tools; no newer features listed below.
- SketchUp 2027 (machine B): all SketchUp 2026 functionality plus hatching
  and tag folders.

`MIN_RUBY` and `MIN_PYTHON` compatibility floors are unchanged by this matrix.

## Feature matrix (checked)

| Feature | Minimum | SketchUp 2026 | SketchUp 2027 | Client action when absent |
|---|---|---|---|---|
| hatching (`list/add/set/get_hatch_pattern`) | 2027 | unavailable | available | use plain color/texture fills; or open on 2027+ |
| tag folders (`list/create/set_layer_folder`) | 2027 | unavailable | available | keep tags flat; or open on 2027+ |

`get_model_info` and `dev_call.py --doctor` report `capabilities` and
`sketchup_year`, so a client can choose a scenario before calling a tool.
Calling a gated tool on an unsupported version returns `-32602` with a message
like `capability 'hatching' requires SketchUp 2027+ (detected: 2026)` and a
`hint` with an alternative. There is no silent downgrade or emulation.

## Unknown versions

For an unrecognised SketchUp version the plugin is conservative and reports
only features already verified on the stands above; it never invents support
for an untested release.

## Multi-computer workflow

If `capabilities` lacks a feature, switch to an alternative workflow on the
current machine or move the task to a computer with the required SketchUp
version. See `docs/clients.md`.
