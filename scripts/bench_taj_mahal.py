#!/usr/bin/env python
"""Build the Taj Mahal complex in SketchUp via MCP in three detail levels.

Includes enclosure walls, gateway, corner towers, mausoleum with dome and
chhatris, 4 minarets, flanking red-sandstone buildings, charbagh garden with
paths, water channels/pool, lawns, and trees. Every group gets a colour
material; key surfaces also get procedural textures.

Usage:
    python scripts/bench_taj_mahal.py --dry-run
    python scripts/bench_taj_mahal.py --levels low,medium,high --smoke \
        --out-dir C:/skwork/taj --results C:/skwork/taj/results.json \
        --task-start-file C:/skwork/taj_task_start.txt
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mcp_bench_common import (  # noqa: E402
    BATCH_ENTRY_LIMIT,
    Bench,
    beam_part,
    box_part,
    build_scene_level,
    centered_box_part,
    clamp,
    close_connection,
    cone_part,
    cylinder_part,
    get_connection,
    oriented_box_part,
    plan_dry_run,
    SketchUpError,
    sphere_part,
)
from taj_textures import ensure_textures  # noqa: E402

# Scale 1:25: 300 m site -> 12000 mm; 73 m height -> ~2920 mm.
S = 6000.0
GROUND_H = 60.0
WALL_H = 330.0
WALL_T = 60.0
WALL_TOP = GROUND_H + WALL_H
WALL_LEN = 2 * (S - 90.0)
PLINTH_CY = 3600.0
PLINTH_HX = 2200.0
PLINTH_HY = 1900.0
PLINTH_H = 180.0
PLINTH_TOP = GROUND_H + PLINTH_H
MAIN_HALF = 950.0
MAIN_W = 2 * MAIN_HALF
MAIN_WALL_H = 1180.0
MAIN_TOP = PLINTH_TOP + MAIN_WALL_H  # 1420
MOON_Y = -5770.0
GARDEN_HALF_X = 4500.0
GARDEN_SOUTH = -5000.0
GARDEN_NORTH = 1450.0

MATERIALS = [
    ("Taj_Marble", "#F3EFE5"),
    ("Taj_Marble_Shade", "#D8D0BF"),
    ("Taj_Sandstone", "#B45A3C"),
    ("Taj_Sandstone_Dark", "#8E452E"),
    ("Taj_Grass", "#4E7A3A"),
    ("Taj_Water", "#2F78A8"),
    ("Taj_Path", "#C9A77A"),
    ("Taj_Foliage", "#2F5D2A"),
    ("Taj_Trunk", "#5A4632"),
    ("Taj_Gold", "#C9A227"),
    ("Taj_Recess", "#3A3835"),
    ("Taj_Ground", "#B89F7A"),
]

TEX_SPECS = {
    "marble": ("marble.png", "Taj_MarbleTex", 520.0, 520.0),
    "sandstone": ("sandstone.png", "Taj_SandstoneTex", 420.0, 420.0),
    "grass": ("grass.png", "Taj_GrassTex", 520.0, 520.0),
    "water": ("water.png", "Taj_WaterTex", 620.0, 620.0),
    "path": ("path.png", "Taj_PathTex", 360.0, 360.0),
    "foliage": ("foliage.png", "Taj_FoliageTex", 300.0, 300.0),
    "earth": ("earth.png", "Taj_EarthTex", 900.0, 900.0),
}
TEX: dict[str, str] = {}


def tx(name: str, width_mm: float | None = None, height_mm: float | None = None,
       material: str | None = None) -> dict:
    filename, mat, w, h = TEX_SPECS[name]
    return {
        "file": TEX[filename],
        "material": material or mat,
        "width_mm": width_mm or w,
        "height_mm": height_mm or h,
    }


class Builder:
    def __init__(self, level: str):
        self.level = level
        self.counter = 0

    def _name(self, tag: str) -> str:
        self.counter += 1
        return f"Taj_{self.level}_{tag}_{self.counter:05d}"

    def box(self, tag, mat, x0, y0, z0, sx, sy, sz, texture=None):
        p = box_part(self._name(tag), mat, x0, y0, z0, sx, sy, sz)
        if texture:
            p["tex"] = texture
        return p

    def cbox(self, tag, mat, cx, cy, cz, sx, sy, sz, texture=None):
        return self.box(tag, mat, cx - sx / 2.0, cy - sy / 2.0, cz - sz / 2.0,
                        sx, sy, sz, texture=texture)

    def cyl(self, tag, mat, cx, cy, z0, diameter, height, segments=24,
            texture=None, scale=None):
        p = cylinder_part(self._name(tag), mat, cx, cy, z0, diameter, height, segments, scale=scale)
        p["smooth"] = True
        if texture:
            p["tex"] = texture
        return p

    def cone(self, tag, mat, cx, cy, z0, diameter, height, segments=20, texture=None):
        p = cone_part(self._name(tag), mat, cx, cy, z0, diameter, height, segments)
        p["smooth"] = True
        if texture:
            p["tex"] = texture
        return p

    def sphere(self, tag, mat, cx, cy, cz, diameter, segments=24, texture=None, scale=None):
        p = sphere_part(self._name(tag), mat, cx, cy, cz, diameter, segments)
        p["smooth"] = True
        if scale is not None:
            p["scale"] = [float(scale[0]), float(scale[1]), float(scale[2])]
        if texture:
            p["tex"] = texture
        return p

    def beam(self, tag, mat, p1, p2, thickness, texture=None):
        p = beam_part(self._name(tag), mat, p1, p2, thickness)
        if p and texture:
            p["tex"] = texture
        return p


# ---------------------------------------------------------------------------
# Site, enclosure, towers, gateway
# ---------------------------------------------------------------------------
def add_ground_and_garden(b: Builder, detail: str) -> tuple[list[dict], list[dict], list[dict]]:
    ground = [b.box("ground", "Taj_Ground", -S, -S, 0.0, 2 * S, 2 * S, GROUND_H,
                    texture=tx("earth", 1000, 1000))]
    paths = [
        b.box("path", "Taj_Path", -450.0, -5400.0, GROUND_H, 900.0, 7100.0, 12.0,
              texture=tx("path")),
        b.box("path", "Taj_Path", -GARDEN_HALF_X, -1950.0, GROUND_H, 2 * GARDEN_HALF_X, 900.0, 12.0,
              texture=tx("path")),
    ]
    lawns = []
    for sx in (-1, 1):
        x0 = -GARDEN_HALF_X if sx < 0 else 480.0
        x1 = -480.0 if sx < 0 else GARDEN_HALF_X
        lawns.append(b.box("lawn", "Taj_Grass", x0, GARDEN_SOUTH, GROUND_H,
                           x1 - x0, -2020.0 - GARDEN_SOUTH, 14.0, texture=tx("grass")))
        lawns.append(b.box("lawn", "Taj_Grass", x0, -980.0, GROUND_H,
                           x1 - x0, GARDEN_NORTH - (-980.0), 14.0, texture=tx("grass")))
    return ground, paths, lawns


def add_water(b: Builder, detail: str) -> list[dict]:
    parts = []
    # central pool 1000 x 1000 centered (0, -1500)
    parts.append(b.box("pool", "Taj_Water", -500.0, -2000.0, GROUND_H, 1000.0, 1000.0, 20.0,
                       texture=tx("water")))
    # channels
    for (x0, y0, sx, sy) in [(-90.0, -4400.0, 180.0, 2400.0),
                             (-90.0, -1000.0, 180.0, 2550.0),
                             (-3900.0, -1590.0, 3400.0, 180.0),
                             (500.0, -1590.0, 3400.0, 180.0)]:
        parts.append(b.box("channel", "Taj_Water", x0, y0, GROUND_H, sx, sy, 18.0,
                           texture=tx("water")))
    # marble rims: pool 4 edges + channels
    rim_h = 28.0
    rim_w = 55.0
    for sign in (-1, 1):
        parts.append(b.box("rim", "Taj_Marble", -500.0 - rim_w, -2000.0 - rim_w + (1000.0 + 2 * rim_w if sign > 0 else 0.0),
                           GROUND_H, 1000.0 + 2 * rim_w, rim_w, rim_h))
        parts.append(b.box("rim", "Taj_Marble", -500.0 - rim_w + (1000.0 + 2 * rim_w if sign > 0 else 0.0), -2000.0,
                           GROUND_H, rim_w, 1000.0, rim_h))
    for (x0, y0, sx, sy) in [(-90.0, -4400.0, 180.0, 2400.0),
                             (-90.0, -1000.0, 180.0, 2550.0),
                             (-3900.0, -1590.0, 3400.0, 180.0),
                             (500.0, -1590.0, 3400.0, 180.0)]:
        if sx >= sy:  # horizontal channel
            parts.append(b.box("rim", "Taj_Marble", x0, y0 - rim_w, GROUND_H, sx, rim_w, rim_h))
            parts.append(b.box("rim", "Taj_Marble", x0, y0 + sy, GROUND_H, sx, rim_w, rim_h))
        else:  # vertical channel
            parts.append(b.box("rim", "Taj_Marble", x0 - rim_w, y0, GROUND_H, rim_w, sy, rim_h))
            parts.append(b.box("rim", "Taj_Marble", x0 + sx, y0, GROUND_H, rim_w, sy, rim_h))
    if detail in ("medium", "high"):
        parts.append(b.cyl("fountain", "Taj_Marble", 0.0, -1500.0, GROUND_H + 20.0, 130.0, 120.0, 16))
        parts.append(b.sphere("fountain", "Taj_Water", 0.0, -1500.0, GROUND_H + 150.0, 160.0, 16))
    return parts


def add_tree(b: Builder, x: float, y: float, detail: str) -> list[dict]:
    parts = []
    z0 = GROUND_H + 14.0
    parts.append(b.cyl("trunk", "Taj_Trunk", x, y, z0, 38.0, 170.0, 10))
    parts.append(b.sphere("canopy", "Taj_Foliage", x, y, z0 + 170.0 + 90.0, 220.0, 16,
                          texture=tx("foliage")))
    if detail == "high":
        parts.append(b.sphere("canopy", "Taj_Foliage", x + 45.0, y - 35.0, z0 + 235.0, 150.0, 12))
    return parts


def add_trees(b: Builder, detail: str) -> list[dict]:
    per_quad = {"low": 3, "medium": 6, "high": 10}[detail]
    xs = [850.0, 1900.0, 3000.0, 4100.0]
    ys_south = [-4750.0, -4000.0, -3200.0, -2400.0]
    ys_north = [-700.0, 100.0, 800.0, 1350.0]
    parts = []
    for sx in (-1, 1):
        for ys in (ys_south, ys_north):
            candidates = [(sx * x, y) for y in ys for x in xs]
            n = min(per_quad, len(candidates))
            picks = [candidates[round(i * (len(candidates) - 1) / max(1, n - 1))] for i in range(n)]
            for (x, y) in picks:
                parts.extend(add_tree(b, x, y, detail))
    return parts


def add_tower(b: Builder, cx: float, cy: float, detail: str) -> list[dict]:
    z0 = GROUND_H
    parts = []
    if detail == "low":
        parts.append(b.cyl("ctower", "Taj_Sandstone", cx, cy, z0, 190.0, 520.0, 16,
                           texture=tx("sandstone")))
        parts.append(b.sphere("ctower_cap", "Taj_Marble", cx, cy, z0 + 520.0 + 110.0, 220.0, 18))
        parts.append(b.cone("ctower_finial", "Taj_Gold", cx, cy, z0 + 520.0 + 220.0, 30.0, 90.0, 12))
        return parts
    base_h = 90.0 if detail == "medium" else 110.0
    parts.append(b.cbox("ctower_base", "Taj_Sandstone_Dark", cx, cy, z0 + base_h / 2.0,
                        240.0, 240.0, base_h))
    body_z = z0 + base_h
    if detail == "medium":
        body_h, top_d, top_s = 470.0, 170.0, 210.0
    else:
        body_h, top_d, top_s = 430.0, 170.0, 210.0
    parts.append(b.cyl("ctower_body", "Taj_Sandstone", cx, cy, body_z, 160.0, body_h, 18,
                       texture=tx("sandstone")))
    z = body_z + body_h
    parts.append(b.cyl("ctower_balcony", "Taj_Sandstone_Dark", cx, cy, z, 230.0, 36.0, 18))
    z += 36.0
    if detail == "high":
        parts.append(b.cyl("ctower_body2", "Taj_Sandstone", cx, cy, z, 136.0, 120.0, 18,
                           texture=tx("sandstone")))
        z += 120.0
        parts.append(b.cyl("ctower_balcony", "Taj_Sandstone_Dark", cx, cy, z, 205.0, 30.0, 18))
        z += 30.0
    parts.append(b.cyl("ctower_drum", "Taj_Marble", cx, cy, z, top_d, 60.0, 18,
                       texture=tx("marble")))
    z += 60.0
    parts.append(b.sphere("ctower_dome", "Taj_Marble", cx, cy, z + top_s / 2.0, top_s, 18,
                          texture=tx("marble")))
    z += top_s
    parts.append(b.cone("ctower_finial", "Taj_Gold", cx, cy, z, 30.0, 90.0, 12))
    return parts


def add_enclosure(b: Builder, detail: str) -> list[dict]:
    parts = []
    zc = GROUND_Z = GROUND_H + WALL_H / 2.0
    walls = [
        (0.0, S - WALL_T / 2.0, WALL_LEN, WALL_T),
        (0.0, -(S - WALL_T / 2.0), WALL_LEN, WALL_T),
        (S - WALL_T / 2.0, 0.0, WALL_T, WALL_LEN),
        (-(S - WALL_T / 2.0), 0.0, WALL_T, WALL_LEN),
    ]
    for (cx, cy, sx, sy) in walls:
        parts.append(b.cbox("wall", "Taj_Sandstone", cx, cy, zc, sx, sy, WALL_H,
                            texture=tx("sandstone")))
        parts.append(b.cbox("wallcap", "Taj_Sandstone_Dark", cx, cy, WALL_TOP + 14.0,
                            sx + 24.0, sy + 24.0, 28.0))
    n_merlons = {"low": 0, "medium": 4, "high": 9}[detail]
    if n_merlons:
        span = WALL_LEN / 2.0 - 220.0
        for (vertical, sign) in ((False, 1), (False, -1), (True, 1), (True, -1)):
            for k in range(n_merlons):
                pos = -span + 2 * span * k / max(1, n_merlons - 1)
                if not vertical:
                    if sign < 0 and abs(pos) < 820.0:
                        continue
                    parts.append(b.cbox("merlon", "Taj_Sandstone_Dark", pos,
                                        sign * (S - WALL_T / 2.0), WALL_TOP + 28.0 + 27.5,
                                        90.0, WALL_T + 10.0, 55.0))
                else:
                    parts.append(b.cbox("merlon", "Taj_Sandstone_Dark",
                                        sign * (S - WALL_T / 2.0), pos, WALL_TOP + 28.0 + 27.5,
                                        WALL_T + 10.0, 90.0, 55.0))
    for cx, cy in [(S - 110.0, S - 110.0), (S - 110.0, -(S - 110.0)),
                   (-(S - 110.0), S - 110.0), (-(S - 110.0), -(S - 110.0))]:
        parts.extend(add_tower(b, cx, cy, detail))
    return parts


def add_gateway(b: Builder, detail: str) -> list[dict]:
    parts = []
    z0 = GROUND_H
    gw, gd, gh = 1500.0, 460.0, 640.0
    cy = -5770.0
    parts.append(b.cbox("gateway", "Taj_Sandstone", 0.0, cy, z0 + gh / 2.0,
                        gw, gd, gh, texture=tx("sandstone")))
    front_y = cy - gd / 2.0
    parts.append(b.cbox("gate_arch", "Taj_Recess", 0.0, front_y - 6.0, z0 + 120.0 + 210.0,
                        300.0, 24.0, 420.0))
    if detail in ("medium", "high"):
        for sign in (-1, 1):
            parts.append(b.cbox("gate_pilaster", "Taj_Marble",
                                sign * 185.0, front_y - 10.0, z0 + 170.0 + 230.0,
                                54.0, 40.0, 460.0))
        parts.append(b.cbox("gate_lintel", "Taj_Marble", 0.0, front_y - 10.0,
                            z0 + 630.0 + 25.0, 410.0, 42.0, 50.0))
        for sign in (-1, 1):
            parts.append(b.cbox("gate_arch", "Taj_Recess", sign * 470.0, front_y - 5.0,
                                z0 + 80.0 + 115.0, 160.0, 20.0, 230.0))
    # central dome on gateway
    z = z0 + gh
    parts.append(b.cyl("gate_drum", "Taj_Marble", 0.0, cy, z, 300.0, 70.0, 20,
                       texture=tx("marble")))
    z += 70.0
    parts.append(b.sphere("gate_dome", "Taj_Marble", 0.0, cy, z + 160.0, 320.0, 20,
                          texture=tx("marble")))
    z += 320.0
    parts.append(b.cone("gate_finial", "Taj_Gold", 0.0, cy, z, 36.0, 100.0, 12))
    if detail != "low":
        for sx in (-1, 1):
            for sy in (-1, 1):
                cx, ccy = sx * 560.0, cy + sy * 120.0
                parts.append(b.cyl("gate_chat", "Taj_Marble", cx, ccy, z0 + gh, 110.0, 55.0, 14))
                parts.append(b.sphere("gate_chat", "Taj_Marble", cx, ccy, z0 + gh + 55.0 + 70.0, 140.0, 14,
                                      texture=tx("marble")))
                if detail == "high":
                    parts.append(b.cone("gate_chat_finial", "Taj_Gold", cx, ccy,
                                        z0 + gh + 55.0 + 140.0, 20.0, 55.0, 10))
    return parts


# ---------------------------------------------------------------------------
# Mausoleum, minarets, annexes
# ---------------------------------------------------------------------------
def add_plinth(b: Builder, detail: str) -> list[dict]:
    parts = [b.cbox("plinth", "Taj_Marble", 0.0, PLINTH_CY, GROUND_H + PLINTH_H / 2.0,
                    2 * PLINTH_HX, 2 * PLINTH_HY, PLINTH_H, texture=tx("marble", 700, 700))]
    n_steps = {"low": 1, "medium": 2, "high": 3}[detail]
    for i in range(n_steps):
        h = PLINTH_H * (i + 1) / n_steps
        y0 = 1700.0 - 180.0 * (n_steps - i)
        parts.append(b.box("step", "Taj_Marble", -440.0, y0, GROUND_H,
                           880.0 - 80.0 * (n_steps - 1 - i), 1700.0 - y0, h,
                           texture=tx("marble", 400, 400)))
    return parts


def add_main_building(b: Builder, detail: str) -> tuple[list[dict], list[dict]]:
    """Returns (mausoleum parts, minaret parts) sharing detail level."""
    parts = []
    cy = PLINTH_CY
    z0 = PLINTH_TOP
    # main marble cube
    parts.append(b.cbox("mausoleum", "Taj_Marble", 0.0, cy, z0 + MAIN_WALL_H / 2.0,
                        MAIN_W, MAIN_W, MAIN_WALL_H, texture=tx("marble", 600, 600)))
    # south facade central iwan (dark recess), frame, side arches
    front_y = cy - MAIN_W / 2.0
    parts.append(b.cbox("iwan", "Taj_Recess", 0.0, front_y - 8.0, z0 + 300.0 + 360.0,
                        330.0, 18.0, 720.0))
    if detail != "low":
        for sign in (-1, 1):
            parts.append(b.cbox("iwan_frame", "Taj_Marble_Shade",
                                sign * 190.0, front_y - 12.0, z0 + 330.0 + 400.0,
                                52.0, 34.0, 800.0))
        parts.append(b.cbox("iwan_lintel", "Taj_Marble_Shade", 0.0,
                            front_y - 12.0, z0 + 1060.0 + 28.0, 440.0, 38.0, 56.0))
        for sign in (-1, 1):
            parts.append(b.cbox("side_arch", "Taj_Recess", sign * 620.0, front_y - 6.0,
                                z0 + 380.0 + 210.0, 170.0, 16.0, 420.0))
    if detail == "high":
        # extra side arches on south + east/west faces
        for sign in (-1, 1):
            parts.append(b.cbox("side_arch", "Taj_Recess", sign * 360.0, front_y - 6.0,
                                z0 + 380.0 + 210.0, 150.0, 16.0, 420.0))
            parts.append(b.cbox("side_arch", "Taj_Recess", sign * (MAIN_HALF + 6.0), cy,
                                z0 + 380.0 + 210.0, 16.0, 230.0, 420.0))
        # corner pilasters on roof level
        for sx in (-1, 1):
            for sy in (-1, 1):
                parts.append(b.cbox("corner_pilaster", "Taj_Marble_Shade",
                                    sx * 900.0, cy + sy * 900.0, z0 + MAIN_WALL_H / 2.0,
                                    90.0, 90.0, MAIN_WALL_H + 40.0))
    # roof slab, drum, onion dome, finial
    parts.append(b.cbox("roof", "Taj_Marble", 0.0, cy, MAIN_TOP + 30.0, 2020.0, 2020.0, 60.0,
                        texture=tx("marble", 600, 600)))
    z = MAIN_TOP + 60.0
    parts.append(b.cyl("drum", "Taj_Marble", 0.0, cy, z, 940.0, 280.0, 36,
                       texture=tx("marble", 500, 500)))
    z += 280.0
    parts.append(b.sphere("dome", "Taj_Marble", 0.0, cy, z + 540.0, 1080.0, 32,
                          texture=tx("marble", 600, 600), scale=[1.0, 1.0, 1.06]))
    z += 1080.0
    parts.append(b.cyl("finial_stem", "Taj_Gold", 0.0, cy, z, 42.0, 110.0, 12))
    parts.append(b.cone("finial", "Taj_Gold", 0.0, cy, z + 110.0, 78.0, 140.0, 12))
    # four roof chhatris
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, ccy = sx * 760.0, cy + sy * 760.0
            cz = MAIN_TOP + 60.0
            parts.append(b.cyl("chhatri_drum", "Taj_Marble", cx, ccy, cz, 270.0, 150.0, 18,
                               texture=tx("marble", 360, 360)))
            parts.append(b.sphere("chhatri_dome", "Taj_Marble", cx, ccy, cz + 150.0 + 160.0,
                                  340.0, 20, texture=tx("marble", 360, 360)))
            if detail != "low":
                parts.append(b.cone("chhatri_finial", "Taj_Gold", cx, ccy,
                                    cz + 150.0 + 320.0, 26.0, 75.0, 10))
            if detail == "high":
                for dx in (-110.0, 110.0):
                    for dy in (-110.0, 110.0):
                        parts.append(b.cyl("chhatri_col", "Taj_Marble_Shade", cx + dx, ccy + dy,
                                           cz, 32.0, 150.0, 10))
    minarets = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            minarets.extend(add_minaret(b, sx * 1750.0, cy + sy * 1600.0, detail))
    return parts, minarets


def add_minaret(b: Builder, cx: float, cy: float, detail: str) -> list[dict]:
    z0 = PLINTH_TOP
    parts = []
    if detail == "low":
        parts.append(b.cyl("minaret", "Taj_Marble", cx, cy, z0, 150.0, 1550.0, 20,
                           texture=tx("marble", 380, 380)))
        parts.append(b.sphere("minaret_dome", "Taj_Marble", cx, cy, z0 + 1550.0 + 105.0, 210.0, 18,
                              texture=tx("marble", 300, 300)))
        parts.append(b.cone("minaret_finial", "Taj_Gold", cx, cy, z0 + 1550.0 + 210.0, 26.0, 80.0, 10))
        return parts
    base_h = 80.0 if detail == "medium" else 95.0
    parts.append(b.cbox("minaret_base", "Taj_Marble", cx, cy, z0 + base_h / 2.0,
                        230.0, 230.0, base_h))
    z = z0 + base_h
    segs = [(150.0, 650.0, 230.0, 35.0), (136.0, 600.0, 210.0, 35.0)]
    if detail == "high":
        segs = [(158.0, 600.0, 250.0, 35.0), (142.0, 540.0, 230.0, 35.0), (128.0, 480.0, 210.0, 35.0)]
    for i, (dia, h, bal_d, bal_h) in enumerate(segs):
        parts.append(b.cyl("minaret", "Taj_Marble", cx, cy, z, dia, h, 20,
                           texture=tx("marble", 380, 380)))
        z += h
        parts.append(b.cyl("balcony", "Taj_Marble_Shade", cx, cy, z, bal_d, bal_h, 20))
        z += bal_h
    parts.append(b.cyl("minaret_pavilion", "Taj_Marble", cx, cy, z, 190.0, 95.0, 18,
                       texture=tx("marble", 320, 320)))
    z += 95.0
    parts.append(b.sphere("minaret_dome", "Taj_Marble", cx, cy, z + 120.0, 240.0, 18,
                          texture=tx("marble", 300, 300)))
    z += 240.0
    parts.append(b.cone("minaret_finial", "Taj_Gold", cx, cy, z, 28.0, 85.0, 10))
    return parts


def add_annex(b: Builder, cx: float, detail: str) -> list[dict]:
    parts = []
    z0 = PLINTH_TOP
    w, d, h = 520.0, 1000.0, 480.0
    parts.append(b.cbox("annex", "Taj_Sandstone", cx, PLINTH_CY, z0 + h / 2.0,
                        w, d, h, texture=tx("sandstone", 420, 420)))
    # dark recesses on front (south) face
    if detail != "low":
        for off in (-300.0, 0.0, 300.0):
            parts.append(b.cbox("annex_arch", "Taj_Recess", cx, PLINTH_CY - d / 2.0 - 6.0,
                                z0 + 150.0 + 130.0, 130.0, 16.0, 260.0))
    # small domes on roof
    n_domes = 1 if detail == "low" else (3 if detail == "medium" else 3)
    if n_domes == 1:
        offs = [0.0]
    else:
        offs = [-300.0, 0.0, 300.0]
    for off in offs:
        cy = PLINTH_CY + off
        parts.append(b.cyl("annex_drum", "Taj_Marble", cx, cy, z0 + h, 150.0, 50.0, 16,
                           texture=tx("marble", 300, 300)))
        parts.append(b.sphere("annex_dome", "Taj_Marble", cx, cy, z0 + h + 50.0 + 90.0, 180.0, 16,
                              texture=tx("marble", 300, 300)))
        if detail == "high":
            parts.append(b.cone("annex_finial", "Taj_Gold", cx, cy, z0 + h + 50.0 + 180.0,
                                18.0, 50.0, 10))
    return parts


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------
def generate_level(level: str) -> list[tuple[str, list[dict]]]:
    b = Builder(level)
    ground, paths, lawns = add_ground_and_garden(b, level)
    phases = [
        ("ground", ground + paths + lawns),
        ("water", add_water(b, level)),
        ("enclosure", add_enclosure(b, level)),
        ("gateway", add_gateway(b, level)),
        ("trees", add_trees(b, level)),
        ("plinth", add_plinth(b, level)),
    ]
    mausoleum, minarets = add_main_building(b, level)
    phases.append(("mausoleum", mausoleum))
    phases.append(("minarets", minarets))
    annexes = add_annex(b, -1550.0, level) + add_annex(b, 1550.0, level)
    phases.append(("annexes", annexes))
    return phases


GENERATORS = {
    "low": lambda: generate_level("low"),
    "medium": lambda: generate_level("medium"),
    "high": lambda: generate_level("high"),
}


def dry_run(levels: list[str]) -> int:
    plans = {}
    ok = True
    for level in levels:
        plan = plan_dry_run(GENERATORS[level](), MATERIALS)
        plans[level] = plan
        ok = ok and plan["ok"]
    print(json.dumps({"ok": ok, "levels": plans}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def parse_task_start(path: str | None) -> datetime | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    return datetime.fromisoformat(p.read_text(encoding="utf-8-sig").strip())


async def main_async(args, launch_time: datetime):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    levels = [x.strip() for x in args.levels.split(",") if x.strip()]
    conn = await get_connection()
    results = []
    try:
        for level in levels:
            print(f"=== level: {level} ===", flush=True)
            phases = GENERATORS[level]()
            res = await build_scene_level(
                conn, level, phases, MATERIALS, out_dir, prefix="taj-mahal",
                smoke=args.smoke, camera_vec=(0.95, -1.55, 0.72),
                camera_distance_factor=1.45, camera_fov=36.0,
                width=1600, height=1000,
            )
            results.append(res)
            print(json.dumps({k: v for k, v in res.items() if k != "calls"},
                             ensure_ascii=False, indent=2), flush=True)
    finally:
        await close_connection()

    task_start = parse_task_start(args.task_start_file)
    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "script_launched_at": launch_time.isoformat(),
        "task_started_at": task_start.isoformat() if task_start else None,
        "preparation_time_seconds": round((launch_time - task_start).total_seconds(), 1)
        if task_start else None,
        "levels_order": levels,
        "results": results,
    }
    results_path = Path(args.results) if args.results else out_dir / "results.json"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Results written: {results_path}")
    return 0 if all(not r["errors"] for r in results) else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", default="low,medium,high")
    parser.add_argument("--out-dir", default="C:/skwork/taj")
    parser.add_argument("--results", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--task-start-file", default=None)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    texture_paths = ensure_textures(out_dir / "textures")
    TEX.clear()
    TEX.update(texture_paths)
    if args.dry_run:
        return dry_run([x.strip() for x in args.levels.split(",") if x.strip()])
    launch_time = datetime.now().astimezone()
    try:
        return asyncio.run(main_async(args, launch_time))
    except (ConnectionError, OSError) as exc:
        print(f"SketchUp unreachable: {exc}", file=sys.stderr)
        return 2
    except SketchUpError as exc:
        print(f"SketchUp error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
