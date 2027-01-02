import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sketchup_mcp.app import mcp

ROOT = Path(__file__).resolve().parents[1]


def _spec():
    return {
        "spec_version": 1,
        "scene": {"name": "Demo", "units": "mm", "seed": 1},
        "materials": [{"name": "plaster", "color": [230, 225, 215]}],
        "nodes": [
            {"id": "root", "type": "group", "tag": "Demo", "position": [0, 0, 0]},
            {"id": "b1", "type": "box", "parent": "root", "params": {"width_mm": 1000, "depth_mm": 500, "height_mm": 300}},
        ],
    }


def test_scene_check_cli_valid_invalid(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_spec()), encoding="utf-8")
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "scene_check.py"), str(good)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert "OK: spec valid" in res.stdout
    bad_spec = _spec()
    bad_spec["spec_version"] = 9
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(bad_spec), encoding="utf-8")
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "scene_check.py"), str(bad)],
                         capture_output=True, text=True)
    assert res.returncode == 2
    assert "spec_version" in res.stderr


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": json.dumps({"root_id": 5})}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_build_scene_schema_and_arguments(dispatch_conn):
    tools = {t.name: t for t in await mcp.list_tools()}
    props = tools["build_scene"].inputSchema["properties"]
    assert {"spec", "spec_path", "mode", "root_name"} <= set(props)
    await mcp.call_tool("build_scene", {
        "spec": _spec(), "mode": "replace", "root_name": "DemoRoot"})
    name, args = dispatch_conn.send_command.await_args.args
    assert name == "build_scene"
    assert args == {"spec": _spec(), "mode": "replace", "root_name": "DemoRoot"}
    await mcp.call_tool("build_scene", {"spec_path": "scene.json"})
    _name, args = dispatch_conn.send_command.await_args.args
    assert args == {"spec_path": "scene.json", "mode": "append"}
