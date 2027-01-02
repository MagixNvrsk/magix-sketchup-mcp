"""build_scene v2 offline contracts: --predict, node attributes validator, tool args."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _spec(nodes=None, materials=None):
    return {
        "spec_version": 1,
        "scene": {"name": "Demo", "units": "mm", "seed": 1},
        "materials": materials or [{"name": "plaster", "color": [230, 225, 215]}],
        "nodes": nodes or [
            {"id": "root", "type": "group", "tag": "Demo"},
            {"id": "g1", "type": "group", "parent": "root", "params": {"material": "plaster"}},
            {"id": "b1", "type": "box", "parent": "g1",
             "params": {"width_mm": 1000, "depth_mm": 500, "height_mm": 300}},
            {"id": "b2", "type": "box", "parent": "g1",
             "params": {"width_mm": 200, "depth_mm": 200, "height_mm": 200}},
        ],
    }


def test_predict_same_spec_is_all_unchanged():
    sc = _load("scene_check", "scripts/scene_check.py")
    p = sc.predict_increment(_spec(), _spec())
    assert p["ok"] is True
    assert p["added"] == 0 and p["removed"] == 0
    assert p["updated_transform"] == 0 and p["updated_params"] == 0
    assert p["unchanged"] == 4
    assert len(p["spec_hash"]) == 64


def test_predict_params_transform_material_add_remove():
    sc = _load("scene_check", "scripts/scene_check.py")
    old = _spec()
    new = json.loads(json.dumps(old))
    new["nodes"][2]["params"]["width_mm"] = 1500  # params replace
    new["nodes"][3]["position"] = [10, 0, 0]    # transform update
    p = sc.predict_increment(old, new)
    assert p["ok"]
    assert p["updated_params"] == 1
    assert p["updated_transform"] == 1
    assert p["unchanged"] == 2

    mat = json.loads(json.dumps(old))
    mat["nodes"][1]["params"]["material"] = "other"
    p2 = sc.predict_increment(old, mat)
    assert p2["updated_transform"] == 1 and p2["updated_params"] == 0

    added = json.loads(json.dumps(old))
    added["materials"].append({"name": "other", "color": [0, 0, 0]})
    added["nodes"].append({"id": "b3", "type": "box", "parent": "g1",
                           "params": {"width_mm": 10, "depth_mm": 10, "height_mm": 10}})
    p3 = sc.predict_increment(old, added)
    assert p3["added"] == 1 and p3["removed"] == 0 and p3["unchanged"] == 4

    removed = _spec(nodes=[n for n in old["nodes"] if n["id"] != "b2"])
    p4 = sc.predict_increment(old, removed)
    assert p4["removed"] == 1 and p4["added"] == 0 and p4["unchanged"] == 3


def test_predict_cli_matches_expected_json(tmp_path):
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    old.write_text(json.dumps(_spec()), encoding="utf-8")
    spec = _spec()
    spec["nodes"][2]["position"] = [1, 2, 3]
    new.write_text(json.dumps(spec), encoding="utf-8")
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "scene_check.py"), str(new),
         "--predict", "--previous", str(old)],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["updated_transform"] == 1
    assert payload["updated"] == 1
    assert payload["added"] == 0 and payload["removed"] == 0
    missing = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "scene_check.py"), str(new), "--predict"],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert missing.returncode == 2
    assert "--previous" in missing.stderr


def test_predict_rejects_root_id_change():
    sc = _load("scene_check", "scripts/scene_check.py")
    new = _spec()
    new["nodes"][0]["id"] = "root2"
    for node in new["nodes"]:
        if node.get("parent") == "root":
            node["parent"] = "root2"
    p = sc.predict_increment(_spec(), new)
    assert p["ok"] is False
    assert "mode=replace" in p["errors"][0]


def test_scene_attributes_validator():
    gc = _load("geometry_check", "scripts/geometry_check.py")
    rows = [
        {"id": 1, "name": "DemoRoot", "tag": "Demo", "depth": 0, "parent_id": None,
         "root_name": "DemoRoot",
         "attributes": {"spec_node_id": "root", "spec_type": "group", "build_seq": 1}},
        {"id": 2, "name": "b1", "tag": "Layer0", "depth": 1, "parent_id": 1,
         "attributes": {"spec_node_id": "b1", "spec_type": "box", "build_seq": 2}},
    ]
    res = gc.evaluate_scene_attributes(rows)
    assert res["status"] == "PASS", res
    bad = [dict(rows[1], name="Wrong", tag="Other"), dict(rows[1], attributes={})]
    res_bad = gc.evaluate_scene_attributes(bad)
    assert res_bad["status"] == "FAIL"
    assert "disagrees" in res_bad["detail"] or "missing spec_node_id" in res_bad["detail"]
    assert gc.evaluate_scene_attributes([])["status"] == "SKIP"


def test_scene_profile_and_test_scene_example_are_valid():
    gc = _load("geometry_check", "scripts/geometry_check.py")
    sc = _load("scene_check", "scripts/scene_check.py")
    assert gc.PROFILES["scene"]["phases"] == ["structure"]
    path = ROOT / "examples" / "scenes" / "test-scene-100.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    errors, _warnings, expanded = sc.validate_spec(spec)
    assert not errors, errors
    assert expanded == 100


@pytest.fixture
def conn():
    c = MagicMock()
    c.send_command = AsyncMock(return_value={
        "content": [{"text": json.dumps({"root_id": 5, "entity_id": 5})}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=c)):
        yield c


async def test_build_scene_increment_arguments_and_schema(conn):
    tools = {t.name: t for t in await mcp.list_tools()}
    props = tools["build_scene"].inputSchema["properties"]
    assert "root_id" in props
    assert "increment" in json.dumps(props["mode"])
    await mcp.call_tool("build_scene", {"spec": _spec(), "mode": "increment", "root_id": 42})
    name, args = conn.send_command.await_args.args
    assert name == "build_scene"
    assert args["mode"] == "increment" and args["root_id"] == 42
    assert "marker" not in args  # default true is omitted on the wire
