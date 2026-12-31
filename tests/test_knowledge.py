"""Checks for the canonical knowledge base and generated MCP prompt."""
from pathlib import Path
import importlib.util
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_sync():
    path = ROOT / "scripts" / "knowledge_sync.py"
    spec = importlib.util.spec_from_file_location("knowledge_sync", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.mark.checkout
def test_knowledge_base_sync_and_invariants():
    ok, detail = _load_sync().check_knowledge()
    assert ok, detail


@pytest.mark.checkout
def test_root_entry_point_is_agents_only():
    assert (ROOT / "AGENTS.md").is_file()
    assert not (ROOT / "CLAUDE.md").exists()
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "docs/knowledge-base.md" in agents


@pytest.mark.checkout
def test_prompt_comes_from_knowledge_base():
    sync = _load_sync()
    kb = (ROOT / "docs" / "knowledge-base.md").read_text(encoding="utf-8")
    prompt = sync.extract_prompt_text(kb)
    from sketchup_mcp.strategy_prompt import STRATEGY_TEXT

    assert STRATEGY_TEXT == prompt
    assert len(prompt) > 2000


@pytest.mark.checkout
def test_old_reference_docs_are_thin_pointers():
    for rel in (
        "docs/mcp-extension-cheatsheet.md",
        "docs/sketchup-ruby-cookbook.md",
        "docs/project-map.md",
        "docs/live-testing.md",
        "docs/troubleshooting.md",
        "docs/playbooks/README.md",
        "docs/playbooks/new-mcp-tool.md",
        "docs/playbooks/geometry-operation.md",
        "docs/playbooks/benchmark-research.md",
        "docs/playbooks/report-document.md",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "knowledge-base.md" in text, rel
        assert len(text) < 1200, f"{rel} still contains migrated knowledge instead of a pointer"
