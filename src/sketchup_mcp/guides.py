"""Lazy knowledge-base guides over MCP (R3 or the blender-MCP adoption roadmap).

Every guide comes from ``knowledge/<topic>.md``; ``guides_data.py`` is the
generated copy (``scripts/knowledge_sync.py --write``) that ships in the
Python package, so an installed wheel serves the same text without a
repository checkout. The CLI ``scripts/kb.py`` stays the source-of-truth
tool for developers; this module only reads the generated snapshot.
"""
from __future__ import annotations

from typing import Any

from sketchup_mcp.app import mcp

try:
    from sketchup_mcp.guides_data import GUIDES
except ImportError:  # first checkout before `scripts/knowledge_sync.py --write`
    GUIDES: dict[str, dict[str, object]] = {}


def topic_ids() -> list[str]:
    """All guide topic ids, sorted."""
    return sorted(GUIDES)


def normalize_topic(topic: object) -> str | None:
    """Resolve a user-supplied topic to an id: case-insensitive, optional .md.

    Returns None for anything that is not a known topic.
    """
    if not isinstance(topic, str):
        return None
    key = topic.strip().lower()
    if key.endswith(".md"):
        key = key[:-3].strip()
    return key if key in GUIDES else None


def guide_index() -> list[dict[str, Any]]:
    """The index rows returned by get_guide() without a topic."""
    rows: list[dict[str, Any]] = []
    for topic in topic_ids():
        entry = GUIDES[topic]
        rows.append({
            "topic": topic,
            "title": entry["title"],
            "summary": entry["summary"],
            "checked": bool(entry["checked"]),
            "triggers": list(entry["triggers"]),
        })
    return rows


def guide_text(topic: object) -> str | None:
    """Full Markdown body of a topic, or None for an unknown topic."""
    key = normalize_topic(topic)
    if key is None:
        return None
    return str(GUIDES[key]["body"])


@mcp.resource(
    "sketchup://guide/{topic}",
    name="sketchup_guide",
    description=(
        "A lazy SketchUp knowledge-base topic (knowledge/<topic>.md): roof, walls, "
        "openings, floors, foundation, site, heating, loads, solid_modeling, textures, ruby_api."
    ),
    mime_type="text/markdown",
)
def sketchup_guide_resource(topic: str) -> str:
    """Serve one guide topic over MCP; unknown topics list the available ones."""
    text = guide_text(topic)
    if text is None:
        raise ValueError(
            f"unknown guide topic {topic!r}; available: {', '.join(topic_ids())}"
        )
    return text
