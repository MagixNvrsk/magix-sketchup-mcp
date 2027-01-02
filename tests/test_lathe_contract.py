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


async def test_lathe_profile_schema_and_arguments(dispatch_conn):
    tools = {t.name: t for t in await mcp.list_tools()}
    tool = tools["lathe_profile"]
    props = tool.inputSchema["properties"]
    assert {"profile", "axis", "arc_deg", "segments", "prof_segments", "close_to_axis",
            "twist_deg", "twist_distribution", "name"} <= set(props)
    await mcp.call_tool("lathe_profile", {
        "profile": {"points": [[50, 0], [50, 200]]}, "arc_deg": 999,
        "segments": 500, "prof_segments": 2, "close_to_axis": "auto",
        "twist_deg": 90, "twist_distribution": "ease", "name": "Column"})
    name, args = dispatch_conn.send_command.await_args.args
    assert name == "lathe_profile"
    assert args == {"profile": {"points": [[50, 0], [50, 200]]}, "arc_deg": 999,
                    "segments": 500, "prof_segments": 2, "close_to_axis": "auto",
                    "twist_deg": 90, "twist_distribution": "ease", "name": "Column"}
    await mcp.call_tool("lathe_profile", {"profile": {"points": [[10, 0], [10, 10]]}})
    _name, args = dispatch_conn.send_command.await_args.args
    assert args["arc_deg"] == 360.0 and args["segments"] == 32 and args["prof_segments"] == 24
    assert "axis" not in args and "name" not in args
