"""Python stdlib .rbz builder tests."""
from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_build_plugin_creates_rbz_with_root_loader_and_version(tmp_path):
    out = tmp_path / "plugin.rbz"
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_plugin.py"),
                          "--output", str(out)], capture_output=True, text=True, check=True)
    assert out.is_file() and res.stdout.strip().endswith("plugin.rbz")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    with zipfile.ZipFile(out) as zf:
        entries = [e for e in zf.namelist() if not e.endswith("/")]
        roots = {e.split("/", 1)[0] for e in entries}
        assert roots == {"mcp_for_sketchup.rb", "mcp_for_sketchup"}
        assert "mcp_for_sketchup/handlers/shell.rb" in entries
        assert "mcp_for_sketchup/handlers/lathe.rb" in entries
        assert not any(e.lower().endswith(".rbz") for e in entries)
        loader = zf.read("mcp_for_sketchup.rb").decode("utf-8")
        assert re.search(rf"ext\.version\s*=\s*'{re.escape(version)}'", loader)


def test_release_workflow_requires_tag_version_and_signed_draft_policy():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "tags: ['v*']" in wf
    assert "Check tag matches VERSION" in wf
    assert "build_plugin.py" in wf
    assert "--draft" in wf
    assert "-unsigned.rbz" in wf
