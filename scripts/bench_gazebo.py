#!/usr/bin/env python
"""Build a maximally detailed gazebo with brick BBQ, brick fence and garden.

Single maximal-detail run through MCP. Real-world mm scale (bricks 250x120x65,
mortar joint 10 mm). Every brick is a separate group; mortar cores fill joints.
All groups are assigned to separate layers via '<Layer>__<tag>__<counter>' names.

Usage:
    python scripts/bench_gazebo.py --dry-run
    python scripts/bench_gazebo.py --out-dir C:/skwork/gazebo-... --results ... \
        --task-start-file C:/skwork/gazebo_task_start.txt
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
from gazebo_textures import ensure_textures  # noqa: E402

# ---------------------------------------------------------------------------
# Dimensions (mm, real scale)
# ---------------------------------------------------------------------------
BL, BW, BH = 250.0, 120.0, 65.0
JOINT = 10.0
MOD_L = BL + JOINT          # 260
COURSE = BH + JOINT         # 75

SITE_HX, SITE_HY = 5500.0, 4000.0

GZ_W, GZ_D = 6000.0, 4000.0
GZ_X0, GZ_X1 = -3000.0, 3000.0
GZ_Y0, GZ_Y1 = -1200.0, 2800.0
GZ_YC = 800.0
FLOOR_H = 150.0

ROOF_A, ROOF_B = 3500.0, 2500.0
ROOF_ZE = 2700.0
ROOF_PITCH = math.tan(math.radians(30.0))
ROOF_ZR = ROOF_ZE + ROOF_B * ROOF_PITCH
ROOF_RIDGE_HALF = ROOF_A - ROOF_B
ROOF_SLOPE = math.hypot(ROOF_B, ROOF_ZR - ROOF_ZE)

LAYERS = [
    "Site_Grass", "Site_Paths", "Site_Pond", "Site_Fountain", "Site_Trees",
    "Fence_Bricks", "Fence_Mortar", "Fence_Cap",
    "Gazebo_Floor", "Gazebo_Steps", "Gazebo_Frame", "Gazebo_StoneWall",
    "Gazebo_Glass", "Gazebo_GlassFrame",
    "Roof_Fascia", "Roof_Rafters", "Roof_Lathing", "Roof_Finish",
    "Roof_Soffit", "Roof_Flashing",
    "BBQ_Bricks", "BBQ_Mortar", "BBQ_Trim", "BBQ_Counter", "BBQ_Cabinets",
    "BBQ_Metal",
]

MATERIALS = [
    ("Gazebo_Glass", "#BFE4EE", 0.10),  # 90% transparent
    ("Gazebo_Metal", "#4E5358"),
    ("Stainless_Steel", "#C6CBD0"),
    ("Firebox_Dark", "#1C1814"),
    ("Mortar_Plain", "#B0AAA0"),
    ("Cap_Stone_Plain", "#BAB4A8"),
]

TEX_SPECS = {
    "brick_red": ("brick_red.png", "Brick_RedTex", 260.0, 130.0),
    "brick_dark": ("brick_dark.png", "Brick_DarkTex", 260.0, 130.0),
    "brick_buff": ("brick_buff.png", "Brick_BuffTex", 260.0, 130.0),
    "mortar": ("mortar.png", "MortarTex", 300.0, 300.0),
    "wood_frame": ("wood_frame.png", "Wood_FrameTex", 500.0, 500.0),
    "wood_dark": ("wood_dark.png", "Wood_DarkTex", 500.0, 500.0),
    "wood_soffit": ("wood_soffit.png", "Wood_SoffitTex", 500.0, 500.0),
    "shingle": ("shingle.png", "Roof_ShingleTex", 800.0, 800.0),
    "tile_floor": ("tile_floor.png", "Tile_FloorTex", 600.0, 600.0),
    "stone_wall": ("stone_wall.png", "Stone_WallTex", 800.0, 600.0),
    "counter_stone": ("counter_stone.png", "Counter_StoneTex", 500.0, 500.0),
    "path_stone": ("path_stone.png", "Path_StoneTex", 400.0, 400.0),
    "grass": ("grass.png", "Grass_Tex", 600.0, 600.0),
    "water": ("water.png", "Water_Tex", 700.0, 700.0),
    "pond_stone": ("pond_stone.png", "Pond_StoneTex", 500.0, 500.0),
    "foliage": ("foliage.png", "Foliage_Tex", 500.0, 500.0),
    "cabinet_wood": ("cabinet_wood.png", "Cabinet_WoodTex", 400.0, 400.0),
    "metal": ("metal.png", "Metal_Tex", 400.0, 400.0),
    "cap_stone": ("cap_stone.png", "Cap_StoneTex", 500.0, 500.0),
}
TEX: dict[str, str] = {}


def tex_for(key: str, w: float | None = None, h: float | None = None) -> dict:
    file_name, mat, tw, th = TEX_SPECS[key]
    return {"file": TEX[file_name], "material": mat,
            "width_mm": w or tw, "height_mm": h or th}


class Builder:
    def __init__(self):
        self.counter = 0

    def _name(self, layer: str, tag: str) -> str:
        self.counter += 1
        return f"{layer}__{tag}__{self.counter:05d}"

    def box(self, layer, tag, mat, x0, y0, z0, sx, sy, sz, tex=None):
        p = box_part(self._name(layer, tag), mat, x0, y0, z0, sx, sy, sz)
        if tex:
            p["tex"] = tex
        return p

    def cbox(self, layer, tag, mat, cx, cy, cz, sx, sy, sz, tex=None):
        return self.box(layer, tag, mat, cx - sx / 2.0, cy - sy / 2.0, cz - sz / 2.0,
                        sx, sy, sz, tex=tex)

    def rbox(self, layer, tag, mat, cx, cy, cz, sx, sy, sz, rotation=(0, 0, 0), tex=None):
        p = oriented_box_part(self._name(layer, tag), mat, cx, cy, cz, sx, sy, sz, rotation)
        if tex:
            p["tex"] = tex
        return p

    def beam(self, layer, tag, mat, p1, p2, thickness, tex=None):
        p = beam_part(self._name(layer, tag), mat, p1, p2, thickness)
        if p and tex:
            p["tex"] = tex
        return p

    def cyl(self, layer, tag, mat, cx, cy, z0, d, h, segments=20, tex=None,
            scale=None, smooth=True):
        p = cylinder_part(self._name(layer, tag), mat, cx, cy, z0, d, h, segments, scale=scale)
        if tex:
            p["tex"] = tex
        if smooth:
            p["smooth"] = True
        return p

    def cone(self, layer, tag, mat, cx, cy, z0, d, h, segments=16, tex=None,
             smooth=True, scale=None):
        p = cone_part(self._name(layer, tag), mat, cx, cy, z0, d, h, segments)
        if tex:
            p["tex"] = tex
        if scale is not None:
            p["scale"] = [float(scale[0]), float(scale[1]), float(scale[2])]
        if smooth:
            p["smooth"] = True
        return p

    def sphere(self, layer, tag, mat, cx, cy, cz, d, segments=20, tex=None,
               scale=None, smooth=True):
        p = sphere_part(self._name(layer, tag), mat, cx, cy, cz, d, segments)
        if tex:
            p["tex"] = tex
        if scale is not None:
            p["scale"] = [float(scale[0]), float(scale[1]), float(scale[2])]
        if smooth:
            p["smooth"] = True
        return p


# ---------------------------------------------------------------------------
# Brick masonry helpers
# ---------------------------------------------------------------------------
def subtract_intervals(a: float, b: float, blocks: list[tuple[float, float]]) -> list[tuple[float, float]]:
    intervals = [(a, b)]
    for c, d in sorted(blocks):
        new = []
        for x0, x1 in intervals:
            if d <= x0 or c >= x1:
                new.append((x0, x1))
            else:
                if x0 < c:
                    new.append((x0, min(x1, c)))
                if d < x1:
                    new.append((max(x0, d), x1))
        intervals = new
    return [(x0, x1) for x0, x1 in intervals if x1 - x0 > 5.0]


def add_brick_wall(b: Builder, layers: dict, start: float, end: float, z0: float,
                   courses: int, axis: str, line_coord: float, openings=None,
                   pattern=None):
    """Brick wall with running bond, separate bricks, clean openings, mortar core."""
    openings = openings or []
    parts = []
    layer_b = layers["brick"]
    layer_m = layers["mortar"]
    for ci in range(courses):
        zb = z0 + ci * COURSE
        active = [op for op in openings if op[2] < zb + BH and op[3] > zb]
        blocks = [(op[0], op[1]) for op in active]
        solid = subtract_intervals(start, end, blocks)
        for (a, be) in solid:
            cursor = a
            bidx = 0
            while be - cursor > 5.0:
                rem = be - cursor
                if (ci % 2 == 1) and bidx == 0 and rem >= 130.0:
                    blen = 120.0
                elif rem >= 250.0:
                    blen = 250.0
                else:
                    blen = rem
                if blen < 10.0:
                    break
                if rem - blen > 0 and rem - blen < 10.0:
                    blen = rem
                tex_key, mat = pattern(ci, bidx) if pattern else ("brick_red", "Brick_Red")
                tex = tex_for(tex_key)
                if axis == "x":
                    p = b.box(layer_b, "brick", mat, cursor, line_coord - BW / 2.0, zb,
                              blen, BW, BH, tex=tex)
                else:
                    p = b.box(layer_b, "brick", mat, line_coord - BW / 2.0, cursor, zb,
                              BW, blen, BH, tex=tex)
                parts.append(p)
                cursor += blen + JOINT
                bidx += 1
    # mortar core, recessed 5 mm from each face, split around openings
    cuts = sorted(set([z0, z0 + courses * COURSE] +
                      [v for op in openings for v in (op[2], op[3])
                       if z0 < v < z0 + courses * COURSE]))
    core_t = BW - 10.0
    for zb, zt in zip(cuts, cuts[1:]):
        if zt - zb < 0.1:
            continue
        active = [(op[0], op[1]) for op in openings if op[2] < zt and op[3] > zb]
        for a, be in subtract_intervals(start, end, active):
            if be - a < 5.0:
                continue
            if axis == "x":
                parts.append(b.box(layer_m, "core", "Mortar_Plain", a, line_coord - core_t / 2.0,
                                   zb, be - a, core_t, zt - zb, tex=tex_for("mortar")))
            else:
                parts.append(b.box(layer_m, "core", "Mortar_Plain", line_coord - core_t / 2.0,
                                   a, zb, core_t, be - a, zt - zb, tex=tex_for("mortar")))
    return parts


def add_brick_pillar(b: Builder, layers: dict, cx: float, cy: float, z0: float,
                     courses: int, pattern=None):
    """510x510 mm brick pillar: 8 bricks/course, alternating basket-weave courses."""
    parts = []
    layer_b, layer_m = layers["brick"], layers["mortar"]
    parts.append(b.box(layer_m, "core", "Mortar_Plain", cx - 250.0, cy - 250.0, z0,
                       500.0, 500.0, courses * COURSE, tex=tex_for("mortar")))
    for ci in range(courses):
        zb = z0 + ci * COURSE
        if ci % 2 == 0:
            for ix in range(2):
                for iy in range(4):
                    x0 = cx - 255.0 + ix * MOD_L
                    y0 = cy - 255.0 + iy * (BW + JOINT)
                    tex_key, mat = pattern(ci, ix + iy * 2, True) if pattern else ("brick_red", "Brick_Red")
                    parts.append(b.box(layer_b, "pillarbrick", mat, x0, y0, zb,
                                       BL, BW, BH, tex=tex_for(tex_key)))
        else:
            for ix in range(4):
                for iy in range(2):
                    x0 = cx - 255.0 + ix * (BW + JOINT)
                    y0 = cy - 255.0 + iy * MOD_L
                    tex_key, mat = pattern(ci, ix + iy * 4, True) if pattern else ("brick_red", "Brick_Red")
                    parts.append(b.box(layer_b, "pillarbrick", mat, x0, y0, zb,
                                       BW, BL, BH, tex=tex_for(tex_key)))
    return parts


def fence_pattern(ci: int, idx: int, pillar: bool = False):
    if pillar:
        if ci % 6 == 0:
            return ("brick_dark", "Brick_Dark")
        if ci % 6 == 3 and idx % 2 == 0:
            return ("brick_buff", "Brick_Buff")
        return ("brick_red", "Brick_Red")
    if ci % 6 == 5:
        return ("brick_buff", "Brick_Buff")
    if ((idx + 2 * ci) % 6 == 0) or ((idx - 2 * ci) % 6 == 0):
        return ("brick_dark", "Brick_Dark")
    return ("brick_red", "Brick_Red")


def bbq_pattern(ci: int, idx: int):
    if ci % 4 == 2 and idx % 4 == 1:
        return ("brick_dark", "Brick_Dark")
    return ("brick_red", "Brick_Red")


# ---------------------------------------------------------------------------
# Site: lawn, paths, pond, fountain, trees
# ---------------------------------------------------------------------------
def add_site_basics(b: Builder):
    parts = []
    parts.append(b.box("Site_Grass", "lawn", "Grass_Plain", -SITE_HX, -SITE_HY, -60.0,
                       2 * SITE_HX, 2 * SITE_HY, 60.0, tex=tex_for("grass")))
    # main path and branch to fountain
    parts.append(b.box("Site_Paths", "path", "Path_Plain", 700.0, -3450.0, 0.0,
                       1400.0, 1800.0, 15.0, tex=tex_for("path_stone")))
    parts.append(b.box("Site_Paths", "path", "Path_Plain", -2100.0, -2650.0, 0.0,
                       2800.0, 700.0, 15.0, tex=tex_for("path_stone")))
    # small spur toward east steps / pond side
    parts.append(b.box("Site_Paths", "path", "Path_Plain", 2100.0, -1900.0, 0.0,
                       500.0, 500.0, 15.0, tex=tex_for("path_stone")))
    return parts


def add_pond(b: Builder):
    parts = []
    cx, cy = 3200.0, -2350.0
    # outer stone ellipse 2400x1700, water ellipse 2100x1440
    parts.append(b.cyl("Site_Pond", "pond_stone", "Pond_Stone", cx, cy, 0.0, 2400.0, 80.0,
                       segments=48, tex=tex_for("pond_stone"), scale=[1.0, 1700.0 / 2400.0, 1.0]))
    parts.append(b.cyl("Site_Pond", "pond_water", "Water_Plain", cx, cy, 72.0, 2100.0, 18.0,
                       segments=48, tex=tex_for("water"), scale=[1.0, 1440.0 / 2100.0, 1.0]))
    # shoreline rocks
    for k in range(10):
        a = 2 * math.pi * k / 10
        rx = cx + math.cos(a) * 1230.0
        ry = cy + math.sin(a) * 890.0
        d = 220.0 + (k % 3) * 60.0
        parts.append(b.sphere("Site_Pond", "rock", "Pond_Stone", rx, ry, 60.0, d, 12,
                              tex=tex_for("pond_stone"), scale=[1.0, 1.0, 0.65]))
    # lily pads
    for (dx, dy, d) in [(-300, 120, 180), (220, -140, 150), (420, 180, 130), (-120, -240, 120)]:
        parts.append(b.cyl("Site_Pond", "lily", "Foliage_Plain", cx + dx, cy + dy, 90.0,
                           d, 8.0, segments=14, tex=tex_for("foliage"), smooth=False))
    return parts


def add_fountain(b: Builder):
    parts = []
    cx, cy = -2900.0, -2350.0
    parts.append(b.cyl("Site_Fountain", "basin_base", "Pond_Stone", cx, cy, 0.0, 1800.0, 160.0,
                       segments=40, tex=tex_for("pond_stone")))
    parts.append(b.cyl("Site_Fountain", "basin_water", "Water_Plain", cx, cy, 150.0, 1640.0, 30.0,
                       segments=40, tex=tex_for("water")))
    # raised rim blocks around basin
    for k in range(16):
        a = 2 * math.pi * k / 16
        rx = cx + math.cos(a) * 830.0
        ry = cy + math.sin(a) * 830.0
        parts.append(b.rbox("Site_Fountain", "rim", "Pond_Stone", rx, ry, 135.0,
                            170.0, 220.0, 270.0, rotation=(0, 0, math.degrees(a) + 90.0),
                            tex=tex_for("pond_stone")))
    parts.append(b.cyl("Site_Fountain", "column", "Pond_Stone", cx, cy, 160.0, 220.0, 520.0,
                       segments=20, tex=tex_for("pond_stone")))
    parts.append(b.cone("Site_Fountain", "bowl", "Pond_Stone", cx, cy, 680.0, 760.0, 120.0,
                        segments=28, tex=tex_for("pond_stone")))
    parts.append(b.cyl("Site_Fountain", "bowl_water", "Water_Plain", cx, cy, 785.0, 620.0, 18.0,
                       segments=28, tex=tex_for("water")))
    parts.append(b.cyl("Site_Fountain", "spout", "Pond_Stone", cx, cy, 800.0, 110.0, 180.0,
                       segments=16, tex=tex_for("pond_stone")))
    parts.append(b.sphere("Site_Fountain", "finial", "Pond_Stone", cx, cy, 1030.0, 190.0, 16,
                          tex=tex_for("pond_stone")))
    return parts


def add_trees(b: Builder):
    parts = []
    positions = [(-4550.0, 3250.0, 1050.0), (4550.0, 3250.0, 1000.0),
                 (-4500.0, -3250.0, 950.0), (4700.0, -3250.0, 980.0),
                 (-4300.0, 1300.0, 850.0), (4450.0, 1200.0, 900.0)]
    for i, (x, y, cd) in enumerate(positions):
        z0 = 0.0
        parts.append(b.cyl("Site_Trees", "trunk", "Wood_Dark", x, y, z0, 130.0, 1250.0, segments=12,
                           tex=tex_for("wood_dark")))
        cz = z0 + 1250.0 + cd * 0.32
        parts.append(b.sphere("Site_Trees", "canopy", "Foliage_Plain", x, y, cz, cd, 16,
                              tex=tex_for("foliage"), scale=[1.0, 1.0, 0.9]))
        parts.append(b.sphere("Site_Trees", "canopy2", "Foliage_Plain",
                              x + cd * 0.22, y - cd * 0.12, cz + cd * 0.15, cd * 0.72, 14,
                              tex=tex_for("foliage"), scale=[1.0, 1.0, 0.9]))
    # small bushes near gazebo corners
    for (x, y) in [(-3300.0, 2850.0), (3300.0, 2850.0), (3550.0, -1350.0)]:
        parts.append(b.sphere("Site_Trees", "bush", "Foliage_Plain", x, y, 360.0, 620.0, 14,
                              tex=tex_for("foliage"), scale=[1.0, 1.0, 0.75]))
    return parts


# ---------------------------------------------------------------------------
# Brick fence
# ---------------------------------------------------------------------------
def add_fence(b: Builder):
    parts = []
    layers = {"brick": "Fence_Bricks", "mortar": "Fence_Mortar"}
    pillar_positions = [
        (-SITE_HX, -SITE_HY), (0.0, -SITE_HY), (SITE_HX, -SITE_HY),
        (-SITE_HX, SITE_HY), (0.0, SITE_HY), (SITE_HX, SITE_HY),
        (-SITE_HX, 0.0), (SITE_HX, 0.0),
    ]
    for (px, py) in pillar_positions:
        parts.extend(add_brick_pillar(b, layers, px, py, 0.0, 24, fence_pattern))
        parts.append(b.box("Fence_Cap", "cap", "Cap_Stone_Plain", px - 295.0, py - 295.0,
                           1800.0, 590.0, 590.0, 80.0, tex=tex_for("cap_stone")))
        parts.append(b.cone("Fence_Cap", "pyramid", "Cap_Stone_Plain", px, py, 1880.0,
                            640.0, 150.0, segments=4, tex=tex_for("cap_stone"), smooth=False,
                            scale=[1.0, 1.0, 1.0]))
    wall_specs = []
    for sy in (-1, 1):
        y = sy * SITE_HY
        for (x0, x1) in [(-SITE_HX + 255.0, -255.0), (255.0, SITE_HX - 255.0)]:
            wall_specs.append(("x", y, x0, x1))
    for sx in (-1, 1):
        x = sx * SITE_HX
        for (y0, y1) in [(-SITE_HY + 255.0, -255.0), (255.0, SITE_HY - 255.0)]:
            wall_specs.append(("y", x, y0, y1))
    for axis, line_coord, a, be in wall_specs:
        parts.extend(add_brick_wall(b, layers, a, be, 0.0, 16, axis, line_coord,
                                    pattern=lambda ci, idx: fence_pattern(ci, idx, False)))
        # coping stone
        if axis == "x":
            parts.append(b.box("Fence_Cap", "wallcap", "Cap_Stone_Plain", a, line_coord - 80.0,
                               1200.0, be - a, 160.0, 60.0, tex=tex_for("cap_stone")))
        else:
            parts.append(b.box("Fence_Cap", "wallcap", "Cap_Stone_Plain", line_coord - 80.0, a,
                               1200.0, 160.0, be - a, 60.0, tex=tex_for("cap_stone")))
    return parts


# ---------------------------------------------------------------------------
# Gazebo: floor, steps, frame, walls, glass
# ---------------------------------------------------------------------------
def add_gazebo_shell(b: Builder):
    parts = []
    # floor slab and steps
    parts.append(b.box("Gazebo_Floor", "floor", "Tile_Plain", GZ_X0, GZ_Y0, 0.0,
                       GZ_W, GZ_D, FLOOR_H, tex=tex_for("tile_floor", 600, 600)))
    for i in range(3):
        z1 = 50.0 * (i + 1)
        y0 = -1200.0 - 150.0 * (3 - i) + 150.0
        parts.append(b.box("Gazebo_Steps", "step", "Tile_Plain", 700.0, -1650.0 + 150.0 * i, 0.0,
                           1400.0, 150.0, z1, tex=tex_for("tile_floor", 600, 600)))
    # posts
    post_positions = [(GZ_X0 + 120.0, GZ_Y0 + 120.0), (GZ_X1 - 120.0, GZ_Y0 + 120.0),
                      (GZ_X0 + 120.0, GZ_Y1 - 120.0), (GZ_X1 - 120.0, GZ_Y1 - 120.0)]
    for (x, y) in post_positions:
        parts.append(b.box("Gazebo_Frame", "post", "Wood_Frame", x - 100.0, y - 100.0,
                           FLOOR_H, 200.0, 200.0, 2550.0, tex=tex_for("wood_frame")))
        parts.append(b.box("Gazebo_Frame", "postbase", "Wood_Dark", x - 115.0, y - 115.0,
                           FLOOR_H, 230.0, 230.0, 90.0, tex=tex_for("wood_dark")))
    # top perimeter beams
    beam_z = FLOOR_H + 2550.0 - 125.0  # top of posts = 2700; beam 250
    parts.append(b.box("Gazebo_Frame", "beam", "Wood_Dark", GZ_X0, GZ_Y0 + 20.0,
                       FLOOR_H + 2550.0 - 250.0, GZ_W, 200.0, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Gazebo_Frame", "beam", "Wood_Dark", GZ_X0, GZ_Y1 - 220.0,
                       FLOOR_H + 2550.0 - 250.0, GZ_W, 200.0, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Gazebo_Frame", "beam", "Wood_Dark", GZ_X0 + 20.0, GZ_Y0,
                       FLOOR_H + 2550.0 - 250.0, 200.0, GZ_D, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Gazebo_Frame", "beam", "Wood_Dark", GZ_X1 - 220.0, GZ_Y0,
                       FLOOR_H + 2550.0 - 250.0, 200.0, GZ_D, 250.0, tex=tex_for("wood_dark")))
    # knee braces at corners
    for (x, y) in post_positions:
        sx = 1.0 if x < 0 else -1.0
        sy = 1.0 if y < GZ_YC else -1.0
        p1 = (x, y, 1950.0)
        p2 = (x + sx * 650.0, y, 2500.0)
        parts.append(b.beam("Gazebo_Frame", "knee", "Wood_Frame", p1, p2, 110.0,
                            tex=tex_for("wood_frame")))
        p3 = (x, y, 1950.0)
        p4 = (x, y + sy * 650.0, 2500.0)
        parts.append(b.beam("Gazebo_Frame", "knee", "Wood_Frame", p3, p4, 110.0,
                            tex=tex_for("wood_frame")))
    # stone walls: north + west
    parts.append(b.box("Gazebo_StoneWall", "northwall", "Stone_Plain", GZ_X0 + 100.0,
                       GZ_Y1 - 80.0, FLOOR_H, GZ_W - 200.0, 80.0, 2400.0,
                       tex=tex_for("stone_wall")))
    parts.append(b.box("Gazebo_StoneWall", "westwall", "Stone_Plain", GZ_X0 + 40.0,
                       GZ_Y0 + 100.0, FLOOR_H, 80.0, GZ_D - 200.0, 2400.0,
                       tex=tex_for("stone_wall")))
    # east glass wall
    gx = GZ_X1 - 110.0
    parts.append(b.box("Gazebo_Glass", "glass", "Gazebo_Glass", gx - 6.0,
                       GZ_Y0 + 120.0, FLOOR_H, 12.0, GZ_D - 240.0, 2300.0))
    # glass frames (top/bottom rails, mullions)
    for z in (FLOOR_H, FLOOR_H + 2270.0):
        parts.append(b.box("Gazebo_GlassFrame", "rail", "Gazebo_Metal", gx - 30.0,
                           GZ_Y0 + 100.0, z, 60.0, GZ_D - 200.0, 50.0, tex=tex_for("metal")))
    for yy in (GZ_Y0 + 140.0, GZ_Y0 + 1320.0, GZ_Y0 + 2500.0, GZ_Y1 - 140.0):
        parts.append(b.box("Gazebo_GlassFrame", "mullion", "Gazebo_Metal", gx - 30.0,
                           yy - 25.0, FLOOR_H, 60.0, 50.0, 2300.0, tex=tex_for("metal")))
    # south glass panels left/right of steps opening
    gy = GZ_Y0 + 30.0
    for (xa, xb) in [(GZ_X0 + 120.0, 650.0), (2150.0, GZ_X1 - 140.0)]:
        parts.append(b.box("Gazebo_Glass", "glass", "Gazebo_Glass", xa, gy - 6.0,
                           FLOOR_H, xb - xa, 12.0, 2300.0))
        for z in (FLOOR_H, FLOOR_H + 2270.0):
            parts.append(b.box("Gazebo_GlassFrame", "rail", "Gazebo_Metal", xa, gy - 30.0,
                               z, xb - xa, 60.0, 50.0, tex=tex_for("metal")))
        for xx in (xa, xb - 50.0):
            parts.append(b.box("Gazebo_GlassFrame", "mullion", "Gazebo_Metal", xx, gy - 30.0,
                               FLOOR_H, 50.0, 60.0, 2300.0, tex=tex_for("metal")))
    return parts


# ---------------------------------------------------------------------------
# Roof: rafters, lathing, finish, soffit, fascia, flashing
# ---------------------------------------------------------------------------
def _roof_top_point(x: float, sy: float):
    ax = abs(x)
    if ax <= ROOF_RIDGE_HALF:
        return (x, GZ_YC, ROOF_ZR)
    t = clamp((ax - ROOF_RIDGE_HALF) / ROOF_B, 0.0, 1.0)
    return (x, GZ_YC + sy * ROOF_B * t, ROOF_ZR - (ROOF_ZR - ROOF_ZE) * t)


def add_roof(b: Builder):
    parts = []
    # rafters front/back
    xs = [(-3400.0 + i * 400.0) for i in range(18)]
    for sy in (-1.0, 1.0):
        for x in xs:
            eave = (x, GZ_YC + sy * ROOF_B, ROOF_ZE)
            top = _roof_top_point(x, sy)
            length = math.dist(eave, top)
            if length < 200.0:
                continue
            parts.append(b.beam("Roof_Rafters", "rafter", "Wood_Dark", eave, top, 70.0,
                                tex=tex_for("wood_dark")))
    # hip end rafters
    for sx in (-1.0, 1.0):
        for k in range(-5, 6):
            y_off = k * 460.0
            y = GZ_YC + y_off
            mu = abs(y_off) / ROOF_B
            eave = (sx * ROOF_A, y, ROOF_ZE)
            top = (sx * (ROOF_RIDGE_HALF + ROOF_B * mu), y,
                   ROOF_ZR - (ROOF_ZR - ROOF_ZE) * mu)
            if math.dist(eave, top) < 200.0:
                continue
            parts.append(b.beam("Roof_Rafters", "hiprafter", "Wood_Dark", eave, top, 70.0,
                                tex=tex_for("wood_dark")))
    # ridge and 4 hip rafters
    parts.append(b.beam("Roof_Rafters", "ridge", "Wood_Dark",
                        (-ROOF_RIDGE_HALF, GZ_YC, ROOF_ZR), (ROOF_RIDGE_HALF, GZ_YC, ROOF_ZR),
                        110.0, tex=tex_for("wood_dark")))
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p1 = (sx * ROOF_RIDGE_HALF, GZ_YC, ROOF_ZR)
            p2 = (sx * ROOF_A, GZ_YC + sy * ROOF_B, ROOF_ZE)
            parts.append(b.beam("Roof_Rafters", "hip", "Wood_Dark", p1, p2, 100.0,
                                tex=tex_for("wood_dark")))
    # lathing (horizontal battens, 7 levels)
    s_levels = [0.08, 0.22, 0.36, 0.50, 0.64, 0.78, 0.92]
    for s in s_levels:
        z = ROOF_ZE + (ROOF_ZR - ROOF_ZE) * s + 75.0
        half_x = ROOF_RIDGE_HALF + ROOF_B * (1.0 - s)
        for sy in (-1.0, 1.0):
            y = GZ_YC + sy * ROOF_B * (1.0 - s)
            parts.append(b.box("Roof_Lathing", "batten", "Wood_Frame",
                               -half_x * 0.97, y - 20.0, z, 2 * half_x * 0.97, 40.0, 25.0,
                               tex=tex_for("wood_frame")))
        half_y = ROOF_B * (1.0 - s)
        for sx in (-1.0, 1.0):
            x = sx * (ROOF_RIDGE_HALF + ROOF_B * (1.0 - s))
            parts.append(b.box("Roof_Lathing", "batten", "Wood_Frame",
                               x - 20.0, GZ_YC - half_y * 0.97, z, 40.0, 2 * half_y * 0.97, 25.0,
                               tex=tex_for("wood_frame")))
    # roof finish: 8 bands per slope, slightly overlapping
    n_bands = 8
    band_len = ROOF_SLOPE / n_bands * 1.08
    for i in range(n_bands):
        s_mid = (i + 0.5) / n_bands
        z = ROOF_ZE + (ROOF_ZR - ROOF_ZE) * s_mid + 120.0
        width_x = 2.0 * (ROOF_RIDGE_HALF + ROOF_B * (1.0 - s_mid))
        for sy in (-1.0, 1.0):
            y = GZ_YC + sy * ROOF_B * (1.0 - s_mid)
            rx = 30.0 if sy < 0 else 150.0
            parts.append(b.rbox("Roof_Finish", "shingle", "Roof_Shingle", 0.0, y, z,
                                width_x, band_len, 24.0, rotation=(rx, 0, 0),
                                tex=tex_for("shingle")))
        width_y = 2.0 * ROOF_B * (1.0 - s_mid)
        if width_y < 120.0:
            continue
        for sx in (-1.0, 1.0):
            x = sx * (ROOF_RIDGE_HALF + ROOF_B * (1.0 - s_mid))
            rz = 180.0 if sx > 0 else 0.0
            parts.append(b.rbox("Roof_Finish", "shingle", "Roof_Shingle", x, GZ_YC, z,
                                band_len, width_y, 24.0, rotation=(0, -30.0, rz),
                                tex=tex_for("shingle")))
    # ridge cap and hip caps
    parts.append(b.box("Roof_Finish", "ridgecap", "Roof_Shingle", -ROOF_RIDGE_HALF - 40.0,
                       GZ_YC - 70.0, ROOF_ZR + 150.0, 2 * ROOF_RIDGE_HALF + 80.0, 140.0, 80.0,
                       tex=tex_for("shingle")))
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p1 = (sx * ROOF_RIDGE_HALF, GZ_YC, ROOF_ZR + 170.0)
            p2 = (sx * ROOF_A, GZ_YC + sy * ROOF_B, ROOF_ZE + 130.0)
            parts.append(b.beam("Roof_Finish", "hipcap", "Wood_Dark", p1, p2, 100.0,
                                tex=tex_for("wood_dark")))
    # light soffit ceiling strips inside gazebo
    for i in range(8):
        y0 = GZ_Y0 + 130.0 + i * 465.0
        parts.append(b.box("Roof_Soffit", "slat", "Wood_Soffit", GZ_X0 + 180.0, y0, 2600.0,
                           GZ_W - 360.0, 430.0, 25.0, tex=tex_for("wood_soffit")))
    # dark fascia boards around eaves
    zf = 2575.0
    parts.append(b.box("Roof_Fascia", "fascia", "Wood_Dark", -ROOF_A, GZ_YC - ROOF_B - 30.0,
                       zf, 2 * ROOF_A, 60.0, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Roof_Fascia", "fascia", "Wood_Dark", -ROOF_A, GZ_YC + ROOF_B - 30.0,
                       zf, 2 * ROOF_A, 60.0, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Roof_Fascia", "fascia", "Wood_Dark", -ROOF_A - 30.0, GZ_YC - ROOF_B,
                       zf, 60.0, 2 * ROOF_B, 250.0, tex=tex_for("wood_dark")))
    parts.append(b.box("Roof_Fascia", "fascia", "Wood_Dark", ROOF_A - 30.0, GZ_YC - ROOF_B,
                       zf, 60.0, 2 * ROOF_B, 250.0, tex=tex_for("wood_dark")))
    # flashing collar around chimney where it passes roof (~z 3537 at x=-500,y=1850)
    parts.append(b.box("Roof_Flashing", "collar", "Gazebo_Metal", -1065.0, 1290.0, 3490.0,
                       1130.0, 1120.0, 50.0, tex=tex_for("metal")))
    parts.append(b.box("Roof_Flashing", "collar", "Gazebo_Metal", -1000.0, 1355.0, 3560.0,
                       1000.0, 990.0, 45.0, tex=tex_for("metal")))
    return parts


# ---------------------------------------------------------------------------
# Brick BBQ complex
# ---------------------------------------------------------------------------
def add_bbq(b: Builder):
    parts = []
    cx, cy = -500.0, 1850.0
    half = 515.0          # outer 1030 x 1030 (4 bricks + joints)
    inner = 395.0         # inner channel 790 x 790 (3 bricks + joints)
    z0 = FLOOR_H
    courses = 58          # 4350 mm, top 4500
    layers = {"brick": "BBQ_Bricks", "mortar": "BBQ_Mortar"}
    # front wall (south face y = cy-half), with wood niche and firebox openings
    fy = cy - half + BW / 2.0
    openings = [
        (cx - 255.0, cx + 255.0, 300.0, 750.0),    # wood storage channel
        (cx - 255.0, cx + 255.0, 900.0, 1350.0),   # firebox chamber
    ]
    parts.extend(add_brick_wall(b, layers, cx - half, cx + half, z0, courses, "x", fy,
                                openings=openings, pattern=bbq_pattern))
    # back wall
    parts.extend(add_brick_wall(b, layers, cx - half, cx + half, z0, courses, "x",
                                cy + half - BW / 2.0, pattern=bbq_pattern))
    # west/east walls between front/back walls (inner span 790)
    parts.extend(add_brick_wall(b, layers, cy - inner, cy + inner, z0, courses, "y",
                                cx - half + BW / 2.0, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, cy - inner, cy + inner, z0, courses, "y",
                                cx + half - BW / 2.0, pattern=bbq_pattern))
    # internal shelf separating wood niche from firebox (z 750..900)
    parts.append(b.box("BBQ_Mortar", "shelf", "Mortar_Plain", cx - inner, cy - inner, 750.0,
                       2 * inner, 2 * inner, 150.0, tex=tex_for("mortar")))
    # dark firebox lining panels at back of firebox chamber
    parts.append(b.box("BBQ_Metal", "fireback", "Firebox_Dark", cx - inner + 20.0,
                       cy + inner - 30.0, 900.0, 2 * inner - 40.0, 20.0, 450.0))
    # chimney cavity bottom/top rim; metal chimney cap on 4 posts
    for (px, py) in [(cx - 470, cy - 470), (cx + 470, cy - 470),
                     (cx - 470, cy + 470), (cx + 470, cy + 470)]:
        parts.append(b.box("BBQ_Metal", "capleg", "Gazebo_Metal", px - 20.0, py - 20.0,
                           4500.0, 40.0, 40.0, 240.0, tex=tex_for("metal")))
    parts.append(b.box("BBQ_Metal", "chimneycap", "Gazebo_Metal", cx - 470.0, cy - 470.0,
                       4740.0, 940.0, 940.0, 45.0, tex=tex_for("metal")))
    parts.append(b.cyl("BBQ_Metal", "fluecap", "Gazebo_Metal", cx, cy, 4785.0, 560.0, 40.0,
                       segments=4, tex=tex_for("metal"), smooth=False))
    # metal lintels over openings
    for zc in (775.0, 1375.0):
        parts.append(b.box("BBQ_Trim", "lintel", "Cap_Stone_Plain", cx - 300.0, cy - half - 15.0,
                           zc, 600.0, 150.0, 45.0, tex=tex_for("counter_stone")))
    # firebox steel grate bars
    for k in range(5):
        zbar = 990.0 + k * 70.0
        parts.append(b.box("BBQ_Metal", "grate", "Stainless_Steel", cx - 240.0,
                           cy - inner + 80.0, zbar, 480.0, 25.0, 14.0))
    # counter wings brick bases
    # left wing x[-2600,-1025], right wing x[25,1500]; front face y=1700
    wing_specs = [("left", -2600.0, -1030.0, -2600.0, -2540.0, 3),
                  ("right", 25.0, 1500.0, 1440.0, 1500.0, 1)]
    for (name, x0, x1, sx0, sx1, doors) in wing_specs:
        # front wall along X at y=1700..1820 (center 1760)
        parts.extend(add_brick_wall(b, layers, x0, x1, FLOOR_H, 10, "x", 1760.0,
                                    pattern=bbq_pattern))
        # outer side return along Y from 1820..2350
        side_line = (x0 + 60.0) if name == "left" else (x1 - 60.0)
        parts.extend(add_brick_wall(b, layers, 1820.0, 2350.0, FLOOR_H, 10, "y", side_line,
                                    pattern=bbq_pattern))
        # countertop stone slab z 900..950, depth y 1680..2380
        parts.append(b.box("BBQ_Counter", "top", "Counter_Stone", x0, 1680.0, 900.0,
                           x1 - x0, 700.0, 50.0, tex=tex_for("counter_stone")))
        # cabinet doors / stainless grill on front face at y=1700 (outward = south)
        yfront = 1674.0
        if name == "left":
            for d in range(doors):
                wdoor = 350.0
                gap = (x1 - x0 - doors * wdoor) / (doors + 1)
                dx = x0 + gap + d * (wdoor + gap)
                parts.append(b.box("BBQ_Cabinets", "door", "Cabinet_Wood", dx, yfront,
                                   330.0, wdoor, 26.0, 520.0, tex=tex_for("cabinet_wood")))
                parts.append(b.box("BBQ_Metal", "handle", "Stainless_Steel",
                                   dx + wdoor - 55.0, yfront - 15.0, 480.0, 12.0, 20.0, 110.0))
            # sink + faucet on left countertop
            parts.append(b.box("BBQ_Metal", "sink", "Stainless_Steel", -2300.0, 1890.0,
                               950.0, 420.0, 300.0, 12.0))
            parts.append(b.cyl("BBQ_Metal", "faucet", "Stainless_Steel", -2150.0, 2020.0,
                               950.0, 38.0, 260.0, segments=12))
            parts.append(b.beam("BBQ_Metal", "spout", "Stainless_Steel",
                                (-2150.0, 2020.0, 1210.0), (-2150.0, 1900.0, 1170.0), 32.0))
        else:
            # stainless steel built-in grill panel + one wood door
            parts.append(b.box("BBQ_Metal", "grill", "Stainless_Steel", x0 + 60.0, yfront,
                               310.0, 620.0, 28.0, 500.0))
            parts.append(b.box("BBQ_Metal", "grillpanel", "Firebox_Dark", x0 + 90.0,
                               yfront - 5.0, 350.0, 560.0, 12.0, 420.0))
            for k in range(4):
                parts.append(b.box("BBQ_Metal", "grillbar", "Stainless_Steel",
                                   x0 + 110.0, yfront - 18.0, 390.0 + k * 75.0, 520.0, 12.0, 14.0))
            xdoor = x1 - 60.0 - 360.0
            parts.append(b.box("BBQ_Cabinets", "door", "Cabinet_Wood", xdoor, yfront,
                               330.0, 360.0, 26.0, 520.0, tex=tex_for("cabinet_wood")))
            parts.append(b.box("BBQ_Metal", "handle", "Stainless_Steel",
                               xdoor + 310.0, yfront - 15.0, 480.0, 12.0, 20.0, 110.0))
    return parts


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def generate_phases():
    b = Builder()
    phases = [
        ("site", add_site_basics(b) + add_pond(b) + add_fountain(b) + add_trees(b)),
        ("fence", add_fence(b)),
        ("gazebo", add_gazebo_shell(b)),
        ("roof", add_roof(b)),
        ("bbq", add_bbq(b)),
    ]
    return phases


def dry_run() -> int:
    plan = plan_dry_run(generate_phases(), MATERIALS)
    plan["layers"] = LAYERS
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0 if plan["ok"] else 1


def parse_task_start(path: str | None):
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    return datetime.fromisoformat(p.read_text(encoding="utf-8-sig").strip())


CUSTOM_VIEWS = {
    "gazebo-bbq.png": {"eye": (900.0, -350.0, 1750.0), "target": (-500.0, 1850.0, 1350.0), "fov": 42.0},
    "gazebo-roof.png": {"eye": (5200.0, -5200.0, 5200.0), "target": (0.0, 600.0, 2800.0), "fov": 35.0},
}


async def render_custom(conn, b: Bench, path: Path, eye, target, fov: float = 40.0):
    b.phase = "extra_views"
    code = f'''
require 'json'
m = Sketchup.active_model
eye = Geom::Point3d.new({eye[0]}.mm, {eye[1]}.mm, {eye[2]}.mm)
target = Geom::Point3d.new({target[0]}.mm, {target[1]}.mm, {target[2]}.mm)
cam = Sketchup::Camera.new(eye, target, Geom::Vector3d.new(0, 0, 1))
cam.perspective = true
cam.fov = {fov}
m.active_view.camera = cam
m.selection.clear
m.active_view.refresh
ok = m.active_view.write_image(filename: "{str(path).replace(chr(92), '/')}", width: 1600, height: 1100, antialias: true)
{{ok: ok}}.to_json
'''
    res, dt = await b.call(conn, "eval_ruby", {"code": code})
    return res, dt


async def main_async(args, launch_time: datetime):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = await get_connection()
    b_views = Bench()
    try:
        phases = generate_phases()
        res = await build_scene_level(
            conn, "max", phases, MATERIALS, out_dir, prefix="gazebo",
            smoke=args.smoke, layers=LAYERS,
            transparent_back_material=True,
            rendering_options={"MaterialTransparency": True, "ModelTransparency": False},
            camera_vec=(0.9, -1.45, 0.78), camera_distance_factor=1.55,
            camera_fov=36.0, width=1800, height=1200,
        )
        extra = {}
        for name, view in CUSTOM_VIEWS.items():
            path = out_dir / name
            out, dt = await render_custom(conn, b_views, path, view["eye"], view["target"], view["fov"])
            extra[name] = {"result": out, "seconds": round(dt, 3),
                           "bytes": path.stat().st_size if path.exists() else None}
        res["extra_views"] = extra
        res["extra_view_calls"] = [
            {"phase": ph, "tool": tool, "seconds": round(dt, 3), "ok": ok, "error": err}
            for ph, tool, dt, ok, err in b_views.calls
        ]
    finally:
        await close_connection()

    task_start = parse_task_start(args.task_start_file)
    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "script_launched_at": launch_time.isoformat(),
        "task_started_at": task_start.isoformat() if task_start else None,
        "preparation_time_seconds": round((launch_time - task_start).total_seconds(), 1)
        if task_start else None,
        "result": res,
    }
    results_path = Path(args.results) if args.results else out_dir / "results.json"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "calls"},
                     ensure_ascii=False, indent=2))
    print(f"Results written: {results_path}")
    return 0 if not res.get("errors") else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="C:/skwork/gazebo-max")
    parser.add_argument("--results", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--task-start-file", default=None)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    paths = ensure_textures(out_dir / "textures")
    TEX.clear()
    TEX.update(paths)
    if args.dry_run:
        return dry_run()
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
