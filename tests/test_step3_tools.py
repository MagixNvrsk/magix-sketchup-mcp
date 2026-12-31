"""Step 3: delete_entities ignore_missing wire arguments."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sketchup_mcp.app import mcp


@pytest.fixture
def dispatch_conn():
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={"content": [{"text": "ok"}]})
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        yield conn


async def test_delete_entities_default_atomic(dispatch_conn):
    await mcp.call_tool("delete_entities", {"ids": [1, "2"]})
    dispatch_conn.send_command.assert_called_once_with(
        "delete_entities", {"ids": ["1", "2"], "ignore_missing": False})


async def test_delete_entities_ignore_missing(dispatch_conn):
    await mcp.call_tool("delete_entities", {"ids": [1, 999], "ignore_missing": True})
    dispatch_conn.send_command.assert_called_once_with(
        "delete_entities", {"ids": ["1", "999"], "ignore_missing": True})
