"""Tests for the summarize_scene MCP tool wrapper (R4)."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mcp.types import CallToolResult

from sketchup_mcp.app import mcp
from sketchup_mcp.errors import SketchUpError

_PAYLOAD = {
    "root": {"id": None, "name": "Model", "type": "model"},
    "fields": ["id", "name", "type", "tag", "hidden", "bbox"],
    "rows": [
        {"id": 1, "name": "Table", "type": "group", "tag": "Layer0",
         "hidden": False, "bbox": {"min": [0.0, 0.0, 0.0], "max": [1000.0, 600.0, 750.0]}},
    ],
    "total": 1,
    "offset": 0,
    "returned": 1,
    "truncated": False,
}


def _ruby_result(payload=None):
    return {"content": [{"type": "text", "text": json.dumps(payload or _PAYLOAD)}],
            "isError": False}


def _mock_connection(result=None, side_effect=None):
    conn = MagicMock()
    if side_effect is not None:
        conn.send_command = AsyncMock(side_effect=side_effect)
    else:
        conn.send_command = AsyncMock(return_value=result or _ruby_result())
    return patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn))


def _error_text(result) -> str:
    assert isinstance(result, CallToolResult), f"expected an error result, got {result!r}"
    assert result.isError is True
    return result.content[0].text


async def test_summarize_scene_defaults_forwarded():
    captured: dict = {}

    async def fake_send(name, args):
        captured["name"] = name
        captured["args"] = args
        return _ruby_result()

    with _mock_connection(side_effect=fake_send):
        from sketchup_mcp.tools import summarize_scene

        text = await summarize_scene(ctx=None)  # type: ignore[arg-type]

    assert captured["name"] == "summarize_scene"
    assert captured["args"] == {"limit": 50, "offset": 0}
    assert json.loads(text) == _PAYLOAD


async def test_summarize_scene_optional_args_forwarded():
    captured: dict = {}

    async def fake_send(name, args):
        captured["args"] = args
        return _ruby_result()

    with _mock_connection(side_effect=fake_send):
        from sketchup_mcp.tools import summarize_scene

        await summarize_scene(ctx=None, fields=["name", "size"], query="Roof",  # type: ignore[arg-type]
                              root=123, limit=10, offset=5)

    assert captured["args"] == {
        "fields": ["name", "size"],
        "query": "Roof",
        "root": "123",
        "limit": 10,
        "offset": 5,
    }


async def test_summarize_scene_reports_a_ruby_error():
    err = SketchUpError(-32602, "field fields contains unknown field 'bogus'",
                        {"tool": "summarize_scene"})
    with _mock_connection(side_effect=err):
        from sketchup_mcp.tools import summarize_scene

        text = _error_text(await summarize_scene(ctx=None, fields=["bogus"]))  # type: ignore[arg-type]
    assert text.startswith("[-32602] field fields contains unknown field 'bogus'")


async def test_summarize_scene_connection_error_is_an_error_result():
    with patch("sketchup_mcp.tools.get_connection",
               AsyncMock(side_effect=ConnectionError("refused"))):
        from sketchup_mcp.tools import summarize_scene

        text = _error_text(await summarize_scene(ctx=None))  # type: ignore[arg-type]
    assert text == "SketchUp not running or extension not started: refused"


async def test_summarize_scene_via_mcp_dispatch():
    with _mock_connection():
        import sketchup_mcp.tools  # noqa: F401
        result = await mcp.call_tool("summarize_scene", {"limit": 5})
    text = result[0].text if isinstance(result, list) else result.content[0].text
    assert json.loads(text)["total"] == 1


@pytest.mark.parametrize("payload,bad_name", [
    ({"limit": 0}, "limit"),
    ({"limit": 501}, "limit"),
    ({"offset": -1}, "offset"),
])
async def test_summarize_scene_invalid_params_rejected(payload, bad_name):
    with _mock_connection():
        import sketchup_mcp.tools  # noqa: F401
        with pytest.raises(Exception) as exc_info:
            await mcp.call_tool("summarize_scene", payload)
        assert bad_name in str(exc_info.value)


async def test_summarize_scene_schema_shape():
    import sketchup_mcp.tools  # noqa: F401
    tool = next(t for t in await mcp.list_tools() if t.name == "summarize_scene")
    props = tool.inputSchema["properties"]
    assert set(props) == {"fields", "query", "filters", "root", "limit", "offset"}
    assert props["limit"]["default"] == 50
    assert props["limit"]["maximum"] == 500
    assert props["offset"]["default"] == 0
