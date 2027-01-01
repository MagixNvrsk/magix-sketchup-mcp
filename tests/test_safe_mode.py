"""R5: SKETCHUP_MCP_SAFE_MODE — config flag and eval_ruby forwarding."""
import importlib
from unittest.mock import AsyncMock, MagicMock, patch

from mcp.types import CallToolResult

from sketchup_mcp import config
from sketchup_mcp.app import mcp
from sketchup_mcp.errors import SketchUpError


def _ruby_ok(text="2"):
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _mock_conn(result=None, side_effect=None):
    conn = MagicMock()
    if side_effect is not None:
        conn.send_command = AsyncMock(side_effect=side_effect)
    else:
        conn.send_command = AsyncMock(return_value=result or _ruby_ok())
    return patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn))


async def test_eval_ruby_without_safe_mode_sends_code_only(monkeypatch):
    monkeypatch.setattr(config, "SAFE_MODE", False)
    captured: dict = {}

    async def fake_send(name, args):
        captured["name"] = name
        captured["args"] = args
        return _ruby_ok()

    with _mock_conn(side_effect=fake_send):
        from sketchup_mcp.tools import eval_ruby

        out = await eval_ruby(ctx=None, code="1 + 1")  # type: ignore[arg-type]

    assert out == "2"
    assert captured["name"] == "eval_ruby"
    assert captured["args"] == {"code": "1 + 1"}


async def test_eval_ruby_with_safe_mode_sends_safe_mode_true(monkeypatch):
    monkeypatch.setattr(config, "SAFE_MODE", True)
    captured: dict = {}

    async def fake_send(name, args):
        captured["args"] = args
        return _ruby_ok()

    with _mock_conn(side_effect=fake_send):
        from sketchup_mcp.tools import eval_ruby

        await eval_ruby(ctx=None, code="system('dir')")  # type: ignore[arg-type]

    assert captured["args"] == {"code": "system('dir')", "safe_mode": True}


async def test_eval_ruby_safe_mode_refusal_is_an_error_result(monkeypatch):
    monkeypatch.setattr(config, "SAFE_MODE", True)
    err = SketchUpError(
        -32602,
        "safe mode refused: call to forbidden method 'system' (Ripper AST). "
        "Rewrite the code without it, using the typed tools or plain SketchUp API. "
        "Safe mode guards the MCP eval_ruby path against prompt-injected code; "
        "it is not a sandbox.",
        {"tool": "eval_ruby"},
    )
    with _mock_conn(side_effect=err):
        from sketchup_mcp.tools import eval_ruby

        result = await eval_ruby(ctx=None, code='system("dir")')  # type: ignore[arg-type]

    assert isinstance(result, CallToolResult)
    assert result.isError is True
    assert "[-32602] safe mode refused" in result.content[0].text


def test_config_safe_mode_env_flag(monkeypatch):
    try:
        monkeypatch.delenv("SKETCHUP_MCP_SAFE_MODE", raising=False)
        assert importlib.reload(config).SAFE_MODE is False
        monkeypatch.setenv("SKETCHUP_MCP_SAFE_MODE", "1")
        assert importlib.reload(config).SAFE_MODE is True
        monkeypatch.setenv("SKETCHUP_MCP_SAFE_MODE", "true")
        assert importlib.reload(config).SAFE_MODE is True
        monkeypatch.setenv("SKETCHUP_MCP_SAFE_MODE", "0")
        assert importlib.reload(config).SAFE_MODE is False
    finally:
        monkeypatch.undo()
        importlib.reload(config)


async def test_eval_ruby_schema_does_not_expose_safe_mode():
    import sketchup_mcp.tools  # noqa: F401
    tool = next(t for t in await mcp.list_tools() if t.name == "eval_ruby")
    assert set(tool.inputSchema["properties"]) == {"code"}
