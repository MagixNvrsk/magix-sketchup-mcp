"""Unit tests for geometry_check pure helpers (no SketchUp needed)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load_geometry_check():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    path = SCRIPTS / "geometry_check.py"
    spec = importlib.util.spec_from_file_location("geometry_check", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def edge(x0, x1, y0, y1, z0, z1, length=1118.0):
    return {"id": 1, "type": "edge", "length_mm": length,
            "bbox_mm": {"min": [min(x0, x1), min(y0, y1), min(z0, z1)],
                        "max": [max(x0, x1), max(y0, y1), max(z0, z1)]}}


def test_line_from_edge_front_and_back_slopes():
    gc = _load_geometry_check()
    front = edge(0, 0, -3000, -2000, 3250, 3750)
    line = gc.line_from_edge(front)
    assert line == (0.0, -3000.0, 3250.0, -2000.0, 3750.0)
    back = edge(0, 0, 2100, 3000, 3650, 4000)
    line_b = gc.line_from_edge(back)
    # closer to ridge (y=2100) is higher; eave (y=3000) is lower
    assert line_b == (0.0, 2100.0, 4000.0, 3000.0, 3650.0)


def test_roof_bearing_pass_and_floating_fail():
    gc = _load_geometry_check()
    rafter = {"id": "1", "name": "Roof_Rafters__rafter__1",
              "bbox_mm": {"min": [-35, -3000, 3250], "max": [35, -2000, 3750]}}
    supports = [{"name": "Pavilion_Frame__wallplate__1",
                 "bbox_mm": {"min": [-100, -2600, 3430], "max": [100, -2400, 3500]}}]
    good_edges = {"1": [edge(0, 0, -3000, -2000, 3250, 3750)]}
    ok = gc.evaluate_roof_bearing([rafter], supports, good_edges, 5.0)
    assert ok["status"] == "PASS"
    assert ok["data"]["checked"] == 1

    # raise the bottom line by 100 mm: it floats 50+ mm above the plate top
    floating = {"id": "2", "name": "Roof_Rafters__rafter__2",
                "bbox_mm": {"min": [-35, -3000, 3350], "max": [35, -2000, 3850]}}
    bad_edges = {"2": [edge(0, 0, -3000, -2000, 3350, 3850)]}
    bad = gc.evaluate_roof_bearing([floating], supports, bad_edges, 5.0)
    assert bad["status"] == "FAIL"
    assert "floating above plate" in bad["data"]["failures"][0]


def test_roof_bearing_requires_support_crossing():
    gc = _load_geometry_check()
    rafter = {"id": "1", "name": "Roof_Rafters__rafter__1",
              "bbox_mm": {"min": [-35, -3900, 2310], "max": [35, -3100, 2710]}}
    supports = [{"name": "Pavilion_Frame__wallplate__1",
                 "bbox_mm": {"min": [-100, -2600, 3430], "max": [100, -2400, 3500]}}]
    edges = {"1": [edge(0, 0, -3900, -3100, 2310, 2710)]}
    res = gc.evaluate_roof_bearing([rafter], supports, edges, 5.0)
    assert res["status"] == "FAIL"
    assert "no common rafter crosses" in res["detail"]


def test_roof_ridge_ignores_short_cross_edges():
    gc = _load_geometry_check()
    ridge = {"id": "9", "name": "Roof_Rafters__ridge__9",
             "bbox_mm": {"min": [0, -75, 4639], "max": [2200, 75, 4789]}}
    edges = [edge(0, 2200, 0, 0, 4700, 4700, length=2200.0),
             edge(0, 2200, 0, 0, 4800, 4800, length=2200.0),
             edge(0, 0, 0, 0, 4640, 4790, length=150.0)]
    res = gc.evaluate_roof_ridge(ridge, edges, 5.0)
    assert res["status"] == "PASS"
    tilted = [edge(0, 2200, 0, 0, 4700, 4720, length=2200.0)]
    assert gc.evaluate_roof_ridge(ridge, tilted, 5.0)["status"] == "FAIL"


def test_roof_hips_quadrants():
    gc = _load_geometry_check()
    hips = []
    for i, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))):
        cx, cy = sx * 2500.0, sy * 1500.0
        hips.append({"id": str(i), "name": f"Roof_Rafters__hip__{i}",
                     "bbox_mm": {"min": [cx - 700, cy - 800, 3300],
                                 "max": [cx + 700, cy + 800, 4800]}})
    ridge = {"id": "r", "bbox_mm": {"min": [-1100, -75, 4639], "max": [1100, 75, 4789]}}
    res = gc.evaluate_roof_hips(hips, ridge, 5.0)
    assert res["status"] == "PASS"
    assert res["data"]["quadrants"] == 4
    assert gc.evaluate_roof_hips(hips[:3], ridge, 5.0)["status"] == "FAIL"


def test_walls_posts_footing_top_and_plumb():
    gc = _load_geometry_check()
    profile = gc.PROFILES["winter-pavilion"]
    frames = [
        {"id": "1", "name": "Pavilion_Frame__post__1",
         "bbox_mm": {"min": [-50, -50, 450], "max": [50, 50, 3430]}},
        {"id": "2", "name": "Pavilion_Frame__topbeam__1",
         "bbox_mm": {"min": [-100, -50, 3190], "max": [100, 50, 3430]}},
        {"id": "3", "name": "Pavilion_Frame__wallplate__1",
         "bbox_mm": {"min": [-100, -50, 3430], "max": [100, 50, 3510]}},
    ]
    footings = [{"id": "4", "name": "Pavilion_Plinth__post_footing__1",
                 "bbox_mm": {"min": [-100, -100, 0], "max": [100, 100, 450]}}]
    post_edges = {"1": [edge(0, 0, 0, 0, 450, 3430, length=2980.0)]}
    results = {r["name"]: r for r in gc.evaluate_walls(frames, footings, post_edges, profile, 5.0, 5.0)}
    assert all(r["status"] == "PASS" for r in results.values()), results
    frames[0]["bbox_mm"]["min"][2] = 470.0  # 20 mm gap above footing
    results2 = {r["name"]: r for r in gc.evaluate_walls(frames, footings, post_edges, profile, 5.0, 5.0)}
    assert results2["walls.posts_footing"]["status"] == "FAIL"
    # leaning edge: y drift > tolerance
    leaning = {"1": [edge(0, 0, 0, 20, 450, 3430, length=2980.0)]}
    results3 = {r["name"]: r for r in gc.evaluate_walls(frames, footings, leaning, profile, 5.0, 5.0)}
    assert results3["walls.posts_plumb"]["status"] == "FAIL"


def test_loft_profile_and_closed_volume_checks():
    gc = _load_geometry_check()
    assert gc.PROFILES["loft"]["phases"] == ["loft"]
    skipped = gc.evaluate_loft([], 0.0)
    assert skipped["status"] == "SKIP"
    good = gc.evaluate_loft(
        [{"name": "Loft_20270101", "closed": True, "volume_mm3": 1234.5,
          "self_intersection_risk": True}], 0.0)
    assert good["status"] == "PASS", good
    assert good["data"]["self_intersection_risk_groups"] == 1
    bad = gc.evaluate_loft(
        [{"name": "Loft_bad", "closed": False, "volume_mm3": 0.0}], 0.0)
    assert bad["status"] == "FAIL"
    assert bad["data"]["failures"]


def test_openings_demo_skip_and_normative_checks():
    gc = _load_geometry_check()
    demo = gc.evaluate_openings([], 10.0, demo=True)
    assert demo["status"] == "SKIP"
    comps = [
        {"id": "1", "name": "Window__window_opening__1",
         "bbox_mm": {"min": [0, -100, 800], "max": [1000, 100, 2300]}},
        {"id": "2", "name": "Window__window_frame__1",
         "bbox_mm": {"min": [100, -50, 900], "max": [800, 50, 2200]}},
        {"id": "3", "name": "Window__sill__1",
         "bbox_mm": {"min": [0, 0, 850], "max": [1000, 100, 880]}},
    ]
    res = gc.evaluate_openings(comps, 10.0, demo=False)
    assert res["status"] == "PASS", res
    comps[2]["bbox_mm"]["max"][2] = 950.0  # sill above frame bottom (900)
    bad = gc.evaluate_openings(comps, 10.0, demo=False)
    assert bad["status"] == "FAIL"
    # frame sticking outside opening by > tolerance
    comps[2]["bbox_mm"]["max"][2] = 880.0
    comps[1]["bbox_mm"]["max"][0] = 1100.0
    bad2 = gc.evaluate_openings(comps, 10.0, demo=False)
    assert bad2["status"] == "FAIL"

def test_evaluate_hierarchy_top_level_detail_fails_and_allowlist_passes():
    gc = _load_geometry_check()
    rows = [
        {"name": "Stove", "depth": 0, "children": 2},
        {"name": "Stove_Leg", "depth": 1, "layer": "Layer0"},
        {"name": "Chair_Seat", "depth": 0},
        {"name": "Loft_Surface", "depth": 0},
        {"name": "Pavilion_Roof_Panel", "depth": 0},
    ]
    bad = gc.evaluate_hierarchy(rows)
    assert bad["status"] == "FAIL"
    assert "Chair_Seat" in bad["detail"]
    good = gc.evaluate_hierarchy([r for r in rows if r["name"] != "Chair_Seat"])
    assert good["status"] == "PASS", good


def test_structure_profile_declares_structure_phase():
    gc = _load_geometry_check()
    profile = gc.PROFILES["structure"]
    assert profile["phases"] == ["structure"]
    assert "Loft_" in profile["allowlist_prefixes"]
