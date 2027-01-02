"""DX bootstrap tests: syntax and contract markers for scripts/bootstrap.ps1."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bootstrap.ps1"


def test_bootstrap_exists_and_covers_required_steps():
    text = SCRIPT.read_text(encoding="utf-8")
    for token in (
        "SketchUp.exe",
        "Get-SketchUpSurvey",
        "gh release download",
        "signed",
        "unsigned",
        "install_plugin.ps1",
        "uv venv",
        "uv pip install",
        ".python-version",
        "SKETCHUP_MCP_AUTOSTART",
        "Test-TcpPort",
        "magix-sketchup-mcp",
        "dev_call.py",
        "--doctor",
        "get_model_info",
        "client_config.py",
        "[switch]$Check",
    ):
        assert token in text, f"bootstrap.ps1 is missing {token!r}"


def test_bootstrap_rejects_python_outside_classifiers():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "Programming Language :: Python" in text or "Python\\s*::\\s*3" in text
    assert "not in pyproject classifiers" in text
    assert "uv venv --python" in text


@pytest.mark.skipif(shutil.which("powershell") is None, reason="Windows PowerShell not available")
def test_bootstrap_powershell_syntax_parses():
    check = (
        "$e=$null; [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{SCRIPT}', [ref]$null, [ref]$e) > $null; "
        "if ($e.Count -gt 0) { $e | ForEach-Object { Write-Error $_.Message }; exit 1 }"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", check],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert res.returncode == 0, res.stderr or res.stdout
