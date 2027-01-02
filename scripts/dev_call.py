#!/usr/bin/env python
"""Call magix-sketchup-mcp tools directly from the shell, bypassing an MCP client.

Usage (from the fork root):

    uv run python scripts/dev_call.py get_model_info
    uv run python scripts/dev_call.py chamfer_edge --args '{"id": "5", "distance": 2}'
    uv run python scripts/dev_call.py list_components --args '{"limit": 5}'
    uv run python scripts/dev_call.py get_viewport_screenshot --out shot.png
    uv run python scripts/dev_call.py list
    uv run python scripts/dev_call.py --doctor
    uv run python scripts/dev_call.py --batch-file calls.jsonl

Tool names may be MCP names (chamfer_edge, fillet_edge, export_scene) or wire
names (chamfer_edges, fillet_edges, export); MCP names are mapped through
annotations.WIRE_NAMES. ``--batch-file`` runs JSONL entries
(``{"tool": "...", "arguments": {...}}``) over one connection.
"""
import argparse
import asyncio
import base64
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp import config  # noqa: E402
from sketchup_mcp.annotations import TOOL_ANNOTATIONS, WIRE_NAMES  # noqa: E402
from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402


def _configure_utf8() -> None:
    """Windows consoles often default to cp1251/cp866; keep Cyrillic output intact."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def _local_token_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path.home() / ".config"
    return base / "MCPforSketchUp" / "auth_token"


def _read_token_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SystemExit(f"cannot read token file {path}: {exc}") from None


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a number of seconds, got {value!r}") from None
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError(f"must be a finite number > 0, got {value!r}")
    return number


def _apply_options(ns: argparse.Namespace) -> None:
    """Apply CLI overrides after config import; never print the token."""
    if getattr(ns, "timeout", None) is not None:
        config.TIMEOUT = ns.timeout
    token = None
    if getattr(ns, "token_file", None):
        token = _read_token_file(Path(ns.token_file).expanduser())
    elif getattr(ns, "use_local_token", False):
        path = _local_token_path()
        token = _read_token_file(path)
    if token is not None:
        if not token:
            raise SystemExit("token file is empty")
        config.TOKEN = token


def _token_status() -> str:
    if config.TOKEN:
        return "set"
    local = _local_token_path()
    if local.exists():
        return f"not set in env (local token file exists: {local}; use --use-local-token)"
    return "missing (set SKETCHUP_MCP_TOKEN or pass --use-local-token)"


def _resolve_tool(name: str) -> str:
    return WIRE_NAMES.get(name, name) if name in TOOL_ANNOTATIONS else name


def _extract_text(result: dict) -> str:
    content = result.get("content") if isinstance(result, dict) else None
    if isinstance(content, list) and content and isinstance(content[0], dict) \
            and "text" in content[0]:
        return content[0]["text"]
    return json.dumps(result, ensure_ascii=False)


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

    print(f"client: magix-sketchup-mcp v{client_version} (needs plugin v{compat.MIN_RUBY} or newer)")
    print(f"target: {config.HOST}:{config.PORT} (timeout {config.TIMEOUT:g}s)")
    print(f"token: {_token_status()}")
    print("tool names: run --list (server key is sketchup; tool names have no sketchup_ prefix)")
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
        text = _extract_text(result)
        try:
            payload = json.loads(text)
            if isinstance(payload, dict) and "ruby_version" in payload:
                print(f"live plugin: v{payload.get('ruby_version')} "
                      f"(needs client v{payload.get('min_compatible_python')} or newer)")
                caps = payload.get("capabilities")
                if isinstance(caps, list):
                    print("capabilities: " + (", ".join(str(c) for c in caps) if caps else "(none)"))
                else:
                    print("capabilities: not reported by plugin (update the SketchUp extension)")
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


def _list_tools() -> int:
    for name in sorted(TOOL_ANNOTATIONS):
        wire = WIRE_NAMES.get(name, name)
        suffix = f" -> wire: {wire}" if wire != name else ""
        print(f"{name}{suffix}")
    return 0


def _write_out(path: str, text: str) -> None:
    target = Path(path)
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        payload = None
    if isinstance(payload, dict) and isinstance(payload.get("png_base64"), str):
        data = base64.b64decode(payload["png_base64"])
        target.write_bytes(data)
        print(f"wrote {len(data)} bytes to {target}")
        meta = {k: v for k, v in payload.items() if k != "png_base64"}
        print(json.dumps(meta, ensure_ascii=False))
    else:
        target.write_text(text, encoding="utf-8")
        print(f"wrote {len(text)} chars to {target}")


async def _run_batch_file(path: str, raw: bool) -> int:
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    connection = await get_connection()
    failures = 0
    try:
        for lineno, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"[{lineno}] invalid JSON: {exc}", file=sys.stderr)
                failures += 1
                continue
            if not isinstance(item, dict) or not isinstance(item.get("tool"), str):
                print(f"[{lineno}] expected {{\"tool\": ..., \"arguments\": {{...}}}}", file=sys.stderr)
                failures += 1
                continue
            tool = _resolve_tool(item["tool"])
            arguments = item.get("arguments") or {}
            try:
                result = await connection.send_command(tool, arguments)
                text = json.dumps(result, ensure_ascii=False) if raw else _extract_text(result)
                print(f"[{lineno}] {tool}: {text}")
            except SketchUpError as exc:
                print(f"[{lineno}] {tool}: ERROR {exc}", file=sys.stderr)
                failures += 1
    finally:
        await close_connection()
    return 1 if failures else 0


def main() -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(
        description="Directly call magix-sketchup-mcp tools, without an MCP client.")
    parser.add_argument("tool", nargs="?",
                        help="MCP or wire tool name, e.g. get_model_info or chamfer_edge")
    parser.add_argument("--args", default="{}",
                        help="JSON object with the tool arguments (default: {})")
    parser.add_argument("--args-file",
                        help="UTF-8 JSON file with the tool arguments (use this on Windows shells "
                             "that mangle quoted JSON)")
    parser.add_argument("--raw", action="store_true",
                        help="Print the whole MCP result envelope instead of its text")
    parser.add_argument("--doctor", action="store_true",
                        help="Print client/plugin versions, installed plugin path and update command")
    parser.add_argument("--list", action="store_true",
                        help="List MCP tool names (and wire names where they differ)")
    parser.add_argument("--out", metavar="FILE",
                        help="Write screenshot PNG (png_base64) or text response to FILE")
    parser.add_argument("--batch-file", metavar="JSONL",
                        help="Run one JSON call per line over a single connection")
    parser.add_argument("--timeout", type=_positive_float, metavar="SECONDS",
                        help="Override SKETCHUP_MCP_TIMEOUT for this invocation")
    parser.add_argument("--token-file", metavar="FILE",
                        help="Read MCP token from FILE (never printed; prefer --use-local-token)")
    parser.add_argument("--use-local-token", action="store_true",
                        help="Read the local plugin token from MCPforSketchUp/auth_token")
    ns = parser.parse_args()
    _apply_options(ns)
    if ns.doctor:
        return _doctor()
    if ns.list:
        return _list_tools()
    if ns.batch_file:
        try:
            return asyncio.run(_run_batch_file(ns.batch_file, ns.raw))
        except (ConnectionError, OSError) as exc:
            print(f"SketchUp unreachable: {exc}", file=sys.stderr)
            return 2
    if not ns.tool:
        parser.error("tool is required unless --doctor/--list/--batch-file is used")

    try:
        if ns.args_file:
            arguments = json.loads(Path(ns.args_file).read_text(encoding="utf-8-sig"))
        else:
            arguments = json.loads(ns.args)
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"arguments are not valid JSON: {exc}")
    if not isinstance(arguments, dict):
        parser.error("arguments must be a JSON object")

    tool = _resolve_tool(ns.tool)
    try:
        result = asyncio.run(_call(tool, arguments))
    except (ConnectionError, OSError) as exc:
        print(f"SketchUp unreachable: {exc}", file=sys.stderr)
        return 2
    except SketchUpError as exc:
        print(f"SketchUp error: {exc}", file=sys.stderr)
        return 1

    if ns.out:
        text = _extract_text(result)
        _write_out(ns.out, text)
        return 0
    if ns.raw:
        print(json.dumps(result, ensure_ascii=False))
        return 0
    print(_extract_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
