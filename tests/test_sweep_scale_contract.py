import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": json.dumps({"id": 1})}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_sweep_profile_scale_schema_and_serialization(dispatch_conn):
    tools = {t.name: t for t in await mcp.list_tools()}
    props = tools["sweep_profile"].inputSchema["properties"]
    assert "scale" in props
    nodes = [{"t": 0, "scale": 1.0}, {"t": 0.5, "scale": 0.5}, {"t": 1, "scale": 0.25}]
    await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [500, 0, 0]]},
        "profile": {"type": "circle", "radius_mm": 50},
        "profile_segments": 64, "scale": nodes})
    name, args = dispatch_conn.send_command.await_args.args
    assert name == "sweep_profile"
    assert args["scale"] == nodes
    assert args["profile_segments"] == 64
    await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [500, 0, 0]]},
        "profile": {"type": "circle", "radius_mm": 50}, "scale": 0.5})
    _name, args = dispatch_conn.send_command.await_args.args
    assert args["scale"] == 0.5
    await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [500, 0, 0]]},
        "profile": {"type": "circle", "radius_mm": 50}})
    _name, args = dispatch_conn.send_command.await_args.args
    assert "scale" not in args
