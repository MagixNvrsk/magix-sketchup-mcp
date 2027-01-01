#!/usr/bin/env python
"""Synchronize generated knowledge-base sections with the codebase.

The canonical knowledge base is ``docs/knowledge-base.md``. Two parts of it
are generated and checked for drift:

* the full per-tool reference (between ``<!-- BEGIN TOOL REFERENCE -->`` and
  ``<!-- END TOOL REFERENCE -->``) — generated from ``src/sketchup_mcp/tools.py``,
  ``TOOL_ANNOTATIONS`` and the live checklist results;
* the MCP prompt ``sketchup_modeling_strategy`` (between
  ``<!-- BEGIN PROMPT:sketchup_modeling_strategy -->`` and
  ``<!-- END PROMPT:sketchup_modeling_strategy -->``) — generated into
  ``src/sketchup_mcp/strategy_prompt.py``.

The check also verifies that the knowledge base is English-only, mentions the
current VERSION, covers every MCP tool, keeps internal links valid and keeps
AGENTS.md as the only root AI entry point.

Usage:
    python scripts/knowledge_sync.py --write   # regenerate KB section + prompt module
    python scripts/knowledge_sync.py --check   # verify (default)
"""
from __future__ import annotations

import inspect
import json
import re
import sys
import types
import typing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB_PATH = ROOT / "docs" / "knowledge-base.md"
CHECKLIST_PATH = ROOT / "docs" / "m7-full-checklist.md"
GENERATED_PATH = ROOT / "src" / "sketchup_mcp" / "strategy_prompt.py"
GUIDES_PATH = ROOT / "src" / "sketchup_mcp" / "guides_data.py"
TEXTURES_PATH = ROOT / "knowledge" / "textures.md"
TOOL_REF_BEGIN = "<!-- BEGIN TOOL REFERENCE -->"
TOOL_REF_END = "<!-- END TOOL REFERENCE -->"
BEGIN = "<!-- BEGIN PROMPT:sketchup_modeling_strategy -->"
END = "<!-- END PROMPT:sketchup_modeling_strategy -->"
HEADER = "# Generated from docs/knowledge-base.md by scripts/knowledge_sync.py. DO NOT EDIT.\n\n"
GUIDES_HEADER = "# Generated from knowledge/*.md by scripts/knowledge_sync.py. DO NOT EDIT.\n\n"
KB_META_RE = re.compile(r"<!--\s*kb-meta\s*(\{.*?\})\s*-->", re.S)
LOAD_WHEN_RE = re.compile(r"^##\s+Load this topic when\s*$(.*?)(?=^##\s|\Z)", re.M | re.S)


def normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n")


def extract_between_lines(text: str, begin: str, end: str, label: str) -> str:
    lines = normalise_newlines(text).splitlines()
    try:
        start = lines.index(begin)
        finish = lines.index(end, start + 1)
    except ValueError as exc:
        raise ValueError(f"{label} markers are missing in docs/knowledge-base.md") from exc
    return "\n".join(lines[start + 1:finish]).strip("\n")


def replace_between_lines(text: str, begin: str, end: str, body: str) -> str:
    lines = normalise_newlines(text).splitlines()
    try:
        start = lines.index(begin)
        finish = lines.index(end, start + 1)
    except ValueError as exc:
        raise ValueError(f"markers are missing in docs/knowledge-base.md: {begin}") from exc
    new_lines = lines[: start + 1] + body.splitlines() + lines[finish:]
    return "\n".join(new_lines) + "\n"


def extract_prompt_text(kb_text: str) -> str:
    lines = extract_between_lines(kb_text, BEGIN, END, "prompt").splitlines()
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


def _guide_summary(text: str, meta: dict) -> str:
    """One-paragraph summary of a knowledge topic for the get_guide index."""
    match = LOAD_WHEN_RE.search(text)
    if match:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", match.group(1)) if p.strip()]
        if paragraphs:
            return " ".join(paragraphs[0].split())
    triggers = ", ".join(str(t) for t in meta.get("triggers", [])[:6])
    title = str(meta.get("title", "")).strip()
    return f"{title} (triggers: {triggers})" if triggers else title


def load_guides() -> dict[str, dict[str, object]]:
    """All knowledge topics as {topic: {title, summary, triggers, checked, body}}.

    The single source is knowledge/*.md (INDEX.md is the routing table, not a
    topic); the MCP server ships this generated copy so get_guide and the
    sketchup://guide/{topic} resource work from an installed wheel.
    """
    guides: dict[str, dict[str, object]] = {}
    for path in sorted((ROOT / "knowledge").glob("*.md")):
        if path.name == "INDEX.md":
            continue
        text = normalise_newlines(path.read_text(encoding="utf-8"))
        match = KB_META_RE.search(text)
        if not match:
            raise ValueError(f"{path.name}: missing kb-meta block")
        meta = json.loads(match.group(1))
        if not isinstance(meta, dict):
            raise ValueError(f"{path.name}: kb-meta must be a JSON object")
        guides[path.stem] = {
            "title": str(meta.get("title", path.stem)),
            "summary": _guide_summary(text, meta),
            "triggers": [str(t) for t in meta.get("triggers", [])],
            "checked": bool(meta.get("checked", False)),
            "body": text,
        }
    return guides


def expected_guides_module() -> str:
    guides = load_guides()
    lines = [GUIDES_HEADER.rstrip("\n"), "", "GUIDES: dict[str, dict[str, object]] = {"]
    for topic in sorted(guides):
        entry = guides[topic]
        lines.append(f"    {topic!r}: {{")
        for key in ("title", "summary", "triggers", "checked", "body"):
            lines.append(f"        {key!r}: {entry[key]!r},")
        lines.append("    },")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _type_name(ann: object) -> str:
    """Version-independent text for an annotation.

    Python 3.14 prints ``Optional[T]`` as ``T | None`` and ``Union[A, B]`` as
    ``A | B``, while older Pythons keep the ``typing`` spelling; Field
    metadata would also leak pydantic's ``FieldInfo`` into the reference.
    Formatting the annotation ourselves keeps the generated KB identical on
    every supported Python.
    """
    if ann is inspect._empty:
        return ""
    if isinstance(ann, str):
        return ann
    if ann is None or ann is type(None):
        return "None"
    origin = typing.get_origin(ann)
    args = typing.get_args(ann)
    if origin is typing.Annotated:
        return _type_name(args[0]) if args else ""
    if origin is typing.Union or origin is types.UnionType:
        return " | ".join(_type_name(a) for a in args)
    if origin is typing.Literal:
        return "Literal[" + ", ".join(repr(a) for a in args) + "]"
    if origin is not None:
        name = getattr(origin, "__name__", None) or str(origin).replace("typing.", "")
        if args:
            return f"{name}[{', '.join(_type_name(a) for a in args)}]"
        return name
    if ann is typing.Any:
        return "Any"
    if isinstance(ann, type):
        return ann.__name__
    return str(ann).replace("typing.", "")


def _annotation_info(ann: object) -> tuple[str, str]:
    desc = ""
    base = ann
    try:
        if typing.get_origin(ann) is typing.Annotated:
            args = typing.get_args(ann)
            if args:
                base = args[0]
                for meta in args[1:]:
                    d = getattr(meta, "description", None)
                    if d:
                        desc = str(d)
    except Exception:  # noqa: BLE001
        pass
    typ = _type_name(base)
    typ = re.sub(r"\s+", " ", typ).strip()
    if len(typ) > 80:
        typ = typ[:77] + "..."
    return typ, desc


def _doc_parts(func: object) -> tuple[str, str, str]:
    doc = inspect.getdoc(func) or ""
    raw_lines = doc.splitlines()
    blocks: list[str] = []
    cur: list[str] = []
    for line in raw_lines:
        if line.strip():
            cur.append(line.strip())
        elif cur:
            blocks.append(" ".join(cur))
            cur = []
    if cur:
        blocks.append(" ".join(cur))
    purpose = blocks[0] if blocks else "(no description in tools.py)"
    returns = ""
    notes: list[str] = []
    for block in blocks[1:]:
        if block.startswith("Returns:"):
            returns = block[len("Returns:"):].strip()
        else:
            notes.append(block)
    return purpose, returns or "See handler response and tests.", " ".join(notes) or "—"


def _placeholder(name: str) -> object:
    low = name.lower()
    if low in ("ids", "edge_ids"):
        return ["<id>"]
    if low in ("p1", "p2", "apex", "start", "end", "origin", "center", "position", "offset", "move", "up"):
        return [0.0, 0.0, 0.0]
    if low == "rotation":
        return [0.0, 0.0, 0.0]
    if low == "scale":
        return [1.0, 1.0, 1.0]
    if low == "dimensions":
        return [100.0, 100.0, 100.0]
    if low == "calls":
        return [{"tool": "get_version", "arguments": {}}]
    if low in ("distance", "radius"):
        return 10.0
    if low.endswith("_id") or low == "id":
        return "<id>"
    if low == "text":
        return "Text"
    if low in ("name", "new_name", "material", "dictionary", "key", "path", "texture",
               "pattern", "layer", "folder", "description", "color"):
        return "Value"
    if low == "value":
        return "value"
    if low.endswith("_mm") or low.endswith("_deg") or low in (
        "height_mm", "width_mm", "depth_mm", "angle_deg", "fov", "precision",
        "latitude", "longitude", "north_angle",
    ):
        return 0.0
    return "<value>"


def _load_tool_modules():
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    import sketchup_mcp.tools as tools_mod  # noqa: PLC0415
    from sketchup_mcp.annotations import TOOL_ANNOTATIONS  # noqa: PLC0415

    return tools_mod, TOOL_ANNOTATIONS


def _live_statuses() -> dict[str, str]:
    if not CHECKLIST_PATH.is_file():
        return {}
    text = normalise_newlines(CHECKLIST_PATH.read_text(encoding="utf-8"))
    rows = re.findall(r"^\|\s*\d+\s*\|\s*`([^`]+)`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|", text, re.M)
    return {name.strip(): f"{status.strip()} ({date.strip()})" for name, date, status in rows}


def generate_tool_reference() -> str:
    tools_mod, annotations = _load_tool_modules()
    statuses = _live_statuses()
    entries: list[str] = []
    for name in sorted(annotations):
        func = getattr(tools_mod, name, None)
        if func is None or not callable(func):
            raise ValueError(f"tool wrapper {name!r} is missing in src/sketchup_mcp/tools.py")
        original = getattr(func, "__wrapped__", func)
        sig = inspect.signature(original)
        arg_parts: list[str] = []
        example: dict[str, object] = {}
        for p in sig.parameters.values():
            if p.name in ("ctx", "context"):
                continue
            typ, desc = _annotation_info(p.annotation)
            required = p.default is inspect._empty
            piece = f"`{p.name}`"
            if typ:
                piece += f" ({typ})"
            if required:
                piece += ", required"
                example[p.name] = _placeholder(p.name)
            else:
                piece += f", default `{p.default!r}`"
            if desc:
                piece += f" — {desc}"
            arg_parts.append(piece)
        args_text = "; ".join(arg_parts) if arg_parts else "none"
        purpose, returns, notes = _doc_parts(original)
        if len(notes) > 1400:
            notes = notes[:1397] + "..."
        if len(args_text) > 1400:
            args_text = args_text[:1397] + "..."
        example_json = json.dumps(example, ensure_ascii=False)
        live = statuses.get(name, "not recorded in docs/m7-full-checklist.md")
        entries.append(
            f"### `{name}`\n\n"
            f"- **Purpose:** {purpose}\n"
            f"- **Arguments:** {args_text}\n"
            f"- **Returns:** {returns}\n"
            f"- **Notes / limits:** {notes}\n"
            f"- **Example payload (shape; replace placeholders with real values):** `{example_json}`\n"
            f"- **Live check:** {live}\n"
        )
    return "\n".join(entries).rstrip() + "\n"


def check_knowledge() -> tuple[bool, str]:
    errors: list[str] = []
    if not KB_PATH.is_file():
        return False, f"missing {KB_PATH.relative_to(ROOT)}"
    kb = normalise_newlines(KB_PATH.read_text(encoding="utf-8"))
    try:
        prompt = extract_prompt_text(kb)
        ref_actual = extract_between_lines(kb, TOOL_REF_BEGIN, TOOL_REF_END, "tool reference")
        ref_expected = generate_tool_reference().strip("\n")
    except ValueError as exc:
        return False, str(exc)
    if ref_actual.strip() != ref_expected:
        errors.append("tool reference in docs/knowledge-base.md is out of sync with tools.py (run --write)")

    # Every tool entry must have the full cheat-sheet fields.
    required_fields = ("**Purpose:**", "**Arguments:**", "**Returns:**", "**Notes / limits:**",
                       "**Example payload", "**Live check:**")
    _, annotations = _load_tool_modules()
    missing_entries: list[str] = []
    for name in sorted(annotations):
        needle = f"### `{name}`"
        if needle not in ref_actual:
            missing_entries.append(name)
            continue
        start = ref_actual.index(needle)
        next_h = ref_actual.find("\n### `", start + 1)
        chunk = ref_actual[start: next_h if next_h != -1 else len(ref_actual)]
        if any(field not in chunk for field in required_fields):
            missing_entries.append(name)
    if missing_entries:
        errors.append("incomplete tool entries: " + ", ".join(missing_entries[:10]) +
                      (f" (+{len(missing_entries) - 10})" if len(missing_entries) > 10 else ""))

    expected = expected_module(prompt)
    if not GENERATED_PATH.is_file():
        errors.append(f"missing {GENERATED_PATH.relative_to(ROOT)} (run --write)")
    elif normalise_newlines(GENERATED_PATH.read_text(encoding="utf-8")) != expected:
        errors.append("src/sketchup_mcp/strategy_prompt.py is out of sync with docs/knowledge-base.md (run --write)")

    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if f"**{version}**" not in kb:
        errors.append(f"knowledge base does not mention current VERSION **{version}**")

    if re.search(r"[А-Яа-яЁё]", kb):
        bad_line = next((line for line in kb.splitlines() if re.search(r"[А-Яа-яЁё]", line)), "")
        errors.append("knowledge base must be English-only; found Cyrillic: " + bad_line[:100])

    missing_tools = [name for name in sorted(annotations) if f"### `{name}`" not in kb]
    if missing_tools:
        errors.append("knowledge base misses tools: " + ", ".join(missing_tools[:10]))
    if not (ROOT / "AGENTS.md").is_file():
        errors.append("missing AGENTS.md")
    if (ROOT / "CLAUDE.md").exists():
        errors.append("CLAUDE.md must not exist (AGENTS.md is the root entry point)")

    docs_dir = KB_PATH.parent
    link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    missing_links = []
    for target in link_re.findall(kb):
        target = target.strip()
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        path_part = target.split("#", 1)[0]
        if path_part and not (docs_dir / path_part).exists():
            missing_links.append(target)
    if missing_links:
        errors.append("broken Markdown links: " + ", ".join(sorted(set(missing_links))[:10]))

    # Lazy texture catalog is generated from scripts/texture_library.py.
    try:
        scripts_dir = str(ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from texture_library import catalog_markdown  # noqa: PLC0415
        expected_textures = normalise_newlines(catalog_markdown())
        if not TEXTURES_PATH.is_file():
            errors.append("missing knowledge/textures.md (run scripts/knowledge_sync.py --write)")
        elif normalise_newlines(TEXTURES_PATH.read_text(encoding="utf-8")) != expected_textures:
            errors.append("knowledge/textures.md is out of sync with scripts/texture_library.py (run --write)")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"texture catalog check failed: {exc}")

    # Lazy guides for get_guide / sketchup://guide/{topic} are generated from knowledge/*.md.
    guides_count = 0
    try:
        expected_guides = expected_guides_module()
        guides_count = len(load_guides())
        if not GUIDES_PATH.is_file():
            errors.append(f"missing {GUIDES_PATH.relative_to(ROOT)} (run --write)")
        elif normalise_newlines(GUIDES_PATH.read_text(encoding="utf-8")) != expected_guides:
            errors.append("src/sketchup_mcp/guides_data.py is out of sync with knowledge/*.md (run --write)")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"guides check failed: {exc}")

    if errors:
        return False, "; ".join(errors)
    return True, (f"prompt synced ({len(prompt)} chars); tool reference synced ({len(annotations)} tools); "
                  f"texture catalog synced; guides synced ({guides_count} topics); "
                  f"VERSION={version}; language=English; links ok")


def main() -> int:
    if "--write" in sys.argv:
        kb = normalise_newlines(KB_PATH.read_text(encoding="utf-8"))
        ref = generate_tool_reference()
        kb = replace_between_lines(kb, TOOL_REF_BEGIN, TOOL_REF_END, ref)
        KB_PATH.write_text(kb, encoding="utf-8")
        prompt = extract_prompt_text(kb)
        GENERATED_PATH.write_text(expected_module(prompt), encoding="utf-8")
        scripts_dir = str(ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from texture_library import write_catalog  # noqa: PLC0415
        textures_path = write_catalog(TEXTURES_PATH)
        guides_text = expected_guides_module()
        GUIDES_PATH.write_text(guides_text, encoding="utf-8")
        print(f"wrote tool reference ({len(ref.splitlines())} lines), {GENERATED_PATH.relative_to(ROOT)} "
              f"({len(prompt)} chars), {textures_path.relative_to(ROOT)} and "
              f"{GUIDES_PATH.relative_to(ROOT)} ({len(load_guides())} topics)")
        return 0
    ok, detail = check_knowledge()
    print(("[OK] " if ok else "[FAIL] ") + "knowledge: " + detail)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
