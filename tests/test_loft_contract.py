"""Contract tests for the loft_profiles MCP tool."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(
        return_value={"content": [{"text": json.dumps({"id": 1})}]}
    )
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_loft_profiles_is_registered_with_expected_schema():
    tools = {tool.name: tool for tool in await mcp.list_tools()}
    tool = tools["loft_profiles"]
    props = tool.inputSchema["properties"]
    assert tool.inputSchema["required"] == ["profiles"]
    assert {"profiles", "segments", "morphing", "superellipse_power_start",
            "superellipse_power_end", "twist_deg", "twist_distribution", "caps"} <= set(props)
    for name in props:
        assert props[name].get("description"), f"loft_profiles.{name} has no description"
    assert props["profiles"]["minItems"] == 2
    assert props["profiles"]["maxItems"] == 16
    assert "superellipse" in (tool.description or "").lower()
    assert "twist" in (tool.description or "").lower()


async def test_loft_profiles_sends_all_explicit_arguments(dispatch_conn):
    profiles = [
        {"points": [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]]},
        {"points": [[0, 0, 200], [100, 0, 200], [100, 100, 200], [0, 100, 200]]},
    ]
    await mcp.call_tool("loft_profiles", {
        "profiles": profiles,
        "segments": 48,
        "morphing": "superellipse",
        "superellipse_power_start": 2.5,
        "superellipse_power_end": 5.5,
        "twist_deg": -45.0,
        "twist_distribution": "ease",
        "caps": [True, False],
    })
    dispatch_conn.send_command.assert_awaited_once()
    name, args = dispatch_conn.send_command.await_args.args
    assert name == "loft_profiles"
    assert args == {
        "profiles": profiles,
        "segments": 48,
        "morphing": "superellipse",
        "superellipse_power_start": 2.5,
        "superellipse_power_end": 5.5,
        "twist_deg": -45.0,
        "twist_distribution": "ease",
        "caps": [True, False],
    }


async def test_loft_profiles_omits_auto_morphing_and_caps_defaults(dispatch_conn):
    profiles = [
        {"points": [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]]},
        {"points": [[0, 0, 200], [100, 0, 200], [100, 100, 200], [0, 100, 200]]},
    ]
    await mcp.call_tool("loft_profiles", {"profiles": profiles})
    _name, args = dispatch_conn.send_command.await_args.args
    assert "morphing" not in args
    assert "caps" not in args
    assert args["segments"] == 32
    assert args["twist_deg"] == 0.0


@pytest.mark.parametrize("count", [1, 17])
async def test_loft_profiles_schema_rejects_wrong_profile_count(dispatch_conn, count):
    profiles = [
        {"points": [[0, 0, i * 10], [100, 0, i * 10], [100, 100, i * 10]]}
        for i in range(count)
    ]
    with pytest.raises(Exception) as exc_info:
        await mcp.call_tool("loft_profiles", {"profiles": profiles})
    assert "profiles" in str(exc_info.value)
    dispatch_conn.send_command.assert_not_awaited()
