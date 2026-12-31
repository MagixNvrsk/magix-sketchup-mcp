"""Tests for the M6 tools: tags, attributes, annotations, model, visibility."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_layer_tools(dispatch_conn):
    await mcp.call_tool("rename_layer", {"name": "Old", "new_name": "New"})
    dispatch_conn.send_command.assert_called_with("rename_layer", {"name": "Old", "new_name": "New"})
    await mcp.call_tool("delete_layer", {"name": "Old"})
    dispatch_conn.send_command.assert_called_with("delete_layer", {"name": "Old"})
    await mcp.call_tool("set_layer_color", {"name": "L", "color": "#ff0000"})
    dispatch_conn.send_command.assert_called_with("set_layer_color", {"name": "L", "color": "#ff0000"})
    await mcp.call_tool("set_layer_visible", {"name": "L", "visible": False})
    dispatch_conn.send_command.assert_called_with("set_layer_visible", {"name": "L", "visible": False})
    await mcp.call_tool("set_entity_layer", {"id": 7, "layer": "L"})
    dispatch_conn.send_command.assert_called_with("set_entity_layer", {"id": "7", "layer": "L"})


async def test_attribute_tools(dispatch_conn):
    await mcp.call_tool("get_attribute", {"dictionary": "d", "key": "k"})
    dispatch_conn.send_command.assert_called_with("get_attribute", {"dictionary": "d", "key": "k"})
    await mcp.call_tool("get_attribute", {"entity_id": 5, "dictionary": "d", "key": "k"})
    dispatch_conn.send_command.assert_called_with(
        "get_attribute", {"dictionary": "d", "key": "k", "entity_id": "5"})
    await mcp.call_tool("set_attribute", {"entity_id": "5", "dictionary": "d", "key": "k", "value": 3})
    dispatch_conn.send_command.assert_called_with(
        "set_attribute", {"dictionary": "d", "key": "k", "value": 3, "entity_id": "5"})
    await mcp.call_tool("list_attributes", {"dictionary": "d"})
    dispatch_conn.send_command.assert_called_with("list_attributes", {"dictionary": "d"})
    await mcp.call_tool("delete_attribute", {"dictionary": "d", "key": "k"})
    dispatch_conn.send_command.assert_called_with("delete_attribute", {"dictionary": "d", "key": "k"})


async def test_annotation_tools(dispatch_conn):
    await mcp.call_tool("add_text", {"text": "Hi", "position": [0, 0, 100]})
    dispatch_conn.send_command.assert_called_with(
        "add_text", {"text": "Hi", "position": [0, 0, 100]})
    await mcp.call_tool("add_3d_text", {"text": "Hi", "height_mm": 100})
    dispatch_conn.send_command.assert_called_with(
        "add_3d_text", {"text": "Hi", "height_mm": 100, "depth_mm": 0.0,
                        "alignment": "center", "font": "Arial", "bold": False, "italic": False})
    await mcp.call_tool("add_dimension_linear", {
        "p1": [0, 0, 0], "p2": [1000, 0, 0], "offset": [0, 0, 100]})
    dispatch_conn.send_command.assert_called_with(
        "add_dimension_linear", {"p1": [0, 0, 0], "p2": [1000, 0, 0], "offset": [0, 0, 100]})
    await mcp.call_tool("add_dimension_radial", {
        "arc_id": 9, "leader_break_point": [100, 100, 0]})
    dispatch_conn.send_command.assert_called_with(
        "add_dimension_radial", {"arc_id": "9", "leader_break_point": [100, 100, 0]})


async def test_model_settings_and_stats(dispatch_conn):
    await mcp.call_tool("model_settings", {})
    dispatch_conn.send_command.assert_called_with("model_settings", {})
    await mcp.call_tool("model_settings", {
        "units": "mm", "precision": 2, "north_angle": 15.0,
        "axes": {"origin": [0, 0, 0], "x_axis": [1, 0, 0],
                 "y_axis": [0, 1, 0], "z_axis": [0, 0, 1]}})
    dispatch_conn.send_command.assert_called_with(
        "model_settings", {"units": "mm", "precision": 2, "north_angle": 15.0,
                           "axes": {"origin": [0, 0, 0], "x_axis": [1, 0, 0],
                                    "y_axis": [0, 1, 0], "z_axis": [0, 0, 1]}})
    await mcp.call_tool("get_statistics", {})
    dispatch_conn.send_command.assert_called_with("get_statistics", {})
    await mcp.call_tool("purge_model", {})
    dispatch_conn.send_command.assert_called_with("purge_model", {})


async def test_visibility_tools(dispatch_conn):
    await mcp.call_tool("set_visibility", {"ids": [1, "2"], "hidden": True})
    dispatch_conn.send_command.assert_called_with(
        "set_visibility", {"ids": ["1", "2"], "hidden": True})
    await mcp.call_tool("isolate", {"ids": [1]})
    dispatch_conn.send_command.assert_called_with("isolate", {"ids": ["1"]})
    await mcp.call_tool("isolate", {})
    dispatch_conn.send_command.assert_called_with("isolate", {})
    await mcp.call_tool("show_all", {})
    dispatch_conn.send_command.assert_called_with("show_all", {})


async def test_layer_folder_tools(dispatch_conn):
    await mcp.call_tool("list_layer_folders", {})
    dispatch_conn.send_command.assert_called_with("list_layer_folders", {})
    await mcp.call_tool("create_layer_folder", {"name": "Roof", "parent": "Building"})
    dispatch_conn.send_command.assert_called_with(
        "create_layer_folder", {"name": "Roof", "parent": "Building"})
    await mcp.call_tool("set_layer_folder", {"name": "Walls", "folder": "Roof"})
    dispatch_conn.send_command.assert_called_with(
        "set_layer_folder", {"name": "Walls", "folder": "Roof"})
    await mcp.call_tool("set_layer_folder", {"name": "Walls"})
    dispatch_conn.send_command.assert_called_with(
        "set_layer_folder", {"name": "Walls"})


async def test_hatch_pattern_tools(dispatch_conn):
    await mcp.call_tool("list_hatch_patterns", {})
    dispatch_conn.send_command.assert_called_with("list_hatch_patterns", {})
    await mcp.call_tool("add_hatch_pattern", {"name": "Brick", "path": "C:/p/brick.skh"})
    dispatch_conn.send_command.assert_called_with(
        "add_hatch_pattern", {"name": "Brick", "path": "C:/p/brick.skh"})
    await mcp.call_tool("set_hatch_pattern", {"material": "Wall", "pattern": "Brick"})
    dispatch_conn.send_command.assert_called_with(
        "set_hatch_pattern", {"material": "Wall", "pattern": "Brick"})
    await mcp.call_tool("set_hatch_pattern", {"material": "Wall"})
    dispatch_conn.send_command.assert_called_with(
        "set_hatch_pattern", {"material": "Wall"})
    await mcp.call_tool("get_hatch_pattern", {"material": "Wall"})
    dispatch_conn.send_command.assert_called_with(
        "get_hatch_pattern", {"material": "Wall"})
