#!/usr/bin/env python3
"""Build the SketchUp extension .rbz without Ruby (stdlib zipfile only).

Mirrors package.rb invariants: the archive root holds exactly the loader
mcp_for_sketchup.rb and the same-named folder mcp_for_sketchup/. Built
archives (.rbz), caches and hidden files are excluded.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG_ROOT = ROOT / "mcp_for_sketchup"
LOADER = PKG_ROOT / "mcp_for_sketchup.rb"
PLUGIN_DIR = PKG_ROOT / "mcp_for_sketchup"


def read_version() -> str:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"invalid VERSION: {version!r}")
    return version


def collect_files(version: str) -> list[tuple[Path, str]]:
    if not LOADER.is_file():
        raise SystemExit(f"missing loader: {LOADER}")
    if not PLUGIN_DIR.is_dir():
        raise SystemExit(f"missing plugin folder: {PLUGIN_DIR}")
    loader_text = LOADER.read_text(encoding="utf-8")
    match = re.search(r"ext\.version\s*=\s*'([^']+)'", loader_text)
    if not match or match.group(1) != version:
        raise SystemExit(
            f"loader version {match.group(1) if match else None!r} does not match VERSION {version}")
    files: list[tuple[Path, str]] = [(LOADER, "mcp_for_sketchup.rb")]
    for path in sorted(PLUGIN_DIR.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(PLUGIN_DIR)
        if any(part == "__pycache__" or part.startswith(".") for part in rel.parts):
            continue
        if path.suffix.lower() in {".rbz", ".pyc", ".pyo"}:
            continue
        files.append((path, f"mcp_for_sketchup/{rel.as_posix()}"))
    names = [arc for _src, arc in files]
    if len(names) != len(set(names)):
        raise SystemExit("duplicate archive entries")
    roots = {arc.split("/", 1)[0] for arc in names}
    if roots != {"mcp_for_sketchup.rb", "mcp_for_sketchup"}:
        raise SystemExit(f"unexpected archive roots: {sorted(roots)}")
    return files


def build(output: Path | None = None) -> Path:
    version = read_version()
    files = collect_files(version)
    target = output or (PKG_ROOT / f"mcp_for_sketchup_v{version}.rbz")
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arc in files:
            zf.write(src, arc)
    with zipfile.ZipFile(target) as zf:
        if zf.testzip() is not None:
            raise SystemExit(f"zip verification failed: {target}")
        entries = [e for e in zf.namelist() if not e.endswith("/")]
        if any(e.lower().endswith(".rbz") for e in entries):
            raise SystemExit("nested .rbz entry found in archive")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None, help="Output .rbz path")
    args = parser.parse_args()
    target = build(args.output)
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
