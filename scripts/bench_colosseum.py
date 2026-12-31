#!/usr/bin/env python
"""Build a parametric Colosseum in SketchUp via MCP in three detail levels.

Each level gets a fresh SketchUp model, timed batched geometry, saved .skp and
PNG screenshot. Uses the shared runner in scripts/mcp_bench_common.py.

Usage:
    python scripts/bench_colosseum.py --dry-run
    python scripts/bench_colosseum.py --levels low --smoke --out-dir C:/skwork/colosseum
    python scripts/bench_colosseum.py --levels low,medium,high --smoke \\
        --out-dir C:/skwork/colosseum --results C:/skwork/colosseum/results.json \\
        --task-start-file C:/skwork/colosseum_task_start.txt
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
    build_scene_level,
    centered_box_part,
    clamp,
    close_connection,
    cylinder_part,
    ellipse_normal,
    ellipse_point,
    get_connection,
    oriented_box_part,
    plan_dry_run,
    SketchUpError,
)

# Colosseum at 1:20: outer full 189 x 156 m -> semi-axes 4725 x 3900 mm,
# height 48 m -> 2400 mm.
A, B = 4725.0, 3900.0
WALL_DEPTH = 130.0
BASE_H = 100.0
TIER_H = 580.0
CORNICE_H = 40.0
ATTIC_Z0 = 1960.0
ATTIC_H = 400.0
TOTAL_H = 2400.0
ARENA_A, ARENA_B = 2200.0, 1400.0
ARENA_FLOOR_Z = 100.0
ARENA_FLOOR_H = 60.0

TIERS = [
    (100.0, TIER_H),   # 100..680
    (720.0, TIER_H),   # 720..1300
    (1340.0, TIER_H),  # 1340..1920
]
CORNICE_Z = [700.0, 1320.0, 1940.0, 2380.0]  # centers; 40 mm high

MATERIALS = [
    ("Colosseum_Travertine", "#CBBFA5"),
    ("Colosseum_Trim", "#E0D6C0"),
    ("Colosseum_Recess", "#7D725F"),
    ("Colosseum_Arena", "#C6AE7C"),
    ("Colosseum_Seat", "#AA9C84"),
]


class Builder:
    def __init__(self, level: str):
        self.level = level
        self.counter = 0

    def _name(self, tag: str) -> str:
        self.counter += 1
        return f"Colosseum_{self.level}_{tag}_{self.counter:05d}"

    def rbox(self, tag, mat, cx, cy, cz, sx, sy, sz, rz):
        return oriented_box_part(self._name(tag), mat, cx, cy, cz, sx, sy, sz, (0, 0, rz))

    def beam(self, tag, mat, p1, p2, t):
        return beam_part(self._name(tag), mat, p1, p2, t)

    def cyl_disk(self, tag, mat, a, b, z0, h, segments=64):
        # ellipse from scaled cylinder: diameter 2a, then scale Y by b/a
        part = cylinder_part(self._name(tag), mat, 0.0, 0.0, z0, 2.0 * a, h, segments)
        part["scale"] = [1.0, b / a, 1.0]
        return part


def bay_geometry(k: int, n: int, a=A, b=B):
    t0 = 2.0 * math.pi * k / n
    t1 = 2.0 * math.pi * (k + 1) / n
    p0 = ellipse_point(t0, a, b)
    p1 = ellipse_point(t1, a, b)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    tx, ty = dx / length, dy / length
    mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
    tm = (t0 + t1) / 2.0
    nx, ny = ellipse_normal(tm, a, b)
    # local Y after rotation rz = atan2(ty, tx) is (-ty, tx) = inward for CCW ellipse
    rz = math.degrees(math.atan2(ty, tx))
    return {"p0": p0, "p1": p1, "t0": t0, "t1": t1, "mid": (mx, my),
            "tangent": (tx, ty), "inward": (-ty, tx), "normal": (nx, ny),
            "length": length, "rz": rz}


def add_plinth_and_arena(b: Builder) -> list[dict]:
    parts = []
    parts.append(b.cyl_disk("plinth", "Colosseum_Travertine", A + 110.0, B + 110.0, 0.0, BASE_H))
    parts.append(b.cyl_disk("arena", "Colosseum_Arena", ARENA_A, ARENA_B,
                            ARENA_FLOOR_Z, ARENA_FLOOR_H))
    return parts


def add_cornice_ring(b: Builder, n: int, z_center: float, height: float, depth: float,
                     mat: str = "Colosseum_Trim") -> list[dict]:
    parts = []
    for k in range(n):
        g = bay_geometry(k, n)
        mx, my = g["mid"]
        ix, iy = g["inward"]
        cx, cy = mx + ix * (depth / 2.0), my + iy * (depth / 2.0)
        parts.append(b.rbox("cornice", mat, cx, cy, z_center,
                            g["length"] * 1.04, depth, height, g["rz"]))
    return parts


def add_wall_ring(b: Builder, n: int, z0: float, height: float,
                  mat: str = "Colosseum_Travertine") -> list[dict]:
    parts = []
    for k in range(n):
        g = bay_geometry(k, n)
        mx, my = g["mid"]
        ix, iy = g["inward"]
        cx, cy = mx + ix * (WALL_DEPTH / 2.0), my + iy * (WALL_DEPTH / 2.0)
        parts.append(b.rbox("wall", mat, cx, cy, z0 + height / 2.0,
                            g["length"] * 1.03, WALL_DEPTH, height, g["rz"]))
    return parts


def add_seating_ring(b: Builder, n: int, steps: int, z_tops: list[float]) -> list[dict]:
    """Stepped cavea: concentric elliptical rings of solid terrace blocks."""
    parts = []
    a_in, b_in = ARENA_A + 10.0, ARENA_B + 10.0
    a_out, b_out = A - WALL_DEPTH - 15.0, B - WALL_DEPTH - 15.0
    for j in range(steps):
        a0 = a_in + (a_out - a_in) * j / steps
        a1 = a_in + (a_out - a_in) * (j + 1) / steps
        b0 = b_in + (b_out - b_in) * j / steps
        b1 = b_in + (b_out - b_in) * (j + 1) / steps
        am, bm = (a0 + a1) / 2.0, (b0 + b1) / 2.0
        depth = ((a1 - a0) + (b1 - b0)) / 2.0 * 1.05
        zt = z_tops[j]
        for k in range(n):
            t0 = 2.0 * math.pi * k / n
            t1 = 2.0 * math.pi * (k + 1) / n
            p0 = ellipse_point(t0, am, bm)
            p1 = ellipse_point(t1, am, bm)
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            length = math.hypot(dx, dy)
            rz = math.degrees(math.atan2(dy, dx))
            cx, cy = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
            parts.append(b.rbox("seat", "Colosseum_Seat", cx, cy, zt / 2.0,
                                length * 1.04, depth, zt, rz))
    return parts


def add_pilaster_ring(b: Builder, n: int, z0: float, height: float, depth: float,
                      mat: str = "Colosseum_Trim") -> list[dict]:
    parts = []
    for k in range(n):
        theta = 2.0 * math.pi * k / n
        px, py = ellipse_point(theta, A, B)
        nx, ny = ellipse_normal(theta, A, B)
        # ellipse tangent at theta
        tx, ty = -A * math.sin(theta), B * math.cos(theta)
        rz = math.degrees(math.atan2(ty, tx))
        # center slightly outward relative to wall center, so pilaster projects
        shift = depth / 2.0 - 12.0
        cx, cy = px - nx * shift, py - ny * shift
        parts.append(b.rbox("pilaster", mat, cx, cy, z0 + height / 2.0,
                            56.0, depth, height, rz))
    return parts


def add_arcade_tier(b: Builder, n: int, z0: float, height: float,
                    arch_segments: int, fill_bands: int, pier_w: float,
                    arch_t: float) -> list[dict]:
    parts = []
    for k in range(n):
        g = bay_geometry(k, n)
        mx, my = g["mid"]
        tx, ty = g["tangent"]
        ix, iy = g["inward"]
        length, rz = g["length"], g["rz"]
        # bay wall plane: outer face on ellipse, thickness WALL_DEPTH inward
        wall_cx, wall_cy = mx + ix * (WALL_DEPTH / 2.0), my + iy * (WALL_DEPTH / 2.0)

        # pier at bay boundary (shared visual boundary; one per bay)
        t0 = 2.0 * math.pi * k / n
        px, py = ellipse_point(t0, A, B)
        nx, ny = ellipse_normal(t0, A, B)
        ptx, pty = -A * math.sin(t0), B * math.cos(t0)
        prz = math.degrees(math.atan2(pty, ptx))
        pcx, pcy = px - nx * ((WALL_DEPTH * 1.05) / 2.0), py - ny * ((WALL_DEPTH * 1.05) / 2.0)
        parts.append(b.rbox("pier", "Colosseum_Travertine", pcx, pcy, z0 + height / 2.0,
                            pier_w, WALL_DEPTH * 1.05, height, prz))

        # arch opening
        w_open = max(160.0, length - pier_w * 1.02)
        r = w_open / 2.0
        sp_h = max(70.0, height * 0.14)
        z_s = z0 + height - sp_h - r
        if z_s < z0 + 30.0:
            z_s = z0 + 30.0
            sp_h = max(20.0, height - (z_s - z0) - r)
        # arch ring plane slightly toward outer face
        ax0, ay0 = mx + ix * 22.0, my + iy * 22.0

        def arch_point(u, z):
            return (ax0 + tx * u, ay0 + ty * u, z)

        for j in range(arch_segments):
            a0 = math.pi * j / arch_segments
            a1 = math.pi * (j + 1) / arch_segments
            u0, u1 = -r * math.cos(a0), -r * math.cos(a1)
            zz0, zz1 = z_s + r * math.sin(a0), z_s + r * math.sin(a1)
            part = b.beam("arch", "Colosseum_Trim", arch_point(u0, zz0),
                          arch_point(u1, zz1), arch_t)
            if part:
                parts.append(part)

        # stepped corner masonry fill above springline outside the semicircle
        for side in (-1.0, 1.0):
            for band in range(fill_bands):
                h0 = r * band / fill_bands
                h1 = r * (band + 1) / fill_bands
                w1 = math.sqrt(max(0.0, r * r - h1 * h1))
                width_u = r - w1
                if width_u < 5.0:
                    continue
                uc = side * (w1 + r) / 2.0
                zc = z_s + (h0 + h1) / 2.0
                cx = wall_cx + tx * uc
                cy = wall_cy + ty * uc
                parts.append(b.rbox("archfill", "Colosseum_Travertine", cx, cy, zc,
                                    width_u * 1.03, WALL_DEPTH * 0.92, h1 - h0, rz))

        # spandrel above the crown to tier top
        top_of_arch = z_s + r
        spandrel_h = z0 + height - top_of_arch
        if spandrel_h > 5.0:
            parts.append(b.rbox("spandrel", "Colosseum_Travertine", wall_cx, wall_cy,
                                top_of_arch + spandrel_h / 2.0,
                                length * 1.015, WALL_DEPTH, spandrel_h, rz))
    return parts


def add_attic(b: Builder, n: int, wall_panels: bool, windows: bool) -> list[dict]:
    parts = []
    if wall_panels:
        parts += add_wall_ring(b, n, ATTIC_Z0, ATTIC_H)
    parts += add_pilaster_ring(b, n, ATTIC_Z0, ATTIC_H, WALL_DEPTH + 26.0)
    if windows:
        for k in range(n):
            g = bay_geometry(k, n)
            mx, my = g["mid"]
            ix, iy = g["inward"]
            # small dark recess just in front of attic wall
            cx, cy = mx + ix * 8.0, my + iy * 8.0
            parts.append(b.rbox("window", "Colosseum_Recess", cx, cy,
                                ATTIC_Z0 + ATTIC_H * 0.55,
                                min(110.0, g["length"] * 0.22), 28.0, 150.0, g["rz"]))
    return parts


def generate_low() -> list[tuple[str, list[dict]]]:
    b = Builder("low")
    n = 20
    phases = [("base_arena", add_plinth_and_arena(b))]
    walls = []
    for z0, h in TIERS:
        walls += add_wall_ring(b, n, z0, h)
    walls += add_wall_ring(b, n, ATTIC_Z0, ATTIC_H)
    phases.append(("walls", walls))
    cornices = []
    for zc in CORNICE_Z:
        cornices += add_cornice_ring(b, n, zc, CORNICE_H, WALL_DEPTH + 55.0)
    phases.append(("cornices", cornices))
    phases.append(("seating", add_seating_ring(b, n, 2, [320.0, 560.0])))
    return phases


def generate_medium() -> list[tuple[str, list[dict]]]:
    b = Builder("medium")
    n = 32
    phases = [("base_arena", add_plinth_and_arena(b))]
    arcades = []
    for z0, h in TIERS:
        arcades += add_arcade_tier(b, n, z0, h, arch_segments=4, fill_bands=2,
                                   pier_w=54.0, arch_t=42.0)
    phases.append(("arcades", arcades))
    cornices = []
    for zc in CORNICE_Z:
        cornices += add_cornice_ring(b, n, zc, CORNICE_H, WALL_DEPTH + 55.0)
    phases.append(("cornices", cornices))
    phases.append(("attic", add_attic(b, n, wall_panels=True, windows=True)))
    phases.append(("seating", add_seating_ring(b, n, 4, [220.0, 380.0, 540.0, 700.0])))
    return phases


def generate_high() -> list[tuple[str, list[dict]]]:
    b = Builder("high")
    n = 48
    phases = [("base_arena", add_plinth_and_arena(b))]
    arcades = []
    for z0, h in TIERS:
        arcades += add_arcade_tier(b, n, z0, h, arch_segments=6, fill_bands=3,
                                   pier_w=46.0, arch_t=46.0)
    phases.append(("arcades", arcades))
    cornices = []
    for zc in CORNICE_Z:
        cornices += add_cornice_ring(b, n, zc, CORNICE_H, WALL_DEPTH + 55.0)
    phases.append(("cornices", cornices))
    phases.append(("attic", add_attic(b, n, wall_panels=True, windows=True)))
    phases.append(("seating", add_seating_ring(b, n, 5, [200.0, 360.0, 520.0, 680.0, 840.0])))
    return phases


GENERATORS = {"low": generate_low, "medium": generate_medium, "high": generate_high}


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
                conn, level, phases, MATERIALS, out_dir, prefix="colosseum",
                smoke=args.smoke, camera_vec=(0.75, -1.5, 0.85),
                camera_distance_factor=1.55, camera_fov=35.0,
                width=1500, height=1000,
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
    parser.add_argument("--out-dir", default="C:/skwork/colosseum")
    parser.add_argument("--results", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--task-start-file", default=None)
    args = parser.parse_args()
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
