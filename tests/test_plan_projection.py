"""Tests for the export_plan_projection MCP tool (wrapper and contract).

The handler semantics (visibility, tag folders, transforms, filters, PNG
recovery, JSON round-trip) live in test/test_plan_projection.rb; these tests
pin the Python side: typed schema, sent wire arguments, read-only
classification, strict validation and the retry-safe set.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp import connection
from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_default_call_sends_documented_defaults(dispatch_conn):
    await mcp.call_tool("export_plan_projection", {})
    dispatch_conn.send_command.assert_called_once_with(
        "export_plan_projection",
        {"format": "json", "detail": "geometry", "include_hidden": False,
         "width": 1600, "height": 1200},
    )


async def test_explicit_call_forwards_every_parameter(dispatch_conn):
    await mcp.call_tool("export_plan_projection", {
        "format": "both",
        "detail": "containers",
        "z_range_mm": [0.0, 3000.0],
        "tag_filter": ["Walls", "Storeys"],
        "include_hidden": True,
        "max_entities": 500,
        "width": 800,
        "height": 600,
    })
    dispatch_conn.send_command.assert_called_with(
        "export_plan_projection",
        {"format": "both", "detail": "containers", "z_range_mm": [0.0, 3000.0],
         "tag_filter": ["Walls", "Storeys"], "include_hidden": True,
         "max_entities": 500, "width": 800, "height": 600},
    )


async def test_schema_is_typed_and_described():
    tools = {t.name: t for t in await mcp.list_tools()}
    tool = tools["export_plan_projection"]
    props = tool.inputSchema["properties"]
    assert set(props) == {
        "format", "detail", "z_range_mm", "tag_filter", "include_hidden",
        "max_entities", "width", "height",
    }
    for name, schema in props.items():
        assert schema.get("description"), f"{name} has no description"
    assert props["format"]["enum"] == ["json", "png", "both"]
    assert props["format"]["default"] == "json"
    assert props["detail"]["enum"] == ["containers", "geometry"]
    assert props["detail"]["default"] == "geometry"
    assert props["include_hidden"]["default"] is False
    assert props["width"]["default"] == 1600
    assert props["height"]["default"] == 1200
    assert props["width"]["maximum"] == 16384
    assert props["width"]["minimum"] == 16
    assert props["height"]["maximum"] == 16384
    assert props["height"]["minimum"] == 16
    assert props["max_entities"]["anyOf"][0]["maximum"] == 1_000_000
    assert props["max_entities"]["anyOf"][0]["minimum"] == 1
    assert props["z_range_mm"]["anyOf"][0]["minItems"] == 2
    assert props["z_range_mm"]["anyOf"][0]["maxItems"] == 2
    assert props["tag_filter"]["anyOf"][0]["minItems"] == 1
    desc = " ".join(tool.description.split())
    assert "hidden-line removal" in desc
    assert "not a section cut" in desc
    assert "sketchup-plan-projection/1" in desc


def test_tool_is_read_only_and_retry_safe():
    assert "export_plan_projection" in connection._RETRY_SAFE_TOOLS
    from sketchup_mcp.annotations import TOOL_ANNOTATIONS

    hints = TOOL_ANNOTATIONS["export_plan_projection"]
    assert hints.readOnlyHint is True
    assert hints.destructiveHint is False
    assert hints.openWorldHint is False


async def test_invalid_arguments_are_refused_before_any_wire_call(dispatch_conn):
    bad_calls = [
        {"format": "svg"},
        {"detail": "faces"},
        {"z_range_mm": [1.0]},
        {"z_range_mm": [1.0, 2.0, 3.0]},
        {"tag_filter": []},
        {"width": 15},
        {"height": 16385},
        {"max_entities": 0},
        {"unknown_option": True},
    ]
    for args in bad_calls:
        with pytest.raises(Exception):
            await mcp.call_tool("export_plan_projection", args)
    dispatch_conn.send_command.assert_not_called()


async def test_read_export_file_docstring_mentions_json():
    tools = {t.name: t for t in await mcp.list_tools()}
    assert "json" in tools["read_export_file"].description
