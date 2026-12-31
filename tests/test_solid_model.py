"""Tests for pure-Python solid modeling helpers (no SketchUp needed)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import solid_model as sm  # noqa: E402


def test_roof_plan_faces_partition_rectangle():
    faces = sm.roof_plan_faces(4100.0, 3000.0)
    areas = {name: sm.polygon_area(poly) for name, poly in faces.items()}
    assert set(faces) == {"front", "back", "left", "right"}
    assert math.isclose(areas["front"], 15_600_000.0, rel_tol=1e-9)
    assert math.isclose(areas["back"], areas["front"], rel_tol=1e-9)
    assert math.isclose(areas["left"], 9_000_000.0, rel_tol=1e-9)
    assert math.isclose(areas["right"], areas["left"], rel_tol=1e-9)
    assert math.isclose(sum(areas.values()), 4 * 4100.0 * 3000.0, rel_tol=1e-9)


def test_roof_surface_elevations_and_3d_faces():
    eave = 3300.0
    pitch = 26.0
    rise = 3000.0 * math.tan(math.radians(pitch))
    assert math.isclose(sm.roof_surface_z(0.0, -3000.0, 4100, 3000, pitch, eave), eave)
    assert math.isclose(sm.roof_surface_z(1100.0, 0.0, 4100, 3000, pitch, eave), eave + rise)
    assert math.isclose(sm.roof_surface_z(0.0, 0.0, 4100, 3000, pitch, eave), eave + rise)
    assert math.isclose(sm.roof_surface_z(4100.0, 0.0, 4100, 3000, pitch, eave), eave)
    faces3d = sm.roof_face_polygons_3d(4100, 3000, pitch, eave)
    for name, pts in faces3d.items():
        assert len(pts) == 4 if name in ("front", "back") else 3
        assert all(len(p) == 3 for p in pts)
    ridge_z = max(p[2] for p in faces3d["back"])
    assert math.isclose(ridge_z, eave + rise, rel_tol=1e-9)


def test_polygon_clipping_and_roof_courses_partition_face():
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    clipped = sm.clip_polygon_to_convex(square, [(5.0, -1.0), (11.0, -1.0), (11.0, 11.0), (5.0, 11.0)])
    assert math.isclose(sm.polygon_area(clipped), 50.0, rel_tol=1e-9)

    front = sm.roof_plan_faces(4100, 3000)["front"]
    face_area = sm.polygon_area(front)
    courses = sm.roof_clipped_courses(front, 8, axis="y")
    assert len(courses) == 8
    total = sum(sm.polygon_area(p) for p in courses)
    assert math.isclose(total, face_area, rel_tol=1e-6)
    # every clipped course stays inside the original face y range
    ys = [y for poly in courses for _x, y in poly]
    assert min(ys) >= -3000.0 - 1e-6 and max(ys) <= 1e-6


def test_arch_voussoirs_are_true_wedges_with_radial_joints():
    joint = 8.0
    voussoirs = sm.arch_voussoirs(405.0, 140.0, 120.0, 100.0, joint_mm=joint, segments=4)
    assert len(voussoirs) % 2 == 1 and len(voussoirs) >= 5
    assert voussoirs[len(voussoirs) // 2]["kind"] == "keystone"
    assert sum(1 for v in voussoirs if v["kind"] == "keystone") == 1
    # angular order and uniform mortar gaps measured at mid radius
    for i, v in enumerate(voussoirs):
        assert v["theta1_deg"] > v["theta0_deg"]
        assert len(v["polygon_xz"]) == 10
        assert sm.polygon_area(v["polygon_xz"]) > 0
        if i:
            prev = voussoirs[i - 1]
            gap = v["theta0_deg"] - prev["theta1_deg"]
            assert gap > 0
            mid_gap = math.radians(gap) * v["mid_radius"]
            assert math.isclose(mid_gap, joint, abs_tol=1e-6)
    # springing points lie at (+/- half_span, 0)
    first_pt = voussoirs[0]["polygon_xz"][0]
    last_pt = voussoirs[-1]["polygon_xz"][4]  # end of last inner arc (segments=4)
    assert math.isclose(first_pt[0], -405.0, abs_tol=1e-6)
    assert math.isclose(first_pt[1], 0.0, abs_tol=1e-6)
    assert math.isclose(last_pt[0], 405.0, abs_tol=1e-6)
    assert math.isclose(last_pt[1], 0.0, abs_tol=1e-6)
    # keystone projects outward (radial extra)
    regular = [v for v in voussoirs if v["kind"] == "voussoir"][0]
    key = voussoirs[len(voussoirs) // 2]
    assert math.isclose(key["outer_radius"] - regular["outer_radius"], 25.0)


def test_arch_rejects_even_count_and_too_wide_joints():
    import pytest
    with pytest.raises(ValueError):
        sm.arch_voussoirs(405.0, 140.0, 120.0, 100.0, count=6)
    with pytest.raises(ValueError):
        sm.arch_voussoirs(405.0, 140.0, 120.0, 100.0, joint_mm=2000.0)


def test_running_bond_layout_fills_wall_without_overlaps():
    layout = sm.running_bond_layout(0.0, 1000.0, 0.0, 4,
                                    brick_length=250.0, brick_height=65.0, joint=10.0)
    bricks, joints = layout["bricks"], layout["joints"]
    assert layout["height_mm"] == 4 * 65.0 + 3 * 10.0
    total_area = sum((b["x1"] - b["x0"]) * (b["z1"] - b["z0"]) for b in bricks)
    total_area += sum((j["x1"] - j["x0"]) * (j["z1"] - j["z0"]) for j in joints)
    assert math.isclose(total_area, 1000.0 * layout["height_mm"], rel_tol=1e-9)
    items = bricks + joints
    for i in range(len(items)):
        a = items[i]
        assert 0.0 <= a["x0"] < a["x1"] <= 1000.0
        assert 0.0 <= a["z0"] < a["z1"] <= layout["height_mm"]
        for j in range(i + 1, len(items)):
            assert sm.layout_overlap_area(a, items[j]) <= 1e-9, (a, items[j])
    assert any(j["orientation"] == "horizontal" for j in joints)
    assert any(j["orientation"] == "vertical" for j in joints)
    assert all(math.isclose(j["z1"] - j["z0"], 10.0) for j in joints if j["orientation"] == "horizontal")
    assert all(math.isclose(j["x1"] - j["x0"], 10.0) for j in joints if j["orientation"] == "vertical")


def test_monolith_ring_spec():
    spec = sm.monolith_ring_spec(0.0, 0.0, 7200.0, 5000.0, 180.0, 450.0)
    assert spec["outer"]["size"] == [7200.0, 5000.0, 450.0]
    assert spec["hole"]["position"] == [180.0, 180.0, 0.0]
    assert spec["hole"]["size"] == [6840.0, 4640.0, 450.0]
    assert spec["ring_area_mm2"] == 7200.0 * 5000.0 - 6840.0 * 4640.0
    assert spec["height_mm"] == 450.0
    import pytest
    with pytest.raises(ValueError):
        sm.monolith_ring_spec(0.0, 0.0, 300.0, 5000.0, 180.0, 450.0)
