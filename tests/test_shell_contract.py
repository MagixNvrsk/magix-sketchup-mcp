"""Contract tests for shell_entities v2 and the shell geometry validator."""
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


async def test_shell_entities_schema_v2_and_arguments(dispatch_conn):
    tools = {tool.name: tool for tool in await mcp.list_tools()}
    tool = tools["shell_entities"]
    props = tool.inputSchema["properties"]
    assert {"entity_id", "thickness_mm", "wall_mm", "caps", "ends", "bottom_mm",
            "algorithm", "levels", "open_z"} <= set(props)
    assert "rings" in props["ends"]["description"]
    await mcp.call_tool("shell_entities", {"entity_id": "7", "thickness_mm": 5, "ends": "rings"})
    _name, end_args = dispatch_conn.send_command.await_args.args
    assert end_args["ends"] == "rings"
    assert tool.inputSchema["required"] == ["entity_id"]
    await mcp.call_tool("shell_entities", {
        "entity_id": "7", "wall_mm": 10, "caps": {"top": "ring", "bottom": "closed"},
        "bottom_mm": 10, "algorithm": "sections", "levels": 16, "open_z": 100,
    })
    name, args = dispatch_conn.send_command.await_args.args
    assert name == "shell_entities"
    assert args == {
        "entity_id": "7", "wall_mm": 10, "caps": {"top": "ring", "bottom": "closed"},
        "bottom_mm": 10, "algorithm": "sections", "levels": 16, "open_z": 100,
    }
    await mcp.call_tool("shell_entities", {"entity_id": "7", "thickness_mm": 5})
    _name, args = dispatch_conn.send_command.await_args.args
    assert args["thickness_mm"] == 5
    assert args["algorithm"] == "auto"
    assert args["levels"] == 16
    assert "wall_mm" not in args and "caps" not in args and "open_z" not in args


@pytest.mark.parametrize("levels", [5, 65])
async def test_shell_entities_levels_bounds(dispatch_conn, levels):
    with pytest.raises(Exception):
        await mcp.call_tool("shell_entities", {
            "entity_id": "7", "thickness_mm": 5, "levels": levels})


def test_evaluate_shell_pass_fail_and_open_policy():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "geometry_check.py"
    spec = importlib.util.spec_from_file_location("geometry_check", path)
    gc = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(gc)
    assert gc.PROFILES["shell"]["phases"] == ["shell"]
    good = [
        {"name": "Shell_1", "closed": True, "volume_mm3": 704000, "wall_volume_mm3": 704000,
         "expected_wall_volume_mm3": 704000, "ring_ends": 1, "genus": 0,
         "algorithm": "sections", "caps_json": '{"top":"ring","bottom":"closed"}'},
        {"name": "Shell_2", "closed": False, "volume_mm3": None, "wall_volume_mm3": 100,
         "expected_wall_volume_mm3": 100, "ring_ends": 0, "genus": None,
         "algorithm": "extrusion", "caps_json": '{"top":"open","bottom":"open"}'},
    ]
    res = gc.evaluate_shell(good, 0.01)
    assert res["status"] == "PASS", res
    bad = [dict(good[0], wall_volume_mm3=800000)]
    assert gc.evaluate_shell(bad, 0.01)["status"] == "FAIL"
    bad_open = [dict(good[1], genus=0)]
    assert gc.evaluate_shell(bad_open, 0.01)["status"] == "FAIL"
    assert gc.evaluate_shell([], 0.01)["status"] == "SKIP"
