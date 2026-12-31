#!/usr/bin/env python
"""Compatibility wrapper: texture generators moved to texture_library.py.

Kept so existing benchmark scripts and external imports keep working.
New code should import from texture_library.
"""
from __future__ import annotations

from texture_library import (  # noqa: F401
    SIZE,
    TAJ_TEXTURES as TEXTURES,
    _clamp,
    _earth,
    _hash,
    _marble,
    _sandstone,
    _taj_foliage,
    _taj_grass,
    _taj_path,
    _taj_water,
    ensure_taj_textures as ensure_textures,
    write_png,
)

if __name__ == "__main__":
    out = ensure_textures("C:/skwork/taj/textures")
    for k, v in out.items():
        print(f"{k}: {v}")
