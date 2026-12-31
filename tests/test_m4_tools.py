"""Tests for the M4 tools: camera, scenes, section planes and shadows."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_get_camera_sends_no_args(dispatch_conn):
    await mcp.call_tool("get_camera", {})
    dispatch_conn.send_command.assert_called_once_with("get_camera", {})


async def test_set_camera_passes_only_given_fields(dispatch_conn):
    await mcp.call_tool("set_camera", {
        "eye": [1000.0, 0.0, 1000.0], "target": [0.0, 0.0, 0.0],
        "fov": 60.0, "perspective": True})
    dispatch_conn.send_command.assert_called_once_with(
        "set_camera", {"eye": [1000.0, 0.0, 1000.0], "target": [0.0, 0.0, 0.0],
                       "fov": 60.0, "perspective": True})
    await mcp.call_tool("set_camera", {"perspective": False, "height_mm": 2000.0})
    dispatch_conn.send_command.assert_called_with(
        "set_camera", {"perspective": False, "height_mm": 2000.0})


async def test_set_camera_rejects_bad_fov(dispatch_conn):
    with pytest.raises(Exception):
        await mcp.call_tool("set_camera", {"fov": 200.0})
    dispatch_conn.send_command.assert_not_called()


async def test_zoom_to_ids_and_default(dispatch_conn):
    await mcp.call_tool("zoom_to", {})
    dispatch_conn.send_command.assert_called_with("zoom_to", {})
    await mcp.call_tool("zoom_to", {"ids": [12, "34"]})
    dispatch_conn.send_command.assert_called_with("zoom_to", {"ids": ["12", "34"]})


async def test_list_scenes_no_args(dispatch_conn):
    await mcp.call_tool("list_scenes", {})
    dispatch_conn.send_command.assert_called_once_with("list_scenes", {})


async def test_create_scene_defaults_and_optional(dispatch_conn):
    await mcp.call_tool("create_scene", {"name": "Overview"})
    dispatch_conn.send_command.assert_called_once_with(
        "create_scene", {"name": "Overview", "select": True})
    await mcp.call_tool("create_scene", {
        "name": "Section", "description": "Plan cut", "select": False})
    dispatch_conn.send_command.assert_called_with(
        "create_scene", {"name": "Section", "description": "Plan cut", "select": False})


async def test_update_scene_by_index_and_name(dispatch_conn):
    await mcp.call_tool("update_scene", {"index": 0, "new_name": "Renamed"})
    dispatch_conn.send_command.assert_called_with(
        "update_scene", {"recapture": True, "index": 0, "new_name": "Renamed"})
    await mcp.call_tool("update_scene", {
        "name": "Renamed", "description": "Updated", "recapture": False})
    dispatch_conn.send_command.assert_called_with(
        "update_scene", {"recapture": False, "name": "Renamed", "description": "Updated"})


async def test_select_scene_name_or_index(dispatch_conn):
    await mcp.call_tool("select_scene", {"name": "Overview"})
    dispatch_conn.send_command.assert_called_with("select_scene", {"name": "Overview"})
    await mcp.call_tool("select_scene", {"index": 1})
    dispatch_conn.send_command.assert_called_with("select_scene", {"index": 1})


async def test_create_section_plane_defaults_and_name(dispatch_conn):
    await mcp.call_tool("create_section_plane", {
        "origin": [1000.0, 0.0, 0.0], "normal": [1.0, 0.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "create_section_plane",
        {"origin": [1000.0, 0.0, 0.0], "normal": [1.0, 0.0, 0.0], "activate": True})
    await mcp.call_tool("create_section_plane", {
        "origin": [0.0, 0.0, 1500.0], "normal": [0.0, 0.0, -1.0],
        "name": "Plan cut", "activate": False})
    dispatch_conn.send_command.assert_called_with(
        "create_section_plane",
        {"origin": [0.0, 0.0, 1500.0], "normal": [0.0, 0.0, -1.0],
         "name": "Plan cut", "activate": False})


async def test_set_section_plane_passes_given_fields(dispatch_conn):
    await mcp.call_tool("set_section_plane", {
        "id": 77, "origin": [0.0, 0.0, 2000.0], "normal": [0.0, 0.0, 1.0],
        "name": "Cut", "active": True})
    dispatch_conn.send_command.assert_called_once_with(
        "set_section_plane",
        {"id": "77", "origin": [0.0, 0.0, 2000.0], "normal": [0.0, 0.0, 1.0],
         "name": "Cut", "active": True})


async def test_list_section_planes_no_args(dispatch_conn):
    await mcp.call_tool("list_section_planes", {})
    dispatch_conn.send_command.assert_called_once_with("list_section_planes", {})


async def test_shadow_info_read_and_write(dispatch_conn):
    await mcp.call_tool("shadow_info", {})
    dispatch_conn.send_command.assert_called_with("shadow_info", {})
    await mcp.call_tool("shadow_info", {"options": {"DisplayShadows": True}})
    dispatch_conn.send_command.assert_called_with(
        "shadow_info", {"options": {"DisplayShadows": True}})
