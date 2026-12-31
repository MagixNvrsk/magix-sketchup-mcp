#!/usr/bin/env python
"""Single procedural texture library for all SketchUp benchmarks.

Stdlib only (no Pillow): deterministic 128x128 RGB PNGs written via zlib/struct.
Consolidates the former taj_textures.py, gazebo_textures.py and
winter_textures.py generators. Old modules stay as thin compatibility wrappers.

The catalog below is the single source of truth for texture metadata
(category, generator, repeat_mm, usage). ``render_catalog_markdown()`` exports
it to ``knowledge/textures.md``; ``knowledge_sync.py --write/--check`` keeps the
export in sync.
"""
from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

SIZE = 128
ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# PNG writer and deterministic value noise
# ---------------------------------------------------------------------------
def _hash(x: int, y: int, seed: int = 0) -> float:
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 255) / 255.0


def _clamp(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path: Path, pixel_fn) -> None:
    rows = []
    for y in range(SIZE):
        row = bytearray([0])
        for x in range(SIZE):
            r, g, b = pixel_fn(x, y)
            row += bytes((_clamp(r), _clamp(g), _clamp(b)))
        rows.append(bytes(row))
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += _chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    png += _chunk(b"IEND", b"")
    Path(path).write_bytes(png)


# ---------------------------------------------------------------------------
# Brick, wood, roof, stone, tile, metal
# ---------------------------------------------------------------------------
def _brick(base, seed):
    def fn(x, y):
        n = (_hash(x, y, seed) - 0.5) * 24.0
        m = math.sin(x * 0.09 + y * 0.05) * 6.0
        return base[0] + n + m, base[1] + n * 0.55 + m, base[2] + n * 0.4 + m
    return fn


def _wood(base, seed, vertical=False):
    def fn(x, y):
        along = x if vertical else y
        across = y if vertical else x
        grain = math.sin(across * 0.45 + math.sin(along * 0.06) * 2.4) * 14.0
        n = (_hash(x, y, seed) - 0.5) * 12.0
        return base[0] + grain + n, base[1] + grain * 0.8 + n, base[2] + grain * 0.55 + n
    return fn


def _soffit(x, y):
    n = (_hash(x, y, 9) - 0.5) * 10.0
    grain = math.sin(y * 0.25 + math.sin(x * 0.05) * 1.5) * 8.0
    line = -38.0 if (y % 32 in (0, 1)) else 0.0
    return 205 + line + grain + n, 171 + line + grain * 0.8 + n, 124 + line + grain * 0.6 + n


def _shingle(x, y):
    row = y // 24
    joint = (y % 24 == 0) or ((x + row * 28) % 56 == 0)
    n = (_hash(x, y, 11) - 0.5) * 16.0
    d = -24.0 if joint else 0.0
    return 52 + d + n, 45 + d + n, 39 + d + n


def _tiles(x, y):
    grout = (x % 64 == 0) or (y % 64 == 0)
    n = (_hash(x, y, 12) - 0.5) * 8.0
    d = -48.0 if grout else 0.0
    return 214 + d + n, 198 + d + n, 170 + d + n


def _stone_wall(x, y):
    row = y // 32
    joint = (y % 32 == 0) or ((x + row * 23) % 58 == 0)
    n = (_hash(x, y, 13) - 0.5) * 20.0 + math.sin(x * 0.07) * 5.0
    d = -38.0 if joint else 0.0
    return 150 + d + n, 132 + d + n * 0.8, 108 + d + n * 0.65


def _granite(x, y):
    n = (_hash(x, y, 14) - 0.5) * 46.0
    return 96 + n, 85 + n, 76 + n


def _pavers(x, y):
    row = y // 32
    joint = (y % 32 == 0) or ((x + row * 20) % 44 == 0)
    n = (_hash(x, y, 15) - 0.5) * 15.0
    d = -32.0 if joint else 0.0
    return 126 + d + n, 117 + d + n, 104 + d + n


def _pond_stone(x, y):
    n = (_hash(x, y, 18) - 0.5) * 26.0
    moss = max(0.0, math.sin(x * 0.12) * math.cos(y * 0.11)) * 12.0
    return 124 + n - moss * 0.4, 126 + n + moss * 0.5, 118 + n - moss * 0.2


def _metal(x, y):
    n = (_hash(x, y, 20) - 0.5) * 8.0
    brushed = math.sin(y * 0.55) * 7.0
    return 88 + brushed + n, 92 + brushed + n, 97 + brushed + n


def _cap_stone(x, y):
    n = (_hash(x, y, 21) - 0.5) * 18.0
    return 186 + n, 181 + n, 170 + n


# ---------------------------------------------------------------------------
# Taj Mahal stone / landscape generators
# ---------------------------------------------------------------------------
def _marble(x, y):
    base = 244
    wave = math.sin(x * 0.11 + y * 0.07 + math.sin(y * 0.05) * 2.0)
    vein = max(0.0, wave - 0.82) * 55.0
    n = (_hash(x, y, 1) - 0.5) * 8.0
    return base - vein + n, 240 - vein + n, 230 - vein * 0.9 + n


def _sandstone(x, y):
    n = (_hash(x, y, 2) - 0.5) * 18.0
    row = y // 32
    joint = (y % 32 == 0) or ((x + row * 17) % 48 == 0)
    d = -30 if joint else 0
    tint = math.sin(x * 0.06 + y * 0.04) * 6.0
    return 181 + n + d + tint, 92 + n * 0.6 + d, 61 + n * 0.5 + d


def _taj_grass(x, y):
    n = (_hash(x, y, 3) - 0.5) * 24.0
    blade = math.sin(x * 0.33 + math.sin(y * 0.17) * 2.0) * 7.0
    return 76 + n + blade, 124 + n * 1.2 + blade, 58 + n * 0.6


def _taj_water(x, y):
    wave = math.sin(x * 0.16 + math.sin(y * 0.09) * 2.5 + y * 0.05)
    n = (_hash(x, y, 4) - 0.5) * 8.0
    c = wave * 20.0
    return 46 + c * 0.6 + n, 118 + c * 0.8 + n, 168 + c + n


def _taj_path(x, y):
    row = y // 32
    joint = (y % 32 == 0) or ((x + row * 16) % 32 == 0)
    n = (_hash(x, y, 5) - 0.5) * 10.0
    d = -28 if joint else 0
    return 204 + n + d, 172 + n + d, 128 + n + d * 0.8


def _taj_foliage(x, y):
    blob = math.sin(x * 0.18) * math.cos(y * 0.16) + math.sin((x + y) * 0.11) * 0.6
    n = (_hash(x, y, 6) - 0.5) * 22.0
    c = blob * 12.0
    return 42 + c + n, 92 + c + n, 40 + c * 0.6 + n


def _earth(x, y):
    n = (_hash(x, y, 7) - 0.5) * 14.0
    speck = -25.0 if _hash(x // 2, y // 2, 8) > 0.94 else 0.0
    return 184 + n + speck, 158 + n + speck, 116 + n + speck


# ---------------------------------------------------------------------------
# Gazebo landscape generators
# ---------------------------------------------------------------------------
def _gazebo_grass(x, y):
    n = (_hash(x, y, 16) - 0.5) * 30.0
    blade = math.sin(x * 0.4 + math.sin(y * 0.18) * 2.0) * 8.0
    return 70 + n + blade, 124 + n + blade, 54 + n * 0.7


def _gazebo_water(x, y):
    wave = math.sin(x * 0.16 + math.sin(y * 0.09) * 2.2 + y * 0.05) * 20.0
    n = (_hash(x, y, 17) - 0.5) * 8.0
    return 44 + wave * 0.6 + n, 116 + wave * 0.8 + n, 168 + wave + n


def _gazebo_foliage(x, y):
    blob = math.sin(x * 0.18) * math.cos(y * 0.16) + math.sin((x + y) * 0.11) * 0.6
    n = (_hash(x, y, 19) - 0.5) * 24.0
    c = blob * 13.0
    return 40 + c + n, 92 + c + n, 38 + c * 0.6 + n


# ---------------------------------------------------------------------------
# Winter generators
# ---------------------------------------------------------------------------
def _snow(x, y):
    n = (_hash(x, y, 31) - 0.5) * 16.0
    drift = math.sin(x * 0.08 + math.sin(y * 0.05) * 1.5) * 6.0
    spark = 12.0 if (x * 7 + y * 13) % 97 == 0 else 0.0
    return 236 + n + drift + spark, 242 + n + drift + spark, 250 + n + drift * 0.7


def _snow_foliage(x, y):
    n = (_hash(x, y, 32) - 0.5) * 18.0
    branches = math.sin(x * 0.35) * math.sin(y * 0.31) * 16.0
    if _hash(x // 3, y // 3, 33) > 0.43:
        return 224 + n, 234 + n, 242 + n
    return 44 + n * 0.5 + branches * 0.3, 88 + n * 0.5 + branches * 0.5, 52 + n * 0.4


def _spruce(x, y):
    n = (_hash(x, y, 34) - 0.5) * 20.0
    needles = math.sin(x * 0.55 + math.sin(y * 0.12) * 2.0) * 14.0
    dark = -10.0 if (x + y * 2) % 29 == 0 else 0.0
    return 28 + n + needles + dark, 68 + n * 0.8 + needles * 0.8 + dark, 38 + n * 0.5 + needles * 0.4


def _bark(x, y):
    n = (_hash(x, y, 35) - 0.5) * 18.0
    groove = math.sin(x * 0.6 + math.sin(y * 0.08) * 1.6) * 18.0
    return 82 + groove + n, 58 + groove * 0.7 + n, 42 + groove * 0.5 + n


# ---------------------------------------------------------------------------
# Filename maps (kept separately because taj/gazebo both have grass/water/foliage)
# ---------------------------------------------------------------------------
TAJ_TEXTURES = {
    "marble.png": _marble,
    "sandstone.png": _sandstone,
    "grass.png": _taj_grass,
    "water.png": _taj_water,
    "path.png": _taj_path,
    "foliage.png": _taj_foliage,
    "earth.png": _earth,
}

GAZEBO_TEXTURES = {
    "brick_red.png": _brick((166, 72, 52), 22),
    "brick_dark.png": _brick((106, 50, 38), 23),
    "brick_buff.png": _brick((188, 132, 86), 24),
    "mortar.png": _brick((170, 165, 156), 25),
    "wood_frame.png": _wood((174, 122, 66), 26),
    "wood_dark.png": _wood((76, 47, 31), 27),
    "wood_soffit.png": _soffit,
    "shingle.png": _shingle,
    "tile_floor.png": _tiles,
    "stone_wall.png": _stone_wall,
    "counter_stone.png": _granite,
    "path_stone.png": _pavers,
    "grass.png": _gazebo_grass,
    "water.png": _gazebo_water,
    "pond_stone.png": _pond_stone,
    "foliage.png": _gazebo_foliage,
    "cabinet_wood.png": _wood((196, 168, 122), 28, vertical=True),
    "metal.png": _metal,
    "cap_stone.png": _cap_stone,
}

WINTER_EXTRA = {
    "snow.png": _snow,
    "snow_foliage.png": _snow_foliage,
    "spruce.png": _spruce,
    "bark.png": _bark,
}


def _entry(file_name, category, generator, fn, repeat_mm, usage, params=""):
    return {
        "file": file_name,
        "category": category,
        "generator": generator,
        "params": params,
        "repeat_mm": repeat_mm,
        "usage": usage,
        "fn": fn,
    }


# Catalog ids are prefixed where taj/gazebo share a file name.
CATALOG = {
    "taj.marble": _entry("marble.png", "stone", "_marble", _marble, (520, 520), "Taj Mahal white marble", "standard"),
    "taj.sandstone": _entry("sandstone.png", "stone", "_sandstone", _sandstone, (420, 420), "Taj Mahal red sandstone", "standard"),
    "taj.grass": _entry("grass.png", "grass", "_taj_grass", _taj_grass, (520, 520), "Taj garden lawn", "taj palette"),
    "taj.water": _entry("water.png", "water", "_taj_water", _taj_water, (620, 620), "Taj reflecting pool", "taj palette"),
    "taj.path": _entry("path.png", "stone", "_taj_path", _taj_path, (360, 360), "Taj garden path", "standard"),
    "taj.foliage": _entry("foliage.png", "foliage", "_taj_foliage", _taj_foliage, (300, 300), "Taj garden foliage", "taj palette"),
    "taj.earth": _entry("earth.png", "earth", "_earth", _earth, (900, 900), "Taj ground/earth", "standard"),
    "gazebo.brick_red": _entry("brick_red.png", "brick", "_brick", GAZEBO_TEXTURES["brick_red.png"], (260, 130), "Forum/gazebo brick", "base=(166,72,52), seed=22"),
    "gazebo.brick_dark": _entry("brick_dark.png", "brick", "_brick", GAZEBO_TEXTURES["brick_dark.png"], (260, 130), "Dark fired brick", "base=(106,50,38), seed=23"),
    "gazebo.brick_buff": _entry("brick_buff.png", "brick", "_brick", GAZEBO_TEXTURES["brick_buff.png"], (260, 130), "Buff brick", "base=(188,132,86), seed=24"),
    "gazebo.mortar": _entry("mortar.png", "brick", "_brick", GAZEBO_TEXTURES["mortar.png"], (300, 300), "Mortar joint filler", "base=(170,165,156), seed=25"),
    "gazebo.wood_frame": _entry("wood_frame.png", "wood", "_wood", GAZEBO_TEXTURES["wood_frame.png"], (500, 500), "Framing/boards", "base=(174,122,66), seed=26"),
    "gazebo.wood_dark": _entry("wood_dark.png", "wood", "_wood", GAZEBO_TEXTURES["wood_dark.png"], (500, 500), "Dark structural timber", "base=(76,47,31), seed=27"),
    "gazebo.wood_soffit": _entry("wood_soffit.png", "wood", "_soffit", _soffit, (500, 500), "Soffit/ceiling lining", "standard"),
    "gazebo.shingle": _entry("shingle.png", "roofing", "_shingle", _shingle, (800, 800), "Shingle roof covering", "standard"),
    "gazebo.tile_floor": _entry("tile_floor.png", "tile", "_tiles", _tiles, (600, 600), "Interior floor tile", "standard"),
    "gazebo.stone_wall": _entry("stone_wall.png", "stone", "_stone_wall", _stone_wall, (800, 600), "Stone plinth/walls", "standard"),
    "gazebo.counter_stone": _entry("counter_stone.png", "stone", "_granite", _granite, (500, 500), "Stone countertop", "standard"),
    "gazebo.path_stone": _entry("path_stone.png", "stone", "_pavers", _pavers, (400, 400), "Flagstone path/steps", "standard"),
    "gazebo.pond_stone": _entry("pond_stone.png", "stone", "_pond_stone", _pond_stone, (500, 500), "Pond edging/rocks", "standard"),
    "gazebo.grass": _entry("grass.png", "grass", "_gazebo_grass", _gazebo_grass, (600, 600), "Gazebo lawn", "gazebo palette"),
    "gazebo.water": _entry("water.png", "water", "_gazebo_water", _gazebo_water, (700, 700), "Pond/fountain water", "gazebo palette"),
    "gazebo.foliage": _entry("foliage.png", "foliage", "_gazebo_foliage", _gazebo_foliage, (500, 500), "Gazebo trees/shrubs", "gazebo palette"),
    "gazebo.cabinet_wood": _entry("cabinet_wood.png", "wood", "_wood", GAZEBO_TEXTURES["cabinet_wood.png"], (400, 400), "Cabinet/vertical wood", "base=(196,168,122), seed=28, vertical=True"),
    "gazebo.metal": _entry("metal.png", "metal", "_metal", _metal, (400, 400), "Brushed metal", "standard"),
    "gazebo.cap_stone": _entry("cap_stone.png", "stone", "_cap_stone", _cap_stone, (500, 500), "Stone caps/thresholds", "standard"),
    "winter.snow": _entry("snow.png", "snow", "_snow", _snow, (900, 900), "Snow ground/roof dusting", "standard"),
    "winter.snow_foliage": _entry("snow_foliage.png", "snow", "_snow_foliage", _snow_foliage, (500, 500), "Snow on conifer tiers", "standard"),
    "winter.spruce": _entry("spruce.png", "foliage", "_spruce", _spruce, (450, 450), "Spruce needles", "standard"),
    "winter.bark": _entry("bark.png", "wood", "_bark", _bark, (400, 400), "Tree bark/firewood", "standard"),
}


def _write_set(out_dir: str | Path, mapping: dict, paths: dict[str, str] | None = None) -> dict[str, str]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    result = dict(paths or {})
    for name, fn in mapping.items():
        path = directory / name
        write_png(path, fn)
        result[name] = str(path.resolve()).replace("\\", "/")
    return result


def ensure_taj_textures(out_dir: str | Path) -> dict[str, str]:
    return _write_set(out_dir, TAJ_TEXTURES)


def ensure_gazebo_textures(out_dir: str | Path) -> dict[str, str]:
    return _write_set(out_dir, GAZEBO_TEXTURES)


def ensure_winter_textures(out_dir: str | Path) -> dict[str, str]:
    paths = _write_set(out_dir, GAZEBO_TEXTURES)
    return _write_set(out_dir, WINTER_EXTRA, paths)


def catalog_markdown() -> str:
    meta = {
        "id": "textures",
        "title": "Procedural texture library catalog",
        "triggers": ["texture", "material", "procedural texture", "repeat_mm", "текстура", "материал", "процедурная текстура"],
        "applies_to": ["demo", "normative"],
        "checked": True,
        "rules": {},
        "sources": [
            {"ref": "internal: scripts/texture_library.py CATALOG registry; stdlib PNG generators (no Pillow)", "checked": True}
        ],
    }
    lines = [
        "<!-- kb-meta",
        json.dumps(meta, ensure_ascii=False, indent=2),
        "-->",
        "# Procedural texture library catalog",
        "",
        "Generated by `scripts/texture_library.py` / `python scripts/knowledge_sync.py --write`; do not edit by hand.",
        "",
        "Only procedural generation is used (stdlib `zlib`/`struct`, no Pillow, no external assets).",
        "File names are benchmark-local: `taj.grass` and `gazebo.grass` both write `grass.png` into their own benchmark texture folder, so the catalog prefixes ids with the benchmark namespace.",
        "",
        "| ID | File | Category | Generator | Repeat, mm | Usage | Params |",
        "|---|---|---|---|---:|---|---|",
    ]
    for tex_id, entry in CATALOG.items():
        rw, rh = entry["repeat_mm"]
        lines.append(
            f"| `{tex_id}` | `{entry['file']}` | {entry['category']} | `{entry['generator']}` | "
            f"{rw} × {rh} | {entry['usage']} | {entry['params']} |"
        )
    lines += [
        "",
        f"Total: **{len(CATALOG)}** catalog entries; files are generated as 128 × 128 PNG into the benchmark's `textures/` directory.",
        "Check consistency: every catalog `generator` must exist in `scripts/texture_library.py` and be callable (`tests/test_texture_library.py`).",
        "",
    ]
    return "\n".join(lines)


def write_catalog(path: str | Path | None = None) -> Path:
    target = Path(path) if path else ROOT / "knowledge" / "textures.md"
    target.write_text(catalog_markdown(), encoding="utf-8")
    return target


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Procedural texture library")
    parser.add_argument("--out-dir", help="generate all gazebo+winter textures into this directory")
    parser.add_argument("--write-catalog", action="store_true", help="write knowledge/textures.md")
    args = parser.parse_args()
    if args.out_dir:
        result = ensure_winter_textures(args.out_dir)
        print(f"generated {len(result)} texture files in {args.out_dir}")
    if args.write_catalog or not args.out_dir:
        target = write_catalog()
        print(f"catalog written: {target}")
