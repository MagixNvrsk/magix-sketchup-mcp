"""Tests for the M1 tools: wire arguments, defaults and schema bounds."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_list_entities_sends_defaults(dispatch_conn):
    await mcp.call_tool("list_entities", {})
    dispatch_conn.send_command.assert_called_once_with(
        "list_entities",
        {"limit": 100, "offset": 0, "response_format": "detailed"},
    )


async def test_list_entities_passes_container_and_types(dispatch_conn):
    await mcp.call_tool("list_entities", {
        "entity_id": 7, "types": ["face", "edge"], "limit": 10})
    dispatch_conn.send_command.assert_called_once_with(
        "list_entities",
        {"entity_id": "7", "types": ["face", "edge"], "limit": 10, "offset": 0,
         "response_format": "detailed"},
    )


async def test_set_selection_ids_stringified(dispatch_conn):
    await mcp.call_tool("set_selection", {"ids": [3, "4"], "mode": "add"})
    dispatch_conn.send_command.assert_called_once_with(
        "set_selection", {"mode": "add", "ids": ["3", "4"]})


async def test_set_selection_clear(dispatch_conn):
    await mcp.call_tool("set_selection", {})
    dispatch_conn.send_command.assert_called_once_with("set_selection", {"mode": "replace"})


async def test_open_and_close_context(dispatch_conn):
    await mcp.call_tool("open_context", {"id": 12})
    dispatch_conn.send_command.assert_called_with("open_context", {"id": "12"})
    await mcp.call_tool("close_context", {})
    dispatch_conn.send_command.assert_called_with("close_context", {})


async def test_transform_entities_sends_move(dispatch_conn):
    await mcp.call_tool("transform_entities", {"ids": [5], "move": [10.0, 0.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "transform_entities", {"ids": ["5"], "move": [10.0, 0.0, 0.0]})


async def test_transform_entities_empty_ids_rejected(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("transform_entities", {"ids": [], "move": [1.0, 0.0, 0.0]})
    dispatch_conn.send_command.assert_not_called()


async def test_transform_entities_zero_scale_rejected(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("transform_entities", {"ids": [5], "scale": [0.0, 1.0, 1.0]})
    dispatch_conn.send_command.assert_not_called()


async def test_copy_entities_linear_defaults(dispatch_conn):
    await mcp.call_tool("copy_entities", {"ids": [9], "offset": [100.0, 0.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "copy_entities", {"ids": ["9"], "count": 1, "axis": "z",
                          "offset": [100.0, 0.0, 0.0]})


async def test_copy_entities_circular(dispatch_conn):
    await mcp.call_tool("copy_entities", {
        "ids": [9], "count": 4, "angle_deg": 90.0, "axis": "y", "pivot": [0.0, 0.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "copy_entities", {"ids": ["9"], "count": 4, "axis": "y", "angle_deg": 90.0,
                          "pivot": [0.0, 0.0, 0.0]})


async def test_copy_entities_count_out_of_range(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("copy_entities", {"ids": [9], "count": 101})
    dispatch_conn.send_command.assert_not_called()


async def test_rename_entity_args(dispatch_conn):
    await mcp.call_tool("rename_entity", {"id": 1, "name": "x", "description": "d"})
    dispatch_conn.send_command.assert_called_once_with(
        "rename_entity", {"id": "1", "name": "x", "description": "d"})


async def test_make_unique_and_explode(dispatch_conn):
    await mcp.call_tool("make_unique", {"id": 2})
    dispatch_conn.send_command.assert_called_with("make_unique", {"id": "2"})
    await mcp.call_tool("explode", {"id": 3})
    dispatch_conn.send_command.assert_called_with("explode", {"id": "3"})


async def test_redo_sends_no_args(dispatch_conn):
    await mcp.call_tool("redo", {})
    dispatch_conn.send_command.assert_called_once_with("redo", {})


async def test_batch_passes_calls(dispatch_conn):
    calls = [{"tool": "create_component", "arguments": {"dimensions": [10, 10, 10]}}]
    await mcp.call_tool("batch", {"calls": calls})
    dispatch_conn.send_command.assert_called_once_with("batch", {"calls": calls})


async def test_batch_empty_rejected(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("batch", {"calls": []})
    dispatch_conn.send_command.assert_not_called()
