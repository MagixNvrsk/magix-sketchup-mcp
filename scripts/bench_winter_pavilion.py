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
    cylinder_part,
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
OVER = 500.0
ROOF_A = HX + OVER               # 4100
ROOF_B = HY + OVER               # 3000
PITCH_DEG = 26.0
PITCH = math.tan(math.radians(PITCH_DEG))
PLATE_H = 80.0
WALL_TOP = TOP_Z + PLATE_H       # top of wall plates
# Common rafter is 70 mm thick, its underside sits 65 mm below the roof plane.
# At the wall line (y = HY) the rafter underside meets the wall-plate top.
EAVE_Z = WALL_TOP + 65.0 - OVER * PITCH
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
UP_COURSES = 12
UP_H = UP_COURSES * (65.0 + 10.0)  # 900, includes continuous solid top courses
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
# Solid cutters are sized exactly to the pipe outer dimensions: 510 mm square
# brick chimney and 320 mm square stainless flue. They are used by MCP
# boolean_operation(difference) against each roof layer after geometry build.
ROOF_CUTTERS = [
    (CH_CX, CH_CY, 510.0, 510.0, "chimney"),
    (FLUE2_CX, FLUE2_CY, 320.0, 320.0, "flue2"),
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


def add_brick_wall(b: Builder, layers: dict, start: float, end: float, z0: float,
                   courses: int, axis: str, line_coord: float, openings=None,
                   pattern=None):
    """Running-bond brick wall with separate joint strips (no mortar core).

    Bricks and mortar joints occupy disjoint volumes: vertical joints fill the
    10 mm gaps between bricks, horizontal bed joints fill the 10 mm gaps
    between courses; mortar is recessed 2 mm from each face. Openings clip both
    bricks and joints.
    """
    openings = openings or []
    parts = []
    layer_b, layer_m = layers["brick"], layers["mortar"]
    joint_t = gz.BW - 4.0
    def add_box(layer, tag, mat, u0, u1, zb, zt, thick, tex):
        if axis == "x":
            parts.append(b.box(layer, tag, mat, u0, line_coord - thick / 2.0, zb,
                               u1 - u0, thick, zt - zb, tex=tex))
        else:
            parts.append(b.box(layer, tag, mat, line_coord - thick / 2.0, u0, zb,
                               thick, u1 - u0, zt - zb, tex=tex))
    for ci in range(courses):
        zb = z0 + ci * gz.COURSE
        active = [(op[0], op[1]) for op in openings if op[2] < zb + gz.BH and op[3] > zb]
        for a, be in gz.subtract_intervals(start, end, active):
            pos = a
            bidx = 0
            while be - pos > 5.0:
                rem = be - pos
                if ci % 2 == 1 and bidx == 0 and rem >= 130.0:
                    blen = 120.0
                elif rem >= gz.BL:
                    blen = gz.BL
                else:
                    blen = rem
                if rem > blen and rem - blen <= gz.JOINT:
                    half = (rem - gz.JOINT) / 2.0
                    blen = half if half >= 60.0 else rem
                if rem > blen and rem - blen <= gz.JOINT + 5.0:
                    blen = rem
                if blen < 10.0:
                    break
                tex_key, mat = pattern(ci, bidx) if pattern else ("brick_red", "Brick_Red")
                add_box(layer_b, "brick", mat, pos, pos + blen, zb, zb + gz.BH, gz.BW, gz.tex_for(tex_key))
                pos += blen
                bidx += 1
                if pos < be - 1e-6:
                    jw = min(gz.JOINT, be - pos)
                    add_box(layer_m, "joint", "Mortar_Plain", pos, pos + jw, zb, zb + gz.BH,
                            joint_t, gz.tex_for("mortar"))
                    pos += jw
        if ci < courses - 1:
            bz0 = zb + gz.BH
            bz1 = bz0 + gz.JOINT
            active_bed = [(op[0], op[1]) for op in openings if op[2] < bz1 and op[3] > bz0]
            for a, be in gz.subtract_intervals(start, end, active_bed):
                if be - a > 1.0:
                    add_box(layer_m, "joint", "Mortar_Plain", a, be, bz0, bz1,
                            joint_t, gz.tex_for("mortar"))
    return parts


def log_y(b: Builder, layer: str, tag: str, cx: float, cy: float, cz: float,
          diameter: float, length: float, segments: int = 10, tex: dict | None = None):
    """Horizontal log: cylinder along Y, centered at (cx, cy, cz)."""
    p = cylinder_part(b._name(layer, tag), "Tex", cx, cy, cz - length / 2.0,
                      diameter, length, segments)
    p["rotation"] = [90.0, 0.0, 0.0]  # local Z -> world Y
    if tex:
        p["tex"] = tex
    p["smooth"] = True
    return p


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
    # monolithic stone foundation slab (one closed solid; no overlapping strips/footings)
    pt = 180.0
    parts.append(b.box("Pavilion_Plinth", "monolith", "Tex", -HX, -HY, 0.0, 2.0 * HX, 2.0 * HY,
                       PLINTH_H, tex=T("stone_wall", 800, 600)))
    # corner posts stand on the monolithic slab; floor boards are notched around them
    post = 220.0
    pcx = HX - post / 2.0 - 50.0
    pcy = HY - post / 2.0 - 50.0
    posts_xy = [(sx * pcx, sy * pcy) for sx in (-1, 1) for sy in (-1, 1)]
    # wood floor boards with real notches around the four posts
    fx0, fx1 = -HX + pt, HX - pt
    fy0, fy1 = -HY + pt, HY - pt
    nb = 24
    bw = (fy1 - fy0) / nb
    for i in range(nb):
        ya = fy0 + i * bw
        yb = ya + bw - 5.0
        blocked_x = []
        for px, py in posts_xy:
            if not (yb <= py - post / 2.0 - 1.0 or ya >= py + post / 2.0 + 1.0):
                blocked_x.append((px - post / 2.0 - 1.0, px + post / 2.0 + 1.0))
        for xa, xb in gz.subtract_intervals(fx0, fx1, blocked_x):
            if xb - xa > 5.0:
                parts.append(b.box("Pavilion_Floor", "floorboard", "Tex", xa, ya,
                                   PLINTH_H, xb - xa, bw - 5.0, FLOOR_T,
                                   tex=T("cabinet_wood", 700, 700)))
    # front stone steps (3 risers)
    for z0, y0, y1, halfw in [(0.0, -3650.0, -3250.0, 1850.0),
                              (175.0, -3250.0, -2870.0, 1700.0),
                              (350.0, -2870.0, -2500.0, 1550.0)]:
        parts.append(b.box("Pavilion_Steps", "step", "Tex", -halfw, y0, z0, 2 * halfw,
                           y1 - y0, 175.0, tex=T("path_stone", 600, 600)))
    # posts start on foundation top (PLINTH_H) and rise to TOP_Z
    for sx in (-1, 1):
        for sy in (-1, 1):
            px = sx * pcx
            py = sy * pcy
            parts.append(b.box("Pavilion_Frame", "post", "Tex", px - post / 2.0,
                               py - post / 2.0, PLINTH_H, post, post, TOP_Z - PLINTH_H,
                               tex=T("wood_dark", 500, 500)))
    # ring beams at top and bottom
    for y in (-HY + 110.0, HY - 110.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", -HX + 40.0, y - 110.0,
                           TOP_Z - 240.0, 2 * (HX - 40.0), 220.0, 240.0,
                           tex=T("wood_dark", 600, 500)))
    for x in (-HX + 110.0, HX - 110.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", x - 110.0, -HY + 40.0,
                           TOP_Z - 240.0, 220.0, 2 * (HY - 40.0), 240.0,
                           tex=T("wood_dark", 600, 500)))
    # wall plates on top of the ring beams: roof rafters bear directly on them
    for y in (-HY + 110.0, HY - 110.0):
        parts.append(b.box("Pavilion_Frame", "wallplate", "Tex", -HX + 40.0, y - 110.0,
                           TOP_Z, 2 * (HX - 40.0), 220.0, PLATE_H,
                           tex=T("wood_dark", 600, 450)))
    for x in (-HX + 110.0, HX - 110.0):
        parts.append(b.box("Pavilion_Frame", "wallplate", "Tex", x - 110.0, -HY + 40.0,
                           TOP_Z, 220.0, 2 * (HY - 40.0), PLATE_H,
                           tex=T("wood_dark", 600, 450)))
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
                               FZ, 90.0, 90.0, ttop - FZ, tex=T("wood_dark", 400, 400)))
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
                                (x, sy * (ROOF_B - 50.0), EAVE_Z + 50.0 * PITCH - 30.0),
                                (x, y_top, z_top - 30.0), 70.0,
                                tex=T("wood_dark", 500, 400)))
        x += 560.0
    # lathing battens at 7 levels: continuous, holes are cut later by booleans
    n_lat = 7
    for sy in (-1, 1):
        for i in range(n_lat):
            s = i / (n_lat - 1)
            y = sy * ROOF_B * (1.0 - s)
            z = EAVE_Z + (ZR - EAVE_Z) * s + 55.0
            half_x = RIDGE_HALF + ROOF_B * (1.0 - s)
            parts.append(b.box("Roof_Lathing", "batten", "Tex", -half_x, y - 25.0, z,
                               2.0 * half_x, 50.0, 40.0, tex=T("wood_frame", 600, 450)))
    # roof finish bands (8 per slope): top band stops before the ridge;
    # the two flue openings are cut later with boolean operations.
    n_bands = 8
    seg_len = ROOF_SLOPE / n_bands
    for sy in (-1, 1):
        rot = (PITCH_DEG if sy < 0 else 180.0 - PITCH_DEG, 0.0, 0.0)
        for i in range(n_bands):
            s0 = i / n_bands
            s1 = (i + 1) / n_bands
            s = (s0 + s1) / 2.0
            blen = (s1 - s0) * ROOF_SLOPE * (1.03 if i < n_bands - 1 else 0.98)
            y = sy * ROOF_B * (1.0 - s)
            z = EAVE_Z + (ZR - EAVE_Z) * s + 120.0
            half_x = RIDGE_HALF + ROOF_B * (1.0 - s)
            parts.append(b.rbox("Roof_Finish", "shingle", "Tex", 0.0, y, z,
                                2.0 * half_x, blen, 28.0, rotation=rot,
                                tex=T("shingle", 800, 800)))
    # hip end bands (triangular sides approximated by shrinking strips)
    for sx in (-1, 1):
        for i in range(n_bands):
            s0 = i / n_bands
            s1 = (i + 1) / n_bands
            s = (s0 + s1) / 2.0
            blen = (s1 - s0) * ROOF_SLOPE * (1.03 if i < n_bands - 1 else 0.98)
            x = sx * (RIDGE_HALF + ROOF_B * (1.0 - s))
            z = EAVE_Z + (ZR - EAVE_Z) * s + 120.0
            width_y = 2.0 * ROOF_B * (1.0 - s)
            if width_y < 80.0:
                continue
            parts.append(b.rbox("Roof_Finish", "hipshingle", "Tex", x, 0.0, z,
                                blen, width_y * 1.02, 28.0,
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
    # fascia boards around eaves
    zf = EAVE_Z - 150.0
    for y in (-ROOF_B - 20.0, ROOF_B - 40.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A, y, zf,
                           2 * ROOF_A, 60.0, 280.0, tex=T("wood_dark", 700, 450)))
    for x in (-ROOF_A - 20.0, ROOF_A - 40.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", x, -ROOF_B, zf,
                           60.0, 2 * ROOF_B, 280.0, tex=T("wood_dark", 700, 450)))
    # full wood soffit lining under the overhangs on all four sides
    soffit_z = EAVE_Z - 90.0  # top touches the rafter underside at the eave
    soffit_t = 25.0
    n_s = 4
    for ya, yb in ((-ROOF_B + 60.0, -HY + 100.0), (HY - 100.0, ROOF_B - 60.0)):
        dy = (yb - ya) / n_s
        for k in range(n_s):
            parts.append(b.box("Roof_Soffit", "soffit", "Tex", -ROOF_A + 80.0,
                               ya + k * dy, soffit_z, 2.0 * (ROOF_A - 80.0),
                               dy - 4.0, soffit_t, tex=T("wood_soffit", 800, 500)))
    for xa, xb in ((-ROOF_A + 60.0, -HX + 100.0), (HX - 100.0, ROOF_A - 60.0)):
        dx = (xb - xa) / n_s
        for k in range(n_s):
            parts.append(b.box("Roof_Soffit", "soffit", "Tex", xa + k * dx,
                               -HY + 100.0, soffit_z, dx - 4.0, 2.0 * (HY - 100.0),
                               soffit_t, tex=T("wood_soffit", 800, 500)))
    # roof flashing aprons around both pipes: oriented to the back-slope pitch
    # (same rotation as the roof covering; no horizontal flat aprons)
    cos_p = math.cos(math.radians(PITCH_DEG))
    rot_back = (180.0 - PITCH_DEG, 0.0, 0.0)
    flash_t = 20.0
    for cx, cy, w, d, _label in ROOF_CUTTERS:
        ox, oy = 110.0, 70.0
        hx0, hx1 = cx - w / 2.0, cx + w / 2.0
        hy0, hy1 = cy - d / 2.0, cy + d / 2.0
        zc = roof_z_at(cy) + 146.0
        # strips along X (upslope/downslope of the hole), lying in the roof plane
        for y_center, plan_d in ((hy1 + oy / 2.0, oy), (hy0 - oy / 2.0, oy)):
            parts.append(b.rbox("Roof_Flashing", "apron", "Pavilion_Metal",
                                cx, y_center, roof_z_at(y_center) + 146.0,
                                hx1 - hx0 + 2.0 * ox, plan_d / cos_p, flash_t,
                                rotation=rot_back))
        # side strips along Y, centred on the hole
        for x_center in (hx0 - ox / 2.0, hx1 + ox / 2.0):
            parts.append(b.rbox("Roof_Flashing", "apron", "Pavilion_Metal",
                                x_center, cy, zc, ox, (hy1 - hy0) / cos_p, flash_t,
                                rotation=rot_back))
    return parts


async def cut_roof_with_booleans(conn, b: Bench, created: list[dict]):
    """Cut both flue openings with MCP boolean_operation(difference).

    Two solid vertical cutters are sized exactly to the pipe outer dimensions
    (510x510 brick chimney, 320x320 stainless flue) and subtracted from every
    intersecting roof-framing/covering group in Roof_Finish, Roof_Lathing,
    Roof_Rafters and Roof_Snow. Result groups keep the original names (so
    layer assignment by prefix and texture painting work on the new ids).
    """
    b.phase = "roof_cut_boolean"
    started = time.perf_counter()
    z_cut0, z_cut_h = 2700.0, 3100.0
    cutters = []
    for cx, cy, w, d, label in ROOF_CUTTERS:
        res, _ = await b.call(conn, "create_component", {
            "type": "cube",
            "position": [cx - w / 2.0, cy - d / 2.0, z_cut0],
            "dimensions": [w, d, z_cut_h],
            "name": f"ROOF_CUT_{label.upper()}_{int(w)}",
        })
        if not isinstance(res, dict) or "id" not in res:
            raise RuntimeError(f"cutter create failed: {res!r}")
        cutters.append({"id": res["id"], "label": label,
                        "x0": cx - w / 2.0, "x1": cx + w / 2.0,
                        "y0": cy - d / 2.0, "y1": cy + d / 2.0,
                        "z0": z_cut0, "z1": z_cut0 + z_cut_h})
    code = r'''
require 'json'
m = Sketchup.active_model
prefixes = ["Roof_Finish__shingle__", "Roof_Finish__hipshingle__", "Roof_Lathing__",
            "Roof_Rafters__rafter__", "Roof_Snow__"]
m.entities.grep(Sketchup::Group).select { |g| prefixes.any? { |p| g.name.start_with?(p) } }.map do |g|
  bb = g.bounds
  {id: g.entityID, name: g.name,
   min: [bb.min.x * 25.4, bb.min.y * 25.4, bb.min.z * 25.4],
   max: [bb.max.x * 25.4, bb.max.y * 25.4, bb.max.z * 25.4]}
end.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    candidates = json.loads(res) if isinstance(res, str) else res
    by_name = {str(item.get("name")): item for item in created}
    current_id = {str(c["name"]): c["id"] for c in candidates}
    cuts = []
    for cutter in cutters:
        target_names = []
        for cand in candidates:
            bmin, bmax = cand["min"], cand["max"]
            if not (bmax[0] <= cutter["x0"] or bmin[0] >= cutter["x1"] or
                    bmax[1] <= cutter["y0"] or bmin[1] >= cutter["y1"] or
                    bmax[2] <= cutter["z0"] or bmin[2] >= cutter["z1"]):
                target_names.append(str(cand["name"]))
        for nm in target_names:
            tid = current_id.get(nm)
            if tid is None:
                continue
            r, _ = await b.call(conn, "boolean_operation", {
                "target_id": str(tid), "tool_id": str(cutter["id"]),
                "operation": "difference", "delete_originals": False,
            })
            new_id = r.get("id") if isinstance(r, dict) else None
            if new_id is None:
                raise RuntimeError(f"boolean cut returned no id for {nm}: {r!r}")
            await b.call(conn, "delete_component", {"id": str(tid)})
            await b.call(conn, "rename_entity", {"id": str(new_id), "name": nm})
            current_id[nm] = new_id
            if nm in by_name:
                by_name[nm]["id"] = new_id
            cuts.append({"group": nm, "cutter": cutter["label"], "id": new_id})
    for cutter in cutters:
        try:
            await b.call(conn, "delete_component", {"id": str(cutter["id"])})
        except Exception:  # noqa: BLE001
            pass
    return {"cutters": len(cutters), "cuts": len(cuts),
            "seconds": round(time.perf_counter() - started, 3), "details": cuts}


# ---------------------------------------------------------------------------
# Brick BBQ stove with base, two fireboxes, wood niches, chimney and flues
# ---------------------------------------------------------------------------
def add_arch_bricks(b: Builder, layer: str, wall_face_y: float, cx: float, z_spring: float,
                    half_span: float, rise: float = 140.0):
    """Segmental brick arch: wedges sized to fit the arc with 6 mm mortar joints.

    Bricks sit 2 mm proud of the front brick face (not inside the wall), so
    their volumes never overlap the wall bricks or each other.
    """
    parts = []
    radius = (half_span * half_span + rise * rise) / (2.0 * rise)
    zc = z_spring + rise - radius
    alpha = math.asin(min(1.0, half_span / radius))
    arc_len = 2.0 * radius * alpha
    count = max(5, int(round(arc_len / 150.0)))
    seg_len = arc_len / count - 6.0  # 6 mm joints, no overlap along the arc
    depth = 80.0
    y_center = wall_face_y - depth / 2.0 - 2.0
    for i in range(count):
        theta = -alpha + (i + 0.5) * (2.0 * alpha / count)
        x = cx + radius * math.sin(theta)
        z = zc + radius * math.cos(theta)
        rot = (0.0, math.degrees(theta), 0.0)
        parts.append(b.rbox(layer, "archbrick", "Tex", x, y_center, z,
                            seg_len, depth, 110.0, rotation=rot,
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
    # firewood stacked in both niches: real horizontal cylinders, cut ends facing out
    for (x0, x1) in [(-280.0, 630.0), (970.0, 1880.0)]:
        w = x1 - x0
        length = 460.0
        cy = BY0 + 80.0 + length / 2.0  # front cut end 20 mm inside outer brick face
        for row in range(5):
            z = FZ + 155.0 + row * 118.0
            cols = 6 if row % 2 == 0 else 5
            for k in range(cols):
                xc = x0 + 65.0 + k * (w - 130.0) / max(1, cols - 1)
                tex = T("bark" if (row + k) % 2 == 0 else "wood_frame", 300, 300)
                parts.append(log_y(b, "BBQ_Logs", "firewood", xc, cy, z,
                                   110.0, length, segments=10, tex=tex))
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
    for k in range(3):
        parts.append(log_y(b, "BBQ_Logs", "stove_log", lc - 150.0 + k * 150.0,
                           BY0 + 430.0, UP_Z0 + 145.0, 100.0, 380.0,
                           segments=10, tex=T("bark", 300, 300)))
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
    # stainless support frame for the grates: side rails, legs and cross rails
    rail_z = UP_Z0 + 242.0
    for xr in (OPEN_R[0] + 70.0, OPEN_R[1] - 70.0):
        parts.append(b.box("BBQ_Metal", "grill_side_rail", "Stainless_Steel",
                           xr - 15.0, BY0 + 235.0, rail_z, 30.0, 520.0, 45.0))
        for yr in (BY0 + 245.0, BY0 + 735.0):
            parts.append(b.box("BBQ_Metal", "grill_leg", "Stainless_Steel",
                               xr - 15.0, yr - 15.0, UP_Z0 + 55.0, 30.0, 30.0,
                               rail_z - (UP_Z0 + 55.0)))
    for yr in (BY0 + 245.0, BY0 + 735.0):
        parts.append(b.box("BBQ_Metal", "grill_cross_rail", "Stainless_Steel",
                           OPEN_R[0] + 55.0, yr - 15.0, rail_z - 20.0,
                           OPEN_R[1] - OPEN_R[0] - 110.0, 30.0, 45.0))
    # brick segmental arches over both fireboxes (non-overlapping wedges)
    parts.extend(add_arch_bricks(b, "BBQ_Trim", BY0, lc, UP_Z0 + 560.0,
                                 (OPEN_L[1] - OPEN_L[0]) / 2.0))
    parts.extend(add_arch_bricks(b, "BBQ_Trim", BY0, rc, UP_Z0 + 560.0,
                                 (OPEN_R[1] - OPEN_R[0]) / 2.0))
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
    door_z = FZ + 405.0
    door_h = (COUNTER_Z - 20.0) - door_z  # stops 20 mm below the countertop
    for k in range(3):
        x = wx0 + 80.0 + k * ((wx1 - wx0 - 160.0) / 3.0) + 12.0
        wdoor = (wx1 - wx0 - 160.0) / 3.0 - 24.0
        parts.append(b.box("BBQ_Cabinets", "cabinet_door", "Tex", x, wy0 + 90.0,
                           door_z, wdoor, 28.0, door_h,
                           tex=T("cabinet_wood", 450, 450)))
        parts.append(b.box("BBQ_Metal", "door_handle", "Stainless_Steel",
                           x + wdoor - 45.0, wy0 + 68.0,
                           door_z + door_h * 0.62 - 85.0,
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
    "winter-pavilion-reference-view.png": {
        "eye": (-5500.0, -10000.0, 1900.0), "target": (500.0, 0.0, 1800.0), "fov": 36.0},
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
            rendering_options={"MaterialTransparency": True, "ModelTransparency": False},
            camera_vec=(0.9, -1.5, 0.55), camera_distance_factor=2.1,
            camera_fov=32.0, width=1800, height=1200,
            post_geometry=cut_roof_with_booleans,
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
