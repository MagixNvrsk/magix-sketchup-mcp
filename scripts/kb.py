#!/usr/bin/env python
"""Lazy file-based knowledge base CLI (no SQL, stdlib only).

Usage:
    python scripts/kb.py topics
    python scripts/kb.py get roof
    python scripts/kb.py rules roof
    python scripts/kb.py search rafter
    python scripts/kb.py check

Topics live in ``knowledge/*.md`` and are listed in ``knowledge/INDEX.md``.
Each topic starts with an HTML-comment JSON metadata block:

    <!-- kb-meta
    {"id": "roof", "title": "...", "triggers": [...],
     "applies_to": ["demo", "normative"], "checked": true,
     "rules": {"bearing_tolerance_mm": 5.0}, "sources": [...]}
    -->

Machine-checkable ``rules`` are allowed only in topics with ``checked: true``
and at least one checked source. Unchecked topics are read-only notes and
must not be used for pass/fail thresholds.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB_DIR = ROOT / "knowledge"
INDEX_PATH = KB_DIR / "INDEX.md"
AGENTS_PATH = ROOT / "AGENTS.md"
META_RE = re.compile(r"<!--\s*kb-meta\s*(\{.*?\})\s*-->", re.S)
LINK_RE = re.compile(r"\[[^\]]*\]\(([A-Za-z0-9_.-]+\.md)\)")
ALLOWED_PROFILES = {"demo", "normative"}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def parse_meta(path: Path) -> dict:
    text = _read(path)
    match = META_RE.search(text)
    if not match:
        raise ValueError(f"{path.name}: missing kb-meta block")
    try:
        meta = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name}: invalid kb-meta JSON: {exc}") from exc
    if not isinstance(meta, dict):
        raise ValueError(f"{path.name}: kb-meta must be a JSON object")
    return meta


def index_topics() -> list[str]:
    if not INDEX_PATH.is_file():
        return []
    seen: list[str] = []
    for name in LINK_RE.findall(_read(INDEX_PATH)):
        if name not in seen:
            seen.append(name)
    return seen


def topic_files() -> list[Path]:
    return sorted(p for p in KB_DIR.glob("*.md") if p.name != "INDEX.md")


def load_topics() -> dict[str, tuple[Path, dict]]:
    result: dict[str, tuple[Path, dict]] = {}
    for name in index_topics():
        path = KB_DIR / name
        if path.is_file():
            result[path.stem] = (path, parse_meta(path))
    for path in topic_files():
        if path.stem not in result:
            result[path.stem] = (path, parse_meta(path))
    return result


def _validate_meta(path: Path, meta: dict) -> list[str]:
    errors: list[str] = []
    label = path.name
    for key in ("id", "title", "triggers", "applies_to", "checked", "rules", "sources"):
        if key not in meta:
            errors.append(f"{label}: missing metadata key {key!r}")
    if meta.get("id") != path.stem:
        errors.append(f"{label}: metadata id {meta.get('id')!r} != filename stem {path.stem!r}")
    if not isinstance(meta.get("title"), str) or not meta.get("title", "").strip():
        errors.append(f"{label}: title must be a non-empty string")
    triggers = meta.get("triggers")
    if not isinstance(triggers, list) or not triggers or not all(
        isinstance(t, str) and t.strip() for t in triggers
    ):
        errors.append(f"{label}: triggers must be a non-empty list of strings")
    applies = meta.get("applies_to")
    if not isinstance(applies, list) or not applies or any(a not in ALLOWED_PROFILES for a in applies):
        errors.append(f"{label}: applies_to must be a non-empty subset of {sorted(ALLOWED_PROFILES)}")
    checked = meta.get("checked")
    if not isinstance(checked, bool):
        errors.append(f"{label}: checked must be true or false")
    rules = meta.get("rules")
    if not isinstance(rules, dict):
        errors.append(f"{label}: rules must be an object")
        rules = {}
    for key, value in rules.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            errors.append(f"{label}: rule {key!r} must be a finite number, got {value!r}")
    sources = meta.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append(f"{label}: sources must be a non-empty list")
        sources = []
    any_checked_source = False
    for idx, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"{label}: source #{idx} must be an object")
            continue
        if not isinstance(source.get("ref"), str) or not source.get("ref", "").strip():
            errors.append(f"{label}: source #{idx} needs non-empty ref")
        if not isinstance(source.get("checked"), bool):
            errors.append(f"{label}: source #{idx} needs boolean checked")
        if source.get("checked") is True:
            any_checked_source = True
    if rules and checked is not True:
        errors.append(f"{label}: rules require checked: true")
    if rules and not any_checked_source:
        errors.append(f"{label}: rules require at least one checked source")
    return errors


def check() -> tuple[bool, str]:
    errors: list[str] = []
    if not INDEX_PATH.is_file():
        errors.append("knowledge/INDEX.md is missing")
    if not AGENTS_PATH.is_file():
        errors.append("AGENTS.md is missing")
    else:
        agents_text = _read(AGENTS_PATH)
        if "knowledge/INDEX.md" not in agents_text:
            errors.append("AGENTS.md must link to knowledge/INDEX.md")
        if "docs/knowledge-base.md" not in agents_text:
            errors.append("AGENTS.md must keep the docs/knowledge-base.md link for technical lookup")
        lines = agents_text.splitlines()
        if len(lines) > 80:
            errors.append(f"AGENTS.md is {len(lines)} lines (core limit is 80)")

    listed = index_topics()
    if len(listed) != len(set(listed)):
        errors.append("knowledge/INDEX.md lists a topic more than once")
    files = topic_files()
    names = {p.name for p in files}
    for name in listed:
        if name not in names:
            errors.append(f"knowledge/INDEX.md links missing topic {name}")
    for name in sorted(names - set(listed)):
        errors.append(f"topic {name} is not listed in knowledge/INDEX.md")

    for path in files:
        try:
            meta = parse_meta(path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        errors.extend(_validate_meta(path, meta))

    if errors:
        return False, "; ".join(errors)
    return True, (
        f"{len(files)} topics; core AGENTS.md {len(_read(AGENTS_PATH).splitlines())} lines; "
        f"index links valid; metadata checked"
    )


def cmd_topics(_args) -> int:
    for topic_id, (path, meta) in sorted(load_topics().items()):
        checked = "checked" if meta.get("checked") else "unchecked"
        profiles = ",".join(meta.get("applies_to", []))
        triggers = ", ".join(meta.get("triggers", [])[:6])
        print(f"{topic_id}\t{checked}\t{profiles}\t{triggers}\t{path.name}")
    return 0


def _resolve(topic: str) -> Path | None:
    name = topic[:-3] if topic.endswith(".md") else topic
    path = KB_DIR / f"{name}.md"
    if path.is_file() and name != "INDEX":
        return path
    return None


def cmd_get(args) -> int:
    path = _resolve(args.topic)
    if path is None:
        print(f"unknown topic: {args.topic}; run `kb.py topics`", file=sys.stderr)
        return 1
    sys.stdout.write(_read(path))
    return 0


def cmd_rules(args) -> int:
    path = _resolve(args.topic)
    if path is None:
        print(f"unknown topic: {args.topic}", file=sys.stderr)
        return 1
    try:
        meta = parse_meta(path)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not meta.get("checked"):
        print(json.dumps({"topic": path.stem, "checked": False, "rules": {}}, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({"topic": path.stem, "checked": True, "rules": meta.get("rules", {})},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_search(args) -> int:
    needle = args.query.casefold()
    hits = 0
    for topic_id, (path, _meta) in sorted(load_topics().items()):
        for lineno, line in enumerate(_read(path).splitlines(), 1):
            if needle in line.casefold():
                print(f"{topic_id}:{lineno}: {line.strip()}")
                hits += 1
    if not hits:
        print("no matches", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lazy file-based knowledge base CLI (no SQL)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_topics = sub.add_parser("topics", help="list topics and triggers")
    p_topics.set_defaults(func=cmd_topics)
    p_get = sub.add_parser("get", help="print one topic file")
    p_get.add_argument("topic")
    p_get.set_defaults(func=cmd_get)
    p_rules = sub.add_parser("rules", help="print verified machine rules for a topic")
    p_rules.add_argument("topic")
    p_rules.set_defaults(func=cmd_rules)
    p_search = sub.add_parser("search", help="search topics")
    p_search.add_argument("query")
    p_search.set_defaults(func=cmd_search)
    p_check = sub.add_parser("check", help="validate index, metadata and AGENTS core")
    p_check.set_defaults(func=lambda _a: _print_check())
    args = parser.parse_args(argv)
    return args.func(args)


def _print_check() -> int:
    ok, detail = check()
    print(("[OK] " if ok else "[FAIL] ") + "kb: " + detail)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
