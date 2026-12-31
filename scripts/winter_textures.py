#!/usr/bin/env python
"""Compatibility wrapper: texture generators moved to texture_library.py.

Kept so existing benchmark scripts and external imports keep working.
New code should import from texture_library.
"""
from __future__ import annotations

from texture_library import (  # noqa: F401
    WINTER_EXTRA as EXTRA,
    _bark,
    _hash,
    _snow,
    _snow_foliage,
    _spruce,
    ensure_winter_textures,
    write_png,
)
