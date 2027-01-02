<!-- kb-meta
{
  "id": "look",
  "title": "look tool response format and screenshot workflow",
  "triggers": ["look", "screenshot", "png_base64", "scene_views", "viewport", "скриншот", "ракурс", "внешний вид"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {},
  "sources": [
    {"ref": "internal: handlers/look.rb and scripts/dev_call.py --out; verified in test/test_look.rb and tests/test_look.py", "checked": true}
  ]
}
-->
# look tool response format and screenshot workflow

## Load this topic when

You ask for a viewport screenshot or a set of views and need to save/read the
returned images, or you plan visual acceptance of a scene.

## Response format

`look` returns JSON with `views[]`; each view carries `png_base64` (base64 PNG)
alongside its camera/name metadata. The image is not written to disk by the
tool. In `dev_call.py`, pass `--out FILE` to decode a single-view PNG; for
multiple views parse the JSON and decode each `views[i].png_base64` yourself
(with `look` / `get_viewport_screenshot` the same convention applies).

## Process rules (R10)

- Finish all geometry/material edits and save the model first; then take
  **one** screenshot pass (`look(mode="scene_views")` gives iso/front/right/plan)
  instead of repeated captures after each small edit.
- Use `look` or `get_viewport_screenshot`/`View.write_image`; do not use desktop
  screenshots.
- `look` is read-only for the model: it restores camera and render mode.
