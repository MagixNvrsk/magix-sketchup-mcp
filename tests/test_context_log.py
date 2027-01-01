"""R6: opt-in local context log — names and sizes only, never content."""
import importlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from mcp import types as mcp_types
from mcp.types import CallToolResult, TextContent

from sketchup_mcp import config, context_log
from sketchup_mcp.strategy_prompt import STRATEGY_TEXT


def _enable(monkeypatch, tmp_path):
    log_file = tmp_path / "context.jsonl"
    monkeypatch.setattr(config, "CONTEXT_LOG", True)
    monkeypatch.setattr(config, "CONTEXT_LOG_FILE", str(log_file))
    return log_file


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_disabled_by_default_writes_nothing(monkeypatch, tmp_path):
    log_file = tmp_path / "context.jsonl"
    monkeypatch.setattr(config, "CONTEXT_LOG", False)
    monkeypatch.setattr(config, "CONTEXT_LOG_FILE", str(log_file))
    context_log.record_tools_list(102, 1000, 100)
    context_log.record_tool_result("get_model_info", "text")
    assert not log_file.exists()


def test_record_tool_result_writes_sizes_not_content(monkeypatch, tmp_path):
    log_file = _enable(monkeypatch, tmp_path)
    secret = "SECRET-CONTENT-123"
    result = {"content": [{"type": "text", "text": secret}], "isError": False}
    context_log.record_tool_result("get_model_info", result)
    raw = log_file.read_text(encoding="utf-8")
    assert secret not in raw
    lines = _lines(log_file)
    assert len(lines) == 1
    entry = lines[0]
    assert entry["event"] == "tools/call"
    assert entry["tool"] == "get_model_info"
    assert entry["text_chars"] == len(secret)
    assert entry["blocks"] == 1
    assert entry["image_bytes"] == 0
    assert entry["is_error"] is False
    assert entry["ts"].endswith("+00:00")


def test_record_tool_error_logs_only_code(monkeypatch, tmp_path):
    log_file = _enable(monkeypatch, tmp_path)
    context_log.record_tool_error("eval_ruby", -32602)
    entry = _lines(log_file)[0]
    assert entry["tool"] == "eval_ruby"
    assert entry["is_error"] is True
    assert entry["error_code"] == -32602
    assert "text" not in entry


async def test_tools_call_never_logs_arguments_or_result_text(monkeypatch, tmp_path):
    log_file = _enable(monkeypatch, tmp_path)
    secret_result = "RESULT-SECRET-456"
    conn = MagicMock()
    conn.send_command = AsyncMock(return_value={
        "content": [{"type": "text", "text": secret_result}], "isError": False,
    })
    with patch("sketchup_mcp.tools.get_connection", AsyncMock(return_value=conn)):
        from sketchup_mcp.tools import get_component_info

        await get_component_info(ctx=None, id="987654")  # type: ignore[arg-type]

    raw = log_file.read_text(encoding="utf-8")
    assert secret_result not in raw
    assert "987654" not in raw
    entry = _lines(log_file)[0]
    assert entry["event"] == "tools/call"
    assert entry["tool"] == "get_component_info"
    assert entry["text_chars"] == len(secret_result)


async def test_local_get_guide_is_logged(monkeypatch, tmp_path):
    log_file = _enable(monkeypatch, tmp_path)
    from sketchup_mcp.tools import get_guide

    text = await get_guide(ctx=None, topic="roof")  # type: ignore[arg-type]
    entry = _lines(log_file)[0]
    assert entry["tool"] == "get_guide"
    assert entry["text_chars"] == len(text)
    assert "# Roof structure" not in log_file.read_text(encoding="utf-8")


async def test_tools_list_is_logged_with_sizes_only(monkeypatch, tmp_path):
    log_file = _enable(monkeypatch, tmp_path)
    handler = None
    for cls, fn in config_handlers():
        if cls is mcp_types.ListToolsRequest:
            handler = fn
    assert handler is not None
    result = await handler(mcp_types.ListToolsRequest(method="tools/list"))
    tools = result.root.tools
    assert len(tools) == 106
    entry = _lines(log_file)[-1]
    assert entry["event"] == "tools/list"
    assert entry["tools"] == 106
    assert entry["serialized_chars"] > 0
    assert entry["prompt_chars"] == len(STRATEGY_TEXT)
    raw = log_file.read_text(encoding="utf-8")
    assert "Evaluate arbitrary Ruby" not in raw
    assert "sketchup://guide" not in raw


def config_handlers():
    from sketchup_mcp.app import mcp
    return list(mcp._mcp_server.request_handlers.items())


def test_logging_failure_never_raises(monkeypatch, tmp_path):
    missing_dir = tmp_path / "no-such-dir" / "context.jsonl"
    monkeypatch.setattr(config, "CONTEXT_LOG", True)
    monkeypatch.setattr(config, "CONTEXT_LOG_FILE", str(missing_dir))
    context_log.record_tool_result("get_model_info", "ok")  # must not raise
    context_log.record_tools_list(1, 2, 3)  # must not raise


def test_measure_result_shapes():
    assert context_log.measure_result("abc") == {
        "blocks": 1, "text_chars": 3, "image_bytes": 0, "is_error": False}
    ct = CallToolResult(content=[TextContent(type="text", text="hello")], isError=True)
    m = context_log.measure_result(ct)
    assert m == {"blocks": 1, "text_chars": 5, "image_bytes": 0, "is_error": True}
    blocks = ["abc", SimpleNamespace(text="de"), SimpleNamespace(data=b"12345")]
    assert context_log.measure_result(blocks) == {
        "blocks": 3, "text_chars": 5, "image_bytes": 5, "is_error": False}


def test_config_context_log_env_flag(monkeypatch, tmp_path):
    custom = tmp_path / "custom.jsonl"
    try:
        monkeypatch.delenv("SKETCHUP_MCP_CONTEXT_LOG", raising=False)
        monkeypatch.delenv("SKETCHUP_MCP_CONTEXT_LOG_FILE", raising=False)
        reloaded = importlib.reload(config)
        assert reloaded.CONTEXT_LOG is False
        assert reloaded.CONTEXT_LOG_FILE.endswith("sketchup_mcp_context.jsonl")
        monkeypatch.setenv("SKETCHUP_MCP_CONTEXT_LOG", "1")
        monkeypatch.setenv("SKETCHUP_MCP_CONTEXT_LOG_FILE", str(custom))
        reloaded = importlib.reload(config)
        assert reloaded.CONTEXT_LOG is True
        assert reloaded.CONTEXT_LOG_FILE == str(custom)
    finally:
        monkeypatch.undo()
        importlib.reload(config)
