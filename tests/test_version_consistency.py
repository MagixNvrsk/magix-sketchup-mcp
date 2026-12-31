"""Version consistency across the repo and installed-plugin diagnostics."""
import re
from pathlib import Path

import pytest

from sketchup_mcp import __version__, compat

pytestmark = pytest.mark.checkout

ROOT = Path(__file__).resolve().parent.parent


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_release_version_matches_every_release_field():
    version = _read("VERSION").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"VERSION must be X.Y.Z, got {version!r}"
    assert __version__ == version

    pyproject = _read("pyproject.toml")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject)
    assert match and match.group(1) == version, "pyproject.toml version differs from VERSION"

    loader = _read("mcp_for_sketchup/mcp_for_sketchup.rb")
    match = re.search(r"ext\.version\s*=\s*'([^']+)'", loader)
    assert match and match.group(1) == version, "loader ext.version differs from VERSION"

    ruby_compat = _read("mcp_for_sketchup/mcp_for_sketchup/core/compat.rb")
    match = re.search(r'SERVER_VERSION\s*=\s*"([^"]+)"', ruby_compat)
    assert match and match.group(1) == version, "core/compat.rb SERVER_VERSION differs from VERSION"

    # package.rb reads the repo-root VERSION instead of keeping its own copy.
    package = _read("mcp_for_sketchup/package.rb")
    assert "VERSION_FILE" in package and "VERSION" in package
    assert not re.search(r"^VERSION\s*=\s*['\"]\d+\.\d+\.\d+['\"]", package, re.M), \
        "package.rb must not hard-code its own VERSION literal"


def test_compatibility_floors_are_valid_and_not_above_the_release():
    version = _read("VERSION").strip()
    ruby_compat = _read("mcp_for_sketchup/mcp_for_sketchup/core/compat.rb")
    match = re.search(r'MIN_PYTHON\s*=\s*"([^"]+)"', ruby_compat)
    assert match, "MIN_PYTHON missing from core/compat.rb"
    for label, value in (("MIN_RUBY", compat.MIN_RUBY), ("MIN_PYTHON", match.group(1))):
        parsed = compat.parse(value)
        assert parsed <= compat.parse(version), \
            f"{label} {value} must not be newer than release VERSION {version}"


def test_installed_plugin_diagnostics_and_error_hint(tmp_path, monkeypatch):
    (tmp_path / "mcp_for_sketchup.rb").write_text(
        "ext.version = '0.7.0'\n", encoding="utf-8")
    monkeypatch.setenv("SKETCHUP_PLUGINS_DIR", str(tmp_path))
    assert compat.installed_plugin_dir() == tmp_path
    assert compat.installed_plugin_version() == "0.7.0"
    message = compat._msg_ruby_too_old("0.0.1")
    assert "Installed plugin directory" in message
    assert str(tmp_path) in message
    assert "rake plugin:install" in message
