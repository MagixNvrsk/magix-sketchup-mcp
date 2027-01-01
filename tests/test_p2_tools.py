"""Tests for R7/R8 MCP tool wrappers (ruby_api_lookup, describe_sketchup_type,
pick_entity, state_snapshot)."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mcp.types import CallToolResult

from sketchup_mcp.app import mcp
from sketchup_mcp.errors import SketchUpError


def _ruby_result(payload=None):
    return {"content": [{"type": "text", "text": json.dumps(payload or {"ok": True})}],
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


async def test_ruby_api_lookup_forwards_args():
    captured: dict = {}

    async def fake(name, args):
        captured["name"], captured["args"] = name, args
        return _ruby_result({"query": "pushpull", "results": [], "suggestions": []})

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import ruby_api_lookup
        text = await ruby_api_lookup(ctx=None, query="pushpull")  # type: ignore[arg-type]
    assert captured == {"name": "ruby_api_lookup", "args": {"query": "pushpull", "limit": 20}}
    assert json.loads(text)["query"] == "pushpull"


async def test_ruby_api_lookup_limit_forwarded():
    captured: dict = {}

    async def fake(name, args):
        captured["args"] = args
        return _ruby_result()

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import ruby_api_lookup
        await ruby_api_lookup(ctx=None, query="shadow", limit=5)  # type: ignore[arg-type]
    assert captured["args"] == {"query": "shadow", "limit": 5}


async def test_describe_sketchup_type_forwards_type():
    captured: dict = {}

    async def fake(name, args):
        captured["name"], captured["args"] = name, args
        return _ruby_result({"type": "Sketchup::Face", "found": True})

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import describe_sketchup_type
        text = await describe_sketchup_type(ctx=None, type="Sketchup::Face")  # type: ignore[arg-type]
    assert captured == {"name": "describe_sketchup_type", "args": {"type": "Sketchup::Face"}}
    assert json.loads(text)["found"] is True


async def test_pick_entity_forwards_coords():
    captured: dict = {}

    async def fake(name, args):
        captured["name"], captured["args"] = name, args
        return _ruby_result({"picked": False, "entity": None, "path": []})

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import pick_entity
        await pick_entity(ctx=None, x=10.5, y=20)  # type: ignore[arg-type]
    assert captured == {"name": "pick_entity", "args": {"x": 10.5, "y": 20.0}}


async def test_pick_entity_reports_ruby_error():
    err = SketchUpError(-32602, "field x/y must be inside the viewport", {"tool": "pick_entity"})
    with _mock_connection(side_effect=err):
        from sketchup_mcp.tools import pick_entity
        text = _error_text(await pick_entity(ctx=None, x=900.0, y=10.0))  # type: ignore[arg-type]
    assert text.startswith("[-32602] field x/y must be inside the viewport")


async def test_state_snapshot_compare_default_and_false():
    captured: list = []

    async def fake(name, args):
        captured.append((name, args))
        return _ruby_result({"snapshot": {}, "compared_to_previous": False, "changes": None})

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import state_snapshot
        await state_snapshot(ctx=None)  # type: ignore[arg-type]
        await state_snapshot(ctx=None, compare=False)  # type: ignore[arg-type]
    assert captured == [("state_snapshot", {"compare": True}),
                        ("state_snapshot", {"compare": False})]


async def test_activity_log_forwards_params_and_defaults():
    captured: list = []

    async def fake(name, args):
        captured.append((name, args))
        return _ruby_result({"tracked": True, "events": []})

    with _mock_connection(side_effect=fake):
        from sketchup_mcp.tools import activity_log
        await activity_log(ctx=None)  # type: ignore[arg-type]
        await activity_log(ctx=None, origin="user", since_seq=4, limit=10)  # type: ignore[arg-type]
    assert captured == [
        ("activity_log", {"origin": "all", "since_seq": 0, "limit": 50}),
        ("activity_log", {"origin": "user", "since_seq": 4, "limit": 10}),
    ]


@pytest.mark.parametrize("tool,payload,bad", [
    ("ruby_api_lookup", {"query": ""}, "query"),
    ("ruby_api_lookup", {"query": "x", "limit": 0}, "limit"),
    ("ruby_api_lookup", {"query": "x", "limit": 101}, "limit"),
    ("describe_sketchup_type", {"type": ""}, "type"),
    ("pick_entity", {"x": "a", "y": 1}, "x"),
    ("state_snapshot", {"compare": "maybe"}, "compare"),
    ("activity_log", {"origin": "bogus"}, "origin"),
    ("activity_log", {"since_seq": -1}, "since_seq"),
    ("activity_log", {"limit": 0}, "limit"),
    ("activity_log", {"limit": 201}, "limit"),
])
async def test_p2_invalid_params_rejected(tool, payload, bad):
    with _mock_connection():
        import sketchup_mcp.tools  # noqa: F401
        with pytest.raises(Exception) as exc_info:
            await mcp.call_tool(tool, payload)
        assert bad in str(exc_info.value)


async def test_p2_schemas_have_expected_properties():
    import sketchup_mcp.tools  # noqa: F401
    tools = {t.name: t for t in await mcp.list_tools()}
    assert set(tools["ruby_api_lookup"].inputSchema["properties"]) == {"query", "limit"}
    props = tools["ruby_api_lookup"].inputSchema["properties"]
    assert props["limit"]["maximum"] == 100 and props["limit"]["default"] == 20
    assert set(tools["describe_sketchup_type"].inputSchema["properties"]) == {"type"}
    assert set(tools["pick_entity"].inputSchema["properties"]) == {"x", "y"}
    assert set(tools["state_snapshot"].inputSchema["properties"]) == {"compare"}
    assert tools["state_snapshot"].inputSchema["properties"]["compare"]["default"] is True
    props = tools["activity_log"].inputSchema["properties"]
    assert set(props) == {"origin", "since_seq", "limit"}
    assert props["origin"]["default"] == "all"
    assert props["since_seq"]["default"] == 0
    assert props["limit"]["default"] == 50
    assert props["limit"]["maximum"] == 200
