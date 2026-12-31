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


async def test_measure_distance_sends_p1_and_p2(dispatch_conn):
    await mcp.call_tool("measure_distance", {
        "p1": [0.0, 0.0, 0.0], "p2": [300.0, 400.0, 0.0]})
    dispatch_conn.send_command.assert_called_once_with(
        "measure_distance",
        {"p1": [0.0, 0.0, 0.0], "p2": [300.0, 400.0, 0.0]},
    )


async def test_measure_area_sends_id_as_string(dispatch_conn):
    await mcp.call_tool("measure_area", {"id": 77})
    dispatch_conn.send_command.assert_called_once_with("measure_area", {"id": "77"})


async def test_measure_angle_apex_mode(dispatch_conn):
    await mcp.call_tool("measure_angle", {
        "p1": [100.0, 0.0, 0.0],
        "apex": [0.0, 0.0, 0.0],
        "p2": [0.0, 100.0, 0.0],
    })
    dispatch_conn.send_command.assert_called_once_with(
        "measure_angle",
        {"p1": [100.0, 0.0, 0.0], "apex": [0.0, 0.0, 0.0], "p2": [0.0, 100.0, 0.0]},
    )


async def test_measure_angle_edge_mode_stringified(dispatch_conn):
    await mcp.call_tool("measure_angle", {"edge_id1": 5, "edge_id2": "6"})
    dispatch_conn.send_command.assert_called_once_with(
        "measure_angle", {"edge_id1": "5", "edge_id2": "6"})


async def test_measure_angle_no_args_sends_empty(dispatch_conn):
    await mcp.call_tool("measure_angle", {})
    dispatch_conn.send_command.assert_called_once_with("measure_angle", {})
