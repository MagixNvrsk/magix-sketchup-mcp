#!/usr/bin/env python
"""Final independent benchmark: winter glass-and-timber pavilion from the reference photo.

Fresh geometry (not based on the earlier pavilion generator):
- monolithic stone foundation slab;
- exact 4-face hip roof solids from solid_model.roof_face_polygons_3d (no roof boards);
- rafters below the roof (bearing on wall plates), true wedge arch voussoirs;
- brick stove with separate mortar joints only between bricks;
- sloped flashing aprons matching the roof pitch and boolean roof cutouts.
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
import solid_model as sm  # noqa: E402
from mcp_bench_common import (  # noqa: E402
    Bench, build_scene_level, close_connection, cylinder_part, get_connection,
    plan_dry_run, SketchUpError,
)
from winter_textures import ensure_winter_textures  # noqa: E402

# ---------------------------------------------------------------------------
# Dimensions (mm)
# ---------------------------------------------------------------------------
HX, HY = 3800.0, 2700.0
PLINTH_H, FLOOR_T = 480.0, 70.0
FZ = PLINTH_H + FLOOR_T  # 550
WALL_H = 2750.0
TOP_Z = FZ + WALL_H  # 3300
PLATE_H = 90.0
WALL_TOP = TOP_Z + PLATE_H  # 3390
OVER = 600.0
ROOF_A, ROOF_B = HX + OVER, HY + OVER  # 4400, 3300
PITCH_DEG = 26.0
PITCH = math.tan(math.radians(PITCH_DEG))
COS_P = math.cos(math.radians(PITCH_DEG))
ROOF_T = 45.0
RAFTER_T = 70.0
ROOF_RAISE = 128.0
EAVE_Z = WALL_TOP + ROOF_RAISE - OVER * PITCH
ZR = EAVE_Z + ROOF_B * PITCH
RIDGE_HALF = ROOF_A - ROOF_B  # 1100
RAFT_DROP = ROOF_T / COS_P + RAFTER_T / (2.0 * COS_P)

# BBQ / stove
BBQ_CX, BBQ_CY = 200.0, 1000.0
BBQ_W, BBQ_D = 2800.0, 1000.0
BX0, BX1 = BBQ_CX - BBQ_W / 2.0, BBQ_CX + BBQ_W / 2.0
BY0, BY1 = BBQ_CY - BBQ_D / 2.0, BBQ_CY + BBQ_D / 2.0
BASE_COURSES = 10
BASE_TOP = FZ + (BASE_COURSES - 1) * gz.COURSE + gz.BH
COUNTER_T = 70.0
UP_Z0 = BASE_TOP + COUNTER_T
UP_COURSES = 10
UP_TOP = UP_Z0 + (UP_COURSES - 1) * gz.COURSE + gz.BH
CH_CX, CH_CY = BBQ_CX - 650.0, BBQ_CY
FL2_CX, FL2_CY = BBQ_CX + 650.0, BBQ_CY
CH_TOP, FLUE2_TOP = 5250.0, 5200.0
OPEN_L = (-830.0, -70.0)
OPEN_R = (470.0, 1230.0)
OPEN_Z0, OPEN_Z1 = UP_Z0 + 100.0, UP_Z0 + 430.0
ARCH_SPRING = OPEN_Z1
ROOF_CUTTERS = [(CH_CX, CH_CY, 510.0, 510.0, "chimney"), (FL2_CX, FL2_CY, 320.0, 320.0, "flue2")]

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
    "Roof_Finish", "Roof_Rafters", "Roof_Fascia", "Roof_Soffit", "Roof_Flashing",
    "Roof_Snow", "Roof_Gutter",
    "BBQ_Bricks", "BBQ_Mortar", "BBQ_Counter", "BBQ_Cabinets", "BBQ_Metal",
    "BBQ_Logs", "BBQ_Trim", "BBQ_Arch",
]

MATERIALS = [
    ("Pavilion_Glass", "#BFE4EE", 0.10),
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

Builder = gz.Builder


def T(key: str, w: float | None = None, h: float | None = None) -> dict:
    return gz.tex_for(key, w, h)


def roof_z_outer(y: float) -> float:
    """Outer roof surface elevation on the front/back slope."""
    return EAVE_Z + (ZR - EAVE_Z) * (1.0 - min(abs(y), ROOF_B) / ROOF_B)


def brick_wall(b: Builder, layers: dict, start: float, end: float, z0: float,
               courses: int, axis: str, line_coord: float, openings=None, pattern=None):
    """Disjoint bricks + separate mortar joints; no core; openings clip both."""
    openings = openings or []
    parts = []
    lb, lm = layers["brick"], layers["mortar"]
    jt = gz.BW - 4.0
    def put(layer, tag, mat, u0, u1, zb, zt, thick, tex):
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
            pos, bidx = a, 0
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
                put(lb, "brick", mat, pos, pos + blen, zb, zb + gz.BH, gz.BW, gz.tex_for(tex_key))
                pos += blen
                bidx += 1
                if pos < be - 1e-6:
                    jw = min(gz.JOINT, be - pos)
                    put(lm, "joint", "Mortar_Plain", pos, pos + jw, zb, zb + gz.BH, jt,
                        gz.tex_for("mortar"))
                    pos += jw
        if ci < courses - 1:
            bz0, bz1 = zb + gz.BH, zb + gz.BH + gz.JOINT
            blocks = [(op[0], op[1]) for op in openings if op[2] < bz1 and op[3] > bz0]
            for a, be in gz.subtract_intervals(start, end, blocks):
                if be - a > 1.0:
                    put(lm, "joint", "Mortar_Plain", a, be, bz0, bz1, jt, gz.tex_for("mortar"))
    return parts


def brick_pattern(ci: int, idx: int):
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


# ---------------------------------------------------------------------------
# Landscape
# ---------------------------------------------------------------------------
def add_tree(b: Builder, x, y, h, d):
    parts = [b.cyl("Site_Trees", "trunk", "Tex", x, y, 0.0, d * 0.12, h * 0.30,
                   segments=10, tex=T("bark", 350, 450))]
    for i in range(4):
        z0 = h * (0.15 + i * 0.18)
        th = h * 0.33
        td = d * (1.0 - i * 0.19)
        parts.append(b.cone("Site_Trees", "tier", "Tex", x, y, z0, td, th,
                            segments=12, tex=T("spruce", 450, 450)))
        parts.append(b.cone("Site_Trees", "snowcap", "Tex", x, y + 18, z0 + th * 0.55,
                            td * 0.78, th * 0.45, segments=12, tex=T("snow_foliage", 450, 450)))
    return parts


def add_site(b: Builder):
    parts = [b.box("Site_Snow", "ground", "Tex", -15000.0, -15000.0, -120.0, 31000.0, 29000.0, 120.0,
                   tex=T("snow", 1400.0, 1400.0))]
    for x, y, d, sx, sy, sz in ((-4400, -500, 1100, 5.8, 2.8, 0.36), (4400, 900, 1100, 5.5, 2.6, 0.38),
                                (-2100, -3150, 1000, 3.8, 1.6, 0.32), (2300, -3150, 1000, 4.2, 1.6, 0.34),
                                (0, 3450, 1000, 6.0, 2.0, 0.35), (-4800, 3500, 1000, 3.6, 2.0, 0.38),
                                (4700, 3600, 1000, 3.6, 2.0, 0.38)):
        parts.append(b.sphere("Site_Snow", "drift", "Tex", x, y, 15.0, d, segments=16,
                              tex=T("snow", 900, 900), scale=(sx, sy, sz)))
    path = [(0, -4300, 0), (-150, -5050, -5), (230, -5800, 5), (640, -6500, 9),
            (720, -7250, 2), (380, -7950, -7), (-140, -8650, -2), (-430, -9350, -8),
            (-480, -10050, 3), (-160, -10750, 6)]
    for x, y, ang in path:
        parts.append(b.rbox("Site_Path", "flagstone", "Tex", x, y, 22.0, 900.0, 560.0, 44.0,
                            rotation=(0, 0, ang), tex=T("path_stone", 600, 600)))
    rocks = [(-2300, -4200, 650, 1.15, 0.75, 0.65), (2400, -5450, 560, 1.0, 0.8, 0.55),
             (-3500, -4700, 480, 0.9, 1.2, 0.5), (3500, -2800, 740, 1.3, 0.9, 0.6),
             (1700, 3500, 660, 1.2, 0.8, 0.65), (-2600, 3800, 600, 1.0, 1.1, 0.55)]
    for x, y, d, sx, sy, sz in rocks:
        parts.append(b.sphere("Site_Rocks", "rock", "Tex", x, y, 110.0, d, segments=12,
                              tex=T("pond_stone", 500, 500), scale=(sx, sy, sz)))
    trees = [(-6800, -2700, 6900, 2700), (-7500, 400, 8100, 3100), (-6100, 3900, 6000, 2300),
             (-8400, 4900, 7100, 2800), (-3400, 6700, 5600, 2100), (7300, -3600, 7600, 2800),
             (8300, -300, 8400, 3100), (7800, 3300, 6400, 2400), (8900, 5000, 7300, 2800),
             (3900, 7300, 5600, 2200), (-900, 8200, 7800, 3000), (2300, 7700, 6500, 2500),
             (6000, 7500, 7400, 2900), (-10100, -6200, 6000, 2400), (-8500, -8500, 5200, 2100),
             (8400, -7400, 6000, 2500), (10500, -6100, 5300, 2200)]
    for x, y, h, d in trees:
        parts.extend(add_tree(b, x, y, h, d))
    for x, y in ((-1250, -4600), (1250, -5200), (-1050, -7000), (1300, -7600)):
        parts.append(b.cyl("Site_Lanterns", "post", "Pavilion_Metal", x, y, 0.0, 55.0, 880.0, segments=10))
        parts.append(b.box("Site_Lanterns", "lamp", "Warm_Light", x - 75.0, y - 75.0, 880.0, 150.0, 150.0, 190.0))
        parts.append(b.box("Site_Lanterns", "cap", "Pavilion_Metal", x - 110.0, y - 110.0, 1070.0, 220.0, 220.0, 45.0))
        parts.append(b.box("Site_Lanterns", "base", "Cap_Stone_Plain", x - 95.0, y - 95.0, 0.0, 190.0, 190.0, 60.0))
    return parts


# ---------------------------------------------------------------------------
# Pavilion shell, glazing, furniture
# ---------------------------------------------------------------------------
def add_pavilion(b: Builder):
    parts = []
    # monolithic stone foundation slab
    parts.append(b.box("Pavilion_Plinth", "monolith", "Tex", -HX, -HY, 0.0, 2 * HX, 2 * HY, PLINTH_H,
                       tex=T("stone_wall", 800, 600)))
    post = 240.0
    pcx, pcy = HX - post / 2.0 - 60.0, HY - post / 2.0 - 60.0
    posts = [(sx * pcx, sy * pcy) for sx in (-1, 1) for sy in (-1, 1)]
    # wood floor with notches around posts
    fx0, fx1, fy0, fy1 = -HX + 180.0, HX - 180.0, -HY + 180.0, HY - 180.0
    nb = 24
    bw = (fy1 - fy0) / nb
    for i in range(nb):
        ya = fy0 + i * bw
        blocked = []
        for px, py in posts:
            if not (ya + bw - 5.0 <= py - post / 2.0 - 1.0 or ya >= py + post / 2.0 + 1.0):
                blocked.append((px - post / 2.0 - 1.0, px + post / 2.0 + 1.0))
        for xa, xb in gz.subtract_intervals(fx0, fx1, blocked):
            if xb - xa > 5.0:
                parts.append(b.box("Pavilion_Floor", "floorboard", "Tex", xa, ya, PLINTH_H,
                                   xb - xa, bw - 5.0, FLOOR_T, tex=T("cabinet_wood", 700, 700)))
    # stone entrance steps (3 non-overlapping risers)
    for z0, z1, ya, yb, hw in ((0.0, 183.3, -HY - 900, -HY - 600, 2100.0),
                               (0.0, 366.7, -HY - 600, -HY - 300, 1950.0),
                               (0.0, 550.0, -HY - 300, -HY, 1800.0)):
        parts.append(b.box("Pavilion_Steps", "step", "Tex", -hw, ya, z0, 2 * hw, yb - ya, z1 - z0,
                           tex=T("path_stone", 600, 600)))
    # posts
    for px, py in posts:
        parts.append(b.box("Pavilion_Frame", "post", "Tex", px - post / 2.0, py - post / 2.0,
                           PLINTH_H, post, post, TOP_Z - PLINTH_H, tex=T("wood_dark", 500, 500)))
    # ring beams
    for y in (-HY + 120.0, HY - 120.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", -HX + 50.0, y - 110.0, TOP_Z - 240.0,
                           2 * HX - 100.0, 220.0, 240.0, tex=T("wood_dark", 600, 500)))
    for x in (-HX + 120.0, HX - 120.0):
        parts.append(b.box("Pavilion_Frame", "topbeam", "Tex", x - 110.0, -HY + 50.0, TOP_Z - 240.0,
                           220.0, 2 * HY - 100.0, 240.0, tex=T("wood_dark", 600, 500)))
    # wall plates (roof support)
    for y in (-HY + 120.0, HY - 120.0):
        parts.append(b.box("Pavilion_Frame", "wallplate", "Tex", -HX + 50.0, y - 110.0, TOP_Z,
                           2 * HX - 100.0, 220.0, PLATE_H, tex=T("wood_dark", 600, 450)))
    for x in (-HX + 120.0, HX - 120.0):
        parts.append(b.box("Pavilion_Frame", "wallplate", "Tex", x - 110.0, -HY + 50.0, TOP_Z,
                           220.0, 2 * HY - 100.0, PLATE_H, tex=T("wood_dark", 600, 450)))
    # horizontal wood cladding: back wall and east wall rear part
    ph, gap = 172.0, 8.0
    n_planks = int((WALL_H - 250.0) // (ph + gap))
    zs = FZ + 85.0
    for i in range(n_planks):
        z = zs + i * (ph + gap)
        parts.append(b.box("Pavilion_WoodWall", "plank", "Tex", -HX + 170.0, HY - 100.0, z,
                           2 * (HX - 170.0), 30.0, ph, tex=T("wood_frame", 700, 450)))
    ey0, ey1 = -250.0, HY - 190.0
    for i in range(n_planks):
        z = zs + i * (ph + gap)
        parts.append(b.box("Pavilion_WoodWall", "plank", "Tex", HX - 100.0, ey0, z,
                           30.0, ey1 - ey0, ph, tex=T("wood_frame", 700, 450)))
    parts.append(b.box("Pavilion_WoodWall", "baseboard", "Tex", HX - 118.0, ey0, FZ, 42.0,
                       ey1 - ey0, 95.0, tex=T("wood_dark", 500, 500)))
    parts.append(b.box("Pavilion_WoodWall", "baseboard", "Tex", -HX + 160.0, HY - 118.0, FZ,
                       2 * (HX - 160.0), 42.0, 95.0, tex=T("wood_dark", 500, 500)))

    def glass_bay(axis, plane, a0, a1, z0, z1, bays, layer="Pavilion_Glass"):
        fw = 76.0
        if axis == "x":
            for zz in (z0, z1 - 90.0):
                parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal", a0, plane - fw / 2, zz,
                                   a1 - a0, fw, 90.0))
            step = (a1 - a0) / bays
            for i in range(bays + 1):
                x = a0 + i * step
                parts.append(b.box("Pavilion_GlassFrame", "mullion", "Pavilion_Metal", x - fw / 2,
                                   plane - fw / 2, z0, fw, fw, z1 - z0))
            for i in range(bays):
                xa, xb = a0 + i * step + fw / 2, a0 + (i + 1) * step - fw / 2
                parts.append(b.box(layer, "pane", "Pavilion_Glass", xa, plane - 7.0, z0 + 90.0,
                                   xb - xa, 14.0, z1 - z0 - 180.0))
        else:
            for zz in (z0, z1 - 90.0):
                parts.append(b.box("Pavilion_GlassFrame", "rail", "Pavilion_Metal", plane - fw / 2, a0, zz,
                                   fw, a1 - a0, 90.0))
            step = (a1 - a0) / bays
            for i in range(bays + 1):
                y = a0 + i * step
                parts.append(b.box("Pavilion_GlassFrame", "mullion", "Pavilion_Metal", plane - fw / 2,
                                   y - fw / 2, z0, fw, fw, z1 - z0))
            for i in range(bays):
                ya, yb = a0 + i * step + fw / 2, a0 + (i + 1) * step - fw / 2
                parts.append(b.box(layer, "pane", "Pavilion_Glass", plane - 7.0, ya, z0 + 90.0,
                                   14.0, yb - ya, z1 - z0 - 180.0))

    gz0, gz1 = FZ + 15.0, TOP_Z - 200.0
    glass_bay("x", -HY + 100.0, -HX + 180.0, HX - 180.0, gz0, gz1, 5)
    glass_bay("y", -HX + 100.0, -HY + 195.0, HY - 195.0, gz0, gz1, 4)
    glass_bay("y", HX - 100.0, -HY + 195.0, ey0, gz0, gz1, 2)
    for xh in (-320.0, 820.0):
        parts.append(b.box("Pavilion_GlassFrame", "handle", "Stainless_Steel", xh - 12, -HY + 58.0,
                           FZ + 850.0, 24.0, 38.0, 400.0))
    # interior ceiling panels and beams
    cy0, cy1, cx0, cx1 = -HY + 200.0, HY - 200.0, -HX + 200.0, HX - 200.0
    np_ = 6
    pw_ = (cx1 - cx0) / np_
    for i in range(np_):
        parts.append(b.box("Pavilion_Ceiling", "ceiling", "Tex", cx0 + i * pw_ + 4.0, cy0, TOP_Z - 32.0,
                           pw_ - 8.0, cy1 - cy0, 32.0, tex=T("wood_soffit", 800, 500)))
    for xb in (-2600, -1300, 0, 1300, 2600):
        parts.append(b.box("Pavilion_Ceiling", "ceilbeam", "Tex", xb - 85.0, cy0, TOP_Z - 250.0,
                           170.0, cy1 - cy0, 220.0, tex=T("wood_dark", 600, 450)))
    # dining table, benches, chairs
    tx0, tx1, ty0, ty1 = -2700.0, -650.0, -1450.0, -500.0
    ttop = FZ + 760.0
    parts.append(b.box("Pavilion_Furniture", "tabletop", "Tex", tx0, ty0, ttop,
                       tx1 - tx0, ty1 - ty0, 65.0, tex=T("wood_frame", 600, 600)))
    for lx in (tx0 + 110, tx1 - 110):
        for ly in (ty0 + 110, ty1 - 110):
            parts.append(b.box("Pavilion_Furniture", "tableleg", "Tex", lx - 40, ly - 40, FZ,
                               80.0, 80.0, ttop - FZ, tex=T("wood_dark", 400, 400)))
    for by in (-1620.0, -330.0):
        parts.append(b.box("Pavilion_Furniture", "benchseat", "Tex", -2550, by, FZ + 430.0,
                           1800.0, 320.0, 62.0, tex=T("wood_frame", 600, 600)))
        for lx in (-2450, -850):
            parts.append(b.box("Pavilion_Furniture", "benchleg", "Tex", lx - 42, by + 125, FZ,
                               84.0, 84.0, 430.0, tex=T("wood_dark", 400, 400)))
    # pendant lights
    for lx, ly in ((-2150, -950), (-1300, -950), (-450, -950), (200, 1000), (1250, 1000), (2250, 1000)):
        parts.append(b.cyl("Pavilion_Lighting", "cord", "Pavilion_Metal", lx, ly, TOP_Z - 330.0, 22.0, 330.0, segments=8))
        parts.append(b.cyl("Pavilion_Lighting", "shade", "Pavilion_Metal", lx, ly, TOP_Z - 560.0, 310.0, 250.0, segments=16))
        parts.append(b.sphere("Pavilion_Lighting", "bulb", "Warm_Light", lx, ly, TOP_Z - 520.0, 130.0, segments=12))
    return parts


# ---------------------------------------------------------------------------
# Roof structure, trim, gutters, flashing
# ---------------------------------------------------------------------------
def add_roof_trim(b: Builder):
    parts = []
    # ridge beam, hip rafters and common rafters under the exact roof slab
    parts.append(b.beam("Roof_Rafters", "ridge", "Tex",
                        (-RIDGE_HALF, 0.0, ZR - RAFT_DROP), (RIDGE_HALF, 0.0, ZR - RAFT_DROP),
                        150.0, tex=T("wood_dark", 600, 450)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(b.beam("Roof_Rafters", "hip", "Tex",
                                (sx * ROOF_A, sy * ROOF_B, EAVE_Z - RAFT_DROP),
                                (sx * RIDGE_HALF, 0.0, ZR - RAFT_DROP), 110.0,
                                tex=T("wood_dark", 600, 450)))
    for x_i in range(-6, 7):
        x = x_i * 560.0
        for sy in (-1, 1):
            y_eave = sy * (ROOF_B - 50.0)
            y_top = sy * max(0.0, ROOF_B - (ROOF_A - abs(x)))
            parts.append(b.beam("Roof_Rafters", "rafter", "Tex",
                                (x, y_eave, roof_z_outer(y_eave) - RAFT_DROP),
                                (x, y_top, roof_z_outer(y_top) - RAFT_DROP), 70.0,
                                tex=T("wood_dark", 500, 400)))
    # fascia just under the roof slab edge
    z_top = EAVE_Z - ROOF_T / COS_P
    z0 = z_top - 250.0
    for y in (-ROOF_B - 30.0, ROOF_B - 30.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A, y, z0, 2 * ROOF_A, 60.0, 250.0,
                           tex=T("wood_dark", 700, 450)))
    for x in (-ROOF_A - 30.0, ROOF_A - 30.0):
        parts.append(b.box("Roof_Fascia", "fascia", "Tex", x, -ROOF_B, z0, 60.0, 2 * ROOF_B, 250.0,
                           tex=T("wood_dark", 700, 450)))
    # soffit lining outside walls
    so_z = EAVE_Z - RAFT_DROP - 28.0
    for ya, yb in ((-ROOF_B + 70.0, -HY - 40.0), (HY + 40.0, ROOF_B - 70.0)):
        parts.append(b.box("Roof_Soffit", "soffit", "Tex", -ROOF_A + 70.0, ya, so_z,
                           2 * (ROOF_A - 70.0), yb - ya, 25.0, tex=T("wood_soffit", 800, 500)))
    for xa, xb in ((-ROOF_A + 70.0, -HX - 40.0), (HX + 40.0, ROOF_A - 70.0)):
        parts.append(b.box("Roof_Soffit", "soffit", "Tex", xa, -HY + 80.0, so_z,
                           xb - xa, 2 * (HY - 80.0), 25.0, tex=T("wood_soffit", 800, 500)))
    # gutters and four downspouts
    gz_z = EAVE_Z - 150.0
    parts.append(b.beam("Roof_Gutter", "gutter", "Pavilion_Metal", (-ROOF_A - 60, -ROOF_B - 55, gz_z),
                        (ROOF_A + 60, -ROOF_B - 55, gz_z), 110.0))
    parts.append(b.beam("Roof_Gutter", "gutter", "Pavilion_Metal", (-ROOF_A - 60, ROOF_B + 55, gz_z),
                        (ROOF_A + 60, ROOF_B + 55, gz_z), 110.0))
    parts.append(b.beam("Roof_Gutter", "gutter", "Pavilion_Metal", (-ROOF_A - 55, -ROOF_B, gz_z),
                        (-ROOF_A - 55, ROOF_B, gz_z), 110.0))
    parts.append(b.beam("Roof_Gutter", "gutter", "Pavilion_Metal", (ROOF_A + 55, -ROOF_B, gz_z),
                        (ROOF_A + 55, ROOF_B, gz_z), 110.0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * (HX + 60.0), sy * (HY + 60.0)
            parts.append(b.box("Roof_Gutter", "downspout", "Pavilion_Metal", x - 45, y - 45, 0.0, 90.0, 90.0, gz_z,
                               tex=T("metal", 400, 400)))
    # pitched metal flashing aprons around both pipes (same roof pitch)
    rot_back = (180.0 - PITCH_DEG, 0.0, 0.0)
    flash_t = 20.0
    for cx, cy, w, d, _label in ROOF_CUTTERS:
        ox, oy = 110.0, 70.0
        hx0, hx1, hy0, hy1 = cx - w / 2.0, cx + w / 2.0, cy - d / 2.0, cy + d / 2.0
        for yc in (hy1 + oy / 2.0, hy0 - oy / 2.0):
            parts.append(b.rbox("Roof_Flashing", "apron", "Pavilion_Metal", cx, yc,
                                roof_z_outer(yc) + 14.0, hx1 - hx0 + 2 * ox, oy / COS_P, flash_t, rotation=rot_back))
        for xc in (hx0 - ox / 2.0, hx1 + ox / 2.0):
            parts.append(b.rbox("Roof_Flashing", "apron", "Pavilion_Metal", xc, cy,
                                roof_z_outer(cy) + 14.0, ox, (hy1 - hy0) / COS_P, flash_t, rotation=rot_back))
    # thin snow strips near eaves only (no floating patches)
    for sy in (-1, 1):
        rot = (PITCH_DEG if sy < 0 else 180.0 - PITCH_DEG, 0.0, 0.0)
        y = sy * (ROOF_B - 95.0)
        half_x = RIDGE_HALF + ROOF_B * (1.0 - abs(y) / ROOF_B)
        parts.append(b.rbox("Roof_Snow", "eavesnow", "Tex", 0.0, y, roof_z_outer(y) + 10.0,
                            2.0 * half_x * 0.94, 90.0 / COS_P, 16.0, rotation=rot, tex=T("snow", 900, 900)))
    return parts


# ---------------------------------------------------------------------------
# Brick BBQ stove: real joint-only mortar, channels, fireboxes, chimneys
# ---------------------------------------------------------------------------
def log_y(b: Builder, layer: str, tag: str, cx: float, cy: float, cz: float,
          diameter: float, length: float, segments: int = 10, tex=None):
    p = cylinder_part(b._name(layer, tag), "Tex", cx, cy, cz - length / 2.0, diameter, length, segments)
    p["rotation"] = [90.0, 0.0, 0.0]
    if tex:
        p["tex"] = tex
    p["smooth"] = True
    return p


def add_bbq(b: Builder):
    parts = []
    layers = {"brick": "BBQ_Bricks", "mortar": "BBQ_Mortar"}
    # base walls (10 courses) with two wood niches and side vents
    base_open = [(-850.0, -50.0, FZ + 90.0, FZ + 570.0), (450.0, 1250.0, FZ + 90.0, FZ + 570.0)]
    back_open = [(-150.0, 180.0, FZ + 230.0, FZ + 470.0), (1400.0, 1730.0, FZ + 230.0, FZ + 470.0)]
    side_open = [(BY0 + 230.0, BY0 + 430.0, FZ + 190.0, FZ + 380.0),
                 (BY1 - 430.0, BY1 - 230.0, FZ + 190.0, FZ + 380.0)]
    parts.extend(brick_wall(b, layers, BX0, BX1, FZ, BASE_COURSES, "x", BY0 + 60.0, base_open, brick_pattern))
    parts.extend(brick_wall(b, layers, BX0, BX1, FZ, BASE_COURSES, "x", BY1 - 60.0, back_open, brick_pattern))
    parts.extend(brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, FZ, BASE_COURSES, "y", BX0 + 60.0, side_open, brick_pattern))
    parts.extend(brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, FZ, BASE_COURSES, "y", BX1 - 60.0, side_open, brick_pattern))
    # countertop slab on base (upper walls start above it)
    parts.append(b.box("BBQ_Counter", "countertop", "Tex", BX0 - 40.0, BY0 - 40.0, BASE_TOP,
                       BBQ_W + 80.0, BBQ_D + 80.0, COUNTER_T, tex=T("counter_stone", 600, 600)))
    # upper masonry (10 courses) with two firebox openings
    up_open = [(OPEN_L[0], OPEN_L[1], OPEN_Z0, OPEN_Z1), (OPEN_R[0], OPEN_R[1], OPEN_Z0, OPEN_Z1)]
    parts.extend(brick_wall(b, layers, BX0, BX1, UP_Z0, UP_COURSES, "x", BY0 + 60.0, up_open, brick_pattern))
    parts.extend(brick_wall(b, layers, BX0, BX1, UP_Z0, UP_COURSES, "x", BY1 - 60.0, None, brick_pattern))
    parts.extend(brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, UP_Z0, UP_COURSES, "y", BX0 + 60.0, None, brick_pattern))
    parts.extend(brick_wall(b, layers, BY0 + 120.0, BY1 - 120.0, UP_Z0, UP_COURSES, "y", BX1 - 60.0, None, brick_pattern))
    # brick chimney above left firebox: 510 outer, 270 inner cavity, 4 walls
    ch_courses = int((CH_TOP - UP_TOP) // gz.COURSE)
    parts.extend(brick_wall(b, layers, CH_CX - 255.0, CH_CX + 255.0, UP_TOP, ch_courses, "x",
                            CH_CY - 195.0, None, chimney_pattern))
    parts.extend(brick_wall(b, layers, CH_CX - 255.0, CH_CX + 255.0, UP_TOP, ch_courses, "x",
                            CH_CY + 195.0, None, chimney_pattern))
    parts.extend(brick_wall(b, layers, CH_CY - 135.0, CH_CY + 135.0, UP_TOP, ch_courses, "y",
                            CH_CX - 195.0, None, chimney_pattern))
    parts.extend(brick_wall(b, layers, CH_CY - 135.0, CH_CY + 135.0, UP_TOP, ch_courses, "y",
                            CH_CX + 195.0, None, chimney_pattern))
    # chimney stone crown and metal cap on four posts
    cz = CH_TOP + 40.0
    parts.append(b.box("BBQ_Trim", "chimney_crown", "Cap_Stone_Plain", CH_CX - 300.0, CH_CY - 300.0, CH_TOP,
                       600.0, 600.0, 80.0, tex=T("cap_stone", 500, 500)))
    cap_z = cz + 320.0
    parts.append(b.box("BBQ_Metal", "chimney_cap", "Stainless_Steel", CH_CX - 360.0, CH_CY - 360.0, cap_z,
                       720.0, 720.0, 55.0))
    for dx in (-270.0, 270.0):
        for dy in (-270.0, 270.0):
            parts.append(b.box("BBQ_Metal", "cap_post", "Pavilion_Metal", CH_CX + dx - 25, CH_CY + dy - 25,
                               cz, 50.0, 50.0, cap_z - cz))
    # stainless flue above right firebox: 320 square pipe with flanges and cap
    parts.append(b.box("BBQ_Metal", "flue2_pipe", "Stainless_Steel", FL2_CX - 160.0, FL2_CY - 160.0,
                       UP_TOP, 320.0, 320.0, FLUE2_TOP - UP_TOP, tex=T("metal", 400, 400)))
    for zfl in (UP_TOP + 250.0, UP_TOP + 650.0, roof_z_outer(FL2_CY) + 40.0):
        parts.append(b.box("BBQ_Metal", "flue2_flange", "Stainless_Steel", FL2_CX - 190.0, FL2_CY - 190.0,
                           zfl, 380.0, 380.0, 35.0))
    parts.append(b.box("BBQ_Metal", "flue2_cap", "Pavilion_Metal", FL2_CX - 240.0, FL2_CY - 240.0,
                       FLUE2_TOP + 160.0, 480.0, 480.0, 55.0))
    for dx in (-180.0, 180.0):
        for dy in (-180.0, 180.0):
            parts.append(b.box("BBQ_Metal", "flue2_post", "Pavilion_Metal", FL2_CX + dx - 20, FL2_CY + dy - 20,
                               FLUE2_TOP, 40.0, 40.0, 160.0))
    # firewood logs in both niches (horizontal cylinders along Y)
    for x0, x1 in ((-850.0, -50.0), (450.0, 1250.0)):
        w = x1 - x0
        for row in range(5):
            z = FZ + 145.0 + row * 100.0
            cols = 5 if row % 2 == 0 else 4
            for k in range(cols):
                xc = x0 + 80.0 + k * (w - 160.0) / max(1, cols - 1)
                parts.append(log_y(b, "BBQ_Logs", "firewood", xc, BY0 + 290.0, z, 95.0, 420.0,
                                   segments=10, tex=T("bark" if (row + k) % 2 else "wood_frame", 300, 300)))
    # stainless grates and frames inside both fireboxes
    for (ax0, ax1) in (OPEN_L, OPEN_R):
        lc = (ax0 + ax1) / 2.0
        rail_z = OPEN_Z0 + 120.0
        for xr in (ax0 + 60.0, ax1 - 60.0):
            parts.append(b.box("BBQ_Metal", "grill_rail", "Stainless_Steel", xr - 15, BY0 + 230.0, rail_z,
                               30.0, 520.0, 42.0))
            for yr in (BY0 + 245.0, BY0 + 735.0):
                parts.append(b.box("BBQ_Metal", "grill_leg", "Stainless_Steel", xr - 15, yr - 15,
                                   OPEN_Z0 + 30.0, 30.0, 30.0, rail_z - OPEN_Z0 - 30.0))
        for yr in (BY0 + 245.0, BY0 + 735.0):
            parts.append(b.box("BBQ_Metal", "grill_cross", "Stainless_Steel", ax0 + 50.0, yr - 15,
                               rail_z - 18.0, ax1 - ax0 - 100.0, 30.0, 42.0))
        for k in range(4):
            parts.append(log_y(b, "BBQ_Logs", "stove_log", lc - 150 + k * 100, BY0 + 520.0,
                               OPEN_Z0 + 80.0, 70.0, 360.0, segments=8, tex=T("bark", 300, 300)))
        parts.append(b.sphere("BBQ_Logs", "embers", "Ember_Glow", lc, BY0 + 520.0, OPEN_Z0 + 65.0, 180.0,
                              segments=10, scale=(1.8, 1.0, 0.35)))
    return parts


# ---------------------------------------------------------------------------
# Exact roof slabs + wedge arch voussoirs (custom prisms) and boolean cutouts
# ---------------------------------------------------------------------------
async def post_geometry(conn, b: Bench, created: list[dict]):
    b.phase = "custom_geometry"
    started = time.perf_counter()
    faces = sm.roof_face_polygons_3d(ROOF_A, ROOF_B, PITCH_DEG, EAVE_Z)
    jobs = []
    roof_entries = []
    for i, (name, pts) in enumerate(faces.items()):
        gname = f"Roof_Finish__roof_face_{name}__{i + 1:05d}"
        jobs.append({"name": gname, "points": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in pts],
                     "dir": [0, 0, -1], "thickness": ROOF_T})
        roof_entries.append((name, gname, pts))
    # true wedge arch voussoirs (two fireboxes, 7 stones each, 8 mm radial joints)
    arch_specs = []
    for label, cx in (("left", (OPEN_L[0] + OPEN_L[1]) / 2.0), ("right", (OPEN_R[0] + OPEN_R[1]) / 2.0)):
        half = (OPEN_L[1] - OPEN_L[0]) / 2.0
        for v in sm.arch_voussoirs(half, 110.0, 120.0, 80.0, count=7, joint_mm=8.0, segments=4):
            gname = f"BBQ_Arch__voussoir_{label}_{v['index'] + 1:02d}__{len(arch_specs) + 1:05d}"
            pts = [(cx + x, BY0 - 82.0, ARCH_SPRING + z) for x, z in v["polygon_xz"]]
            jobs.append({"name": gname, "points": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in pts],
                         "dir": [0, 1, 0], "thickness": 80.0})
            arch_specs.append((gname, v["index"]))
    data = json.dumps(jobs)
    code = ("require 'json'\n" "jobs = JSON.parse(<<'JOBS'\n" + data + "\nJOBS\n)\n"
            "m = Sketchup.active_model\nout = []\n"
            "jobs.each do |job|\n"
            "  g = m.entities.add_group\n  g.name = job['name']\n"
            "  pts = job['points'].map { |p| Geom::Point3d.new(p[0].to_f / 25.4, p[1].to_f / 25.4, p[2].to_f / 25.4) }\n"
            "  f = g.entities.add_face(pts)\n"
            "  if f.nil?\n    out << {id: nil, name: job['name'], error: 'add_face failed'}\n    next\n  end\n"
            "  d = job['dir']; vec = Geom::Vector3d.new(d[0], d[1], d[2])\n"
            "  sign = f.normal.dot(vec) >= 0 ? 1 : -1\n"
            "  f.pushpull(sign * job['thickness'].to_f / 25.4)\n"
            "  out << {id: g.entityID, name: g.name}\nend\nout.to_json\n")
    raw, _ = await b.call(conn, "eval_ruby", {"code": code})
    created_raw = json.loads(raw) if isinstance(raw, str) else raw
    by_name = {row["name"]: row for row in created_raw if isinstance(row, dict) and row.get("id")}
    stats = {"roof_faces": 0, "arch_voussoirs": 0, "cutters": 0, "cuts": 0,
             "seconds": 0.0, "details": []}
    roof_ids = {}
    for name, gname, pts in roof_entries:
        row = by_name.get(gname)
        if not row:
            raise RuntimeError(f"roof face creation failed: {gname}: {created_raw}")
        tex = T("shingle", 800, 800)
        created.append({"id": row["id"], "name": gname, "mat": tex["material"], "tex": tex, "smooth": False})
        roof_ids[gname] = {"id": row["id"], "pts": pts}
        stats["roof_faces"] += 1
    for gname, idx in arch_specs:
        row = by_name.get(gname)
        if not row:
            raise RuntimeError(f"arch voussoir creation failed: {gname}")
        key = "brick_buff" if idx % 2 == 0 else "brick_dark"
        tex = T(key, 260, 130)
        created.append({"id": row["id"], "name": gname, "mat": tex["material"], "tex": tex, "smooth": False})
        stats["arch_voussoirs"] += 1
    # boolean difference cutters for the two roof penetrations
    cutters = []
    for cx, cy, w, d, label in ROOF_CUTTERS:
        res, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [cx - w / 2.0, cy - d / 2.0, 2200.0],
            "dimensions": [w, d, 4600.0], "name": f"FINAL_CUT_{label.upper()}"})
        cutters.append({"id": res["id"], "label": label,
                        "x0": cx - w / 2.0, "x1": cx + w / 2.0, "y0": cy - d / 2.0, "y1": cy + d / 2.0})
    stats["cutters"] = len(cutters)
    for gname, info in roof_ids.items():
        xs = [p[0] for p in info["pts"]]
        ys = [p[1] for p in info["pts"]]
        xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
        entry = next(c for c in created if c["name"] == gname)
        for cutter in cutters:
            if xmax <= cutter["x0"] or xmin >= cutter["x1"] or ymax <= cutter["y0"] or ymin >= cutter["y1"]:
                continue
            r, _ = await b.call(conn, "boolean_operation", {
                "target_id": str(entry["id"]), "tool_id": str(cutter["id"]),
                "operation": "difference", "delete_originals": False})
            new_id = r.get("id") if isinstance(r, dict) else None
            if new_id is None:
                raise RuntimeError(f"roof cut failed for {gname} ({cutter['label']}): {r!r}")
            await b.call(conn, "delete_component", {"id": str(entry["id"])})
            await b.call(conn, "rename_entity", {"id": str(new_id), "name": gname})
            entry["id"] = new_id
            info["id"] = new_id
            stats["cuts"] += 1
            stats["details"].append({"group": gname, "cutter": cutter["label"], "id": new_id})
    for cutter in cutters:
        try:
            await b.call(conn, "delete_component", {"id": str(cutter["id"])})
        except Exception:  # noqa: BLE001
            pass
    stats["seconds"] = round(time.perf_counter() - started, 3)
    return stats


# ---------------------------------------------------------------------------
# Phases / CLI
# ---------------------------------------------------------------------------
def generate_phases():
    b = Builder()
    return [("site", add_site(b)), ("pavilion", add_pavilion(b)),
            ("roof_trim", add_roof_trim(b)), ("bbq", add_bbq(b))]


def post_geometry_dry_run() -> dict:
    """Offline check of the custom post_geometry inputs and texture lookups (R10b).

    Runs the pure geometry builders and every T(...) lookup post_geometry
    uses, without SketchUp: a NameError, a missing texture key or an empty
    roof face list fails in --dry-run instead of during a live run.
    """
    errors = []
    roof_faces = 0
    voussoirs = 0
    try:
        faces = sm.roof_face_polygons_3d(ROOF_A, ROOF_B, PITCH_DEG, EAVE_Z)
        roof_faces = len(faces)
        if roof_faces == 0:
            errors.append("roof_face_polygons_3d returned no faces")
        for name, pts in faces.items():
            if len(pts) < 3:
                errors.append(f"roof face {name} has fewer than 3 points")
        for label, _cx in (("left", (OPEN_L[0] + OPEN_L[1]) / 2.0),
                           ("right", (OPEN_R[0] + OPEN_R[1]) / 2.0)):
            half = (OPEN_L[1] - OPEN_L[0]) / 2.0
            vs = sm.arch_voussoirs(half, 110.0, 120.0, 80.0, count=7, joint_mm=8.0, segments=4)
            voussoirs += len(vs)
        T("shingle", 800, 800)
        T("brick_buff", 260, 130)
        T("brick_dark", 260, 130)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{type(exc).__name__}: {exc}")
    return {"ok": not errors, "roof_faces": roof_faces, "arch_voussoirs": voussoirs,
            "jobs": roof_faces + voussoirs, "errors": errors}


def dry_run() -> int:
    plan = plan_dry_run(generate_phases(), MATERIALS)
    plan["layers"] = LAYERS
    plan["post_geometry"] = post_geometry_dry_run()
    plan["ok"] = bool(plan.get("ok")) and plan["post_geometry"]["ok"]
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0 if plan.get("ok") else 1


CUSTOM_VIEWS = {
    "winter-pavilion-reference-view.png": {"eye": (-5800.0, -10800.0, 1800.0), "target": (200.0, 100.0, 1750.0), "fov": 36.0},
    "winter-pavilion-hero.png": {"eye": (14500.0, -21500.0, 9500.0), "target": (0.0, 0.0, 2300.0), "fov": 32.0},
    "winter-pavilion-bbq.png": {"eye": (300.0, -8400.0, 2500.0), "target": (200.0, 1000.0, 1450.0), "fov": 40.0},
    "winter-pavilion-roof.png": {"eye": (6200.0, -8200.0, 8200.0), "target": (0.0, 700.0, 4000.0), "fov": 36.0},
}


async def render_custom(conn, b: Bench, path: Path, eye, target, fov):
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
    return await b.call(conn, "eval_ruby", {"code": code})


async def main_async(args, launch_time: datetime):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = await get_connection()
    b_views = Bench()
    try:
        res = await build_scene_level(
            conn, "max", generate_phases(), MATERIALS, out_dir, prefix="winter-pavilion",
            smoke=args.smoke, layers=LAYERS, transparent_back_material=True,
            rendering_options={"MaterialTransparency": True, "ModelTransparency": False},
            camera_vec=(0.9, -1.5, 0.55), camera_distance_factor=2.1, camera_fov=32.0,
            width=1800, height=1200, post_geometry=post_geometry)
        extra = {}
        for name, view in CUSTOM_VIEWS.items():
            path = out_dir / name
            out, dt = await render_custom(conn, b_views, path, view["eye"], view["target"], view["fov"])
            extra[name] = {"result": out, "seconds": round(dt, 3),
                           "bytes": path.stat().st_size if path.exists() else None}
        res["extra_views"] = extra
        res["extra_view_calls"] = [{"phase": ph, "tool": tool, "seconds": round(dt, 3), "ok": ok, "error": err}
                                   for ph, tool, dt, ok, err in b_views.calls]
    finally:
        await close_connection()
    task_start = None
    if args.task_start_file and Path(args.task_start_file).exists():
        task_start = datetime.fromisoformat(Path(args.task_start_file).read_text(encoding="utf-8-sig").strip())
    payload = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "script_launched_at": launch_time.isoformat(),
               "task_started_at": task_start.isoformat() if task_start else None,
               "preparation_time_seconds": round((launch_time - task_start).total_seconds(), 1) if task_start else None,
               "result": res}
    results_path = Path(args.results) if args.results else out_dir / "results.json"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "calls"}, ensure_ascii=False, indent=2))
    print(f"Results written: {results_path}")
    return 0 if not res.get("errors") else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="C:/skwork/final-pavilion")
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



