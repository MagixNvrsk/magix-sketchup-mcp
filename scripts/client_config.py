#!/usr/bin/env python
"""Generate or check an MCP client configuration for magix-sketchup-mcp.

The generator never embeds the token value: it writes a reference to
%APPDATA%\\MCPforSketchUp\\auth_token (or the platform equivalent) so the
token stays in the plugin's own file. Config files are always written as
UTF-8 without BOM -- PowerShell 5.1's Set-Content -Encoding UTF8 adds
EF BB BF and clients silently ignore such a file.

Usage:
  python scripts/client_config.py --client multitool
  python scripts/client_config.py --client multitool --out sketchup-mcp.json
  python scripts/client_config.py --client opencode --out opencode.fragment.json
  python scripts/client_config.py --client claude --out .mcp.json
  python scripts/client_config.py --client codex --out codex.mcp.json
  python scripts/client_config.py --client manual
  python scripts/client_config.py --client multitool --check --config path.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

CLIENT_CHOICES = ("multitool", "opencode", "claude", "codex", "manual")
TOKEN_PLACEHOLDER_PREFIX = "<token from "
TOKEN_PLACEHOLDER_SUFFIX = ">"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9876
DEFAULT_TIMEOUT_SEC = 90


def _configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def _home_appdata(env: dict[str, str] | None = None) -> Path:
    env = env or os.environ
    if os.name == "nt":
        return Path(env.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path.home() / ".config"


def token_file_path(env: dict[str, str] | None = None) -> Path:
    return _home_appdata(env) / "MCPforSketchUp" / "auth_token"


def _display_token_path(env: dict[str, str] | None = None) -> str:
    env = env or os.environ
    if os.name == "nt":
        return r"%APPDATA%\MCPforSketchUp\auth_token"
    if sys.platform == "darwin":
        return "~/Library/Application Support/MCPforSketchUp/auth_token"
    return "~/.config/MCPforSketchUp/auth_token"


def _exe_path(root: Path = ROOT) -> Path:
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "magix-sketchup-mcp.exe"
    return root / ".venv" / "bin" / "magix-sketchup-mcp"


def _token_placeholder() -> str:
    return f"{TOKEN_PLACEHOLDER_PREFIX}{_display_token_path()}{TOKEN_PLACEHOLDER_SUFFIX}"


def _environment(host: str, port: int, timeout_sec: int) -> dict[str, str]:
    return {
        "SKETCHUP_MCP_TOKEN": _token_placeholder(),
        "SKETCHUP_MCP_HOST": host,
        "SKETCHUP_MCP_PORT": str(port),
        "SKETCHUP_MCP_TIMEOUT": str(timeout_sec),
    }


def build_config(
    client: str,
    *,
    exe_path: Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Return the JSON snippet for one client (never contains the token)."""
    if client not in CLIENT_CHOICES:
        raise ValueError(f"unknown client {client!r}; choose from {', '.join(CLIENT_CHOICES)}")
    exe = str((exe_path or _exe_path()).resolve())
    env = _environment(host, port, timeout_sec)
    if client in ("multitool", "opencode"):
        # OpenCode / Multitool schema: type=local, command is an argv array.
        # The path itself carries no quote characters; an array item is the
        # direct executable path, not a shell command line.
        return {
            "mcp": {
                "sketchup": {
                    "type": "local",
                    "command": [exe],
                    "environment": env,
                    "enabled": True,
                    "timeout": timeout_sec * 1000,
                }
            }
        }
    if client in ("claude", "codex", "manual"):
        # Generic mcpServers shape; Codex's plugin format also uses mcpServers.
        return {
            "mcpServers": {
                "sketchup": {
                    "command": exe,
                    "args": [],
                    "env": env,
                    "enabled": True,
                    "timeout": timeout_sec * 1000,
                }
            }
        }
    raise AssertionError(client)


def render_json(config: dict[str, Any]) -> str:
    # ensure_ascii=False keeps Cyrillic paths readable; write_bytes below
    # guarantees UTF-8 without BOM on every platform.
    return json.dumps(config, ensure_ascii=False, indent=2) + "\n"


def write_config(path: Path, text: str) -> None:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _extract_server(config: Any) -> tuple[dict[str, Any] | None, str]:
    if not isinstance(config, dict):
        return None, "root must be a JSON object"
    if isinstance(config.get("mcp"), dict):
        server = config["mcp"].get("sketchup")
        if isinstance(server, dict):
            return server, "mcp.sketchup"
    if isinstance(config.get("mcpServers"), dict):
        server = config["mcpServers"].get("sketchup")
        if isinstance(server, dict):
            return server, "mcpServers.sketchup"
    if "command" in config or "environment" in config or "env" in config:
        return config, "root"
    return None, "no mcp.sketchup, mcpServers.sketchup or root server object found"


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def _check_token_file(token_path: Path) -> str | None:
    try:
        value = token_path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    return value or None


def _read_versions() -> tuple[str | None, str | None, str | None]:
    repo_version = None
    try:
        repo_version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    installed_version = None
    try:
        from sketchup_mcp import compat  # type: ignore
        installed_version = compat.installed_plugin_version()
    except Exception:  # noqa: BLE001
        pass
    return repo_version, installed_version, None


def check_config(
    config_path: Path,
    *,
    token_path: Path | None = None,
    expected_exe: Path | None = None,
) -> tuple[bool, list[str]]:
    """Validate a config file; return (ok, lines). Never prints token values."""
    lines: list[str] = []
    ok = True
    path = Path(config_path).expanduser()

    def fail(message: str) -> None:
        nonlocal ok
        ok = False
        lines.append(f"FAIL: {message}")

    def warn(message: str) -> None:
        lines.append(f"WARN: {message}")

    def good(message: str) -> None:
        lines.append(f"OK: {message}")

    if not path.is_file():
        fail(f"config file not found: {path}")
        return False, lines
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        fail("UTF-8 BOM EF BB BF present; rewrite as UTF-8 without BOM "
             "(Python encoding='utf-8' or PowerShell [Text.UTF8Encoding]::new($false))")
        raw = raw[3:]
    else:
        good("encoding: no BOM")
    try:
        config = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"not valid UTF-8 JSON: {exc}")
        return False, lines

    server, where = _extract_server(config)
    if server is None:
        fail(where)
        return False, lines
    good(f"server block: {where}")

    command = server.get("command")
    command_items = _strings(command)
    if not command_items:
        fail("command is missing or empty")
        exe_text = ""
    else:
        exe_text = command_items[0]
        if '"' in exe_text or exe_text != exe_text.strip():
            fail(f"command contains literal quote characters or outer whitespace: {exe_text!r}; "
                 "use the direct executable path without quotes")
        else:
            good("command: no quote characters")
        exe = Path(exe_text).expanduser()
        if not exe.is_file():
            fail(f"command path does not exist: {exe_text}; run scripts\\bootstrap.ps1")
        else:
            good(f"command path exists: {exe}")
        if expected_exe is not None and exe.resolve() != expected_exe.resolve():
            warn(f"command points to {exe}, expected {expected_exe.resolve()}")
    env = server.get("environment")
    if not isinstance(env, dict):
        env = server.get("env") if isinstance(server.get("env"), dict) else {}
    token_value = env.get("SKETCHUP_MCP_TOKEN") if isinstance(env, dict) else None
    token_path = token_path or token_file_path()
    actual = _check_token_file(token_path)
    if not isinstance(token_value, str) or not token_value.strip():
        fail(f"environment.SKETCHUP_MCP_TOKEN is missing; put the token from {token_path} there")
    elif token_value.strip().startswith(TOKEN_PLACEHOLDER_PREFIX) and token_value.strip().endswith(TOKEN_PLACEHOLDER_SUFFIX):
        fail(f"environment.SKETCHUP_MCP_TOKEN is a placeholder; replace it with the value from {token_path}")
    elif actual is None:
        warn(f"token file not found ({token_path}); cannot compare SKETCHUP_MCP_TOKEN")
    elif token_value.strip() != actual:
        fail(f"environment.SKETCHUP_MCP_TOKEN does not match {token_path}; copy the current token again")
    else:
        good(f"environment.SKETCHUP_MCP_TOKEN matches {token_path.name} (value hidden)")

    for key, expected in (
        ("SKETCHUP_MCP_HOST", DEFAULT_HOST),
        ("SKETCHUP_MCP_PORT", str(DEFAULT_PORT)),
        ("SKETCHUP_MCP_TIMEOUT", str(DEFAULT_TIMEOUT_SEC)),
    ):
        found = env.get(key) if isinstance(env, dict) else None
        if found is None:
            warn(f"{key} is not set (default {expected} is used)")
        elif str(found) != expected:
            warn(f"{key}={found!r} differs from expected {expected!r}")
        else:
            good(f"{key}={found}")

    repo_version, installed_version, _ = _read_versions()
    if repo_version and installed_version:
        if repo_version == installed_version:
            good(f"versions match: client/repo {repo_version}, installed plugin {installed_version}")
        else:
            fail(f"version mismatch: client/repo {repo_version}, installed plugin {installed_version}; "
                 "run scripts\\bootstrap.ps1 to update the extension")
    elif installed_version is None:
        warn("installed SketchUp extension version not found; cannot compare versions")
    else:
        warn(f"client version not found; installed plugin {installed_version}")

    return ok, lines


def _default_config_path(client: str) -> Path:
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    if client == "multitool":
        candidates = [home / ".config" / "gigatool" / "opencode.json",
                      local / "gigatool" / "opencode.json"]
    elif client == "opencode":
        candidates = [home / ".config" / "opencode" / "opencode.json",
                      home / ".config" / "opencode" / "opencode.jsonc"]
    elif client == "claude":
        candidates = [Path.cwd() / ".mcp.json"]
    elif client == "codex":
        candidates = [Path.cwd() / ".mcp.json", Path.cwd() / "codex.mcp.json"]
    else:
        candidates = []
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else Path("mcp.json")


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", choices=CLIENT_CHOICES, help="Target MCP client")
    parser.add_argument("--out", type=Path, help="Write config to this file (UTF-8 without BOM)")
    parser.add_argument("--check", action="store_true", help="Check an existing config")
    parser.add_argument("--config", type=Path, help="Config file to check (with --check)")
    parser.add_argument("--token-file", type=Path, help="auth_token path for --check")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--timeout-sec", type=int, default=DEFAULT_TIMEOUT_SEC)
    parser.add_argument("--exe", type=Path, help="Override the .venv executable path")
    args = parser.parse_args(argv)

    if args.check:
        client = args.client or "multitool"
        config_path = args.config or _default_config_path(client)
        ok, lines = check_config(config_path, token_path=args.token_file,
                                 expected_exe=args.exe or _exe_path())
        print(f"Config: {config_path}")
        for line in lines:
            print(line)
        if ok:
            print("VERDICT: OK")
        else:
            print("VERDICT: FAIL - fix the FAIL lines above, then restart the MCP client")
        return 0 if ok else 1

    if not args.client:
        parser.error("--client is required unless --check is used")
    if args.timeout_sec <= 0:
        parser.error("--timeout-sec must be > 0")
    if not (1 <= args.port <= 65535):
        parser.error("--port must be in 1..65535")
    exe = args.exe or _exe_path()
    config = build_config(args.client, exe_path=exe, host=args.host,
                          port=args.port, timeout_sec=args.timeout_sec)
    text = render_json(config)
    if args.out:
        write_config(args.out, text)
        print(f"Wrote {args.out.resolve()} (UTF-8 without BOM)")
        print("Token value is not embedded: replace the <token from ...> placeholder with "
              f"the contents of {token_file_path()} or use the client GUI.")
        print("Restart the MCP client if it is already running; an open client picks up "
              "the new configuration only after a restart.")
    else:
        sys.stdout.write(text)
        sys.stdout.write("\n# Restart the MCP client after saving this config; token placeholder: "
                         f"{_display_token_path()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
