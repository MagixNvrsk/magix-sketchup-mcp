#!/usr/bin/env python
"""Synchronize the MCP modeling-strategy prompt with docs/knowledge-base.md.

The canonical text lives in docs/knowledge-base.md between the markers
``<!-- BEGIN PROMPT:sketchup_modeling_strategy -->`` and
``<!-- END PROMPT:sketchup_modeling_strategy -->`` (inside a fenced text block).
This script writes the generated Python constant to
``src/sketchup_mcp/strategy_prompt.py`` and checks the knowledge base for
drift: prompt sync, version, tool catalog and internal Markdown links.

Usage:
    python scripts/knowledge_sync.py --write   # update generated module
    python scripts/knowledge_sync.py --check   # verify (default)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB_PATH = ROOT / "docs" / "knowledge-base.md"
GENERATED_PATH = ROOT / "src" / "sketchup_mcp" / "strategy_prompt.py"
BEGIN = "<!-- BEGIN PROMPT:sketchup_modeling_strategy -->"
END = "<!-- END PROMPT:sketchup_modeling_strategy -->"
HEADER = "# Generated from docs/knowledge-base.md by scripts/knowledge_sync.py. DO NOT EDIT.\n\n"


def extract_prompt_text(kb_text: str) -> str:
    all_lines = kb_text.replace("\r\n", "\n").splitlines()
    try:
        start = all_lines.index(BEGIN)
        end = all_lines.index(END, start + 1)
    except ValueError as exc:
        raise ValueError("prompt markers are missing in docs/knowledge-base.md") from exc
    lines = all_lines[start + 1:end]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[0].lstrip().startswith("```"):
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
    prompt = "\n".join(lines).strip("\n")
    if not prompt.strip():
        raise ValueError("prompt section is empty")
    return prompt


def expected_module(prompt: str) -> str:
    return HEADER + "STRATEGY_TEXT = " + json.dumps(prompt, ensure_ascii=False) + "\n"


def normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n")


def check_knowledge() -> tuple[bool, str]:
    errors: list[str] = []
    if not KB_PATH.is_file():
        return False, f"missing {KB_PATH.relative_to(ROOT)}"
    kb = normalise_newlines(KB_PATH.read_text(encoding="utf-8"))
    try:
        prompt = extract_prompt_text(kb)
    except ValueError as exc:
        return False, str(exc)
    expected = expected_module(prompt)
    if not GENERATED_PATH.is_file():
        errors.append(f"missing {GENERATED_PATH.relative_to(ROOT)} (run --write)")
    elif normalise_newlines(GENERATED_PATH.read_text(encoding="utf-8")) != expected:
        errors.append("src/sketchup_mcp/strategy_prompt.py is out of sync with docs/knowledge-base.md (run --write)")

    # Version marker.
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if f"**{version}**" not in kb:
        errors.append(f"knowledge base does not mention current VERSION **{version}**")

    # Tool catalog matches annotations.
    sys.path.insert(0, str(ROOT / "src"))
    from sketchup_mcp.annotations import TOOL_ANNOTATIONS  # noqa: PLC0415

    missing_tools = [name for name in sorted(TOOL_ANNOTATIONS) if f"`{name}`" not in kb]
    if missing_tools:
        errors.append("knowledge base misses tools: " + ", ".join(missing_tools[:10]) +
                      (f" (+{len(missing_tools) - 10})" if len(missing_tools) > 10 else ""))
    if f"Tool catalog ({len(TOOL_ANNOTATIONS)} MCP tools)" not in kb:
        errors.append(f"knowledge base lacks 'Tool catalog ({len(TOOL_ANNOTATIONS)} MCP tools)' heading")

    # Root AI entry points: AGENTS.md only.
    if not (ROOT / "AGENTS.md").is_file():
        errors.append("missing AGENTS.md")
    if (ROOT / "CLAUDE.md").exists():
        errors.append("CLAUDE.md must not exist (AGENTS.md is the root entry point)")

    # Internal Markdown links resolve relative to docs/.
    docs_dir = KB_PATH.parent
    link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    missing_links = []
    for target in link_re.findall(kb):
        target = target.strip()
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        path_part = target.split("#", 1)[0]
        if not path_part:
            continue
        if not (docs_dir / path_part).exists():
            missing_links.append(target)
    if missing_links:
        errors.append("broken Markdown links: " + ", ".join(sorted(set(missing_links))[:10]))

    if errors:
        return False, "; ".join(errors)
    return True, (f"prompt synced ({len(prompt)} chars); VERSION={version}; "
                  f"{len(TOOL_ANNOTATIONS)} tools; links ok")


def main() -> int:
    if "--write" in sys.argv:
        kb = normalise_newlines(KB_PATH.read_text(encoding="utf-8"))
        prompt = extract_prompt_text(kb)
        GENERATED_PATH.write_text(expected_module(prompt), encoding="utf-8")
        print(f"wrote {GENERATED_PATH.relative_to(ROOT)} ({len(prompt)} chars)")
        return 0
    ok, detail = check_knowledge()
    print(("[OK] " if ok else "[FAIL] ") + "knowledge: " + detail)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
