"""R3: get_guide tool and the sketchup://guide/{topic} MCP resource.

The guides are read from the generated snapshot of knowledge/*.md; these
tests pin that the index lists every topic, a topic returns the exact
Markdown of its source file, and unknown topics list what exists.
"""
import json
from pathlib import Path

import pytest
from mcp.types import CallToolResult

from sketchup_mcp import guides
from sketchup_mcp.app import mcp

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"


def _source(name: str) -> str:
    return (KNOWLEDGE / name).read_text(encoding="utf-8")


async def test_index_lists_all_ten_knowledge_topics():
    from sketchup_mcp.tools import get_guide

    payload = json.loads(await get_guide(ctx=None))  # type: ignore[arg-type]
    files = sorted(p.stem for p in KNOWLEDGE.glob("*.md") if p.name != "INDEX.md")
    assert payload["count"] == len(files) == 16
    assert "ruby_api" in payload["topics"][-1]["topic"] or "ruby_api" in [r["topic"] for r in payload["topics"]]
    assert [row["topic"] for row in payload["topics"]] == files
    for row in payload["topics"]:
        assert row["title"]
        assert row["summary"]
        assert isinstance(row["checked"], bool)
        assert isinstance(row["triggers"], list) and row["triggers"]


async def test_topic_returns_the_source_markdown():
    from sketchup_mcp.tools import get_guide

    text = await get_guide(ctx=None, topic="roof")  # type: ignore[arg-type]
    assert text == _source("roof.md")
    assert "# Roof structure and penetrations" in text
    assert "kb-meta" in text


async def test_topic_accepts_md_suffix_and_case():
    from sketchup_mcp.tools import get_guide

    expected = await get_guide(ctx=None, topic="roof")  # type: ignore[arg-type]
    assert await get_guide(ctx=None, topic="roof.md") == expected  # type: ignore[arg-type]
    assert await get_guide(ctx=None, topic="Roof.MD") == expected  # type: ignore[arg-type]


async def test_unknown_topic_is_an_error_listing_available_topics():
    from sketchup_mcp.tools import get_guide

    result = await get_guide(ctx=None, topic="nope")  # type: ignore[arg-type]
    assert isinstance(result, CallToolResult)
    assert result.isError is True
    text = result.content[0].text
    assert "unknown guide topic" in text
    for topic in guides.topic_ids():
        assert topic in text


async def test_guide_resource_serves_the_same_markdown():
    contents = list(await mcp.read_resource("sketchup://guide/roof"))
    assert len(contents) == 1
    assert contents[0].mime_type == "text/markdown"
    assert contents[0].content == _source("roof.md")
    templates = await mcp.list_resource_templates()
    assert "sketchup://guide/{topic}" in [t.uriTemplate for t in templates]


async def test_guide_resource_rejects_an_unknown_topic():
    with pytest.raises(ValueError, match="available"):
        await mcp.read_resource("sketchup://guide/nope")


def test_generated_guides_match_the_knowledge_files():
    for path in sorted(KNOWLEDGE.glob("*.md")):
        if path.name == "INDEX.md":
            continue
        entry = guides.GUIDES[path.stem]
        assert entry["body"] == _source(path.name)
        meta = json.loads(entry["body"].split("<!-- kb-meta", 1)[1].split("-->", 1)[0])
        assert entry["title"] == meta["title"]
        assert entry["checked"] is meta["checked"]
        assert entry["triggers"] == meta["triggers"]

