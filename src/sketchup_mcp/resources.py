"""SketchUp-backed MCP resources (R9 of the blender-MCP adoption roadmap).

sketchup://model          — get_model_info payload of the active model
sketchup://object/{id}    — get_component_info payload of one group/component
sketchup://material/{name} — one material row from list_materials (exact name)

The lazy guide resource sketchup://guide/{topic} lives in guides.py.
Mention search and an MCP App viewport depend on client support and are not
provided here.
"""
from __future__ import annotations

import json
from urllib.parse import unquote

from sketchup_mcp.app import mcp


async def _fetch(tool: str, args: dict) -> str:
    """Run a read-only SketchUp tool and return its text payload."""
    from sketchup_mcp.tools import _extract_text, _raw_call  # noqa: PLC0415

    result = await _raw_call(None, tool, **args)  # type: ignore[arg-type]
    return _extract_text(result)


@mcp.resource(
    "sketchup://model",
    name="sketchup_model",
    description="Current SketchUp model summary (get_model_info payload).",
    mime_type="application/json",
)
async def sketchup_model() -> str:
    return await _fetch("get_model_info", {})


@mcp.resource(
    "sketchup://object/{entity_id}",
    name="sketchup_object",
    description="One group or component by entity id (get_component_info payload).",
    mime_type="application/json",
)
async def sketchup_object(entity_id: str) -> str:
    raw = unquote(entity_id).strip()
    if not raw.isdigit():
        raise ValueError(f"object id must be a non-negative integer, got {entity_id!r}")
    return await _fetch("get_component_info", {"id": raw})


@mcp.resource(
    "sketchup://material/{name}",
    name="sketchup_material",
    description="One material by exact name (a list_materials row).",
    mime_type="application/json",
)
async def sketchup_material(name: str) -> str:
    wanted = unquote(name).strip()
    if not wanted:
        raise ValueError("material name must not be empty")
    data = json.loads(await _fetch("list_materials", {}))
    rows = data.get("materials", []) if isinstance(data, dict) else data
    names: list[str] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        row_name = str(row.get("name", ""))
        names.append(row_name)
        if row_name == wanted:
            return json.dumps(row, ensure_ascii=False)
    hints = [n for n in names if wanted.lower() in n.lower()][:5] or names[:10]
    available = ", ".join(hints) if hints else "(no materials)"
    raise ValueError(f"unknown material {wanted!r}; available: {available}")
