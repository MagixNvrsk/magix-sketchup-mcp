#!/usr/bin/env python
"""Pure-Python solid-modeling helpers for non-overlapping construction.

These helpers implement the geometry rules in ``knowledge/solid_modeling.md``:
monolithic volumes, disjoint mortar joints, exact hip-roof polygons and true
wedge-shaped brick arch voussoirs. They return plain coordinates/polygons
(millimetres) and perform no SketchUp calls, so they can be unit-tested and
used by generators before issuing typed MCP operations.
"""
from __future__ import annotations

import math
from typing import Iterable

Point2 = tuple[float, float]
Point3 = tuple[float, float, float]


# ---------------------------------------------------------------------------
# 2D polygon helpers
# ---------------------------------------------------------------------------
def polygon_area(points: Iterable[Point2]) -> float:
    """Absolute area of a simple 2D polygon."""
    pts = list(points)
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def _signed_area(points: list[Point2]) -> float:
    s = 0.0
    for i in range(len(points)):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % len(points)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def _ccw(points: list[Point2]) -> list[Point2]:
    return points if _signed_area(points) >= 0 else list(reversed(points))


def clip_polygon_to_convex(subject: Iterable[Point2], clip: Iterable[Point2]) -> list[Point2]:
    """Sutherland-Hodgman clipping of ``subject`` by a convex CCW polygon."""
    output = list(subject)
    clipper = _ccw(list(clip))
    if len(output) < 3 or len(clipper) < 3:
        return []

    def inside(p: Point2, a: Point2, b: Point2) -> bool:
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= -1e-9

    def intersection(p1: Point2, p2: Point2, a: Point2, b: Point2) -> Point2:
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = a
        x4, y4 = b
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-12:
            return p2
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        return x1 + t * (x2 - x1), y1 + t * (y2 - y1)

    for i in range(len(clipper)):
        a = clipper[i]
        b = clipper[(i + 1) % len(clipper)]
        if not output:
            return []
        inp = output
        output = []
        prev = inp[-1]
        for cur in inp:
            cur_in = inside(cur, a, b)
            prev_in = inside(prev, a, b)
            if cur_in:
                if not prev_in:
                    output.append(intersection(prev, cur, a, b))
                output.append(cur)
            elif prev_in:
                output.append(intersection(prev, cur, a, b))
            prev = cur
    return output


def clip_polygon_to_strip(polygon: Iterable[Point2], axis: str, lo: float, hi: float) -> list[Point2]:
    """Clip a polygon to a strip along X or Y (used for roof courses/battens)."""
    pts = list(polygon)
    if not pts:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if axis == "y":
        rect = [(min(xs) - 1.0, lo), (max(xs) + 1.0, lo), (max(xs) + 1.0, hi), (min(xs) - 1.0, hi)]
    elif axis == "x":
        rect = [(lo, min(ys) - 1.0), (hi, min(ys) - 1.0), (hi, max(ys) + 1.0), (lo, max(ys) + 1.0)]
    else:
        raise ValueError("axis must be 'x' or 'y'")
    return clip_polygon_to_convex(pts, rect)


# ---------------------------------------------------------------------------
# Hip roof: exact plan faces, 3D faces, partition into clipped courses
# ---------------------------------------------------------------------------
def roof_plan_faces(half_a: float, half_b: float, ridge_half: float | None = None) -> dict[str, list[Point2]]:
    """Plan polygons of an equal-pitch hip roof, CCW in the XY plane.

    Outer rectangle is [-half_a, half_a] x [-half_b, half_b]; ridge is the
    segment [-ridge_half, ridge_half] on y=0. For equal pitch the ridge half
    length is ``half_a - half_b``.
    """
    if half_a <= half_b or half_b <= 0:
        raise ValueError("require half_a > half_b > 0 for a hip roof with a ridge")
    r = half_a - half_b if ridge_half is None else float(ridge_half)
    if abs(r - (half_a - half_b)) > 0.1:
        raise ValueError("equal-pitch hip roof requires ridge_half = half_a - half_b")
    a, b = float(half_a), float(half_b)
    return {
        "front": [(-a, -b), (a, -b), (r, 0.0), (-r, 0.0)],
        "back": [(-r, 0.0), (r, 0.0), (a, b), (-a, b)],
        "left": [(-a, -b), (-r, 0.0), (-a, b)],
        "right": [(a, -b), (a, b), (r, 0.0)],
    }


def roof_surface_z(x: float, y: float, half_a: float, half_b: float,
                   pitch_deg: float, eave_z: float) -> float:
    """Elevation of the outer roof plane of an equal-pitch hip roof."""
    if abs(x) > half_a + 1e-6 or abs(y) > half_b + 1e-6:
        raise ValueError("point outside roof plan")
    pitch = math.tan(math.radians(pitch_deg))
    run = min(half_b - abs(y), half_a - abs(x))
    return eave_z + max(0.0, run) * pitch


def roof_face_polygons_3d(half_a: float, half_b: float, pitch_deg: float,
                          eave_z: float, ridge_half: float | None = None) -> dict[str, list[Point3]]:
    """3D outer-surface polygons of all four hip-roof faces."""
    faces = roof_plan_faces(half_a, half_b, ridge_half)
    return {
        name: [(x, y, roof_surface_z(x, y, half_a, half_b, pitch_deg, eave_z)) for x, y in poly]
        for name, poly in faces.items()
    }


def roof_clipped_courses(face_plan: list[Point2], n_courses: int, axis: str | None = None) -> list[list[Point2]]:
    """Split a roof face into non-overlapping strips clipped to its polygon.

    For front/back trapezoids the default axis is 'y' (down-slope); for hip
    triangles choose 'x' explicitly. The returned polygons partition the face
    (sum of areas equals face area, no overlaps/gaps).
    """
    if n_courses < 1:
        raise ValueError("n_courses must be >= 1")
    pts = list(face_plan)
    if not pts:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if axis is None:
        # tallest span: use the larger plan extent as the course direction for triangles
        axis = "y" if (max(ys) - min(ys)) >= (max(xs) - min(xs)) else "x"
    lo, hi = (min(ys), max(ys)) if axis == "y" else (min(xs), max(xs))
    step = (hi - lo) / n_courses
    courses = []
    for i in range(n_courses):
        a = lo + i * step
        b = lo + (i + 1) * step
        poly = clip_polygon_to_strip(pts, axis, a, b)
        if len(poly) >= 3 and polygon_area(poly) > 1e-6:
            courses.append(poly)
    return courses


# ---------------------------------------------------------------------------
# Brick arch: true annular-sector voussoirs
# ---------------------------------------------------------------------------
def arch_voussoirs(half_span: float, rise: float, ring_depth: float, wall_depth: float,
                   count: int | None = None, joint_mm: float | None = None,
                   segments: int = 4, keystone_extra_mm: float = 25.0,
                   keystone: bool = True) -> list[dict]:
    """True wedge-shaped segmental-arch voussoirs (no overlaps).

    Parameters are mm. ``joint_mm`` is the joint width measured on the
    mid-radius; if ``count`` is None an odd count is chosen for ~150-170 mm
    wide voussoirs. Coordinates are local XZ: x around the arch center, z
    relative to the springing line (z=0 at the springing points).
    Each returned polygon is ordered CCW in XZ and is extruded along Y by
    ``wall_depth``.
    """
    if half_span <= 0 or rise <= 0 or ring_depth <= 0 or wall_depth <= 0:
        raise ValueError("arch dimensions must be positive")
    if segments < 2:
        raise ValueError("segments must be >= 2")
    joint = 8.0 if joint_mm is None else float(joint_mm)
    if joint < 0:
        raise ValueError("joint_mm must be >= 0")
    radius = (half_span * half_span + rise * rise) / (2.0 * rise)
    z_center = rise - radius
    alpha = math.asin(min(1.0, half_span / radius))
    arc_len = 2.0 * radius * alpha
    mid_radius = radius + ring_depth / 2.0
    if count is None:
        count = max(5, int(round(arc_len / 160.0)))
        if count % 2 == 0:
            count += 1
    count = int(count)
    if count < 3 or count % 2 == 0:
        raise ValueError("count must be an odd number >= 3 (keystone in the middle)")
    if keystone and not (0 < keystone_extra_mm):
        raise ValueError("keystone_extra_mm must be positive when keystone is enabled")
    delta = joint / mid_radius
    total = 2.0 * alpha
    if count * delta >= total:
        raise ValueError("joints too wide for this arch/count")
    angle_brick = (total - (count - 1) * delta) / count
    result = []
    for i in range(count):
        t0 = -alpha + i * (angle_brick + delta)
        t1 = t0 + angle_brick
        is_key = keystone and i == count // 2
        r_out = radius + ring_depth + (keystone_extra_mm if is_key else 0.0)
        inner = []
        for k in range(segments + 1):
            t = t0 + (t1 - t0) * k / segments
            inner.append((radius * math.sin(t), z_center + radius * math.cos(t)))
        outer = []
        for k in range(segments + 1):
            t = t1 - (t1 - t0) * k / segments
            outer.append((r_out * math.sin(t), z_center + r_out * math.cos(t)))
        polygon = inner + outer
        result.append({
            "index": i,
            "kind": "keystone" if is_key else "voussoir",
            "theta0_deg": math.degrees(t0),
            "theta1_deg": math.degrees(t1),
            "polygon_xz": polygon,
            "depth_y": float(wall_depth),
            "inner_radius": radius,
            "outer_radius": r_out,
            "z_center": z_center,
            "mid_radius": mid_radius,
            "joint_angle_deg": math.degrees(delta),
            "joint_mid_mm": joint,
        })
    return result


# ---------------------------------------------------------------------------
# Running-bond brick layout with disjoint mortar joints
# ---------------------------------------------------------------------------
def _overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def running_bond_layout(start: float, end: float, z0: float, courses: int,
                        brick_length: float = 250.0, brick_height: float = 65.0,
                        joint: float = 10.0, half_bond: bool = True) -> dict:
    """Straight running-bond wall: brick boxes + disjoint mortar joint boxes.

    Returns lists of axis-aligned rectangles in wall coordinates:
    ``bricks`` and ``joints`` each with x0,x1,z0,z1 (no opening handling;
    openings should be subtracted by CSG after layout or layout split into
    solid panels around them).
    """
    if end <= start or courses < 1 or brick_length <= 0 or brick_height <= 0 or joint < 0:
        raise ValueError("invalid wall layout parameters")
    bricks: list[dict] = []
    joints: list[dict] = []
    pitch = brick_height + joint
    for ci in range(courses):
        zb = z0 + ci * pitch
        pos = float(start)
        bidx = 0
        while pos < end - 1e-9:
            remaining = end - pos
            if remaining <= brick_length + 1e-9:
                length = remaining
            else:
                length = brick_length
            if bidx == 0 and half_bond and ci % 2 == 1 and remaining > brick_length / 2.0 + joint:
                length = brick_length / 2.0
            # avoid a tiny final sliver: absorb joint + remainder if it fits a brick
            if length < remaining and remaining - length - joint <= brick_length and remaining - length - joint >= 20.0:
                if remaining <= brick_length:
                    length = remaining
            x1 = pos + length
            bricks.append({"kind": "brick", "course": ci, "index": bidx,
                           "x0": pos, "x1": x1, "z0": zb, "z1": zb + brick_height})
            pos = x1
            bidx += 1
            if pos < end - 1e-9:
                jx1 = min(pos + joint, end)
                joints.append({"kind": "joint", "orientation": "vertical", "course": ci,
                               "x0": pos, "x1": jx1, "z0": zb, "z1": zb + brick_height})
                pos = jx1
        if ci < courses - 1:
            joints.append({"kind": "joint", "orientation": "horizontal", "course": ci,
                           "x0": float(start), "x1": float(end),
                           "z0": zb + brick_height, "z1": zb + brick_height + joint})
    return {"bricks": bricks, "joints": joints,
            "width_mm": end - start, "height_mm": courses * brick_height + (courses - 1) * joint}


def layout_overlap_area(a: dict, b: dict) -> float:
    """Intersection area of two axis-aligned wall layout rectangles."""
    dx = _overlap_1d(a["x0"], a["x1"], b["x0"], b["x1"])
    dz = _overlap_1d(a["z0"], a["z1"], b["z0"], b["z1"])
    return dx * dz


# ---------------------------------------------------------------------------
# Monolithic foundation ring
# ---------------------------------------------------------------------------
def monolith_ring_spec(x0: float, y0: float, x1: float, y1: float,
                       thickness: float, height: float, z0: float = 0.0) -> dict:
    """Outer box and inner hole box for one monolithic perimeter plinth ring.

    Build with: create outer box, then boolean difference of the hole box.
    Footings should be unioned to the resulting ring — never left overlapping.
    """
    if x1 <= x0 or y1 <= y0 or thickness <= 0 or height <= 0:
        raise ValueError("invalid ring parameters")
    if 2 * thickness >= (x1 - x0) or 2 * thickness >= (y1 - y0):
        raise ValueError("ring thickness too large for footprint")
    w, d = x1 - x0, y1 - y0
    return {
        "outer": {"position": [x0, y0, z0], "size": [w, d, height]},
        "hole": {"position": [x0 + thickness, y0 + thickness, z0],
                 "size": [w - 2 * thickness, d - 2 * thickness, height]},
        "ring_area_mm2": w * d - (w - 2 * thickness) * (d - 2 * thickness),
        "height_mm": height,
    }
