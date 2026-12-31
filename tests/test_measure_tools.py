"""Tests for the read-only measuring tools: wire arguments and defaults."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_measure_distance_sends_two_points(dispatch_conn):
    await mcp.call_tool("measure_distance", {
        "point_a": [0.0, 0.0, 0.0], "point_b": [300.0, 400.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "measure_distance",
        {"point_a": [0.0, 0.0, 0.0], "point_b": [300.0, 400.0, 0.0]},
    )


async def test_face_area_sends_id_as_string(dispatch_conn):
    await mcp.call_tool("face_area", {"id": 77})
    dispatch_conn.send_command.assert_called_once_with("face_area", {"id": "77"})


async def test_measure_angle_three_points(dispatch_conn):
    await mcp.call_tool("measure_angle", {
        "vertex": [0.0, 0.0, 0.0],
        "point_a": [100.0, 0.0, 0.0],
        "point_b": [0.0, 100.0, 0.0],
    })
    dispatch_conn.send_command.assert_called_once_with(
        "measure_angle",
        {"vertex": [0.0, 0.0, 0.0], "point_a": [100.0, 0.0, 0.0],
         "point_b": [0.0, 100.0, 0.0]},
    )


async def test_measure_angle_two_entities_stringified(dispatch_conn):
    await mcp.call_tool("measure_angle", {"id_a": 5, "id_b": "6"})
    dispatch_conn.send_command.assert_called_once_with(
        "measure_angle", {"id_a": "5", "id_b": "6"})


async def test_measure_angle_no_args_sends_empty(dispatch_conn):
    await mcp.call_tool("measure_angle", {})
    dispatch_conn.send_command.assert_called_once_with("measure_angle", {})
