"""Tests for the look MCP tool wrapper (multi-view visual check).

Validation goes through FastMCP's full dispatch path (mcp.call_tool) so
Pydantic actually runs; the wrapper success/decode tests mock the connection
like test_screenshot.py does.
"""
import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mcp.server.fastmcp import Image
from mcp.types import CallToolResult, ImageContent, TextContent

from sketchup_mcp.app import mcp
from sketchup_mcp.errors import SketchUpError

_TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9Q"
    "DwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
_TINY_PNG_BYTES = base64.b64decode(_TINY_PNG_B64)


def _view(name="front", w=768, h=432):
    return {"view": name, "width": w, "height": h, "bytes": len(_TINY_PNG_BYTES),
            "png_base64": _TINY_PNG_B64}


def _ruby_result(views=None, mode="viewport", shading="default", bounds=None):
    payload = {
        "mode": mode,
        "shading_used": shading,
        "bounds_mm": bounds,
        "views": views if views is not None else [_view("viewport")],
    }
    return {
        "content": [{"type": "text", "text": json.dumps(payload)}],
        "isError": False,
    }


def _mock_connection(result):
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value=result)
    return patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn))


def _error_text(result) -> str:
    assert isinstance(result, CallToolResult), f"expected an error result, got {result!r}"
    assert result.isError is True
    return result.content[0].text


async def test_look_defaults_forwarded():
    captured: dict = {}

    async def fake_send(name, args):
        captured["name"] = name
        captured["args"] = args
        return _ruby_result()

    conn = MagicMock()
    conn.send_command = AsyncMock(side_effect=fake_send)
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        from sketchup_mcp.tools import look

        await look(ctx=None)  # type: ignore[arg-type]

    assert captured["name"] == "look"
    assert captured["args"] == {"mode": "viewport", "shading": "default", "max_size": 768}


async def test_look_optional_args_forwarded():
    captured: dict = {}

    async def fake_send(name, args):
        captured["args"] = args
        return _ruby_result(views=[_view("front"), _view("dir[1.0, 0.0, 0.0]")],
                            mode="angles", shading="shaded")

    conn = MagicMock()
    conn.send_command = AsyncMock(side_effect=fake_send)
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        from sketchup_mcp.tools import look

        await look(ctx=None, mode="angles", views=["front", [1, 0, 0]],
                   target_ids=[5, 6], distance=1000.0, shading="shaded", max_size=1024)

    assert captured["args"] == {
        "mode": "angles",
        "shading": "shaded",
        "max_size": 1024,
        "views": ["front", [1, 0, 0]],
        "target_ids": [5, 6],
        "distance": 1000.0,
    }


async def test_look_scene_views_forwarded():
    captured: dict = {}

    async def fake_send(name, args):
        captured["args"] = args
        views = [_view("iso"), _view("front"), _view("right"), _view("plan")]
        return _ruby_result(views=views, mode="scene_views")

    conn = MagicMock()
    conn.send_command = AsyncMock(side_effect=fake_send)
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        from sketchup_mcp.tools import look

        blocks = await look(ctx=None, mode="scene_views", target_ids=[7], distance=5000.0)

    assert captured["args"] == {
        "mode": "scene_views",
        "shading": "default",
        "max_size": 768,
        "target_ids": [7],
        "distance": 5000.0,
    }
    images = [b for b in blocks if isinstance(b, Image)]
    assert len(images) == 4


async def test_look_returns_images_and_meta():
    res = _ruby_result(views=[_view("front", 768, 432), _view("right", 768, 432)],
                       mode="angles", shading="shaded",
                       bounds={"min": [0.0, 0.0, 0.0], "max": [1000.0, 800.0, 500.0]})
    with _mock_connection(res):
        from sketchup_mcp.tools import look

        blocks = await look(ctx=None, mode="angles")

    images = [b for b in blocks if isinstance(b, Image)]
    texts = [b for b in blocks if isinstance(b, str)]
    assert len(images) == 2
    assert all(img.data == _TINY_PNG_BYTES for img in images)
    assert images[0].to_image_content().mimeType == "image/png"
    meta = json.loads(texts[-1])
    assert meta == {
        "mode": "angles",
        "shading_used": "shaded",
        "views": [{"view": "front", "width": 768, "height": 432},
                  {"view": "right", "width": 768, "height": 432}],
        "bounds_mm": {"min": [0.0, 0.0, 0.0], "max": [1000.0, 800.0, 500.0]},
    }


async def test_look_via_mcp_dispatch():
    res = _ruby_result(views=[_view("front"), _view("top")], mode="angles")
    with _mock_connection(res):
        import sketchup_mcp.tools  # noqa: F401
        result = await mcp.call_tool("look", {"mode": "angles"})

    contents = list(result)
    images = [c for c in contents if isinstance(c, ImageContent)]
    texts = [c for c in contents if isinstance(c, TextContent)]
    assert len(images) == 2
    assert all(c.mimeType == "image/png" for c in images)
    assert texts, "expected a metadata text block"
    meta = json.loads(texts[0].text)
    assert [v["view"] for v in meta["views"]] == ["front", "top"]


@pytest.mark.parametrize("payload,bad_name", [
    ({"mode": "diagonal"}, "mode"),
    ({"shading": "cartoon"}, "shading"),
    ({"max_size": 199}, "max_size"),
    ({"max_size": 2001}, "max_size"),
])
async def test_look_invalid_params_rejected(payload, bad_name):
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value=_ruby_result())
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        import sketchup_mcp.tools  # noqa: F401
        with pytest.raises(Exception) as exc_info:
            await mcp.call_tool("look", payload)
        assert bad_name in str(exc_info.value)


async def test_look_schema_bounds():
    import sketchup_mcp.tools  # noqa: F401
    tool = next(t for t in await mcp.list_tools() if t.name == "look")
    props = tool.inputSchema["properties"]
    assert props["max_size"]["maximum"] == 2000
    assert props["max_size"]["minimum"] == 200
    assert props["max_size"]["default"] == 768
    assert set(props) == {"mode", "views", "target_ids", "distance", "shading", "max_size"}


async def test_look_non_json_payload_is_an_error_result():
    bad = {"content": [{"type": "text", "text": "not json"}], "isError": False}
    with _mock_connection(bad):
        from sketchup_mcp.tools import look
        text = _error_text(await look(ctx=None))  # type: ignore[arg-type]
    assert text.startswith("[-32603] look response not JSON")


async def test_look_missing_views_is_an_error_result():
    bad = {"content": [{"type": "text", "text": json.dumps({"mode": "angles"})}],
           "isError": False}
    with _mock_connection(bad):
        from sketchup_mcp.tools import look
        text = _error_text(await look(ctx=None))  # type: ignore[arg-type]
    assert text.startswith("[-32603] look response missing views")


async def test_look_bad_base64_is_an_error_result():
    bad_view = _view("front")
    bad_view["png_base64"] = "not-base64!@#$"
    with _mock_connection(_ruby_result(views=[bad_view])):
        from sketchup_mcp.tools import look
        text = _error_text(await look(ctx=None))  # type: ignore[arg-type]
    assert text.startswith("[-32603] look views[0] png_base64 decode failed")


async def test_look_reports_a_ruby_error():
    err = SketchUpError(-32000, "look write_image failed for view 'front'",
                        {"tool": "look"})
    conn = MagicMock()
    conn.send_command = AsyncMock(side_effect=err)
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        from sketchup_mcp.tools import look
        text = _error_text(await look(ctx=None))  # type: ignore[arg-type]
    assert text.startswith("[-32000] look write_image failed for view 'front'")


async def test_look_connection_error_is_an_error_result():
    with patch("sketchup_mcp.tools.get_connection",
               AsyncMock(side_effect=ConnectionError("refused"))):
        from sketchup_mcp.tools import look
        text = _error_text(await look(ctx=None))  # type: ignore[arg-type]
    assert text == "SketchUp not running or extension not started: refused"
