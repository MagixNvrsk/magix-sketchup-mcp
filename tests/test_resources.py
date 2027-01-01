"""Tests for R9 SketchUp-backed MCP resources: model, object and material."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


def _conn(result_text):
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={
        "content": [{"type": "text", "text": result_text}], "isError": False})
    return patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn))


async def test_model_resource_serves_get_model_info():
    payload = json.dumps({"path": "x.skp", "title": "Model", "units": "mm"})
    with _conn(payload):
        contents = list(await mcp.read_resource("sketchup://model"))
    assert len(contents) == 1
    assert contents[0].mime_type == "application/json"
    assert json.loads(contents[0].content) == {"path": "x.skp", "title": "Model", "units": "mm"}


async def test_object_resource_serves_get_component_info():
    payload = json.dumps({"id": 42, "name": "Roof", "type": "group"})
    captured: dict = {}
    conn = MagicMock()

    async def fake(name, args):
        captured["name"], captured["args"] = name, args
        return {"content": [{"type": "text", "text": payload}], "isError": False}

    conn.send_command = AsyncMock(side_effect=fake)
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        contents = list(await mcp.read_resource("sketchup://object/42"))
    assert captured == {"name": "get_component_info", "args": {"id": "42"}}
    assert json.loads(contents[0].content)["id"] == 42


async def test_object_resource_rejects_non_numeric_id():
    with pytest.raises(ValueError, match="non-negative integer"):
        await mcp.read_resource("sketchup://object/abc")


async def test_material_resource_returns_exact_row():
    payload = json.dumps({"materials": [
        {"name": "Oak", "color": "#996633"},
        {"name": "Oak Dark", "color": "#553311"},
    ]})
    with _conn(payload):
        contents = list(await mcp.read_resource("sketchup://material/Oak"))
    assert json.loads(contents[0].content) == {"name": "Oak", "color": "#996633"}


async def test_material_resource_unknown_lists_hints():
    payload = json.dumps({"materials": [{"name": "Oak"}, {"name": "Oak Dark"}]})
    with _conn(payload):
        with pytest.raises(ValueError, match="unknown material"):
            await mcp.read_resource("sketchup://material/Spruce")


async def test_resource_templates_and_static_resources_are_registered():
    templates = {t.uriTemplate for t in await mcp.list_resource_templates()}
    assert {"sketchup://guide/{topic}", "sketchup://object/{entity_id}",
            "sketchup://material/{name}"} <= templates
    resources = {str(r.uri) for r in await mcp.list_resources()}
    assert "sketchup://model" in resources
