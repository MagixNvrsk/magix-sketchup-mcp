"""Tests for the consolidated procedural texture library and wrappers."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _import(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module(name)


def test_catalog_entries_and_generators_exist():
    tl = _import("texture_library")
    assert len(tl.CATALOG) == 30
    assert len(set(tl.CATALOG)) == len(tl.CATALOG)
    for tex_id, entry in tl.CATALOG.items():
        for key in ("file", "category", "generator", "params", "repeat_mm", "usage", "fn"):
            assert key in entry, f"{tex_id}: missing {key}"
        generator = getattr(tl, entry["generator"], None)
        assert callable(generator), f"{tex_id}: generator {entry['generator']} is missing"
        assert callable(entry["fn"])
        rw, rh = entry["repeat_mm"]
        assert rw > 0 and rh > 0
        assert entry["category"]
        assert entry["usage"]
        assert entry["file"].endswith(".png")


def test_generation_is_deterministic_and_self_contained(tmp_path):
    tl = _import("texture_library")
    a = tmp_path / "a"
    b = tmp_path / "b"
    first = tl.ensure_winter_textures(a)
    second = tl.ensure_winter_textures(b)
    assert len(first) == 23
    assert len(tl.ensure_taj_textures(tmp_path / "taj")) == 7
    assert len(tl.ensure_gazebo_textures(tmp_path / "gazebo")) == 19
    for name in ("brick_red.png", "snow.png", "spruce.png", "bark.png", "wood_frame.png"):
        assert name in first
        data_a = (a / name).read_bytes()
        data_b = (b / name).read_bytes()
        assert data_a == data_b, f"{name} is not deterministic"
        assert data_a[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(data_a) > 100


def test_compatibility_wrappers_keep_existing_api(tmp_path):
    taj = _import("taj_textures")
    gz = _import("gazebo_textures")
    winter = _import("winter_textures")
    assert len(taj.ensure_textures(tmp_path / "t")) == 7
    assert len(gz.ensure_textures(tmp_path / "g")) == 19
    assert len(winter.ensure_winter_textures(tmp_path / "w")) == 23
    # wrapper pixel functions still exist for existing benchmark imports
    assert callable(taj.write_png) and callable(taj._hash)
    assert callable(gz._brick) and callable(gz._wood)
    assert callable(winter._snow) and callable(winter._bark)


def test_textures_markdown_in_sync_with_catalog():
    tl = _import("texture_library")
    exported = (ROOT / "knowledge" / "textures.md").read_text(encoding="utf-8")
    assert exported.replace("\r\n", "\n") == tl.catalog_markdown().replace("\r\n", "\n")
    assert "Total: **30** catalog entries" in exported
