#!/usr/bin/env python
"""Generate small seamless-ish procedural PNG textures with stdlib only.

Used by scripts/bench_taj_mahal.py; no Pillow dependency.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

SIZE = 128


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
        row = bytearray([0])  # filter type 0
        for x in range(SIZE):
            r, g, b = pixel_fn(x, y)
            row += bytes((_clamp(r), _clamp(g), _clamp(b)))
        rows.append(bytes(row))
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += _chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    png += _chunk(b"IEND", b"")
    path.write_bytes(png)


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


def _grass(x, y):
    n = (_hash(x, y, 3) - 0.5) * 24.0
    blade = math.sin(x * 0.33 + math.sin(y * 0.17) * 2.0) * 7.0
    return 76 + n + blade, 124 + n * 1.2 + blade, 58 + n * 0.6


def _water(x, y):
    wave = math.sin(x * 0.16 + math.sin(y * 0.09) * 2.5 + y * 0.05)
    n = (_hash(x, y, 4) - 0.5) * 8.0
    c = wave * 20.0
    return 46 + c * 0.6 + n, 118 + c * 0.8 + n, 168 + c + n


def _path(x, y):
    row = y // 32
    joint = (y % 32 == 0) or ((x + row * 16) % 32 == 0)
    n = (_hash(x, y, 5) - 0.5) * 10.0
    d = -28 if joint else 0
    return 204 + n + d, 172 + n + d, 128 + n + d * 0.8


def _foliage(x, y):
    blob = math.sin(x * 0.18) * math.cos(y * 0.16) + math.sin((x + y) * 0.11) * 0.6
    n = (_hash(x, y, 6) - 0.5) * 22.0
    c = blob * 12.0
    return 42 + c + n, 92 + c + n, 40 + c * 0.6 + n


def _earth(x, y):
    n = (_hash(x, y, 7) - 0.5) * 14.0
    speck = -25.0 if _hash(x // 2, y // 2, 8) > 0.94 else 0.0
    return 184 + n + speck, 158 + n + speck, 116 + n + speck


TEXTURES = {
    "marble.png": _marble,
    "sandstone.png": _sandstone,
    "grass.png": _grass,
    "water.png": _water,
    "path.png": _path,
    "foliage.png": _foliage,
    "earth.png": _earth,
}


def ensure_textures(out_dir: str | Path) -> dict[str, str]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}
    for name, fn in TEXTURES.items():
        path = directory / name
        write_png(path, fn)
        paths[name] = str(path.resolve()).replace("\\", "/")
    return paths


if __name__ == "__main__":
    out = ensure_textures("C:/skwork/taj/textures")
    for k, v in out.items():
        print(f"{k}: {v}")
