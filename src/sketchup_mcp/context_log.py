"""Opt-in local context log (R6 of the blender-MCP adoption roadmap).

With ``SKETCHUP_MCP_CONTEXT_LOG=1`` one JSON line is appended per MCP event
to a local file (default ``<tempdir>/sketchup_mcp_context.jsonl``, override
with ``SKETCHUP_MCP_CONTEXT_LOG_FILE``). A line carries only the event name,
tool name and SIZES — character/byte/block counts, tool count, error code.
Arguments and result content (text, base64 images, file paths) are never
written. The log exists to measure how much context ``tools/list`` and tool
results take; it is local, off by default, and a logging failure must never
break a tool call.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import tempfile
from typing import Any

from sketchup_mcp import config

logger = logging.getLogger("sketchup_mcp.context_log")

DEFAULT_LOG_NAME = "sketchup_mcp_context.jsonl"


def enabled() -> bool:
    return bool(getattr(config, "CONTEXT_LOG", False))


def log_path() -> str:
    configured = str(getattr(config, "CONTEXT_LOG_FILE", "") or "").strip()
    return configured or os.path.join(tempfile.gettempdir(), DEFAULT_LOG_NAME)


def record(event: str, data: dict[str, Any]) -> None:
    """Append one JSONL line. Never raises: logging must not break a call."""
    if not enabled():
        return
    try:
        entry: dict[str, Any] = {
            "ts": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "event": event,
        }
        entry.update(data)
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        with open(log_path(), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:  # noqa: BLE001
        logger.debug("context log write failed", exc_info=True)


def measure_result(result: Any) -> dict[str, Any]:
    """Sizes of a tool result, never its text or image content."""
    text_chars = 0
    image_bytes = 0
    blocks = 0
    is_error = False
    if isinstance(result, str):
        text_chars = len(result)
        blocks = 1
    elif isinstance(result, dict):
        is_error = bool(result.get("isError", result.get("is_error", False)))
        content = result.get("content")
        if isinstance(content, list):
            blocks = len(content)
            for block in content:
                if not isinstance(block, dict):
                    continue
                if isinstance(block.get("text"), str):
                    text_chars += len(block["text"])
                data = block.get("data")
                if isinstance(data, str):
                    image_bytes += len(data)  # base64 payload size only
        elif "result" in result:
            text_chars = len(str(result["result"]))
    elif isinstance(result, (list, tuple)):
        blocks = len(result)
        for block in result:
            if isinstance(block, str):
                text_chars += len(block)
                continue
            text = getattr(block, "text", None)
            if isinstance(text, str):
                text_chars += len(text)
            data = getattr(block, "data", None)
            if isinstance(data, (bytes, bytearray)):
                image_bytes += len(data)
            elif isinstance(data, str):
                image_bytes += len(data)
    else:
        content = getattr(result, "content", None)
        if content is not None:
            is_error = bool(getattr(result, "isError", False))
            items = content if isinstance(content, list) else [content]
            blocks = len(items)
            for block in items:
                text = getattr(block, "text", None)
                if isinstance(text, str):
                    text_chars += len(text)
                data = getattr(block, "data", None)
                if isinstance(data, (bytes, bytearray)):
                    image_bytes += len(data)
        else:
            text_chars = len(str(result))
    return {
        "blocks": blocks,
        "text_chars": text_chars,
        "image_bytes": image_bytes,
        "is_error": bool(is_error),
    }


def record_tool_result(tool: str, result: Any) -> None:
    if not enabled():
        return
    data: dict[str, Any] = {"tool": str(tool)}
    data.update(measure_result(result))
    record("tools/call", data)


def record_tool_error(tool: str, code: object) -> None:
    if not enabled():
        return
    record("tools/call", {
        "tool": str(tool),
        "blocks": 0,
        "text_chars": 0,
        "image_bytes": 0,
        "is_error": True,
        "error_code": code if isinstance(code, int) else None,
    })


def record_tools_list(tool_count: int, serialized_chars: int, prompt_chars: int = 0) -> None:
    if not enabled():
        return
    record("tools/list", {
        "tools": int(tool_count),
        "serialized_chars": int(serialized_chars),
        "prompt_chars": int(prompt_chars),
    })


def install_tools_list_hook(server: Any) -> None:
    """Wrap the low-level ListToolsRequest handler to log its size (once).

    FastMCP registers a low-level handler that returns ServerResult with
    ListToolsResult.root.tools; the wrapper measures the serialized tools and
    the strategy prompt without touching the response.
    """
    try:
        from mcp import types as mcp_types  # noqa: PLC0415

        handlers = server._mcp_server.request_handlers
        original = handlers.get(mcp_types.ListToolsRequest)
        if original is None or getattr(original, "_context_log_wrapped", False):
            return

        async def wrapped(request: Any) -> Any:
            result = await original(request)
            try:
                root = getattr(result, "root", result)
                tools = getattr(root, "tools", None) or []
                payload = [t.model_dump(mode="json") for t in tools]
                chars = len(json.dumps(payload, ensure_ascii=False))
                prompt_chars = 0
                try:
                    from sketchup_mcp.strategy_prompt import STRATEGY_TEXT  # noqa: PLC0415
                    prompt_chars = len(STRATEGY_TEXT)
                except Exception:  # noqa: BLE001
                    pass
                record_tools_list(len(payload), chars, prompt_chars)
            except Exception:  # noqa: BLE001
                logger.debug("tools/list context log failed", exc_info=True)
            return result

        wrapped._context_log_wrapped = True  # type: ignore[attr-defined]
        handlers[mcp_types.ListToolsRequest] = wrapped
    except Exception:  # noqa: BLE001
        logger.debug("could not install tools/list context log hook", exc_info=True)
