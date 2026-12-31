#!/usr/bin/env python
"""Compatibility wrapper: texture generators moved to texture_library.py.

Kept so existing benchmark scripts and external imports keep working.
New code should import from texture_library.
"""
from __future__ import annotations

from texture_library import (  # noqa: F401
    GAZEBO_TEXTURES as TEXTURES,
    SIZE,
    _bark,
    _brick,
    _cap_stone,
    _clamp,
    _gazebo_foliage,
    _gazebo_grass,
    _gazebo_water,
    _granite,
    _hash,
    _metal,
    _pavers,
    _pond_stone,
    _shingle,
    _soffit,
    _stone_wall,
    _tiles,
    _wood,
    ensure_gazebo_textures as ensure_textures,
    write_png,
)
