"""Python-side pre-dispatch validators and mirror_entities normalisation."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={
        "content": [{"text": json.dumps({
            "created": [101, {"id": 202, "name": "copy"}],
            "deleted": [], "closed_count": 2, "warnings": [],
        })}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


def _text(result) -> str:
    if hasattr(result, "content"):
        content = result.content
        block = content[0]
        return block.text if hasattr(block, "text") else block["text"]
    blocks = result[0] if isinstance(result, tuple) else result
    block = blocks[0]
    return block.text if hasattr(block, "text") else block["text"]


async def test_lathe_validator_refuses_too_few_prof_segments(dispatch_conn):
    result = await mcp.call_tool("lathe_profile", {
        "profile": {"points": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        "prof_segments": 2,
    })
    text = _text(result)
    assert result.isError if hasattr(result, "isError") else True
    assert "[-32602]" in text
    assert "prof_segments" in text
    assert "hint=" in text and "at least 3" in text
    dispatch_conn.send_command.assert_not_called()


async def test_lathe_validator_accepts_enough_prof_segments(dispatch_conn):
    await mcp.call_tool("lathe_profile", {
        "profile": {"points": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        "prof_segments": 3,
    })
    dispatch_conn.send_command.assert_awaited_once()


async def test_sweep_validator_smooth_requires_positive_radius(dispatch_conn):
    result = await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [100, 0, 0]]},
        "profile": {"type": "circle", "radius_mm": 5},
        "corner": "smooth",
    })
    text = _text(result)
    assert "[-32602]" in text
    assert "corner_radius_mm" in text
    assert "hint=" in text and "miter" in text
    dispatch_conn.send_command.assert_not_called()


async def test_sweep_validator_accepts_smooth_with_radius(dispatch_conn):
    await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [100, 0, 0]]},
        "profile": {"type": "circle", "radius_mm": 5},
        "corner": "smooth", "corner_radius_mm": 20,
    })
    dispatch_conn.send_command.assert_awaited_once()


async def test_sweep_validator_refuses_nonplanar_closed_path(dispatch_conn):
    result = await mcp.call_tool("sweep_profile", {
        "path": {"points": [[0, 0, 0], [100, 0, 0], [100, 100, 0], [100, 100, 100]]},
        "profile": {"type": "rect", "width_mm": 10, "height_mm": 5},
        "closed_path": True,
    })
    text = _text(result)
    assert "[-32602]" in text
    assert "Points are not planar" in text
    assert "hint=" in text
    dispatch_conn.send_command.assert_not_called()


async def test_mirror_result_normalises_created_to_dicts(dispatch_conn):
    result = await mcp.call_tool("mirror_entities", {
        "entity_ids": ["1"],
        "plane": {"axis": "x", "value": 0},
    })
    payload = json.loads(_text(result))
    assert payload["created"] == [{"id": 101}, {"id": 202, "name": "copy"}]
    dispatch_conn.send_command.assert_awaited_once()


def test_normalize_created_handles_scalar_and_dict():
    from sketchup_mcp.validators import normalize_result
    assert json.loads(normalize_result("mirror_entities", json.dumps({"created": 7})))["created"] == [{"id": 7}]
    assert json.loads(normalize_result("mirror_entities", json.dumps({"created": {"id": 8}})))["created"] == [{"id": 8}]
    assert normalize_result("other", "not json") == "not json"
