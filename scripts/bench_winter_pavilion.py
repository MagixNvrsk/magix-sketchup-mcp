#!/usr/bin/env python
"""Final benchmark: winter glazed pavilion with a realistic brick BBQ stove.

Reference: attached photograph of a timber-and-glass pavilion in a snowy pine
forest (hip shingle roof, wide eaves, stone plinth, brick/stone BBQ with two
fireboxes, masonry chimney and stainless flue). Built at real-world mm scale:
bricks 250x120x65, mortar joints 10 mm (separate bricks, mortar only in joints),
roof openings cut for both flues, all groups assigned to logical layers and
named <Layer>__<tag>__<counter>.

Usage:
    python scripts/bench_winter_pavilion.py --dry-run
    python scripts/bench_winter_pavilion.py --out-dir C:/skwork/winter-pavilion \
        --results C:/skwork/winter-pavilion/results.json \
        --task-start-file C:/skwork/winter_task_start.txt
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

import bench_gazebo as gz  # noqa: E402
from mcp_bench_common import (  # noqa: E402
    Bench,
    build_scene_level,
    close_connection,
    get_connection,
    plan_dry_run,
    SketchUpError,
)
from winter_textures import ensure_winter_textures  # noqa: E402

# ---------------------------------------------------------------------------
# Geometry constants (mm)
# ---------------------------------------------------------------------------
SITE_X0, SITE_X1 = -14000.0, 16000.0
SITE_Y0, SITE_Y1 = -14000.0, 13000.0

HX, HY = 3600.0, 2500.0          # pavilion half extents
PLINTH_H = 450.0
FLOOR_T = 80.0
FZ = PLINTH_H + FLOOR_T          # 530 floor top
WALL_H = 2900.0
TOP_Z = FZ + WALL_H              # 3430
EAVE_Z = TOP_Z + 20.0            # 3450
OVER = 500.0
ROOF_A = HX + OVER               # 4100
ROOF_B = HY + OVER               # 3000
PITCH_DEG = 26.0
PITCH = math.tan(math.radians(PITCH_DEG))
ZR = EAVE_Z + ROOF_B * PITCH
RIDGE_HALF = ROOF_A - ROOF_B
ROOF_SLOPE = math.hypot(ROOF_B, ZR - EAVE_Z)

# BBQ island / stove
BBQ_CX, BBQ_CY = 800.0, 1000.0
BBQ_W, BBQ_D = 2600.0, 1000.0
BX0, BX1 = BBQ_CX - BBQ_W / 2.0, BBQ_CX + BBQ_W / 2.0
BY0, BY1 = BBQ_CY - BBQ_D / 2.0, BBQ_CY + BBQ_D / 2.0
BASE_H = 900.0
COUNTER_Z = FZ + BASE_H
COUNTER_T = 70.0
UP_Z0 = COUNTER_Z + COUNTER_T
UP_COURSES = 11
UP_H = UP_COURSES * (65.0 + 10.0)  # 825
UP_TOP = UP_Z0 + UP_H
OPEN_L = (-250.0, 560.0)
OPEN_R = (1040.0, 1850.0)
CH_CX, CH_CY = BBQ_CX - 650.0, BBQ_CY
FLUE2_CX, FLUE2_CY = BBQ_CX + 650.0, BBQ_CY
CH_TOP = 5250.0
FLUE2_TOP = 5200.0
ROOF_HOLES = [
    (CH_CX - 340.0, CH_CX + 340.0, CH_CY - 340.0, CH_CY + 340.0),
    (FLUE2_CX - 245.0, FLUE2_CX + 245.0, FLUE2_CY - 245.0, FLUE2_CY + 245.0),
]

EXTRA_TEX_SPECS = {
    "snow": ("snow.png", "Snow_Tex", 900.0, 900.0),
    "snow_foliage": ("snow_foliage.png", "Snow_Foliage_Tex", 500.0, 500.0),
    "spruce": ("spruce.png", "Spruce_Tex", 450.0, 450.0),
    "bark": ("bark.png", "Bark_Tex", 400.0, 400.0),
}

LAYERS = [
    "Site_Snow", "Site_Path", "Site_Trees", "Site_Rocks", "Site_Lanterns",
    "Pavilion_Plinth", "Pavilion_Floor", "Pavilion_Steps", "Pavilion_Frame",
    "Pavilion_WoodWall", "Pavilion_Glass", "Pavilion_GlassFrame",
    "Pavilion_Ceiling", "Pavilion_Furniture", "Pavilion_Lighting",
    "Roof_Fascia", "Roof_Rafters", "Roof_Lathing", "Roof_Finish",
    "Roof_Soffit", "Roof_Flashing", "Roof_Snow",
    "BBQ_Bricks", "BBQ_Mortar", "BBQ_Trim", "BBQ_Counter", "BBQ_Cabinets",
    "BBQ_Metal", "BBQ_Logs",
]

MATERIALS = [
    ("Pavilion_Glass", "#BFE4EE", 0.10),   # 90% transparent glass
    ("Pavilion_Metal", "#33383C"),
    ("Stainless_Steel", "#C7CCD1"),
    ("Firebox_Dark", "#17130F"),
    ("Mortar_Plain", "#B2ACA2"),
    ("Cap_Stone_Plain", "#C0BAB0"),
    ("Warm_Light", "#FFE2A8"),
    ("Ember_Glow", "#FF6B2C"),
    ("Snow_Plain", "#F0F6FA"),
    ("Black_Rubber", "#111214"),
]


def T(key: str, w: float | None = None, h: float | None = None) -> dict:
    return gz.tex_for(key, w, h)


Builder = gz.Builder
add_brick_wall = gz.add_brick_wall


def bbq_pattern(ci: int, idx: int):
    if ci % 5 == 0 or (ci + idx) % 7 == 3:
        return ("brick_dark", "Brick_Dark")
    if ci % 6 == 4 and idx % 3 == 0:
        return ("brick_buff", "Brick_Buff")
    return ("brick_red", "Brick_Red")


def chimney_pattern(ci: int, idx: int):
    if ci % 8 == 7:
        return ("brick_buff", "Brick_Buff")
    if ci % 8 == 0 or (ci % 4 == 2 and idx % 2 == 1):
        return ("brick_dark", "Brick_Dark")
    return ("brick_red", "Brick_Red")


def roof_z_at(y: float) -> float:
    """Roof finish height on the back slope (y >= 0) at given y."""
    ay = min(abs(y), ROOF_B)
    return EAVE_Z + (ZR - EAVE_Z) * (1.0 - ay / ROOF_B)


# ---------------------------------------------------------------------------
# Landscape: snow, path, pines, rocks, lanterns
# ---------------------------------------------------------------------------
def add_snow_ground(b: Builder):
    parts = []
    parts.append(b.box("Site_Snow", "ground", "Tex", SITE_X0, SITE_Y0, -140.0,
                       SITE_X1 - SITE_X0, SITE_Y1 - SITE_Y0, 140.0,
                       tex=T("snow", 1400.0, 1400.0)))
    # soft snow drifts near pavilion edges and path
    drifts = [
        (-3950, -500, 1000, 5.0, 2.6, 0.38), (3950, 800, 1000, 5.5, 2.4, 0.42),
        (-1800, -2850, 1000, 3.8, 1.6, 0.34), (1900, -2850, 1000, 4.2, 1.6, 0.34),
        (0, 3100, 1000, 6.0, 2.0, 0.36), (-4300, 3200, 1000, 3.5, 2.0, 0.40),
        (4300, 3300, 1000, 3.5, 2.0, 0.40),
    ]
    for x, y, d, sx, sy, sz in drifts:
        parts.append(b.sphere("Site_Snow", "drift", "Tex", x, y, 20.0, d, segments=16,
                              tex=T("snow", 900, 900), scale=(sx, sy, sz)))
    # flagstone path from steps towards the foreground
    path = [
        (0, -4050, 0.0), (-120, -4750, -4.0), (240, -5450, 5.0),
        (680, -6100, 9.0), (760, -6850, 1.0), (420, -7550, -7.0),
        (-90, -8200, -2.0), (-360, -8900, -8.0), (-420, -9600, 3.0),
        (-120, -10300, 6.0),
    ]
    for x, y, ang in path:
        parts.append(b.rbox("Site_Path", "flagstone", "Tex", x, y, 22.0,
                            880.0, 560.0, 44.0, rotation=(0, 0, ang),
                            tex=T("path_stone", 600, 600)))
    # small rocks
    rocks = [(-2100, -3900, 600, 1.15, 0.75, 0.65), (2200, -5200, 520, 1.0, 0.8, 0.55),
             (-3300, -4400, 450, 0.9, 1.2, 0.5), (3300, -2500, 700, 1.3, 0.9, 0.6),
             (1500, 3300, 620, 1.2, 0.8, 0.65), (-2400, 3600, 560, 1.0, 1.1, 0.55)]
    for x, y, d, sx, sy, sz in rocks:
        parts.append(b.sphere("Site_Rocks", "rock", "Tex", x, y, 120.0, d, segments=12,
                              tex=T("pond_stone", 500, 500), scale=(sx, sy, sz)))
    return parts


def add_tree(b: Builder, x: float, y: float, h: float, d: float):
    parts = []
    parts.append(b.cyl("Site_Trees", "trunk", "Tex", x, y, 0.0, d * 0.12, h * 0.30,
                       segments=10, tex=T("bark", 350, 450)))
    for i in range(4):
        z0 = h * (0.16 + i * 0.175)
        th = h * 0.32
        td = d * (1.0 - i * 0.18)
        parts.append(b.cone("Site_Trees", "tier", "Tex", x, y, z0, td, th,
                            segments=12, tex=T("spruce", 450, 450)))
        # snow cap on the upper part of each tier
        parts.append(b.cone("Site_Trees", "snowcap", "Tex", x, y + 20.0,
                            z0 + th * 0.55, td * 0.76, th * 0.45,
                            segments=12, tex=T("snow_foliage", 450, 450)))
    return parts


def add_trees(b: Builder):
    parts = []
    trees = [
        (-6200, -2500, 6500, 2600), (-6900, 500, 7800, 3000), (-5600, 3600, 5600, 2200),
        (-7900, 4700, 6900, 2700), (-3000, 6200, 5200, 2000),
        (6900, -3300, 7200, 2700), (7900, -500, 8200, 3000), (7400, 3000, 6000, 2300),
        (8500, 4700, 7000, 2700), (3600, 6800, 5300, 2100),
        (-700, 7800, 7600, 2900), (2100, 7300, 6200, 2400), (5600, 7200, 7200, 2800),
        (-9200, -5800, 5600, 2300), (-7800, -7800, 4800, 2000),
        (7900, -6800, 5600, 2400), (9800, -5600, 5000, 2100),
    ]
    for x, y, h, d in trees:
        parts.extend(add_tree(b, x, y, h, d))
    return parts


def add_lanterns(b: Builder):
    parts = []
    for i, (x, y) in enumerate([(-1050, -4300), (1050, -4900), (-900, -6500), (1100, -7100)]):
        parts.append(b.cyl("Site_Lanterns", "post", "Pavilion_Metal", x, y, 0.0, 55.0, 850.0,
                           segments=10))
        parts.append(b.box("Site_Lanterns", "lamp", "Warm_Light", x - 75.0, y - 75.0, 850.0,
                           150.0, 150.0, 190.0))
        parts.append(b.box("Site_Lanterns", "cap", "Pavilion_Metal", x - 110.0, y - 110.0,
                           1040.0, 220.0, 220.0, 45.0))
        parts.append(b.box("Site_Lanterns", "plinth", "Cap_Stone_Plain", x - 95.0, y - 95.0,
                           0.0, 190.0, 190.0, 60.0))
    return parts


# ---------------------------------------------------------------------------
# Pavilion shell, glazing, timber frame, ceiling, furniture
# ---------------------------------------------------------------------------
def add_pavilion_shell(b: Builder):
    parts = []
    # stone plinth around perimeter
    pt = 180.0
    for x0, y0, sx, sy in [
        (-HX, -HY, 2 * HX, pt), (-HX, HY - pt, 2 * HX, pt),
        (-HX, -HY + pt, pt, 2 * (HY - pt)), (HX - pt, -HY + pt, pt, 2 * (HY - pt)),
    ]:
        parts.append(b.box("Pavilion_Plinth", "plinth", "Tex", x0, y0, 0.0, sx, sy, PLINTH_H,
                           tex=T("stone_wall", 800, 600)))
    # wood floor boards
    fx0, fx1 = -HX + pt, HX - pt
    fy0, fy1 = -HY + pt, HY - pt
    nb = 24
    bw = (fy1 - fy0) / nb
    for i in range(nb):
        parts.append(b.box("Pavilion_Floor", "floorboard", "Tex", fx0, fy0 + i * bw,
                           PLINTH_H, fx1 - fx0, bw - 5.0, FLOOR_T,
                           tex=T("cabinet_wood", 700, 700)))
    # front stone steps (3 risers)
    for z0, y0, y1, halfw in [(0.0, -3650.0, -3250.0, 1850.0),
                              (175.0, -3250.0, -2870.0, 1700.0),
                              (350.0, -2870.0, -2500.0, 1550.0)]:
        parts.append(b.box("Pavilion_Steps", "step", "Tex", -halfw, y0, z0, 2 * halfw,
                           y1 - y0, 175.0, tex=T("path_stone", 600, 600)))
    # corner posts and ring beams
    post = 220.0
    for sx in (-1, 1):
        for sy in (-1, 1):
            px = sx * (HX - post / 2.0 - 40.0)
            py = sy * (HY - post / 2.0 - 40.0)
            parts.append(b.box("Pavilion_Frame", "post", "Tex", px - post / 2.0,
                               py - post / 2.0, FZ, post, post, WALL_H,
                               tex=T("wood_dark", 500, 500)))
            parts.append(b.box("Pavilion_Frame", "postbase", "Cap_Stone_Plain",
                               px - 145.0, py - 145.0, FZ, 290.0, 290.0, 80.0))
    # ring beams at top and bottom
    for y in (-HY + 110.0, HY - 110.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", -HX + 40.0, y - 110.0,
                           TOP_Z - 240.0, 2 * (HX - 40.0), 220.0, 240.0,
                           tex=T("wood_dark", 600, 500)))
    for x in (-HX + 110.0, HX - 110.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", x - 110.0, -HY + 40.0,
                           TOP_Z - 240.0, 220.0, 2 * (HY - 40.0), 240.0,
                           tex=T("wood_dark", 600, 500)))
    # horizontal plank cladding: north (back) wall and most of east wall
    plank_h, gap = 178.0, 8.0
    n_planks = int((WALL_H - 260.0) // (plank_h + gap))
    z_start = FZ + 90.0
    for i in range(n_planks):
        z = z_start + i * (plank_h + gap)
        parts.append(b.box("Pavilion_WoodWall", "plank", "Tex", -HX + 170.0, HY - 95.0,
                           z, 2 * (HX - 170.0), 30.0, plank_h,
                           tex=T("wood_frame", 700, 450)))
    # east wall wood: from y=-650 to back wall
    ey0, ey1 = -650.0, HY - 190.0
    for i in range(n_planks):
        z = z_start + i * (plank_h + gap)
        parts.append(b.box("Pavilion_WoodWall", "plank", "Tex", HX - 95.0, ey0,
                           z, 30.0, ey1 - ey0, plank_h,
                           tex=T("wood_frame", 700, 450)))
    # horizontal shadow trims on wood walls
    parts.append(b.box("Pavilion_WoodWall", "baseboard", "Tex", HX - 112.0, ey0, FZ, 40.0,
                       ey1 - ey0, 100.0, tex=T("wood_dark", 500, 500)))
    parts.append(b.box("Pavilion_WoodWall", "baseboard", "Tex", -HX + 155.0, HY - 112.0, FZ,
                       2 * (HX - 155.0), 40.0, 100.0, tex=T("wood_dark", 500, 500)))

    # glazing helper
    def add_glass_bay(axis: str, plane: float, a0: float, a1: float, z0: float, z1: float,
                      bays: int, layer="Pavilion_Glass"):
        fw = 70.0
        # rails at bottom and top + mullions
        if axis == "x":  # wall along X at y=plane
            parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal",
                               a0, plane - fw / 2.0, z0, a1 - a0, fw, 90.0))
            parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal",
                               a0, plane - fw / 2.0, z1 - 90.0, a1 - a0, fw, 90.0))
            step = (a1 - a0) / bays
            for i in range(bays + 1):
                x = a0 + i * step
                parts.append(b.box("Pavilion_GlassFrame", "mullion", "Pavilion_Metal",
                                   x - fw / 2.0, plane - fw / 2.0, z0, fw, fw, z1 - z0))
            for i in range(bays):
                xa = a0 + i * step + fw / 2.0
                xb = a0 + (i + 1) * step - fw / 2.0
                parts.append(b.box(layer, "pane", "Pavilion_Glass", xa, plane - 7.0,
                                   z0 + 90.0, xb - xa, 14.0, z1 - z0 - 180.0))
        else:  # wall along Y at x=plane
            parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal",
                               plane - fw / 2.0, a0, z0, fw, a1 - a0, 90.0))
            parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal",
                               plane - fw / 2.0, a0, z1 - 90.0, fw, a1 - a0, 90.0))
            step = (a1 - a0) / bays
            for i in range(bays + 1):
                y = a0 + i * step
                parts.append(b.box("Pavilion_GlassFrame", "mullion", "Pavilion_Metal",
                                   plane - fw / 2.0, y - fw / 2.0, z0, fw, fw, z1 - z0))
            for i in range(bays):
                ya = a0 + i * step + fw / 2.0
                yb = a0 + (i + 1) * step - fw / 2.0
                parts.append(b.box(layer, "pane", "Pavilion_Glass", plane - 7.0, ya,
                                   z0 + 90.0, 14.0, yb - ya, z1 - z0 - 180.0))

    gz0, gz1 = FZ + 15.0, TOP_Z - 200.0
    # front glass facade (5 sliding panels) at y = -HY + 90
    add_glass_bay("x", -HY + 95.0, -HX + 170.0, HX - 170.0, gz0, gz1, 5)
    # west glass wall at x = -HX + 95
    add_glass_bay("y", -HX + 95.0, -HY + 190.0, HY - 190.0, gz0, gz1, 4)
    # east front glass bay at x = HX - 95 from front corner to wood wall start
    add_glass_bay("y", HX - 95.0, -HY + 190.0, ey0, gz0, gz1, 2)
    # sliding-door handles on front
    for xh in (-260.0, 760.0):
        parts.append(b.box("Pavilion_GlassFrame", "handle", "Stainless_Steel", xh - 12.0,
                           -HY + 55.0, FZ + 820.0, 24.0, 38.0, 420.0))

    # interior ceiling panels and beams
    ceil_y0, ceil_y1 = -HY + 190.0, HY - 190.0
    ceil_x0, ceil_x1 = -HX + 190.0, HX - 190.0
    n_panels = 6
    pw = (ceil_x1 - ceil_x0) / n_panels
    for i in range(n_panels):
        parts.append(b.box("Pavilion_Ceiling", "ceiling", "Tex", ceil_x0 + i * pw + 4.0,
                           ceil_y0, TOP_Z - 35.0, pw - 8.0, ceil_y1 - ceil_y0, 35.0,
                           tex=T("wood_soffit", 800, 500)))
    for xb in (-2400.0, -1200.0, 0.0, 1200.0, 2400.0):
        parts.append(b.box("Pavilion_Ceiling", "ceilbeam", "Tex", xb - 85.0, ceil_y0,
                           TOP_Z - 255.0, 170.0, ceil_y1 - ceil_y0, 220.0,
                           tex=T("wood_dark", 600, 450)))

    # dining table and two benches on the left side
    tx0, tx1 = -2750.0, -650.0
    ty0, ty1 = -1400.0, -450.0
    ttop = FZ + 780.0
    parts.append(b.box("Pavilion_Furniture", "tabletop", "Tex", tx0, ty0, ttop,
                       tx1 - tx0, ty1 - ty0, 70.0, tex=T("wood_frame", 600, 600)))
    for lx in (tx0 + 120.0, tx1 - 120.0):
        for ly in (ty0 + 120.0, ty1 - 120.0):
            parts.append(b.box("Pavilion_Furniture", "tableleg", "Tex", lx - 45.0, ly - 45.0,
                               FZ, 90.0, 90.0, 720.0, tex=T("wood_dark", 400, 400)))
    for by, side in [(-1580.0, "a"), (-270.0, "b")]:
        parts.append(b.box("Pavilion_Furniture", "benchseat", "Tex", -2550.0, by, FZ + 440.0,
                           1800.0, 330.0, 65.0, tex=T("wood_frame", 600, 600)))
        for lx in (-2450.0, -850.0):
            parts.append(b.box("Pavilion_Furniture", "benchleg", "Tex", lx - 45.0, by + 130.0,
                               FZ, 90.0, 90.0, 440.0, tex=T("wood_dark", 400, 400)))
    # pendant lights over table and BBQ
    for lx, ly in [(-2150, -900), (-1350, -900), (-650, -900), (100, 950), (1450, 950)]:
        parts.append(b.cyl("Pavilion_Lighting", "cord", "Pavilion_Metal", lx, ly,
                           TOP_Z - 320.0, 22.0, 320.0, segments=8))
        parts.append(b.cyl("Pavilion_Lighting", "shade", "Pavilion_Metal", lx, ly,
                           TOP_Z - 540.0, 300.0, 240.0, segments=16))
        parts.append(b.sphere("Pavilion_Lighting", "bulb", "Warm_Light", lx, ly,
                              TOP_Z - 500.0, 130.0, segments=12))
    return parts


# ---------------------------------------------------------------------------
# Roof: rafters, lathing, finish with real holes, flashing, snow, fascia
# ---------------------------------------------------------------------------
def add_roof(b: Builder):
    parts = []
    # ridge beam and hip rafters
    parts.append(b.beam("Roof_Rafters", "ridge", "Tex",
                        (-RIDGE_HALF, 0.0, ZR - 80.0), (RIDGE_HALF, 0.0, ZR - 80.0),
                        150.0, tex=T("wood_dark", 600, 450)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(b.beam("Roof_Rafters", "hip", "Tex",
                                (sx * ROOF_A, sy * ROOF_B, EAVE_Z),
                                (sx * RIDGE_HALF, 0.0, ZR), 110.0,
                                tex=T("wood_dark", 600, 450)))
    # common rafters on front/back slopes
    x = -ROOF_A + 240.0
    while x <= ROOF_A - 240.0:
        for sy in (-1, 1):
            ax = abs(x)
            y_top = sy * max(0.0, ROOF_B - (ROOF_A - ax))
            z_top = EAVE_Z + (ZR - EAVE_Z) * (1.0 - abs(y_top) / ROOF_B)
            parts.append(b.beam("Roof_Rafters", "rafter", "Tex",
                                (x, sy * (ROOF_B - 50.0), EAVE_Z - 30.0),
                                (x, y_top, z_top - 30.0), 70.0,
                                tex=T("wood_dark", 500, 400)))
        x += 560.0
    # lathing battens at 7 levels
    n_lat = 7
    for sy in (-1, 1):
        for i in range(n_lat):
            s = i / (n_lat - 1)
            y = sy * ROOF_B * (1.0 - s)
            z = EAVE_Z + (ZR - EAVE_Z) * s + 55.0
            half_x = RIDGE_HALF + ROOF_B * (1.0 - s)
            blocked = []
            if sy > 0:
                for hx0, hx1, hy0, hy1 in ROOF_HOLES:
                    if not (y + 30.0 < hy0 or y - 30.0 > hy1):
                        blocked.append((hx0, hx1))
            for a, be in gz.subtract_intervals(-half_x, half_x, blocked):
                if be - a > 20.0:
                    parts.append(b.box("Roof_Lathing", "batten", "Tex", a, y - 25.0, z,
                                       be - a, 50.0, 40.0, tex=T("wood_frame", 600, 450)))
    # roof finish bands with holes (8 bands per slope)
    n_bands = 8
    band_len = ROOF_SLOPE / n_bands * 1.08
    for sy in (-1, 1):
        for i in range(n_bands):
            s = (i + 0.5) / n_bands
            y = sy * ROOF_B * (1.0 - s)
            z = EAVE_Z + (ZR - EAVE_Z) * s + 120.0
            half_x = RIDGE_HALF + ROOF_B * (1.0 - s)
            band_half_y = band_len * math.cos(math.radians(PITCH_DEG)) / 2.0
            blocked = []
            if sy > 0:
                for hx0, hx1, hy0, hy1 in ROOF_HOLES:
                    if not (y + band_half_y < hy0 or y - band_half_y > hy1):
                        blocked.append((hx0, hx1))
            rot = (PITCH_DEG if sy < 0 else 180.0 - PITCH_DEG, 0.0, 0.0)
            for a, be in gz.subtract_intervals(-half_x, half_x, blocked):
                if be - a > 20.0:
                    parts.append(b.rbox("Roof_Finish", "shingle", "Tex",
                                        (a + be) / 2.0, y, z, be - a, band_len, 28.0,
                                        rotation=rot, tex=T("shingle", 800, 800)))
    # hip end bands (triangular sides approximated by shrinking strips)
    for sx in (-1, 1):
        for i in range(n_bands):
            s = (i + 0.5) / n_bands
            x = sx * (RIDGE_HALF + ROOF_B * (1.0 - s))
            z = EAVE_Z + (ZR - EAVE_Z) * s + 120.0
            width_y = 2.0 * ROOF_B * (1.0 - s)
            if width_y < 80.0:
                continue
            parts.append(b.rbox("Roof_Finish", "hipshingle", "Tex", x, 0.0, z,
                                band_len, width_y * 1.02, 28.0,
                                rotation=(0.0, -PITCH_DEG, 180.0 if sx > 0 else 0.0),
                                tex=T("shingle", 800, 800)))
    # ridge cap and hip caps
    parts.append(b.box("Roof_Finish", "ridgecap", "Tex",
                       -RIDGE_HALF - 40.0, -80.0, ZR + 120.0,
                       2 * RIDGE_HALF + 80.0, 160.0, 80.0, tex=T("shingle", 500, 500)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(b.beam("Roof_Finish", "hipcap", "Tex",
                                (sx * RIDGE_HALF, 0.0, ZR + 150.0),
                                (sx * ROOF_A, sy * ROOF_B, EAVE_Z + 110.0), 110.0,
                                tex=T("wood_dark", 500, 450)))
    # snow on ridge and a few patches on roofs (skip holes)
    parts.append(b.box("Roof_Snow", "ridgesnow", "Tex",
                       -RIDGE_HALF - 20.0, -45.0, ZR + 195.0,
                       2 * RIDGE_HALF + 40.0, 90.0, 35.0, tex=T("snow", 700, 700)))
    # light snow dusting along the eaves and a few irregular small patches
    for sy in (-1, 1):
        rot = (PITCH_DEG if sy < 0 else 180.0 - PITCH_DEG, 0.0, 0.0)
        s = 0.045
        y = sy * ROOF_B * (1.0 - s)
        z = EAVE_Z + (ZR - EAVE_Z) * s + 145.0
        half_x = RIDGE_HALF + ROOF_B * (1.0 - s)
        parts.append(b.rbox("Roof_Snow", "eavesnow", "Tex", 0.0, y, z,
                            2.0 * half_x * 0.96, 150.0, 22.0, rotation=rot,
                            tex=T("snow", 900, 900)))
        for frac, xoff, wfrac in ((0.22, -0.55, 0.34), (0.34, 0.58, 0.28)):
            y2 = sy * ROOF_B * (1.0 - frac)
            z2 = EAVE_Z + (ZR - EAVE_Z) * frac + 142.0
            hx2 = RIDGE_HALF + ROOF_B * (1.0 - frac)
            parts.append(b.rbox("Roof_Snow", "roofsnow", "Tex", xoff * hx2, y2, z2,
                                hx2 * wfrac, band_len * 0.35, 18.0,
                                rotation=rot, tex=T("snow", 800, 800)))
    # fascia boards around eaves
    zf = EAVE_Z - 150.0
    for y in (-ROOF_B - 20.0, ROOF_B - 40.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A, y, zf,
                           2 * ROOF_A, 60.0, 280.0, tex=T("wood_dark", 700, 450)))
    for x in (-ROOF_A - 20.0, ROOF_A - 40.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", x, -ROOF_B, zf,
                           60.0, 2 * ROOF_B, 280.0, tex=T("wood_dark", 700, 450)))
    # soffit slats under overhang
    for y in (-ROOF_B + 240.0, ROOF_B - 400.0):
        parts.append(b.box("Roof_Soffit", "soffit", "Tex", -HX + 120.0, y, EAVE_Z - 190.0,
                           2 * (HX - 120.0), 160.0, 40.0, tex=T("wood_soffit", 800, 500)))
    for x in (-ROOF_A + 240.0, ROOF_A - 400.0):
        parts.append(b.box("Roof_Soffit", "soffit", "Tex", x, -HY + 120.0, EAVE_Z - 190.0,
                           160.0, 2 * (HY - 120.0), 40.0, tex=T("wood_soffit", 800, 500)))
    # roof flashing around both chimney openings
    for hx0, hx1, hy0, hy1 in ROOF_HOLES:
        cx, cy = (hx0 + hx1) / 2.0, (hy0 + hy1) / 2.0
        zr = roof_z_at(cy) + 30.0
        ox, oy = 110.0, 70.0
        # flat apron strips around the hole
        parts.append(b.box("Roof_Flashing", "apron", "Pavilion_Metal", hx0 - ox, hy1,
                           zr, hx1 - hx0 + 2 * ox, oy, 24.0))
        parts.append(b.box("Roof_Flashing", "apron", "Pavilion_Metal", hx0 - ox, hy0 - oy,
                           zr, hx1 - hx0 + 2 * ox, oy, 24.0))
        parts.append(b.box("Roof_Flashing", "apron", "Pavilion_Metal", hx0 - ox, hy0,
                           zr, ox, hy1 - hy0, 24.0))
        parts.append(b.box("Roof_Flashing", "apron", "Pavilion_Metal", hx1, hy0,
                           zr, ox, hy1 - hy0, 24.0))
    return parts


# ---------------------------------------------------------------------------
# Brick BBQ stove with base, two fireboxes, wood niches, chimney and flues
# ---------------------------------------------------------------------------
def add_arch_bricks(b: Builder, layer: str, front_y: float, cx: float, z_spring: float,
                    half_span: float, count: int = 9):
    parts = []
    for i in range(count):
        a = math.pi * (i + 0.5) / count
        x = cx + half_span * math.cos(a)
        z = z_spring + 180.0 * math.sin(a)
        rot = (0.0, 90.0 - math.degrees(a), 0.0)
        parts.append(b.rbox(layer, "archbrick", "Tex", x, front_y, z,
                            215.0, 170.0, 65.0, rotation=rot,
                            tex=T("brick_dark" if i % 2 else "brick_buff", 260, 130)))
    return parts


def add_bbq(b: Builder):
    parts = []
    layers = {"brick": "BBQ_Bricks", "mortar": "BBQ_Mortar"}
    # base: 12 courses = 900 mm above the floor; openings for two wood niches;
    # side vents and back cleanouts are real holes in the brick walls.
    base_open = [(-300.0, 650.0, FZ + 90.0, FZ + 780.0),
                 (950.0, 1900.0, FZ + 90.0, FZ + 780.0)]
    back_open = [(-150.0, 180.0, FZ + 220.0, FZ + 500.0),
                 (1400.0, 1730.0, FZ + 220.0, FZ + 500.0)]
    parts.extend(add_brick_wall(b, layers, BX0, BX1, FZ, 12, "x", BY0 + 60.0,
                                openings=base_open, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BX0, BX1, FZ, 12, "x", BY1 - 60.0,
                                openings=back_open, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, FZ, 12, "y", BX0 + 60.0,
                                openings=[(770.0, 1010.0, FZ + 190.0, FZ + 360.0)],
                                pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, FZ, 12, "y", BX1 - 60.0,
                                openings=[(990.0, 1230.0, FZ + 190.0, FZ + 360.0)],
                                pattern=bbq_pattern))
    # dark interior of the base, hearth slab and back panel
    parts.append(b.box("BBQ_Metal", "base_hearth", "Cap_Stone_Plain", BX0 + 130.0, BY0 + 130.0,
                       FZ, BX1 - BX0 - 260.0, BY1 - BY0 - 260.0, 40.0))
    parts.append(b.box("BBQ_Metal", "base_backdark", "Firebox_Dark", BX0 + 130.0, BY1 - 130.0,
                       FZ + 40.0, BX1 - BX0 - 260.0, 18.0, BASE_H - 60.0))
    parts.append(b.box("BBQ_Metal", "base_leftdark", "Firebox_Dark", BX0 + 130.0, BY0 + 130.0,
                       FZ + 40.0, 18.0, BY1 - BY0 - 260.0, BASE_H - 60.0))
    # firewood stacked in both niches
    for (x0, x1) in [(-280.0, 630.0), (970.0, 1880.0)]:
        w = x1 - x0
        n = 4
        for row in range(4):
            z = FZ + 120.0 + row * 150.0
            for k in range(n):
                xc = x0 + (k + 0.5) * w / n
                tex = T("wood_frame" if (row + k) % 2 else "cabinet_wood", 350, 350)
                parts.append(b.rbox("BBQ_Logs", "firewood", "Tex", xc, BY0 + 140.0, z + 65.0,
                                    190.0, 130.0, 130.0, rotation=(0, 0, (k % 2) * 8.0 - 4.0),
                                    tex=tex))
    # counter slab over the base
    parts.append(b.box("BBQ_Counter", "countertop", "Tex", BX0 - 40.0, BY0 - 40.0,
                       COUNTER_Z, BBQ_W + 80.0, BBQ_D + 80.0, COUNTER_T,
                       tex=T("counter_stone", 600, 600)))
    # upper masonry: 11 courses; two firebox openings + central pier
    up_open = [(OPEN_L[0], OPEN_L[1], UP_Z0 + 55.0, UP_Z0 + 560.0),
               (OPEN_R[0], OPEN_R[1], UP_Z0 + 55.0, UP_Z0 + 560.0)]
    parts.extend(add_brick_wall(b, layers, BX0, BX1, UP_Z0, UP_COURSES, "x", BY0 + 60.0,
                                openings=up_open, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BX0, BX1, UP_Z0, UP_COURSES, "x", BY1 - 60.0,
                                pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, UP_Z0, UP_COURSES, "y",
                                BX0 + 60.0, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, UP_Z0, UP_COURSES, "y",
                                BX1 - 60.0, pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, UP_Z0, UP_COURSES, "y",
                                BBQ_CX, pattern=bbq_pattern))
    # firebox back liners and hearths
    parts.append(b.box("BBQ_Metal", "firebox_back", "Firebox_Dark", BX0 + 130.0, BY1 - 160.0,
                       UP_Z0, BX1 - BX0 - 260.0, 22.0, UP_H - 20.0))
    parts.append(b.box("BBQ_Metal", "firebox_floor", "Firebox_Dark", BX0 + 150.0, BY0 + 140.0,
                       UP_Z0 + 6.0, BX1 - BX0 - 300.0, BY1 - BY0 - 280.0, 45.0))
    # left firebox: firebrick hearth, embers and logs
    lc = (OPEN_L[0] + OPEN_L[1]) / 2.0
    parts.append(b.box("BBQ_Metal", "left_emberbed", "Ember_Glow", OPEN_L[0] + 60.0,
                       BY0 + 200.0, UP_Z0 + 55.0, OPEN_L[1] - OPEN_L[0] - 120.0, 520.0, 35.0))
    for k in range(4):
        parts.append(b.rbox("BBQ_Logs", "stove_log", "Tex",
                            lc - 200.0 + k * 130.0, BY0 + 420.0, UP_Z0 + 190.0,
                            330.0, 110.0, 110.0, rotation=(0, 0, (k - 1.5) * 4.0),
                            tex=T("wood_frame", 350, 350)))
    # right firebox: stainless grill insert and grates
    rc = (OPEN_R[0] + OPEN_R[1]) / 2.0
    parts.append(b.box("BBQ_Metal", "grill_back", "Stainless_Steel", OPEN_R[0] + 40.0,
                       BY1 - 210.0, UP_Z0 + 70.0, OPEN_R[1] - OPEN_R[0] - 80.0, 25.0, 430.0))
    for k in range(5):
        parts.append(b.box("BBQ_Metal", "grillbar", "Stainless_Steel", OPEN_R[0] + 80.0,
                           BY0 + 280.0 + k * 85.0, UP_Z0 + 300.0,
                           OPEN_R[1] - OPEN_R[0] - 160.0, 28.0, 25.0))
    for k in range(3):
        parts.append(b.box("BBQ_Metal", "grill_rail", "Stainless_Steel", OPEN_R[0] + 60.0,
                           BY0 + 240.0, UP_Z0 + 310.0 + k * 95.0,
                           18.0, 560.0, 18.0))
    # brick arches over both fireboxes
    parts.extend(add_arch_bricks(b, "BBQ_Trim", BY0 + 55.0, lc, UP_Z0 + 610.0, 300.0))
    parts.extend(add_arch_bricks(b, "BBQ_Trim", BY0 + 55.0, rc, UP_Z0 + 610.0, 330.0))
    # iron lintel / trim over niches
    parts.append(b.box("BBQ_Trim", "niche_lintel", "Pavilion_Metal", -320.0, BY0 + 35.0,
                       FZ + 800.0, 1000.0, 40.0, 50.0))
    parts.append(b.box("BBQ_Trim", "niche_lintel", "Pavilion_Metal", 930.0, BY0 + 35.0,
                       FZ + 800.0, 1000.0, 40.0, 50.0))
    # stainless hood above right firebox and duct through the roof (hole #2)
    parts.append(b.box("BBQ_Metal", "hood", "Stainless_Steel", rc - 440.0, BY0 + 150.0,
                       UP_TOP + 20.0, 880.0, 700.0, 250.0))
    parts.append(b.box("BBQ_Metal", "hood_lip", "Stainless_Steel", rc - 470.0, BY0 + 120.0,
                       UP_TOP - 20.0, 940.0, 760.0, 60.0))
    duct_w = 320.0
    parts.append(b.box("BBQ_Metal", "flue2_duct", "Stainless_Steel",
                       FLUE2_CX - duct_w / 2.0, FLUE2_CY - duct_w / 2.0,
                       UP_TOP + 270.0, duct_w, duct_w, FLUE2_TOP - UP_TOP - 270.0))
    # flange seams on stainless duct
    for k in range(6):
        z = UP_TOP + 500.0 + k * 650.0
        if z < FLUE2_TOP - 100.0:
            parts.append(b.box("BBQ_Metal", "duct_flange", "Stainless_Steel",
                               FLUE2_CX - 190.0, FLUE2_CY - 190.0, z, 380.0, 380.0, 35.0))
    # rain cap on flue2
    parts.append(b.box("BBQ_Metal", "flue2_cap", "Pavilion_Metal",
                       FLUE2_CX - 280.0, FLUE2_CY - 280.0, FLUE2_TOP + 160.0,
                       560.0, 560.0, 55.0))
    for dx, dy in [(-220, -220), (220, -220), (-220, 220), (220, 220)]:
        parts.append(b.box("BBQ_Metal", "cap_post", "Pavilion_Metal",
                           FLUE2_CX + dx - 18.0, FLUE2_CY + dy - 18.0, FLUE2_TOP,
                           36.0, 36.0, 170.0))
    # masonry chimney above left firebox: 510x510 outer, 270x270 flue cavity,
    # courses from UP_TOP to CH_TOP, passes through roof opening #1.
    ch_half = 255.0
    ch_wall_c = 195.0
    ch_inner = 135.0
    ch_courses = int((CH_TOP - UP_TOP) / 75.0)
    ch_layers = {"brick": "BBQ_Bricks", "mortar": "BBQ_Mortar"}
    # chimney breast transition from upper body to stack: dark throat and lintel
    parts.append(b.box("BBQ_Trim", "chimney_corbel", "Cap_Stone_Plain",
                       CH_CX - 320.0, CH_CY - 320.0, UP_TOP,
                       640.0, 640.0, 70.0))
    parts.extend(add_brick_wall(b, ch_layers, CH_CX - ch_half, CH_CX + ch_half, UP_TOP,
                                ch_courses, "x", CH_CY - ch_wall_c, pattern=chimney_pattern))
    parts.extend(add_brick_wall(b, ch_layers, CH_CX - ch_half, CH_CX + ch_half, UP_TOP,
                                ch_courses, "x", CH_CY + ch_wall_c, pattern=chimney_pattern))
    parts.extend(add_brick_wall(b, ch_layers, CH_CY - ch_inner, CH_CY + ch_inner, UP_TOP,
                                ch_courses, "y", CH_CX - ch_wall_c, pattern=chimney_pattern))
    parts.extend(add_brick_wall(b, ch_layers, CH_CY - ch_inner, CH_CY + ch_inner, UP_TOP,
                                ch_courses, "y", CH_CX + ch_wall_c, pattern=chimney_pattern))
    # soot-black flue interior liner at top/bottom (visual depth)
    parts.append(b.box("BBQ_Metal", "chimney_soot_rim", "Firebox_Dark",
                       CH_CX - ch_inner + 8.0, CH_CY - ch_inner + 8.0, CH_TOP - 60.0,
                       2 * (ch_inner - 8.0), 2 * (ch_inner - 8.0), 60.0))
    # chimney crown and metal rain cap on four posts
    parts.append(b.box("BBQ_Trim", "chimney_crown", "Cap_Stone_Plain",
                       CH_CX - 320.0, CH_CY - 320.0, CH_TOP,
                       640.0, 640.0, 75.0))
    parts.append(b.box("BBQ_Metal", "chimney_cap", "Pavilion_Metal",
                       CH_CX - 350.0, CH_CY - 350.0, CH_TOP + 300.0,
                       700.0, 700.0, 45.0))
    for dx, dy in [(-270, -270), (270, -270), (-270, 270), (270, 270)]:
        parts.append(b.box("BBQ_Metal", "chimney_cap_post", "Pavilion_Metal",
                           CH_CX + dx - 22.0, CH_CY + dy - 22.0, CH_TOP + 75.0,
                           44.0, 44.0, 225.0))
    # cleanout door on the back of the chimney
    parts.append(b.box("BBQ_Metal", "cleanout_door", "Pavilion_Metal",
                       CH_CX - 140.0, CH_CY + ch_wall_c + 55.0, FZ + 980.0,
                       280.0, 18.0, 320.0))
    parts.append(b.box("BBQ_Metal", "vent_grille", "Stainless_Steel",
                       BX0 + 49.0, 780.0, FZ + 200.0, 22.0, 240.0, 160.0))
    parts.append(b.box("BBQ_Metal", "vent_grille2", "Stainless_Steel",
                       BX1 - 71.0, 1000.0, FZ + 200.0, 22.0, 240.0, 160.0))
    # left bar counter wing (brick base + wood doors + stone top)
    wx0, wx1 = BX0 - 1650.0, BX0 - 40.0
    wy0, wy1 = BY0 + 80.0, BY1 - 80.0
    # brick cabinet base (5 courses = 375; wood plinth and doors above)
    parts.extend(add_brick_wall(b, layers, wx0, wx1, FZ, 5, "x", wy0 + 60.0,
                                pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, wx0, wx1, FZ, 5, "x", wy1 - 60.0,
                                pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, wy0 + 120.0, wy1 - 120.0, FZ, 5, "y", wx0 + 60.0,
                                pattern=bbq_pattern))
    parts.extend(add_brick_wall(b, layers, wy0 + 120.0, wy1 - 120.0, FZ, 5, "y", wx1 - 60.0,
                                pattern=bbq_pattern))
    parts.append(b.box("BBQ_Cabinets", "wing_carcass", "Tex", wx0 + 110.0, wy0 + 110.0,
                       FZ + 375.0, wx1 - wx0 - 220.0, wy1 - wy0 - 220.0, COUNTER_Z - FZ - 375.0,
                       tex=T("wood_dark", 500, 500)))
    for k in range(3):
        x = wx0 + 80.0 + k * ((wx1 - wx0 - 160.0) / 3.0) + 12.0
        wdoor = (wx1 - wx0 - 160.0) / 3.0 - 24.0
        parts.append(b.box("BBQ_Cabinets", "cabinet_door", "Tex", x, wy0 + 90.0,
                           FZ + 405.0, wdoor, 28.0, 700.0,
                           tex=T("cabinet_wood", 450, 450)))
        parts.append(b.box("BBQ_Metal", "door_handle", "Stainless_Steel",
                           x + wdoor - 45.0, wy0 + 68.0, FZ + 650.0,
                           18.0, 35.0, 170.0))
    parts.append(b.box("BBQ_Counter", "wing_countertop", "Tex", wx0 - 30.0, wy0 - 20.0,
                       COUNTER_Z, (wx1 - wx0) + 50.0, (wy1 - wy0) + 60.0, COUNTER_T,
                       tex=T("counter_stone", 600, 600)))
    return parts


# ---------------------------------------------------------------------------
# Assembly / CLI
# ---------------------------------------------------------------------------
def generate_phases():
    b = Builder()
    phases = [
        ("site", add_snow_ground(b) + add_lanterns(b)),
        ("trees", add_trees(b)),
        ("pavilion", add_pavilion_shell(b)),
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
    "winter-pavilion-hero.png": {
        "eye": (13500.0, -20500.0, 9000.0), "target": (0.0, 0.0, 2300.0), "fov": 32.0},
    "winter-pavilion-bbq.png": {
        "eye": (300.0, -8600.0, 2700.0), "target": (700.0, 1000.0, 1450.0), "fov": 40.0},
    "winter-pavilion-roof.png": {
        "eye": (5200.0, -7200.0, 7600.0), "target": (400.0, 800.0, 3600.0), "fov": 36.0},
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
            conn, "max", phases, MATERIALS, out_dir, prefix="winter-pavilion",
            smoke=args.smoke, layers=LAYERS,
            transparent_back_material=True,
            rendering_options={"MaterialTransparency": True, "ModelTransparency": True},
            camera_vec=(0.9, -1.5, 0.55), camera_distance_factor=2.1,
            camera_fov=32.0, width=1800, height=1200,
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
    parser.add_argument("--out-dir", default="C:/skwork/winter-pavilion")
    parser.add_argument("--results", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--task-start-file", default=None)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    paths = ensure_winter_textures(out_dir / "textures")
    gz.TEX.clear()
    gz.TEX.update(paths)
    gz.TEX_SPECS.update(EXTRA_TEX_SPECS)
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
