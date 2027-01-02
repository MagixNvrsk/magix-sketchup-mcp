"""Tests for the lazy file-based knowledge base and short AGENTS core."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_kb():
    path = ROOT / "scripts" / "kb.py"
    spec = importlib.util.spec_from_file_location("kb", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_kb_check_passes():
    ok, detail = _load_kb().check()
    assert ok, detail
    assert "16 topics" in detail


def test_agents_core_is_short_and_lazy():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 80
    assert "knowledge/INDEX.md" in text
    assert "docs/knowledge-base.md" in text
    assert "Do not read all reference files" in text
    assert "scripts/kb.py get" in text


def test_topics_metadata_and_checked_rules_only():
    kb = _load_kb()
    topics = kb.load_topics()
    for required in ("solid_modeling", "roof", "walls", "openings", "foundation",
                     "site", "floors", "heating", "loads", "textures"):
        assert required in topics
    for topic_id, (path, meta) in topics.items():
        assert meta["id"] == topic_id
        assert path.name == f"{topic_id}.md"
        assert meta["triggers"]
        assert meta["sources"]
        if meta["checked"] is False:
            assert meta["rules"] == {}, f"unchecked topic {topic_id} must not define rules"
        else:
            assert any(s.get("checked") is True for s in meta["sources"])
    roof_rules = topics["roof"][1]["rules"]
    assert roof_rules["bearing_tolerance_mm"] == 5.0
    assert roof_rules["ridge_tolerance_mm"] == 5.0
    assert roof_rules["hip_corner_tolerance_mm"] == 5.0
    assert topics["walls"][1]["rules"]["wall_top_tolerance_mm"] == 5.0
    solid_rules = topics["solid_modeling"][1]["rules"]
    assert solid_rules["overlap_tolerance_mm"] == 0.01
    assert solid_rules["overlap_volume_mm3_max"] == 0.0
    assert solid_rules["default_arch_joint_mm"] == 8.0


def test_cli_topics_get_and_rules(capsys):
    kb = _load_kb()
    assert kb.main(["topics"]) == 0
    out = capsys.readouterr().out
    assert "roof\tchecked" in out
    assert "foundation\tunchecked" in out
    assert kb.main(["rules", "roof"]) == 0
    rules = json.loads(capsys.readouterr().out)
    assert rules["checked"] is True
    assert rules["rules"]["bearing_tolerance_mm"] == 5.0
    assert kb.main(["rules", "foundation"]) == 0
    unchecked = json.loads(capsys.readouterr().out)
    assert unchecked == {"topic": "foundation", "checked": False, "rules": {}}
    assert kb.main(["get", "roof"]) == 0
    assert "# Roof structure and penetrations" in capsys.readouterr().out

