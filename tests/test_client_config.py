"""Tests for scripts/client_config.py (no SketchUp or network needed)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "client_config.py"


def _load():
    spec = importlib.util.spec_from_file_location("client_config", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_generated_configs_have_no_token_and_no_quotes_around_command():
    cc = _load()
    token = "a" * 64
    for client in ("multitool", "opencode", "claude", "codex", "manual"):
        config = cc.build_config(client, exe_path=Path(r"C:\tools\venv\Scripts\magix-sketchup-mcp.exe"))
        text = json.dumps(config)
        assert token not in text
        server_block = config.get("mcp", {}).get("sketchup") if client in ("multitool", "opencode") else config["mcpServers"]["sketchup"]
        token_ref = (server_block.get("environment") or server_block.get("env"))["SKETCHUP_MCP_TOKEN"]
        assert "MCPforSketchUp" in token_ref and "auth_token" in token_ref
        command = server_block["command"]
        values = command if isinstance(command, list) else [command]
        assert len(values) == 1
        assert values[0].endswith("magix-sketchup-mcp.exe")
        assert all('"' not in value for value in values)
        env = server_block.get("environment") or server_block.get("env")
        assert env["SKETCHUP_MCP_HOST"] == "127.0.0.1"
        assert env["SKETCHUP_MCP_PORT"] == "9876"
        assert env["SKETCHUP_MCP_TIMEOUT"] == "90"
        assert server_block["enabled"] is True


def test_generated_file_is_utf8_without_bom(tmp_path):
    out = tmp_path / "sketchup-mcp.json"
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--client", "multitool", "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert res.returncode == 0, res.stderr
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    config = json.loads(raw.decode("utf-8"))
    assert Path(config["mcp"]["sketchup"]["command"][0]).name.startswith("magix-sketchup-mcp")
    assert "restart" in res.stdout.lower()


def _write_config(tmp_path, payload, *, bom=False, token="b" * 64):
    token_file = tmp_path / "auth_token"
    token_file.write_text(token, encoding="utf-8")
    exe = tmp_path / "magix-sketchup-mcp.exe"
    exe.write_text("stub", encoding="utf-8")
    cfg = tmp_path / "config.json"
    data = payload(exe, token)
    raw = json.dumps(data).encode("utf-8")
    if bom:
        raw = b"\xef\xbb\xbf" + raw
    cfg.write_bytes(raw)
    return cfg, token_file, exe


def test_check_passes_valid_config_and_hides_token(tmp_path, monkeypatch):
    cc = _load()
    monkeypatch.setattr(cc, "_read_versions", lambda: ("0.26.0", "0.26.0", None))
    token = "c" * 64
    cfg, token_file, exe = _write_config(
        tmp_path,
        lambda exe, tok: {"mcp": {"sketchup": {
            "type": "local", "command": [str(exe)],
            "environment": {"SKETCHUP_MCP_TOKEN": tok, "SKETCHUP_MCP_HOST": "127.0.0.1",
                            "SKETCHUP_MCP_PORT": "9876", "SKETCHUP_MCP_TIMEOUT": "90"},
            "enabled": True}}},
        token=token,
    )
    ok, lines = cc.check_config(cfg, token_path=token_file, expected_exe=exe)
    assert ok, lines
    joined = "\n".join(lines)
    assert token not in joined
    assert "no BOM" in joined
    assert "matches auth_token" in joined


def test_check_detects_bom_literal_quotes_missing_path_and_wrong_token(tmp_path):
    cc = _load()
    token = "d" * 64
    cfg, token_file, exe = _write_config(
        tmp_path,
        lambda exe, tok: {"mcp": {"sketchup": {
            "type": "local", "command": ['"' + str(exe) + '"'],
            "environment": {"SKETCHUP_MCP_TOKEN": "0" * 64},
            "enabled": True}}},
        bom=True, token=token,
    )
    ok, lines = cc.check_config(cfg, token_path=token_file, expected_exe=exe)
    assert not ok
    joined = "\n".join(lines)
    assert "BOM EF BB BF" in joined
    assert "quote" in joined.lower()
    assert "does not match" in joined
    missing = tmp_path / "missing.json"
    ok2, lines2 = cc.check_config(missing, token_path=token_file)
    assert not ok2 and "not found" in "\n".join(lines2)


def test_check_detects_missing_exe_and_placeholder_token(tmp_path):
    cc = _load()
    token = "e" * 64
    cfg, token_file, exe = _write_config(
        tmp_path,
        lambda exe, tok: {"mcpServers": {"sketchup": {
            "command": str(tmp_path / "nope.exe"),
            "env": {"SKETCHUP_MCP_TOKEN": "<token from %APPDATA%\\MCPforSketchUp\\auth_token>"},
        }}},
        token=token,
    )
    ok, lines = cc.check_config(cfg, token_path=token_file, expected_exe=exe)
    assert not ok
    joined = "\n".join(lines)
    assert "does not exist" in joined
    assert "placeholder" in joined
