#!/usr/bin/env python
"""Build a parametric Eiffel Tower in SketchUp through MCP in three detail levels.

Each level is built in a fresh SketchUp model through one persistent MCP
connection, timed, saved to its own .skp file, and rendered to a PNG.

Usage (from the fork root, SketchUp running with the plugin server):
    uv run python scripts/bench_landmark.py --levels low
    uv run python scripts/bench_landmark.py --levels low,medium,high \\
        --out-dir C:/skwork/landmarks --results C:/skwork/landmarks/results.json

The geometry is built with MCP tools only (create_component, transform_entities,
batch, create_material, set_material); eval_ruby is used only for model
lifecycle (new empty model, save, camera + screenshot) and excluded from
geometry timing.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402

# ---------------------------------------------------------------------------
# Eiffel Tower profile: real-world proportions at 1:10 (mm).
# Base 125 m -> 12500 mm; height 300 m -> 30000 mm, antenna 330 m -> 33000 mm.
# ---------------------------------------------------------------------------
PROFILE = [
    (0.0, 6250.0),
    (5700.0, 3900.0),
    (11500.0, 2350.0),
    (17000.0, 1500.0),
    (22000.0, 950.0),
    (27600.0, 520.0),
    (30000.0, 320.0),
    (33000.0, 60.0),
]

MATERIALS = [
    ("Eiffel_Iron", "#7A5A3C"),
    ("Eiffel_Bracing", "#473424"),
    ("Eiffel_Deck", "#B8A88E"),
    ("Eiffel_Stone", "#8F8674"),
    ("Eiffel_Gold", "#C9A227"),
]

BATCH_ENTRY_LIMIT = 140
PAINT_CHUNK = 250


def width_at(z: float) -> float:
    """Outer half-width of the corner legs at height z."""
    if z <= PROFILE[0][0]:
        return PROFILE[0][1]
    for (z0, w0), (z1, w1) in zip(PROFILE, PROFILE[1:]):
        if z <= z1:
            t = (z - z0) / (z1 - z0)
            return w0 + (w1 - w0) * t
    return PROFILE[-1][1]


def leg_width_at(z: float) -> float:
    return max(70.0, 0.20 * width_at(z))


def leg_center(z: float, sx: int, sy: int) -> tuple[float, float, float]:
    lw = leg_width_at(z)
    c = max(40.0, width_at(z) - lw / 2.0)
    return (sx * c, sy * c, z)


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def beam_part(name: str, mat: str, p1, p2, thickness: float) -> dict | None:
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-6:
        return None
    cx, cy, cz = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, (p1[2] + p2[2]) / 2.0)
    # Local X axis -> unit direction (dx, dy, dz); R = Rz(rz) * Ry(ry) * Rx(0).
    ry = math.degrees(math.asin(clamp(-dz / length, -1.0, 1.0)))
    horizontal = math.hypot(dx, dy)
    rz = math.degrees(math.atan2(dy, dx)) if horizontal > 1e-9 else 0.0
    t = max(0.1, thickness)
    return {
        "name": name,
        "mat": mat,
        "kind": "beam",
        "position": [cx - length / 2.0, cy - t / 2.0, cz - t / 2.0],
        "dimensions": [length, t, t],
        "rotation": [0.0, ry, rz],
    }


def box_part(name: str, mat: str, x0: float, y0: float, z0: float,
             sx: float, sy: float, sz: float) -> dict:
    return {
        "name": name,
        "mat": mat,
        "kind": "cube",
        "position": [x0, y0, z0],
        "dimensions": [sx, sy, sz],
    }


def centered_box_part(name: str, mat: str, cx: float, cy: float, cz: float,
                      sx: float, sy: float, sz: float) -> dict:
    return box_part(name, mat, cx - sx / 2.0, cy - sy / 2.0, cz - sz / 2.0, sx, sy, sz)


def cylinder_part(name: str, mat: str, cx: float, cy: float, z0: float,
                  diameter: float, height: float, segments: int = 24) -> dict:
    return {
        "name": name,
        "mat": mat,
        "kind": "cylinder",
        "position": [cx - diameter / 2.0, cy - diameter / 2.0, z0],
        "dimensions": [diameter, 0.0, height],
        "segments": segments,
    }


def cone_part(name: str, mat: str, cx: float, cy: float, z0: float,
              diameter: float, height: float, segments: int = 24) -> dict:
    return {
        "name": name,
        "mat": mat,
        "kind": "cone",
        "position": [cx - diameter / 2.0, cy - diameter / 2.0, z0],
        "dimensions": [diameter, 0.0, height],
        "segments": segments,
    }


def subdivide_profile(z_start: float, z_end: float, breakpoints: list[float],
                      max_step: float) -> list[float]:
    knots = [z_start] + [z for z in breakpoints if z_start < z < z_end] + [z_end]
    result = [knots[0]]
    for a, b in zip(knots, knots[1:]):
        n = max(1, int(math.ceil((b - a) / max_step)))
        for k in range(1, n + 1):
            result.append(a + (b - a) * k / n)
    return result


class Builder:
    def __init__(self, level: str):
        self.level = level
        self.counter = 0

    def _name(self, tag: str) -> str:
        self.counter += 1
        return f"Eiffel_{self.level}_{tag}_{self.counter:05d}"

    def box(self, tag: str, mat: str, x0, y0, z0, sx, sy, sz) -> dict:
        return box_part(self._name(tag), mat, x0, y0, z0, sx, sy, sz)

    def cbox(self, tag: str, mat: str, cx, cy, cz, sx, sy, sz) -> dict:
        return centered_box_part(self._name(tag), mat, cx, cy, cz, sx, sy, sz)

    def beam(self, tag: str, mat: str, p1, p2, thickness: float) -> dict | None:
        return beam_part(self._name(tag), mat, p1, p2, thickness)

    def cylinder(self, tag: str, mat: str, cx, cy, z0, diameter, height, segments=24) -> dict:
        return cylinder_part(self._name(tag), mat, cx, cy, z0, diameter, height, segments)

    def cone(self, tag: str, mat: str, cx, cy, z0, diameter, height, segments=24) -> dict:
        return cone_part(self._name(tag), mat, cx, cy, z0, diameter, height, segments)


# ---------------------------------------------------------------------------
# Parts generators
# ---------------------------------------------------------------------------
def add_legs_solid(b: Builder, levels: list[float], mat: str) -> list[dict]:
    parts = []
    for sx in (1, -1):
        for sy in (1, -1):
            for i in range(len(levels) - 1):
                z0, z1 = levels[i], levels[i + 1]
                p0 = leg_center(z0, sx, sy)
                p1 = leg_center(z1, sx, sy)
                t = (leg_width_at(z0) + leg_width_at(z1)) / 2.0 * 0.88
                part = b.beam("leg", mat, p0, p1, t)
                if part:
                    parts.append(part)
    return parts


def leg_chord_point(z: float, sx: int, sy: int, ox: int, oy: int) -> tuple[float, float, float]:
    cx, cy, _ = leg_center(z, sx, sy)
    half = leg_width_at(z) / 2.0
    return (cx + ox * half, cy + oy * half, z)


def add_legs_lattice(b: Builder, levels: list[float], with_ties: bool,
                     all_faces: bool) -> list[dict]:
    """Four chords per leg plus X-bracing (and optional ties on every level)."""
    parts = []
    signs = [(1, 1), (1, -1), (-1, -1), (-1, 1)]
    for sx in (1, -1):
        for sy in (1, -1):
            for i in range(len(levels) - 1):
                z0, z1 = levels[i], levels[i + 1]
                lw0, lw1 = leg_width_at(z0), leg_width_at(z1)
                t_chord = clamp((lw0 + lw1) / 2.0 * 0.11, 28.0, 110.0)
                t_brace = clamp((lw0 + lw1) / 2.0 * 0.045, 14.0, 32.0)
                t_tie = clamp((lw0 + lw1) / 2.0 * 0.045, 14.0, 30.0)

                # 4 corner chords
                for ox, oy in signs:
                    p0 = leg_chord_point(z0, sx, sy, ox, oy)
                    p1 = leg_chord_point(z1, sx, sy, ox, oy)
                    part = b.beam("chord", "Eiffel_Iron", p0, p1, t_chord)
                    if part:
                        parts.append(part)

                # X-bracing: outer faces at least, all four faces in high detail
                faces = []
                # x-constant faces: ox = +1 (outer when sx=+1), ox = -1 (inner)
                for ox in (1, -1):
                    if ox == sx or all_faces:
                        faces.append(("x", ox))
                for oy in (1, -1):
                    if oy == sy or all_faces:
                        faces.append(("y", oy))
                for plane, side in faces:
                    if plane == "x":
                        a0 = leg_chord_point(z0, sx, sy, side, -1)
                        a1 = leg_chord_point(z1, sx, sy, side, 1)
                        b0 = leg_chord_point(z0, sx, sy, side, 1)
                        b1 = leg_chord_point(z1, sx, sy, side, -1)
                    else:
                        a0 = leg_chord_point(z0, sx, sy, -1, side)
                        a1 = leg_chord_point(z1, sx, sy, 1, side)
                        b0 = leg_chord_point(z0, sx, sy, 1, side)
                        b1 = leg_chord_point(z1, sx, sy, -1, side)
                    for p0, p1 in ((a0, a1), (b0, b1)):
                        part = b.beam("brace", "Eiffel_Bracing", p0, p1, t_brace)
                        if part:
                            parts.append(part)

                if with_ties:
                    for ox, oy in signs:
                        # horizontal tie from this chord to the next around the section
                        p0 = leg_chord_point(z1, sx, sy, ox, oy)
                        if (ox, oy) == (1, 1):
                            ox2, oy2 = 1, -1
                        elif (ox, oy) == (1, -1):
                            ox2, oy2 = -1, -1
                        elif (ox, oy) == (-1, -1):
                            ox2, oy2 = -1, 1
                        else:
                            ox2, oy2 = 1, 1
                        p1 = leg_chord_point(z1, sx, sy, ox2, oy2)
                        part = b.beam("tie", "Eiffel_Bracing", p0, p1, t_tie)
                        if part:
                            parts.append(part)
    return parts


def add_pedestals(b: Builder, levels: int = 1) -> list[dict]:
    parts = []
    for sx in (1, -1):
        for sy in (1, -1):
            cx, cy, _ = leg_center(0.0, sx, sy)
            if levels >= 2:
                parts.append(b.cbox("pedestal", "Eiffel_Stone", cx, cy, 300.0, 2100.0, 2100.0, 600.0))
                parts.append(b.cbox("pedestal", "Eiffel_Stone", cx, cy, 690.0, 1700.0, 1700.0, 180.0))
            else:
                parts.append(b.cbox("pedestal", "Eiffel_Stone", cx, cy, 250.0, 1700.0, 1700.0, 500.0))
    return parts


def add_platform(b: Builder, z: float, scale: float, thickness: float,
                 posts_per_side: int, with_frame: bool, with_rails: bool,
                 with_underframe: bool = False) -> list[dict]:
    parts = []
    half = width_at(z) * scale
    parts.append(b.cbox("deck", "Eiffel_Deck", 0.0, 0.0, z, 2 * half, 2 * half, thickness))
    top_z = z + thickness / 2.0
    if with_frame:
        fw = 140.0
        fz = z - thickness / 2.0 - fw / 2.0
        for sign in (1, -1):
            parts.append(b.box("girder", "Eiffel_Iron", -half, sign * half - fw / 2.0, fz, 2 * half, fw, fw))
            parts.append(b.box("girder", "Eiffel_Iron", sign * half - fw / 2.0, -half, fz, fw, 2 * half, fw))
    if with_underframe:
        # a few radial beams under the deck
        n = 4
        for k in range(n):
            ang = math.pi / n * k
            x = math.cos(ang) * half * 0.95
            y = math.sin(ang) * half * 0.95
            part = b.beam("underbeam", "Eiffel_Iron", (-x, -y, z - thickness / 2.0),
                          (x, y, z - thickness / 2.0), 80.0)
            if part:
                parts.append(part)
    if with_rails:
        post = 55.0
        rail_h = 520.0
        rail_t = 50.0
        n = posts_per_side
        for sign in (1, -1):
            y = sign * (half - 80.0)
            for k in range(n):
                x = -half + 160.0 + (2 * half - 320.0) * k / max(1, n - 1)
                parts.append(b.box("post", "Eiffel_Bracing", x - post / 2.0, y - post / 2.0,
                                   top_z, post, post, rail_h))
            parts.append(b.box("rail", "Eiffel_Bracing", -half + 80.0, y - rail_t / 2.0,
                               top_z + rail_h - 25.0, 2 * half - 160.0, rail_t, 50.0))
            x = sign * (half - 80.0)
            for k in range(n):
                yy = -half + 160.0 + (2 * half - 320.0) * k / max(1, n - 1)
                parts.append(b.box("post", "Eiffel_Bracing", x - post / 2.0, yy - post / 2.0,
                                   top_z, post, post, rail_h))
            parts.append(b.box("rail", "Eiffel_Bracing", x - rail_t / 2.0, -half + 80.0,
                               top_z + rail_h - 25.0, rail_t, 2 * half - 160.0, 50.0))
    return parts


def add_arches(b: Builder, segments: int, thickness: float, concentric: bool = False) -> list[dict]:
    parts = []
    w0 = width_at(0.0)
    c0 = w0 - leg_width_at(0.0) / 2.0
    D = w0 * 0.94
    arches = [(c0, 420.0, 3900.0)]
    if concentric:
        arches.append((c0 * 0.86, 520.0, 3250.0))
    for span, z_base, rise in arches:
        for t in range(segments):
            a0 = math.pi * t / segments
            a1 = math.pi * (t + 1) / segments
            x0, x1 = -span * math.cos(a0), -span * math.cos(a1)
            z0, z1 = z_base + rise * math.sin(a0), z_base + rise * math.sin(a1)
            # front/back faces (y), then left/right faces (x)
            for sign in (1, -1):
                y = sign * D
                for p0, p1 in (((x0, y, z0), (x1, y, z1)),
                               ((y, x0, z0), (y, x1, z1))):
                    part = b.beam("arch", "Eiffel_Stone", p0, p1, thickness)
                    if part:
                        parts.append(part)
    return parts


def add_top_spire(b: Builder, ornate: bool) -> list[dict]:
    parts = []
    # lantern cylinder + cone roof + antenna
    if ornate:
        # small colonnade under the lantern
        for sx in (1, -1):
            for sy in (1, -1):
                parts.append(b.cylinder("topcol", "Eiffel_Gold", sx * 190.0, sy * 190.0,
                                        30080.0, 46.0, 880.0, 8))
        for k in range(4):
            a = math.pi / 2 * k
            p0 = (math.cos(a) * 190.0, math.sin(a) * 190.0, 30120.0)
            p1 = (math.cos(a) * 190.0, math.sin(a) * 190.0, 30920.0)
            # ring beams
            a2 = a + math.pi / 2
            q = (math.cos(a2) * 190.0, math.sin(a2) * 190.0, p1[2])
            part = b.beam("topring", "Eiffel_Gold", p0, q, 28.0)
            if part:
                parts.append(part)
        parts.append(b.cylinder("lantern", "Eiffel_Gold", 0.0, 0.0, 30960.0, 520.0, 1050.0, 24))
        parts.append(b.cone("roof", "Eiffel_Gold", 0.0, 0.0, 32010.0, 620.0, 990.0, 24))
        parts.append(b.cylinder("antenna", "Eiffel_Bracing", 0.0, 0.0, 32600.0, 42.0, 400.0, 12))
    else:
        parts.append(b.cylinder("lantern", "Eiffel_Gold", 0.0, 0.0, 30060.0, 460.0, 1000.0, 20))
        parts.append(b.cone("roof", "Eiffel_Gold", 0.0, 0.0, 31060.0, 560.0, 1400.0, 20))
        parts.append(b.cylinder("antenna", "Eiffel_Bracing", 0.0, 0.0, 32200.0, 46.0, 800.0, 12))
    return parts


def generate_low() -> list[tuple[str, list[dict]]]:
    b = Builder("low")
    phases = []
    phases.append(("legs", add_legs_solid(b, [0.0, 5700.0, 11500.0, 27600.0, 30000.0], "Eiffel_Iron")))
    phases.append(("pedestals", add_pedestals(b, levels=1)))
    decks = []
    decks += add_platform(b, 5700.0, 1.20, 220.0, 0, with_frame=False, with_rails=False)
    decks += add_platform(b, 11500.0, 1.25, 180.0, 0, with_frame=False, with_rails=False)
    decks += add_platform(b, 27600.0, 1.70, 140.0, 0, with_frame=False, with_rails=False)
    decks += add_platform(b, 30000.0, 1.70, 120.0, 0, with_frame=False, with_rails=False)
    phases.append(("platforms", decks))
    phases.append(("spire", add_top_spire(b, ornate=False)))
    return phases


def generate_medium() -> list[tuple[str, list[dict]]]:
    b = Builder("medium")
    phases = []
    levels = [0.0, 2850.0, 5700.0, 8600.0, 11500.0, 14300.0, 17000.0,
              19800.0, 22500.0, 25200.0, 27600.0, 28800.0, 30000.0]
    phases.append(("legs", add_legs_lattice(b, levels, with_ties=True, all_faces=False)))
    phases.append(("pedestals", add_pedestals(b, levels=2)))
    phases.append(("arches", add_arches(b, segments=10, thickness=140.0, concentric=False)))
    decks = []
    decks += add_platform(b, 5700.0, 1.18, 240.0, 6, True, True, True)
    decks += add_platform(b, 11500.0, 1.25, 190.0, 4, True, True, False)
    decks += add_platform(b, 27600.0, 1.75, 150.0, 3, True, True, False)
    decks += add_platform(b, 30000.0, 1.80, 130.0, 2, True, True, False)
    phases.append(("platforms", decks))
    phases.append(("spire", add_top_spire(b, ornate=False)))
    return phases


def generate_high() -> list[tuple[str, list[dict]]]:
    b = Builder("high")
    phases = []
    levels = subdivide_profile(0.0, 30000.0, [5700.0, 11500.0, 17000.0, 22000.0, 27600.0], 1600.0)
    phases.append(("legs", add_legs_lattice(b, levels, with_ties=True, all_faces=True)))
    phases.append(("pedestals", add_pedestals(b, levels=2)))
    phases.append(("arches", add_arches(b, segments=16, thickness=150.0, concentric=True)))
    decks = []
    decks += add_platform(b, 5700.0, 1.18, 240.0, 12, True, True, True)
    decks += add_platform(b, 11500.0, 1.25, 190.0, 8, True, True, True)
    decks += add_platform(b, 27600.0, 1.75, 150.0, 6, True, True, False)
    decks += add_platform(b, 30000.0, 1.80, 130.0, 4, True, True, False)
    phases.append(("platforms", decks))
    phases.append(("spire", add_top_spire(b, ornate=True)))
    return phases


GENERATORS = {"low": generate_low, "medium": generate_medium, "high": generate_high}
PHASE_LABELS = {
    "legs": "Ноги (решётка/балки)",
    "pedestals": "Пьедесталы",
    "arches": "Арки",
    "platforms": "Площадки, ограждения",
    "spire": "Шпиль/фонарь",
}


# ---------------------------------------------------------------------------
# MCP runner
# ---------------------------------------------------------------------------
class Bench:
    def __init__(self):
        self.calls: list[tuple[str, str, float, bool, str | None]] = []
        self.errors: list[str] = []
        self.phase = "setup"

    async def call(self, conn, tool, args):
        started = time.perf_counter()
        try:
            result = await conn.send_command(tool, args)
            elapsed = time.perf_counter() - started
            text = ""
            content = result.get("content") if isinstance(result, dict) else None
            if isinstance(content, list) and content and isinstance(content[0], dict):
                text = content[0].get("text", "")
            try:
                payload = json.loads(text)
            except (TypeError, json.JSONDecodeError):
                payload = text
            self.calls.append((self.phase, tool, elapsed, True, None))
            return payload, elapsed
        except Exception as exc:  # noqa: BLE001
            elapsed = time.perf_counter() - started
            self.calls.append((self.phase, tool, elapsed, False, str(exc)))
            self.errors.append(f"{self.phase}/{tool}: {exc}")
            raise


def _extract_id(payload):
    if isinstance(payload, dict) and "id" in payload:
        return payload["id"]
    raise ValueError(f"no id in response: {payload!r}")


def _json_from_ruby(text) -> dict:
    if isinstance(text, dict):
        return text
    if isinstance(text, str):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}
    return {"raw": text}


async def new_empty_model(b: Bench, conn, level: str) -> dict:
    b.phase = "lifecycle"
    code = r'''
require 'json'
ok = Sketchup.file_new
m = Sketchup.active_model
m.start_operation("Clear template", true)
m.entities.clear!
m.commit_operation
{ok: ok, title: m.title, path: m.path, entities: m.entities.length}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    return _json_from_ruby(res)


async def save_model(b: Bench, conn, path: str) -> dict:
    b.phase = "save"
    safe = path.replace("\\", "/")
    code = f'''
require 'json'
m = Sketchup.active_model
ok = m.save("{safe}")
{{ok: ok, path: m.path, modified: m.modified?, entities: m.entities.length}}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    return _json_from_ruby(res)


async def render_png(b: Bench, conn, path: str, width: int = 1400, height: int = 1000) -> dict:
    b.phase = "screenshot"
    safe = path.replace("\\", "/")
    code = f'''
require 'json'
m = Sketchup.active_model
bb = Geom::BoundingBox.new
m.entities.each {{ |e| bb.add(e.bounds) if e.respond_to?(:bounds) && e.bounds.valid? }}
center = bb.center
diag = bb.diagonal
v = Geom::Vector3d.new(0.8, -1.7, 0.45)
v.length = diag * 1.95
cam = Sketchup::Camera.new(center + v, center, Geom::Vector3d.new(0, 0, 1))
cam.perspective = true
cam.fov = 35
m.active_view.camera = cam
m.selection.clear
m.active_view.refresh
ok = m.active_view.write_image(filename: "{safe}", width: {width}, height: {height}, antialias: true)
{{ok: ok, width: {width}, height: {height}, entities: m.entities.length,
  bbox_min: [bb.min.x.to_mm, bb.min.y.to_mm, bb.min.z.to_mm],
  bbox_max: [bb.max.x.to_mm, bb.max.y.to_mm, bb.max.z.to_mm]}}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    return _json_from_ruby(res)


def part_to_entries(part: dict, as_name: str) -> list[dict]:
    kind = part["kind"]
    create_type = "cube" if kind == "beam" else kind
    create = {
        "tool": "create_component",
        "as": as_name,
        "arguments": {
            "type": create_type,
            "position": [round(v, 4) for v in part["position"]],
            "dimensions": [round(v, 4) for v in part["dimensions"]],
            "name": part["name"],
        },
    }
    if kind in ("cylinder", "cone") and "segments" in part:
        create["arguments"]["segments"] = int(part["segments"])
    entries = [create]
    if kind == "beam":
        entries.append({
            "tool": "transform_entities",
            "arguments": {
                "ids": [{"$ref": f"{as_name}.id"}],
                "rotation": [round(v, 4) for v in part["rotation"]],
            },
        })
    return entries


async def build_phase(b: Bench, conn, level: str, phase_name: str, parts: list[dict],
                      created: list[dict], stats: dict) -> None:
    """Send parts in batches; record timing of the whole phase, not per chunk."""
    b.phase = phase_name
    started = time.perf_counter()
    pending_entries: list[dict] = []
    pending_meta: list[tuple[str, str]] = []  # per entry: ("create"/"transform", material)

    async def flush():
        nonlocal pending_entries, pending_meta
        if not pending_entries:
            return
        res, dt = await b.call(conn, "batch", {"calls": pending_entries})
        stats["batches"] += 1
        stats["inner_calls"] += len(pending_entries)
        if not isinstance(res, dict) or res.get("ok") is not True:
            raise RuntimeError(f"batch failed: {res!r}")
        results = res.get("results", [])
        if len(results) != len(pending_entries):
            raise RuntimeError(f"batch result count {len(results)} != {len(pending_entries)}")
        for entry, meta, out in zip(pending_entries, pending_meta, results):
            if not out.get("ok"):
                raise RuntimeError(f"batch inner call failed: {entry['tool']} -> {out!r}")
            if meta[0] == "create":
                payload = out.get("result")
                if not isinstance(payload, dict) or "id" not in payload:
                    raise RuntimeError(f"no id in batch create result: {out!r}")
                created.append({"id": payload["id"], "mat": meta[1], "name": payload.get("name")})
        pending_entries = []
        pending_meta = []

    idx = 0
    for part in parts:
        idx += 1
        as_name = f"{phase_name}_{idx}"
        entries = part_to_entries(part, as_name)
        if len(pending_entries) + len(entries) > BATCH_ENTRY_LIMIT:
            await flush()
        for e in entries:
            pending_entries.append(e)
            pending_meta.append(("create" if e["tool"] == "create_component" else "transform",
                                 part["mat"]))
    await flush()
    elapsed = time.perf_counter() - started
    stats["phase_seconds"][phase_name] = elapsed
    stats["phase_parts"][phase_name] = len(parts)


async def paint_materials(b: Bench, conn, created: list[dict]) -> dict:
    b.phase = "materials"
    started = time.perf_counter()
    create_t = 0.0
    for name, color in MATERIALS:
        _, dt = await b.call(conn, "create_material", {"name": name, "color": color})
        create_t += dt
    paint_t = 0.0
    painted = 0
    for i in range(0, len(created), PAINT_CHUNK):
        chunk = created[i:i + PAINT_CHUNK]
        calls = [{"tool": "set_material", "arguments": {"id": str(c["id"]), "material": c["mat"]}}
                 for c in chunk]
        res, dt = await b.call(conn, "batch", {"calls": calls})
        paint_t += dt
        if not isinstance(res, dict) or res.get("ok") is not True:
            raise RuntimeError(f"paint batch failed: {res!r}")
        painted += len(chunk)
    total = time.perf_counter() - started
    return {"seconds": total, "create_seconds": create_t, "paint_seconds": paint_t,
            "painted": painted, "materials": [m[0] for m in MATERIALS]}


async def build_level(conn, level: str, out_dir: Path) -> dict:
    b = Bench()
    phases = GENERATORS[level]()
    total_parts = sum(len(parts) for _, parts in phases)

    new_info = await new_empty_model(b, conn, level)
    info0, _ = await b.call(conn, "get_model_info", {})

    created: list[dict] = []
    stats = {"batches": 0, "inner_calls": 0, "phase_seconds": {}, "phase_parts": {}}
    geom_start = time.perf_counter()
    for phase_name, parts in phases:
        await build_phase(b, conn, level, phase_name, parts, created, stats)
    geom_elapsed = time.perf_counter() - geom_start

    info1, _ = await b.call(conn, "get_model_info", {})
    material_stats = await paint_materials(b, conn, created)
    info2, _ = await b.call(conn, "get_model_info", {})

    skp_path = out_dir / f"eiffel-{level}.skp"
    png_path = out_dir / f"eiffel-{level}.png"
    save_info = await save_model(b, conn, str(skp_path))
    shot_info = await render_png(b, conn, str(png_path))
    info3, _ = await b.call(conn, "get_model_info", {})

    return {
        "level": level,
        "parts_planned": total_parts,
        "parts_created": len(created),
        "geometry_seconds": round(geom_elapsed, 3),
        "ms_per_part": round(geom_elapsed / max(1, total_parts) * 1000.0, 2),
        "batches": stats["batches"],
        "inner_calls": stats["inner_calls"],
        "phase_seconds": {k: round(v, 3) for k, v in stats["phase_seconds"].items()},
        "phase_parts": stats["phase_parts"],
        "materials": material_stats,
        "new_model": new_info,
        "model_before": {"path": info0.get("path"), "entities": info0.get("entity_count")},
        "model_after_geometry": {"entities": info1.get("entity_count")},
        "model_after_materials": {"entities": info2.get("entity_count")},
        "save": save_info,
        "screenshot": shot_info,
        "model_final": {
            "path": info3.get("path"),
            "title": info3.get("title"),
            "entities": info3.get("entity_count"),
            "bbox_mm": info3.get("bounding_box_mm"),
        },
        "skp_path": str(skp_path),
        "png_path": str(png_path),
        "skp_bytes": skp_path.stat().st_size if skp_path.exists() else None,
        "png_bytes": png_path.stat().st_size if png_path.exists() else None,
        "errors": list(b.errors),
        "calls": [
            {"phase": ph, "tool": tool, "seconds": round(dt, 3), "ok": ok, "error": err}
            for ph, tool, dt, ok, err in b.calls
        ],
    }


async def main_async(args):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    levels = [x.strip() for x in args.levels.split(",") if x.strip()]
    conn = await get_connection()
    results = []
    try:
        for level in levels:
            print(f"=== level: {level} ===", flush=True)
            res = await build_level(conn, level, out_dir)
            results.append(res)
            print(json.dumps({k: v for k, v in res.items() if k != "calls"},
                             ensure_ascii=False, indent=2), flush=True)
    finally:
        await close_connection()

    payload = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}
    results_path = Path(args.results) if args.results else out_dir / "results.json"
    results_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Results written: {results_path}")
    ok = all(not r["errors"] for r in results)
    return 0 if ok else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", default="low,medium,high")
    parser.add_argument("--out-dir", default="C:/skwork/landmarks")
    parser.add_argument("--results", default=None)
    args = parser.parse_args()
    try:
        return asyncio.run(main_async(args))
    except (ConnectionError, OSError) as exc:
        print(f"SketchUp unreachable: {exc}", file=sys.stderr)
        return 2
    except SketchUpError as exc:
        print(f"SketchUp error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
