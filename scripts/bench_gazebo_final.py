#!/usr/bin/env python
"""Final gazebo benchmark: summer timber gazebo with brick BBQ stove from the photo.

Independent geometry rebuilt from the reference photo (no reuse of the old
gazebo layout):
- 5.6 x 4.2 m open timber pavilion, 200 mm posts, 200x240 ring beams, knee braces;
- hipped shingle roof: exact 4-face solid from solid_model.roof_face_polygons_3d
  (two layers: finish + deck), beveled hip rafters / ridge beam fitted to the
  roof underside, ridge and hip caps, fascia, common and side rafters;
- X-brace and V-brace railings, horizontal board walls, diamond lattice panel,
  prep shelf with hanging BBQ tools;
- buff-brick BBQ stove: separate bricks, joints only between bricks, wedge
  segmental arch (solid_model.arch_voussoirs), stone countertop and mid shelves,
  corbels, zinc hood, stainless flue with boolean roof cutout and pitched
  flashing apron, firewood in two tiers, grill;
- table, 4 slatted chairs, tableware;
- landscape: paver patio with border, lawn, flagstone path, thujas, trees,
  bushes, timber picket fence, garden lights.

Usage:
    python scripts/bench_gazebo_final.py --dry-run
    python scripts/bench_gazebo_final.py --out-dir C:/skwork/gazebo-final-r1 \
        --results C:/skwork/gazebo-final-r1/results.json --smoke \
        --task-start-file C:/skwork/gazebo_final_task_start.txt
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
from texture_library import ensure_gazebo_textures  # noqa: E402

# ---------------------------------------------------------------------------
# Dimensions (mm)
# ---------------------------------------------------------------------------
HX, HY = 2800.0, 2100.0              # post centre lines: 5600 x 4200
POST = 200.0
OVER = 650.0
ROOF_A, ROOF_B = HX + OVER, HY + OVER  # 3450, 2750
RIDGE_HALF = ROOF_A - ROOF_B         # 700
PITCH_DEG = 27.0
PITCH = math.tan(math.radians(PITCH_DEG))
COS_P = math.cos(math.radians(PITCH_DEG))
SIN_P = math.sin(math.radians(PITCH_DEG))

FZ = 45.0                            # top of paving (floor datum)
POST_H = 2150.0
BEAM_H = 240.0
BEAM_BOT = FZ + POST_H               # 2195
BEAM_TOP = BEAM_BOT + BEAM_H         # 2435
ROOF_T_FIN = 30.0
ROOF_T_DECK = 25.0
ROOF_T = ROOF_T_FIN + ROOF_T_DECK    # 55 (perpendicular)
RAFT_W, RAFT_H = 70.0, 140.0
FASCIA_T = 40.0
FASCIA_H = 240.0
EAVE_Z = BEAM_TOP + (ROOF_T + RAFT_H) / COS_P - (ROOF_B - HY) * PITCH
ZR = EAVE_Z + ROOF_B * PITCH
SIDE_IN = HX - 80.0                  # inner face of side walls / lattice plane
BACK_IN = HY - 80.0                  # inner face of back wall boards

FRONT_X = [-2800.0, -1450.0, 750.0, 2800.0]
BACK_X = [-2800.0, -1450.0, 750.0, 2800.0]
RAFTER_XS = [-3360.0, -2800.0, -2240.0, -1680.0, -1120.0, -560.0, 0.0,
             560.0, 1120.0, 1680.0, 2240.0, 2800.0, 3360.0]
SIDE_RAFTER_YS = [-2310.0, -1750.0, -1190.0, -630.0, -70.0, 490.0, 1050.0,
                  1610.0, 2170.0]

# BBQ stove complex + sink work zone along the LEFT wall (rotated 90 deg left, faces +X)
CNT_X0, CNT_X1 = -2700.0, -1950.0     # 750 deep counter against the left wall
CNT_Y0, CNT_Y1 = -1950.0, 800.0       # continuous run from the front corner toward the back
CNT_T = 90.0
BASE_COURSES = 13
CNT_BOT = FZ + (BASE_COURSES - 1) * gz.COURSE + gz.BH   # 1010 brick top
CNT_TOP = CNT_BOT + CNT_T                               # 1100 counter top
BASE_X0, BASE_X1 = -2690.0, -2050.0   # 640 deep = 5 brick headers along X
PIER_W = 250.0
PIER_YS = [-1825.0, -475.0, 605.0]    # brick pier centres along the run (Y)
NICHE_Y1 = (-1700.0, -600.0)          # firewood niches between piers
NICHE_Y2 = (-350.0, 480.0)
MID_SHELF_TOP = 485.0
# sink + work zone at the front end of the counter
SINK_X0, SINK_X1 = -2550.0, -2150.0   # 400 along the depth
SINK_Y0, SINK_Y1 = -1560.0, -1000.0   # 560 along the run
SINK_DEPTH = 180.0
SINK_WALL = 18.0
FAUCET_X, FAUCET_Y = -2630.0, -1280.0
# firebox body above the counter: opening shifted toward the back like the photo
BX0, BX1 = -2600.0, -2000.0           # 600 deep, front face at -2000 (+X side)
BY0, BY1 = -600.0, 630.0              # 1230 along the run
WALL_T = 120.0
UP_Z0 = CNT_TOP                       # 1100
UP_COURSES = 10
BRICK_TOP = UP_Z0 + (UP_COURSES - 1) * gz.COURSE + gz.BH  # 1840
OPEN_Z0 = UP_Z0 + gz.COURSE           # 1175
OPEN_HALF = 290.0                     # 580 wide firebox
OPEN_CY = 195.0                       # front-view left pier 505, right pier 145
OPEN_SPRING = OPEN_Z0 + 4 * gz.COURSE  # 1475
ARCH_RISE = 170.0
ARCH_RING = 120.0
ARCH_COUNT = 7
RING_TOP_H = ARCH_RISE + ARCH_RING    # 290 above springing (z=1765)
CORNICE_H = 65.0
HOOD_Z0 = BRICK_TOP + CORNICE_H       # 1905
PIPE_CX, PIPE_CY = -2300.0, 15.0      # flue at the body centre
PIPE_W = 360.0
CUT_W = 450.0

# Arch geometry helpers
ARCH_R = (OPEN_HALF ** 2 + ARCH_RISE ** 2) / (2.0 * ARCH_RISE)
ARCH_ZC = ARCH_RISE - ARCH_R


def w_clear(h: float) -> float:
    """Half-width of the arch opening at height h above springing."""
    if h >= ARCH_RISE:
        return 0.0
    return math.sqrt(max(0.0, ARCH_R ** 2 - (h - ARCH_ZC) ** 2))


def ring_outer(h: float) -> float:
    """Half-width of the arch ring outer envelope at height h above springing."""
    val = (ARCH_R + ARCH_RING) ** 2 - (h - ARCH_ZC) ** 2
    return math.sqrt(val) if val > 0.0 else 0.0


def roof_z(x: float, y: float) -> float:
    run = min(ROOF_B - abs(y), ROOF_A - abs(x))
    return EAVE_Z + max(0.0, run) * PITCH


ROOF_TOP_PIPE_LOW = roof_z(PIPE_CX - PIPE_W / 2.0, PIPE_CY)    # eave-side edge of the flue
ROOF_TOP_PIPE_HIGH = roof_z(PIPE_CX + PIPE_W / 2.0, PIPE_CY)   # ridge-side edge of the flue
HOOD_Z1 = round(ROOF_TOP_PIPE_LOW - ROOF_T / COS_P - 6.0, 1)   # below the roof underside (eave side)
CH_TOP = round(ROOF_TOP_PIPE_HIGH + 350.0, 1)                  # flue stub above the roof


LAYERS = [
    "Site_Lawn", "Site_Paving", "Site_Plants", "Site_Fence", "Site_Lights",
    "Gazebo_Frame", "Gazebo_Braces", "Gazebo_Railings", "Gazebo_Walls",
    "Gazebo_Lattice", "Gazebo_Shelves", "Gazebo_Furniture",
    "Roof_Rafters", "Roof_Ridge", "Roof_Deck", "Roof_Finish", "Roof_Fascia",
    "Roof_Flashing",
    "BBQ_Bricks", "BBQ_Mortar", "BBQ_Counter", "BBQ_Corbels", "BBQ_Arch",
    "BBQ_Hood", "BBQ_Chimney", "BBQ_Metal", "BBQ_Logs",
]

MATERIALS = [
    ("Pale_Stone", "#DAD4C6"),
    ("Zinc_Hood", "#7C8287"),
    ("Stainless_Steel", "#B3B9BF"),
    ("Flashing_Metal", "#6E7479"),
    ("Charcoal_Metal", "#34383B"),
    ("Firebox_Dark", "#191512"),
    ("Ceramic_Cream", "#E8E1D0"),
    ("Bottle_Green", "#2E4B36"),
    ("Warm_Lamp", "#F2E3BF"),
    ("Mortar_Plain", "#B7B0A2"),
]

Builder = gz.Builder


def T(key: str, w: float | None = None, h: float | None = None) -> dict:
    return gz.tex_for(key, w, h)


# ---------------------------------------------------------------------------
# Patterns and masonry
# ---------------------------------------------------------------------------
def bbq_pattern(ci: int, idx: int):
    if ci % 6 == 2 and idx % 5 == 2:
        return ("brick_red", "Brick_Red")
    return ("brick_buff", "Brick_Buff")


def brick_wall(b: Builder, start: float, end: float, z0: float, courses: int,
               axis: str, line_coord: float, blocks_per_course=None,
               pattern=None):
    """Disjoint bricks + separate mortar joints; no core; openings clip both."""
    parts = []
    lb, lm = "BBQ_Bricks", "BBQ_Mortar"
    jt = gz.BW - 4.0

    def put(layer, tag, mat, u0, u1, zb, zt, thick, tex):
        if axis == "x":
            parts.append(b.box(layer, tag, mat, u0, line_coord - thick / 2.0, zb,
                               u1 - u0, thick, zt - zb, tex=tex))
        else:
            parts.append(b.box(layer, tag, mat, line_coord - thick / 2.0, u0, zb,
                               thick, u1 - u0, zt - zb, tex=tex))

    blocks_per_course = blocks_per_course or [[] for _ in range(courses)]
    for ci in range(courses):
        zb = z0 + ci * gz.COURSE
        spans = gz.subtract_intervals(start, end, blocks_per_course[ci])
        for a, be in spans:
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
                tex_key, mat = pattern(ci, bidx) if pattern else ("brick_buff", "Brick_Buff")
                put(lb, "brick", mat, pos, pos + blen, zb, zb + gz.BH, gz.BW,
                    T(tex_key, 260.0, 130.0))
                pos += blen
                bidx += 1
                if pos < be - 1e-6:
                    jw = min(gz.JOINT, be - pos)
                    put(lm, "joint", "Mortar_Plain", pos, pos + jw, zb, zb + gz.BH,
                        jt, T("mortar", 200.0, 130.0))
                    pos += jw
        if ci < courses - 1:
            bz0, bz1 = zb + gz.BH, zb + gz.COURSE
            # bed joints only between this course bricks and the next ones;
            # lower-course block width already covers the arch ring envelope
            bed = list(blocks_per_course[ci])
            for a, be in gz.subtract_intervals(start, end, bed):
                if be - a > 1.0:
                    put(lm, "joint", "Mortar_Plain", a, be, bz0, bz1, jt,
                        T("mortar", 300.0, 60.0))
    return parts


def log_y(b: Builder, layer: str, tag: str, cx: float, cy: float, cz: float,
          diameter: float, length: float, segments: int = 10, tex=None):
    p = cylinder_part(b._name(layer, tag), "Tex", cx, cy, cz - length / 2.0,
                      diameter, length, segments)
    p["rotation"] = [90.0, 0.0, 0.0]
    if tex:
        p["tex"] = tex
    p["smooth"] = True
    return p


def log_x(b: Builder, layer: str, tag: str, cx: float, cy: float, cz: float,
          diameter: float, length: float, segments: int = 10, tex=None):
    p = cylinder_part(b._name(layer, tag), "Tex", cx - length / 2.0, cy, cz,
                      diameter, length, segments)
    p["rotation"] = [0.0, 90.0, 0.0]
    if tex:
        p["tex"] = tex
    p["smooth"] = True
    return p


# ---------------------------------------------------------------------------
# Site: lawn, patio, path, plants, fence, lights
# ---------------------------------------------------------------------------
def add_site(b: Builder):
    parts = []
    parts.append(b.box("Site_Lawn", "lawn", "Tex", -9500.0, -9000.0, -60.0,
                       19000.0, 17000.0, 60.0, tex=T("grass", 1400.0, 1400.0)))
    parts.append(b.box("Site_Paving", "paving", "Tex", -3650.0, -3150.0, 0.0,
                       7300.0, 6000.0, FZ, tex=T("path_stone", 800.0, 800.0)))
    parts.append(b.box("Site_Paving", "border", "Tex", -3900.0, -3400.0, 0.0,
                       7800.0, 250.0, FZ, tex=T("cap_stone", 600.0, 600.0)))
    parts.append(b.box("Site_Paving", "border", "Tex", -3900.0, 2850.0, 0.0,
                       7800.0, 250.0, FZ, tex=T("cap_stone", 600.0, 600.0)))
    parts.append(b.box("Site_Paving", "border", "Tex", -3900.0, -3150.0, 0.0,
                       250.0, 6000.0, FZ, tex=T("cap_stone", 600.0, 600.0)))
    parts.append(b.box("Site_Paving", "border", "Tex", 3650.0, -3150.0, 0.0,
                       250.0, 6000.0, FZ, tex=T("cap_stone", 600.0, 600.0)))
    for (x, y, ang) in ((140.0, -4350.0, 4.0), (-90.0, -5200.0, -5.0),
                        (130.0, -6050.0, 5.0), (-70.0, -6900.0, -4.0)):
        parts.append(b.rbox("Site_Paving", "flagstone", "Tex", x, y, 16.0,
                            950.0, 620.0, 32.0, rotation=(0.0, 0.0, ang),
                            tex=T("path_stone", 700.0, 500.0)))
    return parts


def add_plants(b: Builder):
    parts = []

    def thuja(x, y, h, d):
        parts.append(b.cyl("Site_Plants", "trunk", "Tex", x, y, 0.0, d * 0.13,
                           h * 0.30, segments=8, tex=T("wood_dark", 200.0, 400.0)))
        for (fz, fd, fsz, sc) in ((0.26, 1.02, 1.25, 0.85), (0.48, 0.92, 1.35, 0.9),
                                  (0.68, 0.70, 1.35, 0.85), (0.85, 0.42, 1.4, 0.8)):
            parts.append(b.sphere("Site_Plants", "thuja", "Tex", x, y, h * fz,
                                  d * fd, segments=12, tex=T("foliage", 500.0, 500.0),
                                  scale=(sc, sc, fsz)))

    def broad_tree(x, y, h, d):
        parts.append(b.cyl("Site_Plants", "trunk", "Tex", x, y, 0.0, d * 0.10,
                           h * 0.55, segments=8, tex=T("wood_dark", 250.0, 500.0)))
        for (fz, fd, sc) in ((0.62, d * 0.9, 0.95), (0.82, d * 0.72, 0.85),
                             (0.98, d * 0.5, 0.85), (0.5, d * 0.55, 0.8)):
            parts.append(b.sphere("Site_Plants", "crown", "Tex", x, y, h * fz,
                                  fd, segments=12, tex=T("foliage", 600.0, 600.0),
                                  scale=(sc, sc, 0.75)))

    def bush(x, y, d):
        parts.append(b.sphere("Site_Plants", "bush", "Tex", x, y, d * 0.34, d,
                              segments=12, tex=T("foliage", 400.0, 400.0),
                              scale=(1.15, 1.15, 0.72)))

    for i, x in enumerate((-7200.0, -5400.0, -3600.0, -1800.0, 0.0, 1800.0,
                           3600.0, 5400.0, 7200.0)):
        thuja(x, 4850.0 + (i % 2) * 220.0, 3200.0 + (i * 137 % 900),
              1250.0 + (i * 97 % 250))
    for (x, y, h, d) in ((-5250.0, -1400.0, 3700.0, 1450.0), (-6100.0, 700.0, 4300.0, 1550.0),
                         (-4700.0, 2600.0, 3500.0, 1350.0), (3500.0, 3300.0, 3900.0, 1450.0),
                         (5100.0, 3500.0, 4300.0, 1500.0), (6800.0, 3000.0, 3600.0, 1400.0),
                         (6200.0, 1400.0, 3800.0, 1400.0)):
        thuja(x, y, h, d)
    for (x, y, h, d) in ((-8800.0, 4300.0, 6500.0, 3800.0), (-6600.0, 6200.0, 7000.0, 4200.0),
                         (-3000.0, 6800.0, 6400.0, 3900.0), (3200.0, 6900.0, 6800.0, 4100.0),
                         (6800.0, 6000.0, 7200.0, 4300.0), (8800.0, 4200.0, 6200.0, 3700.0)):
        broad_tree(x, y, h, d)
    for (x, y, d) in ((-4700.0, -3700.0, 760.0), (-2900.0, -3900.0, 620.0),
                      (3100.0, -3850.0, 700.0), (4850.0, -3400.0, 820.0),
                      (-4800.0, 1800.0, 700.0), (4800.0, 2500.0, 780.0),
                      (-4700.0, 3200.0, 650.0), (4600.0, -200.0, 620.0),
                      (-3000.0, 3600.0, 800.0), (0.0, 3650.0, 700.0),
                      (3000.0, 3600.0, 800.0)):
        bush(x, y, d)
    return parts


def add_fence(b: Builder):
    parts = []
    fy = 4400.0
    posts_x = [-8200.0 + k * 2050.0 for k in range(9)]
    for px in posts_x:
        parts.append(b.box("Site_Fence", "post", "Tex", px - 60.0, fy - 60.0, 0.0,
                           120.0, 120.0, 1850.0, tex=T("wood_dark", 300.0, 600.0)))
        parts.append(b.box("Site_Fence", "postcap", "Tex", px - 75.0, fy - 75.0,
                           1850.0, 150.0, 150.0, 45.0, tex=T("wood_dark", 200.0, 100.0)))
    for z0 in (260.0, 1280.0):
        for k in range(len(posts_x) - 1):
            xa = posts_x[k] + 60.0
            xb = posts_x[k + 1] - 60.0
            parts.append(b.box("Site_Fence", "rail", "Tex", xa, fy - 25.0, z0,
                               xb - xa, 50.0, 120.0, tex=T("wood_dark", 700.0, 200.0)))
    px = -8100.0
    while px <= 8100.0:
        if all(abs(px - p) > 95.0 for p in posts_x):
            parts.append(b.box("Site_Fence", "picket", "Tex", px - 50.0, fy - 47.0,
                               160.0, 100.0, 22.0, 1520.0, tex=T("wood_soffit", 220.0, 600.0)))
        px += 130.0
    return parts


def add_lights(b: Builder):
    parts = []
    for (x, y) in ((-2600.0, -3800.0), (2600.0, -3800.0), (-4050.0, -500.0),
                   (4050.0, -500.0), (-4050.0, 2400.0), (4050.0, 2400.0)):
        parts.append(b.cyl("Site_Lights", "base", "Charcoal_Metal", x, y, 0.0, 140.0, 70.0, segments=14))
        parts.append(b.cyl("Site_Lights", "post", "Charcoal_Metal", x, y, 70.0, 70.0, 430.0, segments=12))
        parts.append(b.cyl("Site_Lights", "lamp", "Warm_Lamp", x, y, 500.0, 120.0, 95.0, segments=14))
        parts.append(b.cyl("Site_Lights", "cap", "Charcoal_Metal", x, y, 595.0, 170.0, 28.0, segments=14))
    return parts


# ---------------------------------------------------------------------------
# Pavilion frame, braces, railings
# ---------------------------------------------------------------------------
def add_frame(b: Builder):
    parts = []
    posts = [(x, -HY) for x in FRONT_X] + [(x, HY) for x in BACK_X] + \
            [(HX, 0.0), (-HX, 0.0)]
    for (px, py) in posts:
        parts.append(b.box("Gazebo_Frame", "post", "Tex", px - POST / 2.0, py - POST / 2.0,
                           FZ, POST, POST, BEAM_TOP - FZ, tex=T("wood_frame", 500.0, 900.0)))
    for sy in (-1.0, 1.0):
        y = sy * HY
        for i in range(len(FRONT_X) - 1):
            xa = FRONT_X[i] + POST / 2.0
            xb = FRONT_X[i + 1] - POST / 2.0
            parts.append(b.box("Gazebo_Frame", "beam", "Tex", xa, y - POST / 2.0,
                               BEAM_BOT, xb - xa, POST, BEAM_H, tex=T("wood_frame", 700.0, 400.0)))
    for sx in (-1.0, 1.0):
        x = sx * HX
        for (ya, yb) in ((-HY + POST / 2.0, -POST / 2.0), (POST / 2.0, HY - POST / 2.0)):
            parts.append(b.box("Gazebo_Frame", "beam", "Tex", x - POST / 2.0, ya,
                               BEAM_BOT, POST, yb - ya, BEAM_H, tex=T("wood_frame", 700.0, 400.0)))
    # knee braces: corners touch post face and beam underside (45 deg, square 90)
    tb = 90.0
    off = tb / math.sqrt(2.0)
    d = 280.0

    def brace_x(x_face, sign, y):
        p = b.beam("Gazebo_Braces", "brace", "Tex",
                   (x_face + sign * off, y, BEAM_BOT - off - d),
                   (x_face + sign * (off + d), y, BEAM_BOT - off), tb,
                   tex=T("wood_frame", 400.0, 300.0))
        if p:
            parts.append(p)

    def brace_y(y_face, sign, x):
        p = b.beam("Gazebo_Braces", "brace", "Tex",
                   (x, y_face + sign * off, BEAM_BOT - off - d),
                   (x, y_face + sign * (off + d), BEAM_BOT - off), tb,
                   tex=T("wood_frame", 400.0, 300.0))
        if p:
            parts.append(p)

    for sy in (-1.0, 1.0):
        y = sy * HY
        for i in range(len(FRONT_X) - 1):
            xa = FRONT_X[i] + POST / 2.0
            xb = FRONT_X[i + 1] - POST / 2.0
            brace_x(xa, 1.0, y)
            brace_x(xb, -1.0, y)
    for sx in (-1.0, 1.0):
        x = sx * HX
        for (ya, yb) in ((-HY + POST / 2.0, -POST / 2.0), (POST / 2.0, HY - POST / 2.0)):
            brace_y(ya, 1.0, x)
            brace_y(yb, -1.0, x)
    return parts


def add_railings(b: Builder):
    parts = []

    def rail_x(xa, xb, y):
        parts.append(b.box("Gazebo_Railings", "toprail", "Tex", xa, y - 40.0, 1015.0,
                           xb - xa, 80.0, 90.0, tex=T("wood_frame", 800.0, 350.0)))
        parts.append(b.box("Gazebo_Railings", "bottomrail", "Tex", xa, y - 35.0, 115.0,
                           xb - xa, 70.0, 80.0, tex=T("wood_frame", 800.0, 300.0)))

    def brace(p1, p2, th):
        p = b.beam("Gazebo_Railings", "brace", "Tex", p1, p2, th,
                   tex=T("wood_frame", 500.0, 300.0))
        if p:
            parts.append(p)

    # front-left bay: X-brace under the bar counter (like the photo)
    y = -HY
    xa, xb = -2700.0, -1550.0
    rail_x(xa, xb, y)
    brace((xa + 90.0, -2135.0, 1015.0), (xb - 90.0, -2135.0, 195.0), 62.0)
    brace((xa + 90.0, -2065.0, 195.0), (xb - 90.0, -2065.0, 1015.0), 62.0)
    # front-right bay: X-brace (two planes, no mutual overlap)
    xa, xb = 850.0, 2700.0
    rail_x(xa, xb, y)
    brace((xa + 90.0, -2135.0, 1015.0), (xb - 90.0, -2135.0, 195.0), 62.0)
    brace((xa + 90.0, -2065.0, 195.0), (xb - 90.0, -2065.0, 1015.0), 62.0)
    # side front bays: X-brace railings
    for sx in (-1.0, 1.0):
        x = sx * HX
        ya, yb = -2000.0, -100.0
        parts.append(b.box("Gazebo_Railings", "toprail", "Tex", x - 40.0, ya, 1015.0,
                           80.0, yb - ya, 90.0, tex=T("wood_frame", 800.0, 350.0)))
        parts.append(b.box("Gazebo_Railings", "bottomrail", "Tex", x - 35.0, ya, 115.0,
                           70.0, yb - ya, 80.0, tex=T("wood_frame", 800.0, 300.0)))
        brace((x + sx * 35.0, ya + 90.0, 1015.0), (x + sx * 35.0, yb - 90.0, 195.0), 62.0)
        brace((x - sx * 35.0, ya + 90.0, 195.0), (x - sx * 35.0, yb - 90.0, 1015.0), 62.0)
    return parts


# ---------------------------------------------------------------------------
# Walls, lattice, shelf and tools
# ---------------------------------------------------------------------------
def board_wall(b: Builder, layer, tag, axis, plane, a0, a1, z0, z1, tex_key,
               thickness=28.0, plank=140.0, gap=8.0):
    parts = []
    n = max(1, int((z1 - z0 + gap) // (plank + gap)))
    for i in range(n):
        z = z0 + i * (plank + gap)
        h = min(plank, z1 - z)
        if h < 30.0:
            break
        if axis == "x":
            parts.append(b.box(layer, tag, "Tex", a0, plane - thickness / 2.0, z,
                               a1 - a0, thickness, h, tex=T(tex_key, 800.0, 450.0)))
        else:
            parts.append(b.box(layer, tag, "Tex", plane - thickness / 2.0, a0, z,
                               thickness, a1 - a0, h, tex=T(tex_key, 800.0, 450.0)))
    return parts


def add_walls(b: Builder):
    parts = []
    for (xa, xb) in ((-2700.0, -1550.0), (-1350.0, 650.0), (850.0, 2700.0)):
        parts.extend(board_wall(b, "Gazebo_Walls", "plank", "x", BACK_IN, xa, xb,
                                350.0, 2150.0, "wood_dark"))
    # left side wall: full-height boards behind the work zone and stove
    parts.extend(board_wall(b, "Gazebo_Walls", "plank", "y", -SIDE_IN,
                            -2000.0, 2000.0, 350.0, 2150.0, "wood_dark"))
    # right side wall: lower boards, lattice above
    parts.extend(board_wall(b, "Gazebo_Walls", "plank", "y", SIDE_IN,
                            100.0, 2000.0, 350.0, 1082.0, "wood_dark"))
    return parts


def add_lattice(b: Builder):
    parts = []
    for sx in (1.0,):
        x = sx * SIDE_IN
        y0, y1 = 100.0, 2000.0
        parts.append(b.box("Gazebo_Lattice", "frame", "Tex", x - 29.0, y0, 1082.0,
                           58.0, y1 - y0, 68.0, tex=T("wood_frame", 800.0, 250.0)))
        parts.append(b.box("Gazebo_Lattice", "frame", "Tex", x - 29.0, y0, 2062.0,
                           58.0, y1 - y0, 68.0, tex=T("wood_frame", 800.0, 250.0)))
        z0, z1 = 1150.0, 2062.0
        step = 130.0 * math.sqrt(2.0)
        c = (z0 - y1) + step * 0.5
        while c < (z1 - y0):
            ya, yb = max(y0, z0 - c), min(y1, z1 - c)
            if yb - ya > 60.0:
                yc = (ya + yb) / 2.0
                parts.append(b.rbox("Gazebo_Lattice", "slat", "Tex", x, yc, yc + c,
                                    22.0, (yb - ya) * math.sqrt(2.0), 46.0,
                                    rotation=(45.0, 0.0, 0.0),
                                    tex=T("wood_frame", 500.0, 220.0)))
            c += step
        c = (z0 + y0) + step * 0.5
        while c < (z1 + y1):
            ya, yb = max(y0, c - z1), min(y1, c - z0)
            if yb - ya > 60.0:
                yc = (ya + yb) / 2.0
                parts.append(b.rbox("Gazebo_Lattice", "slat", "Tex", x, yc, -yc + c,
                                    22.0, (yb - ya) * math.sqrt(2.0), 46.0,
                                    rotation=(-45.0, 0.0, 0.0),
                                    tex=T("wood_frame", 500.0, 220.0)))
            c += step
    return parts


def add_shelves_tools(b: Builder):
    parts = []
    wx = -SIDE_IN + 14.0     # inner face of the left wall boards (-2706)
    # hanging BBQ tools on the left wall above the sink work zone
    # long fork with three tines
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1697.0, 1310.0,
                       14.0, 14.0, 500.0))
    for dy in (-30.0, 0.0, 30.0):
        parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1690.0 + dy,
                           1230.0, 10.0, 10.0, 90.0))
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1720.0, 1810.0,
                       12.0, 60.0, 12.0))
    # wide spatula / peel with a flat blade
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1583.0, 1330.0,
                       14.0, 14.0, 520.0))
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1636.0, 1230.0,
                       10.0, 120.0, 130.0))
    # hook / poker
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1483.0, 1380.0,
                       14.0, 14.0, 470.0))
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx, -1510.0, 1530.0,
                       12.0, 70.0, 12.0))
    parts.append(b.box("Gazebo_Shelves", "tool", "Charcoal_Metal", wx + 1.0, -1518.0, 1400.0,
                       10.0, 86.0, 15.0))
    return parts


# ---------------------------------------------------------------------------
# Furniture
# ---------------------------------------------------------------------------
def add_chair(b: Builder, cx: float, cy: float, s: float):
    parts = []
    lay = "Gazebo_Furniture"
    leg = 45.0
    xoff = 230.0 - leg / 2.0
    yoff = 230.0 - leg / 2.0
    seat_z0, seat_z1 = FZ + 405.0, FZ + 450.0
    for sx in (-1.0, 1.0):
        parts.append(b.box(lay, "chairleg", "Tex", cx + sx * xoff - leg / 2.0,
                           cy + s * yoff - leg / 2.0, FZ, leg, leg, 405.0,
                           tex=T("wood_frame", 200.0, 400.0)))
        parts.append(b.box(lay, "chairleg", "Tex", cx + sx * xoff - leg / 2.0,
                           cy - s * yoff - leg / 2.0, FZ, leg, leg, 900.0 - FZ,
                           tex=T("wood_frame", 200.0, 500.0)))
    for k in range(4):
        yo = -165.0 + k * 110.0
        parts.append(b.box(lay, "seat", "Tex", cx - 220.0, cy + yo - 50.0, seat_z0,
                           440.0, 100.0, 45.0, tex=T("wood_frame", 500.0, 200.0)))
    for k in range(5):
        xo = -150.0 + k * 75.0
        parts.append(b.box(lay, "backslat", "Tex", cx + xo - 30.0,
                           cy - s * 176.0 - 9.0, 540.0, 60.0, 18.0, 360.0,
                           tex=T("wood_frame", 200.0, 450.0)))
    parts.append(b.box(lay, "chairtop", "Tex", cx - 220.0, cy - s * 207.5 - 22.5, 900.0,
                       440.0, 45.0, 45.0, tex=T("wood_frame", 500.0, 150.0)))
    for sx in (-1.0, 1.0):
        ax = cx + sx * xoff
        y0 = cy - 185.0 if s > 0 else cy - 230.0
        parts.append(b.box(lay, "armrest", "Tex", ax - 27.5, y0, 665.0, 55.0, 415.0, 35.0,
                           tex=T("wood_frame", 450.0, 150.0)))
        parts.append(b.box(lay, "armsupport", "Tex", ax - 20.0, cy + s * 180.0 - 20.0,
                           seat_z1, 40.0, 40.0, 170.0, tex=T("wood_frame", 150.0, 300.0)))
    return parts


def add_furniture(b: Builder):
    parts = []
    lay = "Gazebo_Furniture"
    tx0, tx1, ty0, ty1 = 650.0, 2150.0, -800.0, 100.0
    top_z = FZ + 760.0
    parts.append(b.box(lay, "tabletop", "Tex", tx0, ty0, top_z - 55.0, tx1 - tx0,
                       ty1 - ty0, 55.0, tex=T("wood_frame", 800.0, 500.0)))
    for lx in (tx0 + 80.0, tx1 - 170.0):
        for ly in (ty0 + 80.0, ty1 - 170.0):
            parts.append(b.box(lay, "leg", "Tex", lx, ly, FZ, 90.0, 90.0, top_z - 55.0 - FZ,
                               tex=T("wood_dark", 300.0, 500.0)))
    parts.append(b.box(lay, "apron", "Tex", 820.0, -690.0, 660.0, 1160.0, 30.0, 90.0,
                       tex=T("wood_dark", 600.0, 250.0)))
    parts.append(b.box(lay, "apron", "Tex", 820.0, -40.0, 660.0, 1160.0, 30.0, 90.0,
                       tex=T("wood_dark", 600.0, 250.0)))
    parts.append(b.box(lay, "apron", "Tex", 760.0, -630.0, 660.0, 30.0, 560.0, 90.0,
                       tex=T("wood_dark", 300.0, 250.0)))
    parts.append(b.box(lay, "apron", "Tex", 2010.0, -630.0, 660.0, 30.0, 560.0, 90.0,
                       tex=T("wood_dark", 300.0, 250.0)))
    for s, cy in ((1.0, -1180.0), (-1.0, 470.0)):
        for cx in (1000.0, 1800.0):
            parts.extend(add_chair(b, cx, cy, s))
    # tableware
    parts.append(b.box(lay, "board", "Tex", 800.0, -470.0, top_z, 460.0, 300.0, 24.0,
                       tex=T("wood_frame", 400.0, 300.0)))
    parts.append(b.cyl(lay, "plate", "Ceramic_Cream", 1480.0, -300.0, top_z, 250.0, 18.0, segments=24))
    parts.append(b.cyl(lay, "bowl", "Ceramic_Cream", 1720.0, -450.0, top_z, 190.0, 65.0, segments=20))
    parts.append(b.cyl(lay, "bottle", "Bottle_Green", 1880.0, -230.0, top_z, 72.0, 230.0, segments=16))
    parts.append(b.cyl(lay, "bottleneck", "Bottle_Green", 1880.0, -230.0, top_z + 230.0, 28.0, 95.0, segments=12))
    return parts


# ---------------------------------------------------------------------------
# Roof trim (Builder parts): rafters, fascia, ridge cap strips, flashing
# ---------------------------------------------------------------------------
def add_roof_trim(b: Builder):
    parts = []
    offd = ROOF_T + RAFT_H / 2.0
    for x in RAFTER_XS:
        for sy in (-1.0, 1.0):
            y_eave = sy * ROOF_B
            if abs(x) <= RIDGE_HALF:
                y_end = sy * (90.0 + RAFT_H * SIN_P)
            else:
                y_end = sy * (abs(x) - RIDGE_HALF) + sy * 160.0
            if abs(y_end) >= abs(y_eave) - 40.0:
                continue
            p1 = (x, y_eave, roof_z(x, y_eave))
            p2 = (x, y_end, roof_z(x, y_end))
            mx, my, mz = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, (p1[2] + p2[2]) / 2.0)
            nx, ny, nz = 0.0, sy * SIN_P, COS_P
            ln = math.hypot(p2[1] - p1[1], p2[2] - p1[2])
            rot = (PITCH_DEG if sy < 0 else -PITCH_DEG, 0.0, 0.0)
            parts.append(b.rbox("Roof_Rafters", "rafter", "Tex",
                                mx - nx * offd, my - ny * offd, mz - nz * offd,
                                RAFT_W, ln, RAFT_H, rotation=rot,
                                tex=T("wood_dark", 600.0, 300.0)))
    for y in SIDE_RAFTER_YS:
        if abs(y - PIPE_CY) < 260.0:
            continue
        for sx in (-1.0, 1.0):
            x_eave = sx * ROOF_A
            x_end = sx * (RIDGE_HALF + abs(y) + 160.0)
            if abs(x_end) >= abs(x_eave) - 40.0:
                continue
            p1 = (x_eave, y, roof_z(x_eave, y))
            p2 = (x_end, y, roof_z(x_end, y))
            mx, my, mz = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, (p1[2] + p2[2]) / 2.0)
            nx, ny, nz = sx * SIN_P, 0.0, COS_P
            ln = math.hypot(p2[0] - p1[0], p2[2] - p1[2])
            rot = (0.0, PITCH_DEG if sx > 0 else -PITCH_DEG, 0.0)
            parts.append(b.rbox("Roof_Rafters", "rafter_side", "Tex",
                                mx - nx * offd, my - ny * offd, mz - nz * offd,
                                ln, RAFT_W, RAFT_H, rotation=rot,
                                tex=T("wood_dark", 600.0, 300.0)))
    # fascia boards around the roof perimeter
    fz0 = EAVE_Z - 10.0 - FASCIA_H
    parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A, -ROOF_B - FASCIA_T, fz0,
                       2 * ROOF_A, FASCIA_T, FASCIA_H, tex=T("wood_dark", 800.0, 350.0)))
    parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A, ROOF_B, fz0,
                       2 * ROOF_A, FASCIA_T, FASCIA_H, tex=T("wood_dark", 800.0, 350.0)))
    parts.append(b.box("Roof_Fascia", "fascia", "Tex", -ROOF_A - FASCIA_T, -ROOF_B, fz0,
                       FASCIA_T, 2 * ROOF_B, FASCIA_H, tex=T("wood_dark", 800.0, 350.0)))
    parts.append(b.box("Roof_Fascia", "fascia", "Tex", ROOF_A, -ROOF_B, fz0,
                       FASCIA_T, 2 * ROOF_B, FASCIA_H, tex=T("wood_dark", 800.0, 350.0)))
    # ridge cap strips (two inclined plates along the ridge)
    for sy in (-1.0, 1.0):
        s_mid = 120.0
        y_mid = sy * s_mid * COS_P
        z_surf = roof_z(0.0, y_mid)
        nx, ny, nz = 0.0, sy * SIN_P, COS_P
        rot = (PITCH_DEG if sy < 0 else -PITCH_DEG, 0.0, 0.0)
        parts.append(b.rbox("Roof_Ridge", "ridgecap", "Tex", 0.0,
                            y_mid + ny * 9.0, z_surf + nz * 9.0,
                            2 * RIDGE_HALF + 170.0, 240.0, 14.0, rotation=rot,
                            tex=T("shingle", 800.0, 800.0)))
    # pitched flashing aprons around the flue (coplanar with the LEFT roof slope)
    off, th = 2.0, 10.0
    nx, ny, nz = -SIN_P, 0.0, COS_P
    rot = (0.0, -PITCH_DEG, 0.0)

    def apron(cx_, cy_, lx, ly):
        zs = roof_z(cx_, cy_)
        parts.append(b.rbox("Roof_Flashing", "apron", "Flashing_Metal",
                            cx_ + nx * (off + th / 2.0), cy_ + ny * (off + th / 2.0),
                            zs + nz * (off + th / 2.0), lx, ly, th, rotation=rot))
    half = PIPE_W / 2.0
    outer = half + 100.0
    apron(PIPE_CX, PIPE_CY - (half + 50.0), (2 * outer) / COS_P, 100.0)
    apron(PIPE_CX, PIPE_CY + (half + 50.0), (2 * outer) / COS_P, 100.0)
    apron(PIPE_CX - (half + 50.0), PIPE_CY, 100.0 / COS_P, 2 * half)
    apron(PIPE_CX + (half + 50.0), PIPE_CY, 100.0 / COS_P, 2 * half)
    return parts


# ---------------------------------------------------------------------------
# BBQ stove (Builder parts)
# ---------------------------------------------------------------------------
def add_bbq(b: Builder):
    parts = []
    lb, lm = "BBQ_Bricks", "BBQ_Mortar"
    # base piers: 3 columns 250 (along the run Y) x 640 (depth X), 13 courses
    for pc in PIER_YS:
        y0 = pc - PIER_W / 2.0
        for ci in range(BASE_COURSES):
            zb = FZ + ci * gz.COURSE
            for k in range(5):
                xb = BASE_X0 + k * (120.0 + gz.JOINT)
                key, mat = bbq_pattern(ci, k)
                parts.append(b.box(lb, "brick", mat, xb, y0, zb, 120.0, 250.0, gz.BH,
                                   tex=T(key, 130.0, 260.0)))
                if k < 4:
                    parts.append(b.box(lm, "joint", "Mortar_Plain", xb + 120.0, y0 + 2.0, zb,
                                       gz.JOINT, 246.0, gz.BH, tex=T("mortar", 130.0, 200.0)))
            if ci < BASE_COURSES - 1:
                parts.append(b.box(lm, "joint", "Mortar_Plain", BASE_X0 + 2.0, y0 + 2.0,
                                   zb + gz.BH, (BASE_X1 - BASE_X0) - 4.0, 246.0, gz.JOINT,
                                   tex=T("mortar", 60.0, 250.0)))
    # mid stone shelves between piers (running along both firewood niches)
    for (ya, yb) in (NICHE_Y1, NICHE_Y2):
        parts.append(b.box("BBQ_Counter", "midshelf", "Tex", BASE_X0 + 5.0, ya, 430.0,
                           (BASE_X1 - BASE_X0) - 10.0, yb - ya, 55.0,
                           tex=T("cap_stone", 600.0, 700.0)))
    # countertop split around the sink opening (work zone at the front end)
    ct_pieces = [
        (CNT_X0, CNT_Y0, SINK_X0 - CNT_X0, CNT_Y1 - CNT_Y0),
        (SINK_X1, CNT_Y0, CNT_X1 - SINK_X1, CNT_Y1 - CNT_Y0),
        (SINK_X0, CNT_Y0, SINK_X1 - SINK_X0, SINK_Y0 - CNT_Y0),
        (SINK_X0, SINK_Y1, SINK_X1 - SINK_X0, CNT_Y1 - SINK_Y1),
    ]
    for (cx0, cy0, cdx, cdy) in ct_pieces:
        parts.append(b.box("BBQ_Counter", "countertop", "Tex", cx0, cy0, CNT_BOT,
                           cdx, cdy, CNT_T, tex=T("cap_stone", 900.0, 600.0)))
    # stepped white corbels under the counter front at each brick pier
    for pc in PIER_YS:
        parts.append(b.box("BBQ_Corbels", "corbel", "Pale_Stone", BASE_X1, pc - 160.0, 940.0,
                           CNT_X1 - BASE_X1, 320.0, 70.0))
        parts.append(b.box("BBQ_Corbels", "corbel", "Pale_Stone", BASE_X1, pc - 120.0, 895.0,
                           CNT_X1 - 40.0 - BASE_X1, 240.0, 45.0))
    # stepped white imposts at both top corners of the firebox body (front face x = BX1)
    for ya in (BY0 + 10.0, BY1 - 160.0):
        parts.append(b.box("BBQ_Corbels", "impost", "Pale_Stone", BX1, ya, 1770.0,
                           35.0, 150.0, 70.0))
        parts.append(b.box("BBQ_Corbels", "impost", "Pale_Stone", BX1, ya + 20.0, 1730.0,
                           25.0, 110.0, 40.0))
    # firewood in both niches: bottom tier 4 rows, upper tier on the mid shelves
    for (ya, yb) in (NICHE_Y1, NICHE_Y2):
        yc = (ya + yb) / 2.0
        w = yb - ya
        n_bot = int((w - 10.0) // 88.0)
        for row, zc in enumerate((89.0, 181.0, 273.0, 365.0)):
            for k in range(n_bot):
                yk = yc + (k - (n_bot - 1) / 2.0) * 88.0
                key = "wood_frame" if (row + k) % 2 == 0 else "cabinet_wood"
                parts.append(log_x(b, "BBQ_Logs", "log", -2370.0, yk, zc, 88.0, 540.0,
                                   segments=10, tex=T(key, 280.0, 280.0)))
        n_up = int((w - 10.0) // 84.0)
        for row, (zc, cnt) in enumerate(((527.0, n_up), (611.0, n_up), (695.0, n_up),
                                         (779.0, max(2, n_up // 2)))):
            for k in range(cnt):
                yk = yc + (k - (cnt - 1) / 2.0) * 84.0
                key = "cabinet_wood" if (row + k) % 2 == 0 else "wood_frame"
                parts.append(log_x(b, "BBQ_Logs", "log", -2370.0, yk, zc, 84.0, 520.0,
                                   segments=10, tex=T(key, 280.0, 280.0)))
    # upper masonry walls (front wall faces +X and carries the firebox opening)
    blocks = []
    for ci in range(UP_COURSES):
        zb = UP_Z0 + ci * gz.COURSE
        zt = zb + gz.BH
        h = zb - OPEN_SPRING
        bl = []
        if zt > OPEN_Z0 and zb < OPEN_SPRING:
            bl.append((OPEN_CY - OPEN_HALF, OPEN_CY + OPEN_HALF))
        elif 0.0 <= h < RING_TOP_H:
            wo = ring_outer(h)
            if wo > 2.0:
                bl.append((OPEN_CY - wo, OPEN_CY + wo))
        blocks.append(bl)
    parts.extend(brick_wall(b, BY0, BY1, UP_Z0, UP_COURSES, "y", BX1 - 60.0, blocks, bbq_pattern))
    parts.extend(brick_wall(b, BY0, BY1, UP_Z0, UP_COURSES, "y", BX0 + 60.0, None, bbq_pattern))
    parts.extend(brick_wall(b, BX0 + WALL_T, BX1 - WALL_T, UP_Z0, UP_COURSES, "x",
                            BY0 + 60.0, None, bbq_pattern))
    parts.extend(brick_wall(b, BX0 + WALL_T, BX1 - WALL_T, UP_Z0, UP_COURSES, "x",
                            BY1 - 60.0, None, bbq_pattern))
    # cornice ring of bricks on edge (sits on the brick top)
    cz0 = BRICK_TOP
    parts.append(b.box(lb, "cornice", "Brick_Buff", BX1 - 35.0, BY0 - 35.0, cz0,
                       70.0, (BY1 - BY0) + 70.0, CORNICE_H, tex=T("brick_buff", 130.0, 500.0)))
    parts.append(b.box(lb, "cornice", "Brick_Buff", BX0 - 35.0, BY0 - 35.0, cz0,
                       70.0, (BY1 - BY0) + 70.0, CORNICE_H, tex=T("brick_buff", 130.0, 500.0)))
    parts.append(b.box(lb, "cornice", "Brick_Buff", BX0 + 35.0, BY0 - 35.0, cz0,
                       (BX1 - BX0) - 70.0, 70.0, CORNICE_H, tex=T("brick_buff", 500.0, 130.0)))
    parts.append(b.box(lb, "cornice", "Brick_Buff", BX0 + 35.0, BY1 - 35.0, cz0,
                       (BX1 - BX0) - 70.0, 70.0, CORNICE_H, tex=T("brick_buff", 500.0, 130.0)))
    # dark firebox floor, fireback, ash tray and stainless grill
    parts.append(b.box("BBQ_Metal", "firefloor", "Firebox_Dark", BX0 + WALL_T, BY0 + WALL_T,
                       UP_Z0, (BX1 - BX0) - 2 * WALL_T, (BY1 - BY0) - 2 * WALL_T,
                       OPEN_Z0 - UP_Z0))
    parts.append(b.box("BBQ_Metal", "fireback", "Firebox_Dark", BX0 + WALL_T,
                       BY0 + 140.0, OPEN_Z0, 16.0, (BY1 - BY0) - 280.0, 515.0))
    parts.append(b.box("BBQ_Metal", "ash_tray", "Charcoal_Metal", BX1 - WALL_T - 310.0,
                       OPEN_CY - 280.0, OPEN_Z0, 280.0, 560.0, 40.0))
    for yr in (OPEN_CY - 220.0, OPEN_CY + 220.0):
        parts.append(b.box("BBQ_Metal", "grill_rail", "Stainless_Steel", BX1 - WALL_T - 310.0,
                           yr - 15.0, 1360.0, 280.0, 30.0, 30.0))
    for xr in (BX1 - WALL_T - 85.0, BX1 - WALL_T - 285.0):
        parts.append(b.box("BBQ_Metal", "grill_cross", "Stainless_Steel", xr,
                           OPEN_CY - 205.0, 1360.0, 30.0, 410.0, 30.0))
    for k in range(9):
        yb = OPEN_CY - 180.0 + k * 45.0
        parts.append(b.box("BBQ_Metal", "grill_bar", "Stainless_Steel", BX1 - WALL_T - 300.0,
                           yb - 5.0, 1390.0, 260.0, 10.0, 12.0))
    # stainless flue duct from the hood through the roof + weather cap
    parts.append(b.box("BBQ_Chimney", "flue", "Stainless_Steel", PIPE_CX - PIPE_W / 2.0,
                       PIPE_CY - PIPE_W / 2.0, HOOD_Z1, PIPE_W, PIPE_W, CH_TOP - HOOD_Z1))
    parts.append(b.box("BBQ_Chimney", "cap", "Stainless_Steel", PIPE_CX - 250.0, PIPE_CY - 250.0,
                       CH_TOP, 500.0, 500.0, 18.0))
    # ---- sink work zone: stainless undermount basin set into the counter cutout
    sw = SINK_WALL
    sz_bot = CNT_TOP - SINK_DEPTH
    wall_h = SINK_DEPTH - 20.0
    parts.append(b.box("BBQ_Metal", "sink_bottom", "Stainless_Steel", SINK_X0, SINK_Y0,
                       sz_bot, SINK_X1 - SINK_X0, SINK_Y1 - SINK_Y0, 20.0))
    parts.append(b.box("BBQ_Metal", "sink_wall", "Stainless_Steel", SINK_X0, SINK_Y0,
                       sz_bot + 20.0, sw, SINK_Y1 - SINK_Y0, wall_h))
    parts.append(b.box("BBQ_Metal", "sink_wall", "Stainless_Steel", SINK_X1 - sw, SINK_Y0,
                       sz_bot + 20.0, sw, SINK_Y1 - SINK_Y0, wall_h))
    parts.append(b.box("BBQ_Metal", "sink_wall", "Stainless_Steel", SINK_X0 + sw, SINK_Y0,
                       sz_bot + 20.0, (SINK_X1 - SINK_X0) - 2 * sw, sw, wall_h))
    parts.append(b.box("BBQ_Metal", "sink_wall", "Stainless_Steel", SINK_X0 + sw,
                       SINK_Y1 - sw, sz_bot + 20.0, (SINK_X1 - SINK_X0) - 2 * sw, sw, wall_h))
    rim = 20.0
    parts.append(b.box("BBQ_Metal", "sink_rim", "Stainless_Steel", SINK_X0 - rim,
                       SINK_Y0 - rim, CNT_TOP, rim, (SINK_Y1 - SINK_Y0) + 2 * rim, 6.0))
    parts.append(b.box("BBQ_Metal", "sink_rim", "Stainless_Steel", SINK_X1,
                       SINK_Y0 - rim, CNT_TOP, rim, (SINK_Y1 - SINK_Y0) + 2 * rim, 6.0))
    parts.append(b.box("BBQ_Metal", "sink_rim", "Stainless_Steel", SINK_X0, SINK_Y0 - rim,
                       CNT_TOP, SINK_X1 - SINK_X0, rim, 6.0))
    parts.append(b.box("BBQ_Metal", "sink_rim", "Stainless_Steel", SINK_X0, SINK_Y1,
                       CNT_TOP, SINK_X1 - SINK_X0, rim, 6.0))
    parts.append(b.cyl("BBQ_Metal", "drain", "Charcoal_Metal", (SINK_X0 + SINK_X1) / 2.0,
                       (SINK_Y0 + SINK_Y1) / 2.0, sz_bot + 20.0, 90.0, 6.0, segments=16))
    # gooseneck faucet behind the basin (wall side) + lever
    parts.append(b.cyl("BBQ_Metal", "faucet", "Stainless_Steel", FAUCET_X, FAUCET_Y,
                       CNT_TOP, 36.0, 250.0, segments=16))
    parts.append(b.box("BBQ_Metal", "faucet", "Stainless_Steel", FAUCET_X - 16.0,
                       FAUCET_Y - 16.0, 1310.0, 300.0, 32.0, 34.0))
    parts.append(b.cyl("BBQ_Metal", "faucet", "Stainless_Steel", -2362.0, FAUCET_Y,
                       1260.0, 34.0, 50.0, segments=14))
    parts.append(b.box("BBQ_Metal", "faucet", "Stainless_Steel", FAUCET_X - 16.0,
                       FAUCET_Y - 80.0, 1206.0, 32.0, 64.0, 14.0))
    # work surface extras: wooden cutting board between the sink and the stove body
    parts.append(b.box("BBQ_Counter", "board", "Tex", -2580.0, -930.0, CNT_TOP,
                       260.0, 300.0, 24.0, tex=T("wood_frame", 400.0, 300.0)))
    return parts


# ---------------------------------------------------------------------------
# Custom geometry: roof slabs, arch voussoirs, beveled timber, hood, roof cuts
# ---------------------------------------------------------------------------
def poly_triangulate(pts):
    n = len(pts)

    def area2(poly):
        s = 0.0
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            s += x1 * y2 - x2 * y1
        return s

    idx = list(range(n))
    if area2(pts) < 0:
        idx.reverse()

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return (cross(a, b, p) >= -1e-9 and cross(b, c, p) >= -1e-9
                and cross(c, a, p) >= -1e-9)

    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        ear = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[(k - 1) % len(idx)], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 1e-12:
                continue
            if any(inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            ear = True
            break
        if not ear:
            for k in range(1, len(idx) - 1):
                tris.append((idx[0], idx[k], idx[k + 1]))
            idx = []
            break
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def orient_faces(faces):
    """Make all faces of a closed mesh consistently oriented via edge adjacency."""
    faces = [list(f) for f in faces]
    m = len(faces)

    def und(a, b):
        return (a, b) if a < b else (b, a)

    adj = {}
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            adj.setdefault(und(f[k], f[(k + 1) % len(f)]), []).append(fi)
    visited = [False] * m
    for s in range(m):
        if visited[s]:
            continue
        visited[s] = True
        stack = [s]
        while stack:
            fi = stack.pop()
            f = faces[fi]
            for k in range(len(f)):
                a, b = f[k], f[(k + 1) % len(f)]
                for fj in adj[und(a, b)]:
                    if fj == fi:
                        continue
                    g = faces[fj]
                    found = None
                    for p in range(len(g)):
                        x, y = g[p], g[(p + 1) % len(g)]
                        if (x == a and y == b) or (x == b and y == a):
                            found = (x, y)
                            break
                    if found is None:
                        continue
                    if found == (a, b):
                        faces[fj] = list(reversed(g))
                    if not visited[fj]:
                        visited[fj] = True
                        stack.append(fj)
    return faces


def mesh_job(name, pts, faces):
    def tri_vol(a, b, c):
        return (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    faces = orient_faces(faces)
    vol = 0.0
    for f in faces:
        if len(f) == 3:
            vol += tri_vol(pts[f[0]], pts[f[1]], pts[f[2]])
        elif len(f) == 4:
            vol += tri_vol(pts[f[0]], pts[f[1]], pts[f[2]])
            vol += tri_vol(pts[f[0]], pts[f[2]], pts[f[3]])
    if vol < 0:
        faces = [list(reversed(f)) for f in faces]
        vol = -vol
    return {"name": name,
            "points": [[round(float(c), 3) for c in p] for p in pts],
            "faces": faces}, vol


def prism_job(name, profile, p0, p1, wvec, trim0=0.0, trim1=0.0):
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    ln = math.sqrt(dx * dx + dy * dy + dz * dz)
    ux, uy, uz = dx / ln, dy / ln, dz / ln
    a = (p0[0] + ux * trim0, p0[1] + uy * trim0, p0[2] + uz * trim0)
    b = (p1[0] - ux * trim1, p1[1] - uy * trim1, p1[2] - uz * trim1)
    pts = [(a[0] + wvec[0] * s, a[1] + wvec[1] * s, a[2] + dzz) for s, dzz in profile]
    pts += [(b[0] + wvec[0] * s, b[1] + wvec[1] * s, b[2] + dzz) for s, dzz in profile]
    n = len(profile)
    tris = poly_triangulate(profile)
    faces = []
    for (i0, i1, i2) in tris:
        faces.append([i0, i1, i2])
        faces.append([n + i2, n + i1, n + i0])
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
    return mesh_job(name, pts, faces)


def poly_normal(pts):
    nx = ny = nz = 0.0
    for i in range(len(pts)):
        x1, y1, z1 = pts[i]
        x2, y2, z2 = pts[(i + 1) % len(pts)]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / ln, ny / ln, nz / ln
    if nz < 0:
        nx, ny, nz = -nx, -ny, -nz
    return nx, ny, nz


def extrude_y_mesh(name, poly, y0, thickness):
    """Extrude an arbitrary XZ polygon along +Y (mesh job for RUBY_MESH)."""
    pts = [(x, y0, z) for x, z in poly] + [(x, y0 + thickness, z) for x, z in poly]
    n = len(poly)
    tris = poly_triangulate(poly)
    faces = []
    for (a, b, c) in tris:
        faces.append([a, b, c])
        faces.append([n + c, n + b, n + a])
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
    return mesh_job(name, pts, faces)


def extrude_front_mesh(name, poly, x_face, thickness):
    """Extrude a YZ polygon along -X from the front wall face (x_face)."""
    pts = [(x_face, y, z) for y, z in poly] + [(x_face - thickness, y, z) for y, z in poly]
    n = len(poly)
    tris = poly_triangulate(poly)
    faces = []
    for (a, b, c) in tris:
        faces.append([a, b, c])
        faces.append([n + c, n + b, n + a])
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])
    return mesh_job(name, pts, faces)


def _parse_eval(raw):
    val = raw
    for _ in range(3):
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except Exception:
                break
        else:
            break
    if isinstance(val, dict) and "result" in val and isinstance(val["result"], str):
        return _parse_eval(val["result"])
    return val


RUBY_PUSHPULL = r'''
require 'json'
jobs = JSON.parse(<<'JOBS')
__JOBS__
JOBS
m = Sketchup.active_model
out = []
jobs.each do |job|
  g = m.entities.add_group
  g.name = job['name']
  pts = job['points'].map { |p| Geom::Point3d.new(p[0].to_f / 25.4, p[1].to_f / 25.4, p[2].to_f / 25.4) }
  f = g.entities.add_face(pts)
  if f.nil?
    out << {id: nil, name: job['name'], error: 'add_face failed'}
    next
  end
  d = job['dir']; vec = Geom::Vector3d.new(d[0], d[1], d[2])
  sign = f.normal.dot(vec) >= 0 ? 1 : -1
  f.pushpull(sign * job['thickness'].to_f / 25.4)
  out << {id: g.entityID, name: g.name}
end
out.to_json
'''

RUBY_MESH = r'''
require 'json'
jobs = JSON.parse(<<'JOBS')
__JOBS__
JOBS
m = Sketchup.active_model
out = []
jobs.each do |job|
  g = m.entities.add_group
  g.name = job['name']
  pts = job['points'].map { |p| Geom::Point3d.new(p[0].to_f / 25.4, p[1].to_f / 25.4, p[2].to_f / 25.4) }
  ok = true
  faces = 0
  job['faces'].each do |fi|
    face = g.entities.add_face(fi.map { |i| pts[i] })
    if face.nil?
      ok = false
    else
      faces += 1
    end
  end
  out << {id: g.entityID, name: g.name, ok: ok, faces: faces}
end
out.to_json
'''


async def post_geometry(conn, b: Bench, created: list[dict]):
    b.phase = "custom_geometry"
    started = time.perf_counter()
    stats = {"roof_faces": 0, "hip_rafters": 0, "ridge_beam": 0, "hip_caps": 0,
             "voussoirs": 0, "hood": 0, "cutters": 0, "cuts": 0, "seconds": 0.0,
             "details": []}

    # ---- 1. roof slabs: finish (30) + deck (25), pushpull along face normal
    faces = sm.roof_face_polygons_3d(ROOF_A, ROOF_B, PITCH_DEG, EAVE_Z)
    pp_jobs, pp_meta = [], []
    roof_ids = {}
    for i, (fname, pts) in enumerate(faces.items()):
        nx, ny, nz = poly_normal(pts)
        g_fin = f"Roof_Finish__roof_face_{fname}__{i + 1:05d}"
        g_deck = f"Roof_Deck__deck_face_{fname}__{i + 1:05d}"
        pp_jobs.append({"name": g_fin, "points": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in pts],
                        "dir": [0, 0, -1], "thickness": ROOF_T_FIN})
        pp_meta.append((g_fin, "finish", fname))
        dpts = [(x - nx * ROOF_T_FIN, y - ny * ROOF_T_FIN, z - nz * ROOF_T_FIN) for x, y, z in pts]
        pp_jobs.append({"name": g_deck, "points": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in dpts],
                        "dir": [0, 0, -1], "thickness": ROOF_T_DECK})
        pp_meta.append((g_deck, "deck", fname))
        roof_ids[fname] = {"finish": g_fin, "deck": g_deck}
    # ---- arch voussoirs (wedge stones, extruded +Y from the front face)
    vous = sm.arch_voussoirs(OPEN_HALF, ARCH_RISE, ARCH_RING, WALL_T,
                             count=ARCH_COUNT, joint_mm=8.0, segments=4,
                             keystone=False)
    arch_jobs = []
    for v in vous:
        gname = f"BBQ_Arch__voussoir__{v['index'] + 1:02d}"
        pts = [(BX1, OPEN_CY + x, OPEN_SPRING + z) for x, z in v["polygon_xz"]]
        arch_jobs.append({"name": gname,
                          "points": [[round(x, 3), round(y, 3), round(z, 3)] for x, y, z in pts],
                          "dir": [-1, 0, 0], "thickness": WALL_T})
    code = RUBY_PUSHPULL.replace("__JOBS__", json.dumps(pp_jobs + arch_jobs))
    raw, _ = await b.call(conn, "eval_ruby", {"code": code})
    rows = _parse_eval(raw)
    if not isinstance(rows, list):
        raise RuntimeError(f"roof pushpull eval failed: {raw!r}")
    by_name = {r["name"]: r for r in rows if isinstance(r, dict) and r.get("id")}
    tex_shingle = T("shingle", 800.0, 800.0)
    tex_deck = T("wood_dark", 800.0, 500.0)
    tex_vous = T("brick_buff", 260.0, 130.0)
    tex_mortar = T("mortar", 150.0, 120.0)
    for gname, kind, fname in pp_meta:
        row = by_name.get(gname)
        if not row:
            raise RuntimeError(f"roof slab creation failed: {gname}: {rows}")
        tex = tex_shingle if kind == "finish" else tex_deck
        created.append({"id": row["id"], "name": gname, "mat": tex["material"], "tex": tex,
                        "smooth": False})
        roof_ids[fname][kind + "_id"] = row["id"]
        stats["roof_faces"] += 1
    for job in arch_jobs:
        row = by_name.get(job["name"])
        if not row:
            raise RuntimeError(f"arch stone creation failed: {job['name']}")
        created.append({"id": row["id"], "name": job["name"], "mat": tex_vous["material"],
                        "tex": tex_vous, "smooth": False})
        stats["voussoirs"] += 1

    # ---- 2. custom mesh solids: hip rafters, ridge beam, hip caps, hood
    mesh_jobs, mesh_meta = [], []
    tex_wood = T("wood_dark", 600.0, 300.0)
    dz_hip = ROOF_T / COS_P
    slope_edge = math.sqrt(2.0) / 2.0
    prof_hip = [(-55.0, -55.0 * PITCH * slope_edge), (0.0, 0.0),
                (55.0, -55.0 * PITCH * slope_edge),
                (55.0, -55.0 * PITCH * slope_edge - 180.0),
                (-55.0, -55.0 * PITCH * slope_edge - 180.0)]
    k = 0
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            k += 1
            name = f"Roof_Rafters__hip__{k:05d}"
            p0 = (sx * ROOF_A, sy * ROOF_B, EAVE_Z - dz_hip)
            p1 = (sx * RIDGE_HALF, 0.0, ZR - dz_hip)
            wvec = (-sy * slope_edge, sx * slope_edge, 0.0)
            job, _v = prism_job(name, prof_hip, p0, p1, wvec, trim0=35.0, trim1=80.0)
            mesh_jobs.append(job)
            mesh_meta.append((name, "wood"))
    # beveled ridge beam
    name = "Roof_Rafters__ridge__00001"
    zr_u = ZR - dz_hip
    prof_ridge = [(-90.0, -90.0 * PITCH), (0.0, 0.0), (90.0, -90.0 * PITCH),
                  (90.0, -90.0 * PITCH - 200.0), (-90.0, -90.0 * PITCH - 200.0)]
    job, _v = prism_job(name, prof_ridge, (-RIDGE_HALF, 0.0, zr_u), (RIDGE_HALF, 0.0, zr_u),
                        (0.0, 1.0, 0.0))
    mesh_jobs.append(job)
    mesh_meta.append((name, "wood"))
    stats["ridge_beam"] = 1
    # hip caps (chevron profile sitting on the roof surface)
    k = 0
    s_cap = 110.0
    dz_e = -s_cap * PITCH * slope_edge
    prof_cap = [(-s_cap, dz_e + 2.0), (0.0, 2.0), (s_cap, dz_e + 2.0),
                (s_cap, dz_e + 18.0), (0.0, 28.0), (-s_cap, dz_e + 18.0)]
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            k += 1
            name = f"Roof_Ridge__hipcap__{k:05d}"
            p0 = (sx * ROOF_A, sy * ROOF_B, EAVE_Z)
            p1 = (sx * RIDGE_HALF, 0.0, ZR)
            wvec = (-sy * slope_edge, sx * slope_edge, 0.0)
            job, _v = prism_job(name, prof_cap, p0, p1, wvec, trim0=25.0, trim1=400.0)
            mesh_jobs.append(job)
            mesh_meta.append((name, "shingle"))
    # hood: truncated pyramid from hood base (body top) up to the flue
    hx0 = (BX1 - BX0) / 2.0 - 5.0
    hy0 = (BY1 - BY0) / 2.0 - 5.0
    hx1 = hy1 = 190.0
    pts = [(PIPE_CX - hx0, PIPE_CY - hy0, HOOD_Z0), (PIPE_CX + hx0, PIPE_CY - hy0, HOOD_Z0),
           (PIPE_CX + hx0, PIPE_CY + hy0, HOOD_Z0), (PIPE_CX - hx0, PIPE_CY + hy0, HOOD_Z0),
           (PIPE_CX - hx1, PIPE_CY - hy1, HOOD_Z1), (PIPE_CX + hx1, PIPE_CY - hy1, HOOD_Z1),
           (PIPE_CX + hx1, PIPE_CY + hy1, HOOD_Z1), (PIPE_CX - hx1, PIPE_CY + hy1, HOOD_Z1)]
    faces = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5],
             [2, 3, 7, 6], [3, 0, 4, 7]]
    job, _v = mesh_job("BBQ_Hood__hood__00001", pts, faces)
    mesh_jobs.append(job)
    mesh_meta.append(("BBQ_Hood__hood__00001", "zinc"))

    # radial mortar joints between voussoirs (8 mm, mid-radius)
    for i in range(len(vous) - 1):
        ta = math.radians(vous[i]["theta1_deg"])
        tb = math.radians(vous[i + 1]["theta0_deg"])
        seg = 2
        r_out = ARCH_R + ARCH_RING
        inner = [(ARCH_R * math.sin(ta + (tb - ta) * k / seg),
                  ARCH_ZC + ARCH_R * math.cos(ta + (tb - ta) * k / seg))
                 for k in range(seg + 1)]
        outer = [(r_out * math.sin(tb - (tb - ta) * k / seg),
                  ARCH_ZC + r_out * math.cos(tb - (tb - ta) * k / seg))
                 for k in range(seg + 1)]
        poly = [(OPEN_CY + x, OPEN_SPRING + z) for x, z in inner + outer]
        name = f"BBQ_Mortar__archjoint__{i + 1:05d}"
        job, _v = extrude_front_mesh(name, poly, BX1, WALL_T)
        mesh_jobs.append(job)
        mesh_meta.append((name, "mortar"))

    # spandrel cut-brick fillers between the arch ring outer arc and the brick courses
    for ci in range(UP_COURSES):
        zb = UP_Z0 + ci * gz.COURSE
        h0 = zb - OPEN_SPRING
        if h0 < 0.0 or h0 >= RING_TOP_H:
            continue
        h_top = min(h0 + gz.COURSE, BRICK_TOP - OPEN_SPRING)
        steps = 4
        h_end = min(h_top, RING_TOP_H)
        for sxr in (1.0, -1.0):
            arc = []
            for k in range(steps + 1):
                h = h0 + (h_end - h0) * k / steps
                arc.append((ring_outer(h), h))
            w0 = ring_outer(h0)
            if h_top > RING_TOP_H:
                poly_rel = arc + [(0.0, h_top), (w0, h_top)]
            else:
                poly_rel = arc + [(w0, h_top)]
            poly = [(OPEN_CY + sxr * x, OPEN_SPRING + h) for (x, h) in poly_rel]
            if sxr < 0:
                poly = list(reversed(poly))
            name = f"BBQ_Bricks__arch_spandrel__{len(mesh_jobs):05d}"
            job, _v = extrude_front_mesh(name, poly, BX1, WALL_T)
            mesh_jobs.append(job)
            mesh_meta.append((name, "brick"))

    code = RUBY_MESH.replace("__JOBS__", json.dumps(mesh_jobs))
    raw, _ = await b.call(conn, "eval_ruby", {"code": code})
    rows = _parse_eval(raw)
    if not isinstance(rows, list):
        raise RuntimeError(f"mesh eval failed: {raw!r}")
    by_name = {r["name"]: r for r in rows if isinstance(r, dict) and r.get("id")}
    for gname, kind in mesh_meta:
        row = by_name.get(gname)
        if not row:
            raise RuntimeError(f"mesh creation failed: {gname}: {rows}")
        if kind == "wood":
            created.append({"id": row["id"], "name": gname, "mat": tex_wood["material"],
                            "tex": tex_wood, "smooth": False})
        elif kind == "shingle":
            created.append({"id": row["id"], "name": gname, "mat": tex_shingle["material"],
                            "tex": tex_shingle, "smooth": False})
        elif kind == "mortar":
            created.append({"id": row["id"], "name": gname, "mat": tex_mortar["material"],
                            "tex": tex_mortar, "smooth": True})
        elif kind == "brick":
            created.append({"id": row["id"], "name": gname, "mat": tex_vous["material"],
                            "tex": tex_vous, "smooth": True})
        else:
            created.append({"id": row["id"], "name": gname, "mat": "Zinc_Hood", "tex": None,
                            "smooth": False})
    stats["hip_rafters"] = 4
    stats["hip_caps"] = 4
    stats["hood"] = 1

    # ---- 3. boolean cutout of the roof layers under the flue
    res, _ = await b.call(conn, "create_component", {
        "type": "cube",
        "position": [PIPE_CX - CUT_W / 2.0, PIPE_CY - CUT_W / 2.0, 2000.0],
        "dimensions": [CUT_W, CUT_W, 3400.0], "name": "GAZEBO_CUT_FLUE"})
    cutter_id = res["id"]
    stats["cutters"] = 1
    # choose the roof face that the flue actually penetrates
    if ROOF_A - abs(PIPE_CX) <= ROOF_B - abs(PIPE_CY):
        cut_face = "left" if PIPE_CX < 0 else "right"
    else:
        cut_face = "front" if PIPE_CY < 0 else "back"
    stats["cut_face"] = cut_face
    target = roof_ids.get(cut_face, {})
    for kind in ("finish", "deck"):
        gname = target.get(kind)
        gid = target.get(kind + "_id")
        if not gid:
            raise RuntimeError(f"{cut_face} roof slab not found for cutout")
        r, _ = await b.call(conn, "boolean_operation", {
            "target_id": str(gid), "tool_id": str(cutter_id),
            "operation": "difference", "delete_originals": False})
        new_id = r.get("id") if isinstance(r, dict) else None
        if new_id is None:
            raise RuntimeError(f"roof cut failed for {gname}: {r!r}")
        await b.call(conn, "delete_component", {"id": str(gid)})
        await b.call(conn, "rename_entity", {"id": str(new_id), "name": gname})
        for item in created:
            if item["id"] == gid and item["name"] == gname:
                item["id"] = new_id
                break
        target[kind + "_id"] = new_id
        stats["cuts"] += 1
        stats["details"].append({"group": gname, "cutter": "flue", "id": new_id})
    try:
        await b.call(conn, "delete_component", {"id": str(cutter_id)})
    except Exception:  # noqa: BLE001
        pass
    stats["seconds"] = round(time.perf_counter() - started, 3)
    return stats


# ---------------------------------------------------------------------------
# Phases / views / CLI
# ---------------------------------------------------------------------------
def generate_phases():
    b = Builder()
    return [("site", add_site(b)), ("plants", add_plants(b)), ("fence", add_fence(b)),
            ("lights", add_lights(b)), ("frame", add_frame(b)), ("railings", add_railings(b)),
            ("walls", add_walls(b)), ("lattice", add_lattice(b)),
            ("shelves", add_shelves_tools(b)), ("furniture", add_furniture(b)),
            ("roof_trim", add_roof_trim(b)), ("bbq", add_bbq(b))]


def dry_run() -> int:
    plan = plan_dry_run(generate_phases(), MATERIALS)
    plan["layers"] = LAYERS
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0 if plan.get("ok") else 1


CUSTOM_VIEWS = {
    "gazebo-reference-view.png": {"eye": (-2600.0, -12500.0, 2000.0), "target": (-900.0, -100.0, 1400.0), "fov": 32.0},
    "gazebo-hero.png": {"eye": (12500.0, -15000.0, 8200.0), "target": (0.0, 0.0, 1250.0), "fov": 35.0},
    "gazebo-bbq.png": {"eye": (600.0, -4400.0, 1750.0), "target": (-2150.0, -600.0, 1500.0), "fov": 42.0},
    "gazebo-roof.png": {"eye": (6600.0, -7400.0, 6800.0), "target": (0.0, -300.0, 3000.0), "fov": 35.0},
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
            conn, "max", generate_phases(), MATERIALS, out_dir, prefix="gazebo",
            smoke=args.smoke, layers=LAYERS,
            rendering_options={"MaterialTransparency": True, "ModelTransparency": False},
            camera_vec=(0.9, -1.45, 0.78), camera_distance_factor=1.55, camera_fov=36.0,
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
    parser.add_argument("--out-dir", default="C:/skwork/gazebo-final")
    parser.add_argument("--results", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--task-start-file", default=None)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    paths = ensure_gazebo_textures(out_dir / "textures")
    gz.TEX.clear()
    gz.TEX.update(paths)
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
