"""Tests for the M5 tools: export scope, file read/save/open/import."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_export_scene_default_and_scope(dispatch_conn):
    await mcp.call_tool("export_scene", {"format": "skp"})
    dispatch_conn.send_command.assert_called_once_with("export", {"format": "skp"})
    await mcp.call_tool("export_scene", {"format": "dwg", "scope": "selection"})
    dispatch_conn.send_command.assert_called_with(
        "export", {"format": "dwg", "scope": "selection"})


async def test_export_scene_accepts_new_formats(dispatch_conn):
    for fmt in ("dwg", "dxf", "pdf"):
        await mcp.call_tool("export_scene", {"format": fmt})
        dispatch_conn.send_command.assert_called_with("export", {"format": fmt})


async def test_read_export_file_path_and_limit(dispatch_conn):
    await mcp.call_tool("read_export_file", {"path": "C:/tmp/a.pdf"})
    dispatch_conn.send_command.assert_called_with(
        "read_export_file", {"path": "C:/tmp/a.pdf"})
    await mcp.call_tool("read_export_file", {"path": "C:/tmp/a.pdf", "max_bytes": 1024})
    dispatch_conn.send_command.assert_called_with(
        "read_export_file", {"path": "C:/tmp/a.pdf", "max_bytes": 1024})


async def test_save_model_no_args(dispatch_conn):
    await mcp.call_tool("save_model", {})
    dispatch_conn.send_command.assert_called_once_with("save_model", {})


async def test_save_as_path(dispatch_conn):
    await mcp.call_tool("save_as", {"path": "C:/tmp/model.skp"})
    dispatch_conn.send_command.assert_called_once_with(
        "save_as", {"path": "C:/tmp/model.skp"})


async def test_open_model_default_and_force(dispatch_conn):
    await mcp.call_tool("open_model", {"path": "C:/tmp/model.skp"})
    dispatch_conn.send_command.assert_called_with(
        "open_model", {"path": "C:/tmp/model.skp", "force": False})
    await mcp.call_tool("open_model", {"path": "C:/tmp/model.skp", "force": True})
    dispatch_conn.send_command.assert_called_with(
        "open_model", {"path": "C:/tmp/model.skp", "force": True})


async def test_import_scene_path_and_options(dispatch_conn):
    await mcp.call_tool("import_scene", {"path": "C:/tmp/asset.dae"})
    dispatch_conn.send_command.assert_called_with(
        "import_scene", {"path": "C:/tmp/asset.dae"})
    await mcp.call_tool("import_scene", {
        "path": "C:/tmp/asset.dae", "options": {"triangulated_faces": True}})
    dispatch_conn.send_command.assert_called_with(
        "import_scene", {"path": "C:/tmp/asset.dae",
                         "options": {"triangulated_faces": True}})
