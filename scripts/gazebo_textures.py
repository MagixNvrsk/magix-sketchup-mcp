#!/usr/bin/env python
"""Procedural textures for the gazebo/BBQ model (stdlib only, 128×128 PNGs)."""
from __future__ import annotations

import math
from pathlib import Path

from taj_textures import SIZE, _clamp, _hash, write_png


def _floor(x): return int(x)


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


def _grass(x, y):
    n = (_hash(x, y, 16) - 0.5) * 30.0
    blade = math.sin(x * 0.4 + math.sin(y * 0.18) * 2.0) * 8.0
    return 70 + n + blade, 124 + n + blade, 54 + n * 0.7


def _water(x, y):
    wave = math.sin(x * 0.16 + math.sin(y * 0.09) * 2.2 + y * 0.05) * 20.0
    n = (_hash(x, y, 17) - 0.5) * 8.0
    return 44 + wave * 0.6 + n, 116 + wave * 0.8 + n, 168 + wave + n


def _pond_stone(x, y):
    n = (_hash(x, y, 18) - 0.5) * 26.0
    moss = max(0.0, math.sin(x * 0.12) * math.cos(y * 0.11)) * 12.0
    return 124 + n - moss * 0.4, 126 + n + moss * 0.5, 118 + n - moss * 0.2


def _foliage(x, y):
    blob = math.sin(x * 0.18) * math.cos(y * 0.16) + math.sin((x + y) * 0.11) * 0.6
    n = (_hash(x, y, 19) - 0.5) * 24.0
    c = blob * 13.0
    return 40 + c + n, 92 + c + n, 38 + c * 0.6 + n


def _metal(x, y):
    n = (_hash(x, y, 20) - 0.5) * 8.0
    brushed = math.sin(y * 0.55) * 7.0
    return 88 + brushed + n, 92 + brushed + n, 97 + brushed + n


def _cap_stone(x, y):
    n = (_hash(x, y, 21) - 0.5) * 18.0
    return 186 + n, 181 + n, 170 + n


TEXTURES = {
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
    "grass.png": _grass,
    "water.png": _water,
    "pond_stone.png": _pond_stone,
    "foliage.png": _foliage,
    "cabinet_wood.png": _wood((196, 168, 122), 28, vertical=True),
    "metal.png": _metal,
    "cap_stone.png": _cap_stone,
}


def ensure_textures(out_dir: str | Path) -> dict[str, str]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, fn in TEXTURES.items():
        path = directory / name
        write_png(path, fn)
        paths[name] = str(path.resolve()).replace("\\", "/")
    return paths
