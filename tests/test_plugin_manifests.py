"""The Claude Code and Codex plugin manifests stay pinned to the package release.

Both integrations launch the MCP server through ``uvx --from sketchup-mcp2==<version>``.
The plugin's own ``version``, the launch pin and the package version in
``pyproject.toml`` must move together, or a client starts an older server than
the plugin advertises. The marketplaces must point at the plugin folders.
"""
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_PLUGIN = ROOT / "integrations" / "claude" / "sketchup-mcp2"
CODEX_PLUGIN = ROOT / "integrations" / "codex" / "plugins" / "sketchup-mcp2"


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _package_version() -> str:
    return _pyproject()["project"]["version"]


def _script_name() -> str:
    return next(iter(_pyproject()["project"]["scripts"]))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_package_script_is_the_manifest_command_target():
    assert _script_name() == "sketchup-mcp2"


def test_claude_plugin_version_matches_package():
    manifest = _read_json(CLAUDE_PLUGIN / ".claude-plugin" / "plugin.json")
    assert manifest["name"] == "sketchup-mcp2"
    assert manifest["version"] == _package_version()


def test_claude_mcp_server_runs_the_pinned_release():
    servers = _read_json(CLAUDE_PLUGIN / ".mcp.json")["mcpServers"]
    server = servers["sketchup-mcp2"]
    assert server["command"] == "uvx"
    assert server["args"] == ["--from", f"sketchup-mcp2=={_package_version()}", "sketchup-mcp2"]
    assert server["env"]["SKETCHUP_MCP_TOKEN"].startswith("${SKETCHUP_MCP_TOKEN")


def test_claude_marketplace_points_at_the_plugin():
    market = _read_json(ROOT / ".claude-plugin" / "marketplace.json")
    assert market["name"] == "sketchup-mcp2"
    entries = [p for p in market["plugins"] if p["name"] == "sketchup-mcp2"]
    assert entries, "marketplace has no sketchup-mcp2 plugin"
    target = (ROOT / entries[0]["source"]).resolve()
    assert target == CLAUDE_PLUGIN.resolve()
    assert (target / ".claude-plugin" / "plugin.json").is_file()
    assert (target / ".mcp.json").is_file()


def test_codex_plugin_version_matches_package_and_links_mcp():
    manifest = _read_json(CODEX_PLUGIN / ".codex-plugin" / "plugin.json")
    assert manifest["name"] == "sketchup-mcp2"
    assert manifest["version"] == _package_version()
    assert manifest["mcpServers"] == "./.mcp.json"
    assert (CODEX_PLUGIN / ".mcp.json").is_file()
    assert manifest["interface"]["displayName"]


def test_codex_mcp_server_runs_the_pinned_release():
    servers = _read_json(CODEX_PLUGIN / ".mcp.json")["mcpServers"]
    server = servers["sketchup-mcp2"]
    assert server["command"] == "uvx"
    assert server["args"] == ["--from", f"sketchup-mcp2=={_package_version()}", "sketchup-mcp2"]
    assert server["tool_timeout_sec"] == 600
    for var in ("SKETCHUP_MCP_TOKEN", "SKETCHUP_MCP_HOST", "SKETCHUP_MCP_PORT"):
        assert var in server["env_vars"]


def test_codex_marketplace_points_at_the_plugin():
    market = _read_json(
        ROOT / "integrations" / "codex" / ".agents" / "plugins" / "marketplace.json")
    entries = [p for p in market["plugins"] if p["name"] == "sketchup-mcp2"]
    assert entries
    target = (ROOT / "integrations" / "codex" / entries[0]["source"]["path"]).resolve()
    assert target == CODEX_PLUGIN.resolve()
    assert (target / ".codex-plugin" / "plugin.json").is_file()


def test_readmes_pin_the_release_version():
    version = _package_version()
    for readme in (CLAUDE_PLUGIN / "README.md", ROOT / "integrations" / "codex" / "README.md"):
        text = readme.read_text(encoding="utf-8")
        pins = re.findall(r"sketchup-mcp2==(\d+\.\d+\.\d+)", text)
        assert pins, f"{readme}: no sketchup-mcp2==<version> pin"
        assert all(pin == version for pin in pins), f"{readme}: pins {pins}, release {version}"
