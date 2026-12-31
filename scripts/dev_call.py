#!/usr/bin/env python
"""Call one sketchup-mcp2 tool directly from the shell, bypassing OpenCode.

Usage (from the fork root):

    uv run python scripts/dev_call.py get_model_info
    uv run python scripts/dev_call.py list_components --args '{"limit": 5}'
    uv run python scripts/dev_call.py get_version --raw

Environment: SKETCHUP_MCP_TOKEN (required), SKETCHUP_MCP_HOST / SKETCHUP_MCP_PORT
(optional, defaults 127.0.0.1:9876) — the same variables the MCP server reads.
The tool name is the wire name (it equals the MCP tool name except for
chamfer_edges / fillet_edges / export).
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402


async def _call(tool: str, arguments: dict) -> dict:
    connection = await get_connection()
    try:
        return await connection.send_command(tool, arguments)
    finally:
        await close_connection()


def _doctor() -> int:
    """Print client/plugin versions, installed plugin path and update command."""
    from sketchup_mcp import __version__ as client_version
    from sketchup_mcp import compat

    print(f"client: sketchup-mcp2 v{client_version} (needs plugin v{compat.MIN_RUBY} or newer)")
    plugins = compat.installed_plugin_dir()
    if plugins is None:
        print("installed plugin: not found (set SKETCHUP_PLUGINS_DIR to point at Plugins)")
    else:
        version = compat.installed_plugin_version(plugins)
        print(f"installed plugin: {plugins / 'mcp_for_sketchup'} "
              f"(version {version or 'unknown'})")
    status = 0
    try:
        result = asyncio.run(_call("get_version", {}))
        content = result.get("content") if isinstance(result, dict) else None
        if isinstance(content, list) and content and isinstance(content[0], dict) \
                and "text" in content[0]:
            text = content[0]["text"]
        else:
            text = json.dumps(result, ensure_ascii=False)
        try:
            payload = json.loads(text)
            if isinstance(payload, dict) and "ruby_version" in payload:
                print(f"live plugin: v{payload.get('ruby_version')} "
                      f"(needs client v{payload.get('min_compatible_python')} or newer)")
            else:
                print(f"live plugin: {text}")
        except (TypeError, json.JSONDecodeError):
            print(f"live plugin: {text}")
    except (ConnectionError, OSError) as exc:
        print(f"live plugin: unreachable ({exc})")
        status = 1
    except SketchUpError as exc:
        print(f"live plugin: {exc}")
        status = 1
    print("update installed plugin: rake plugin:build plugin:install (then restart SketchUp)")
    return status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Directly call one sketchup-mcp2 MCP tool, without an MCP client.")
    parser.add_argument("tool", nargs="?",
                        help="Wire tool name, e.g. get_model_info or list_components")
    parser.add_argument("--args", default="{}",
                        help="JSON object with the tool arguments (default: {})")
    parser.add_argument("--args-file",
                        help="UTF-8 JSON file with the tool arguments (use this on Windows shells "
                             "that mangle quoted JSON)")
    parser.add_argument("--raw", action="store_true",
                        help="Print the whole MCP result envelope instead of its text")
    parser.add_argument("--doctor", action="store_true",
                        help="Print client/plugin versions, installed plugin path and update command")
    ns = parser.parse_args()
    if ns.doctor:
        return _doctor()
    if not ns.tool:
        parser.error("tool is required unless --doctor is used")

    try:
        if ns.args_file:
            arguments = json.loads(Path(ns.args_file).read_text(encoding="utf-8-sig"))
        else:
            arguments = json.loads(ns.args)
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"arguments are not valid JSON: {exc}")
    if not isinstance(arguments, dict):
        parser.error("arguments must be a JSON object")

    try:
        result = asyncio.run(_call(ns.tool, arguments))
    except (ConnectionError, OSError) as exc:
        print(f"SketchUp unreachable: {exc}", file=sys.stderr)
        return 2
    except SketchUpError as exc:
        print(f"SketchUp error: {exc}", file=sys.stderr)
        return 1

    if ns.raw:
        print(json.dumps(result, ensure_ascii=False))
        return 0

    content = result.get("content") if isinstance(result, dict) else None
    if isinstance(content, list) and content and isinstance(content[0], dict) \
            and "text" in content[0]:
        print(content[0]["text"])
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
