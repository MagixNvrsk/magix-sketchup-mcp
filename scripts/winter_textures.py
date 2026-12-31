#!/usr/bin/env python
"""Procedural textures for the winter pavilion benchmark (stdlib only)."""
from __future__ import annotations

import math
from pathlib import Path

from gazebo_textures import ensure_textures as ensure_base_textures
from taj_textures import _hash, write_png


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


EXTRA = {
    "snow.png": _snow,
    "snow_foliage.png": _snow_foliage,
    "spruce.png": _spruce,
    "bark.png": _bark,
}


def ensure_winter_textures(out_dir: str | Path) -> dict[str, str]:
    directory = Path(out_dir)
    paths = ensure_base_textures(directory)
    for name, fn in EXTRA.items():
        path = directory / name
        write_png(path, fn)
        paths[name] = str(path.resolve()).replace("\\", "/")
    return paths
