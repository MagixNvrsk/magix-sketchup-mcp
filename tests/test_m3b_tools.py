"""Tests for the M3b tools: wire arguments and defaults."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_set_texture_sends_id_and_path(dispatch_conn):
    await mcp.call_tool("set_texture", {"id": 42, "texture": "C:/tex/oak.png"})
    dispatch_conn.send_command.assert_called_once_with(
        "set_texture", {"id": "42", "texture": "C:/tex/oak.png"})


async def test_set_texture_passes_optional_fields(dispatch_conn):
    await mcp.call_tool("set_texture", {
        "id": "42", "texture": "C:/tex/oak.png", "material": "oak",
        "width_mm": 600.0, "height_mm": 300.0})
    dispatch_conn.send_command.assert_called_once_with(
        "set_texture", {"id": "42", "texture": "C:/tex/oak.png",
                        "material": "oak", "width_mm": 600.0, "height_mm": 300.0})


async def test_set_texture_rejects_non_positive_size(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("set_texture", {"id": 1, "texture": "x.png", "width_mm": 0})
    dispatch_conn.send_command.assert_not_called()


async def test_position_texture_defaults(dispatch_conn):
    await mcp.call_tool("position_texture", {"id": 7})
    dispatch_conn.send_command.assert_called_once_with(
        "position_texture", {"id": "7", "rotation_deg": 0.0, "front": True})


async def test_position_texture_optional_fields(dispatch_conn):
    await mcp.call_tool("position_texture", {
        "id": "7", "material": "oak", "origin": [1.0, 2.0, 3.0],
        "rotation_deg": 45.0, "front": False})
    dispatch_conn.send_command.assert_called_once_with(
        "position_texture", {"id": "7", "rotation_deg": 45.0, "front": False,
                             "material": "oak", "origin": [1.0, 2.0, 3.0]})


async def test_get_face_texture_stringifies_id(dispatch_conn):
    await mcp.call_tool("get_face_texture", {"id": 9})
    dispatch_conn.send_command.assert_called_once_with("get_face_texture", {"id": "9"})


async def test_get_rendering_options_all_and_keys(dispatch_conn):
    await mcp.call_tool("get_rendering_options", {})
    dispatch_conn.send_command.assert_called_with("get_rendering_options", {})
    await mcp.call_tool("get_rendering_options", {"keys": ["RenderMode", "Texture"]})
    dispatch_conn.send_command.assert_called_with(
        "get_rendering_options", {"keys": ["RenderMode", "Texture"]})


async def test_set_rendering_options_sends_object(dispatch_conn):
    await mcp.call_tool("set_rendering_options", {"options": {"RenderMode": 3}})
    dispatch_conn.send_command.assert_called_once_with(
        "set_rendering_options", {"options": {"RenderMode": 3}})


async def test_list_styles_sends_no_args(dispatch_conn):
    await mcp.call_tool("list_styles", {})
    dispatch_conn.send_command.assert_called_once_with("list_styles", {})


async def test_set_style_name_or_index(dispatch_conn):
    await mcp.call_tool("set_style", {"name": "Architectural"})
    dispatch_conn.send_command.assert_called_with("set_style", {"name": "Architectural"})
    await mcp.call_tool("set_style", {"index": 1})
    dispatch_conn.send_command.assert_called_with("set_style", {"index": 1})
