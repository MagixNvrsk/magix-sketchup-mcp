#!/usr/bin/env python
"""Geometry postcondition validator for live SketchUp models.

Read-only, typed MCP tools only (find_components / list_entities / get_model_info).
No eval_ruby. Thresholds come only from checked topics in ``knowledge/`` via
``scripts/kb.py``.

Profiles:
  winter-pavilion  demo; roof bearing/ridge/hips, walls/footings/plates, openings skipped
  gazebo           demo; column support on floor, beam seat, column plumbness
  loft             demo; Loft_* groups closed and positive volume (self-intersection not checked)
  structure        demo; object hierarchy: top-level detail suffixes and parent/child tags
  normative        same geometry contract with openings enabled when window groups exist

Usage:
    python scripts/geometry_check.py --profile winter-pavilion --phases roof,walls,openings
    python scripts/geometry_check.py --profile winter-pavilion --json-out C:/skwork/geom.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import kb  # noqa: E402
from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402

PROFILES = {
    "winter-pavilion": {
        "demo": True,
        "phases": ["roof", "walls", "openings"],
        "rafters_layer": "Roof_Rafters",
        "frame_layer": "Pavilion_Frame",
        "footing_layer": "Pavilion_Plinth",
        "footing_tag": "monolith",
        "roof_support_layer": "Pavilion_Frame",
        "roof_support_tag": "wallplate",
        "post_tag": "post",
        "topbeam_tag": "topbeam",
        "wallplate_tag": "wallplate",
    },
    "gazebo": {
        "demo": True,
        "phases": ["walls"],
        "rafters_layer": "Roof_Rafters",
        "frame_layer": "Gazebo_Frame",
        "footing_layer": "Gazebo_Floor",
        "footing_tag": "floor",
        "roof_support_layer": "Gazebo_Frame",
        "roof_support_tag": "beam",
        "post_tag": "post",
        "topbeam_tag": "beam",
        "wallplate_tag": "",
    },
    "gazebo-final": {
        "demo": True,
        "phases": ["roof", "walls", "openings"],
        "rafters_layer": "Roof_Rafters",
        "frame_layer": "Gazebo_Frame",
        "footing_layer": "Site_Paving",
        "footing_tag": "paving",
        "roof_support_layer": "Gazebo_Frame",
        "roof_support_tag": "beam",
        "post_tag": "post",
        "topbeam_tag": "beam",
        "wallplate_tag": "",
    },
    "loft": {
        "demo": True,
        "phases": ["loft"],
    },
    "lathe": {
        "demo": True,
        "phases": ["lathe"],
    },
    "shell": {
        "demo": True,
        "phases": ["shell"],
    },
    "structure": {
        "demo": True,
        "phases": ["structure"],
        "allowlist_prefixes": ["Loft_", "Pavilion_", "Roof_", "Gazebo_", "Demo_", "Scene_"],
    },
    "scene": {
        "demo": True,
        "phases": ["structure"],
        "allowlist_prefixes": ["Loft_", "Pavilion_", "Roof_", "Gazebo_", "Demo_", "Scene_"],
    },
    "normative": {
        "demo": False,
        "phases": ["roof", "walls", "openings"],
        "rafters_layer": "Roof_Rafters",
        "frame_layer": "Pavilion_Frame",
        "footing_layer": "Pavilion_Plinth",
        "footing_tag": "monolith",
        "roof_support_layer": "Pavilion_Frame",
        "roof_support_tag": "wallplate",
        "post_tag": "post",
        "topbeam_tag": "topbeam",
        "wallplate_tag": "wallplate",
    },
}


# ---------------------------------------------------------------------------
# Pure geometry helpers (unit-testable without SketchUp)
# ---------------------------------------------------------------------------
def bbox_of(row: dict) -> dict:
    b = row.get("bbox_mm")
    if not isinstance(b, dict):
        raise ValueError(f"row {row.get('name') or row.get('id')} has no bbox_mm")
    return {"min": list(b["min"]), "max": list(b["max"])}


def line_from_edge(edge: dict, tol_axis: float | None = None) -> tuple[float, float, float, float, float]:
    """Return (x, y1, z1, y2, z2) of a straight, mostly YZ edge ordered by y.

    Front-slope rafters (y<0) rise towards y=0; back-slope rafters (y>0) fall
    away from y=0. In both cases the endpoint with the larger |y| is the eave
    and has z_min; the endpoint closer to the ridge has z_max.
    """
    b = bbox_of(edge)
    x = (b["min"][0] + b["max"][0]) / 2.0
    y1, y2 = sorted((b["min"][1], b["max"][1]))
    zmin, zmax = b["min"][2], b["max"][2]
    if abs(y1) >= abs(y2):
        return x, y1, zmin, y2, zmax
    return x, y1, zmax, y2, zmin


def z_on_line(line: tuple[float, float, float, float, float], y: float) -> float:
    _x, y1, z1, y2, z2 = line
    if abs(y2 - y1) < 1e-9:
        return z1
    t = (y - y1) / (y2 - y1)
    return z1 + t * (z2 - z1)


def rafter_bottom_line(edges: list[dict], min_length_mm: float = 100.0):
    """Pick the lowest long longitudinal edge of a common rafter in world mm."""
    longs = []
    for e in edges:
        if float(e.get("length_mm", 0.0)) < min_length_mm:
            continue
        b = bbox_of(e)
        # common rafters are vertical planes: their longitudinal edges keep x constant
        if abs(b["max"][0] - b["min"][0]) > 1.0:
            continue
        # skip end-section edges: their plan span along the slope is much shorter
        # than the edge length (longitudinal edges have dy ~= length*cos(pitch))
        if (b["max"][1] - b["min"][1]) < 0.6 * float(e.get("length_mm", 0.0)):
            continue
        longs.append(e)
    if not longs:
        return None
    best = min(longs, key=lambda e: (bbox_of(e)["min"][2] + bbox_of(e)["max"][2]) / 2.0)
    return line_from_edge(best)


def evaluate_roof_bearing(rafters: list[dict], supports: list[dict], edges_by_id: dict,
                          tolerance_mm: float) -> dict:
    checked = 0
    skipped = 0
    failures = []
    max_penetration = 0.0
    for rafter in rafters:
        if "__rafter__" not in str(rafter.get("name", "")):
            continue
        rb = bbox_of(rafter)
        x = (rb["min"][0] + rb["max"][0]) / 2.0
        edges = edges_by_id.get(str(rafter["id"]), [])
        line = rafter_bottom_line(edges)
        if line is None:
            failures.append(f"{rafter.get('name')}: no longitudinal bottom edge")
            checked += 1
            continue
        _lx, y_lo, _zlo, y_hi, _zhi = line
        overlapping = []
        supported = False
        for sup in supports:
            sb = bbox_of(sup)
            if x < sb["min"][0] - 1.0 or x > sb["max"][0] + 1.0:
                continue
            ya = max(y_lo, sb["min"][1])
            yb = min(y_hi, sb["max"][1])
            if ya > yb + 1e-6:
                continue
            top = sb["max"][2]
            deltas = [z_on_line(line, ya) - top, z_on_line(line, yb) - top]
            lo, hi = min(deltas), max(deltas)
            overlapping.append((sup, lo, hi))
            # Supported when the sloped bottom line touches/crosses THIS plate top
            # inside its footprint. Entirely above by > tol = floating;
            # entirely below by > tol = buried below the plate top.
            if lo <= tolerance_mm and hi >= -tolerance_mm:
                supported = True
                if lo < 0:
                    max_penetration = max(max_penetration, -lo)
                break
        if overlapping:
            checked += 1
            if not supported:
                sup, lo, hi = overlapping[0]
                kind = "floating above plate" if lo > tolerance_mm else "buried below plate top"
                failures.append(
                    f"{rafter.get('name')} at x={x:.1f}: {kind}; "
                    f"delta range [{lo:.2f}, {hi:.2f}] mm > tol {tolerance_mm}"
                )
        else:
            skipped += 1
    if checked == 0:
        status, detail = "FAIL", "no common rafter crosses a wall plate footprint"
    elif failures:
        status = "FAIL"
        detail = f"{len(failures)} of {checked} rafters not bearing; first: {failures[0]}"
    else:
        status = "PASS"
        detail = (f"{checked} rafters bear on wall plates within tol {tolerance_mm} mm "
                  f"({skipped} corner/jack rafters outside plate footprint skipped; "
                  f"max bottom-line penetration into plate {max_penetration:.2f} mm)")
    return {"name": "roof.bearing", "status": status, "detail": detail,
            "data": {"checked": checked, "skipped": skipped, "failures": failures,
                     "tolerance_mm": tolerance_mm, "max_penetration_mm": round(max_penetration, 3)}}


def evaluate_roof_ridge(ridge: dict | None, edges: list[dict], tolerance_mm: float) -> dict:
    if ridge is None:
        return {"name": "roof.ridge", "status": "FAIL", "detail": "no ridge group found", "data": {}}
    rb = bbox_of(ridge)
    ridge_len = max(rb["max"][0] - rb["min"][0], rb["max"][1] - rb["min"][1])
    min_long = max(100.0, 0.5 * ridge_len)
    longs = [e for e in edges if float(e.get("length_mm", 0.0)) >= min_long]
    if not longs:
        return {"name": "roof.ridge", "status": "FAIL", "detail": "ridge has no longitudinal edges", "data": {}}
    span = max((bbox_of(e)["max"][2] - bbox_of(e)["min"][2]) for e in longs)
    status = "PASS" if span <= tolerance_mm else "FAIL"
    return {"name": "roof.ridge", "status": status,
            "detail": f"{ridge.get('name')}: horizontal edge z-span {span:.3f} mm (tol {tolerance_mm} mm)",
            "data": {"z_span_mm": round(span, 3), "tolerance_mm": tolerance_mm}}


def evaluate_roof_hips(hips: list[dict], ridge: dict | None, tolerance_mm: float) -> dict:
    if len(hips) < 4:
        return {"name": "roof.hips", "status": "FAIL",
                "detail": f"expected 4 hip rafters, found {len(hips)}", "data": {"count": len(hips)}}
    quadrants = set()
    zmax_values = []
    for hip in hips:
        b = bbox_of(hip)
        cx = (b["min"][0] + b["max"][0]) / 2.0
        cy = (b["min"][1] + b["max"][1]) / 2.0
        quadrants.add((cx >= 0, cy >= 0))
        if (b["max"][0] - b["min"][0]) < 1000.0 or (b["max"][1] - b["min"][1]) < 1000.0:
            return {"name": "roof.hips", "status": "FAIL",
                    "detail": f"{hip.get('name')} does not span a roof corner-to-ridge quadrant",
                    "data": {"bbox_mm": b}}
        zmax_values.append(b["max"][2])
    if len(quadrants) != 4:
        return {"name": "roof.hips", "status": "FAIL",
                "detail": f"hip rafters occupy {len(quadrants)} quadrants, expected 4",
                "data": {"quadrants": len(quadrants)}}
    ridge_top = bbox_of(ridge)["max"][2] if ridge is not None else None
    spread = max(zmax_values) - min(zmax_values) if zmax_values else 0.0
    status = "PASS" if spread <= tolerance_mm else "FAIL"
    detail = (f"4 hips in 4 quadrants; top z spread {spread:.3f} mm (tol {tolerance_mm} mm); "
              f"precise eave-corner axis check requires face-level probe")
    if ridge_top is not None:
        detail += f"; ridge top z={ridge_top:.1f}"
    return {"name": "roof.hips", "status": status, "detail": detail,
            "data": {"count": len(hips), "quadrants": len(quadrants),
                     "top_z_spread_mm": round(spread, 3), "tolerance_mm": tolerance_mm}}


def evaluate_walls(frames: list[dict], footings: list[dict], edges_by_post: dict,
                   profile: dict, tolerance_mm: float, verticality_mm: float) -> list[dict]:
    results = []
    post_tag, top_tag, plate_tag = profile["post_tag"], profile["topbeam_tag"], profile["wallplate_tag"]
    posts = [g for g in frames if f"__{post_tag}__" in str(g.get("name", ""))]
    topbeams = [g for g in frames if f"__{top_tag}__" in str(g.get("name", ""))]
    plates = [g for g in frames if plate_tag and f"__{plate_tag}__" in str(g.get("name", ""))]
    if not posts:
        return [{"name": "walls.posts", "status": "FAIL", "detail": "no frame posts found", "data": {}}]

    # posts stand on footings/floor top
    if footings:
        max_gap = 0.0
        bad = []
        for p in posts:
            pb = bbox_of(p)
            support_top = None
            for f in footings:
                fb = bbox_of(f)
                # same footprint or the footing directly below the post
                if (pb["min"][0] >= fb["min"][0] - 5.0 and pb["max"][0] <= fb["max"][0] + 5.0 and
                        pb["min"][1] >= fb["min"][1] - 5.0 and pb["max"][1] <= fb["max"][1] + 5.0 and
                        fb["max"][2] <= pb["min"][2] + tolerance_mm):
                    support_top = max(support_top or -1e9, fb["max"][2])
            if support_top is None:
                bad.append(f"{p.get('name')}: no footing under post")
                continue
            gap = abs(pb["min"][2] - support_top)
            max_gap = max(max_gap, gap)
            if gap > tolerance_mm:
                bad.append(f"{p.get('name')}: gap {gap:.2f} mm > tol {tolerance_mm}")
        results.append({
            "name": "walls.posts_footing", "status": "FAIL" if bad else "PASS",
            "detail": f"{len(posts)} posts on footings; max gap {max_gap:.3f} mm (tol {tolerance_mm} mm)"
                      + (f"; first: {bad[0]}" if bad else ""),
            "data": {"posts": len(posts), "max_gap_mm": round(max_gap, 3), "failures": bad}})

    # wall top: posts top == topbeam top; topbeam top uniform; wall plate bottom == wall top
    if topbeams and posts:
        post_tops = [bbox_of(p)["max"][2] for p in posts]
        beam_tops = [bbox_of(b)["max"][2] for b in topbeams]
        all_tops = post_tops + beam_tops
        spread = max(all_tops) - min(all_tops)
        bad_beam = [b.get("name") for b in topbeams if abs(bbox_of(b)["max"][2] - post_tops[0]) > tolerance_mm]
        status = "FAIL" if spread > tolerance_mm or bad_beam else "PASS"
        results.append({
            "name": "walls.wall_top", "status": status,
            "detail": f"posts/topbeams top z spread {spread:.3f} mm (tol {tolerance_mm} mm)",
            "data": {"spread_mm": round(spread, 3), "post_top_z": post_tops[0],
                     "tolerance_mm": tolerance_mm}})
        if plates:
            wall_top = sum(post_tops) / len(post_tops)
            diffs = [abs(bbox_of(b)["min"][2] - wall_top) for b in topbeams]
            # wall plate sits on top of top beams: plate bottom equals topbeam top
            bad = [f"{p.get('name')}: gap {abs(bbox_of(p)['min'][2] - wall_top):.2f} mm"
                   for p in plates if abs(bbox_of(p)["min"][2] - wall_top) > tolerance_mm]
            results.append({
                "name": "walls.wall_plates", "status": "FAIL" if bad else "PASS",
                "detail": f"{len(plates)} wall plates on wall top; max gap "
                          f"{max([abs(bbox_of(p)['min'][2] - wall_top) for p in plates]):.3f} mm (tol {tolerance_mm} mm)"
                          + (f"; first: {bad[0]}" if bad else ""),
                "data": {"plates": len(plates), "tolerance_mm": tolerance_mm}})
            del diffs

    # verticality: long longitudinal edges stay within tolerance in x/y
    max_drift = 0.0
    bad = []
    for p in posts:
        edges = edges_by_post.get(str(p["id"]), [])
        if not edges:
            bad.append(f"{p.get('name')}: no edge rows")
            continue
        pb = bbox_of(p)
        h = pb["max"][2] - pb["min"][2]
        longs = [e for e in edges if float(e.get("length_mm", 0.0)) >= max(100.0, 0.8 * h)]
        if not longs:
            bad.append(f"{p.get('name')}: no long vertical edges")
            continue
        drift = max(max(bbox_of(e)["max"][0] - bbox_of(e)["min"][0],
                        bbox_of(e)["max"][1] - bbox_of(e)["min"][1]) for e in longs)
        max_drift = max(max_drift, drift)
        if drift > verticality_mm:
            bad.append(f"{p.get('name')}: drift {drift:.2f} mm > tol {verticality_mm}")
    results.append({
        "name": "walls.posts_plumb", "status": "FAIL" if bad else "PASS",
        "detail": f"{len(posts)} posts vertical; max edge x/y drift {max_drift:.3f} mm (tol {verticality_mm} mm)"
                  + (f"; first: {bad[0]}" if bad else ""),
        "data": {"posts": len(posts), "max_drift_mm": round(max_drift, 3), "tolerance_mm": verticality_mm}})
    return results


def evaluate_openings(components: list[dict], tolerance_mm: float, demo: bool) -> dict:
    if demo:
        return {"name": "openings", "status": "SKIP",
                "detail": "demo profile: glazed bays are non-normative; opening checks skipped",
                "data": {"tolerance_mm": tolerance_mm}}
    frames = [g for g in components if "window_frame" in str(g.get("name", ""))]
    openings = [g for g in components if "window_opening" in str(g.get("name", ""))]
    sills = [g for g in components if "sill" in str(g.get("name", ""))]
    if not frames:
        return {"name": "openings", "status": "SKIP",
                "detail": "no window_frame groups in active model", "data": {}}
    bad = []
    for fr in frames:
        fb = bbox_of(fr)
        # fit inside an opening, overhang <= tolerance
        if openings:
            matched = False
            for op in openings:
                ob = bbox_of(op)
                cx = (fb["min"][0] + fb["max"][0]) / 2.0
                cy = (fb["min"][1] + fb["max"][1]) / 2.0
                if not (ob["min"][0] <= cx <= ob["max"][0] and ob["min"][1] <= cy <= ob["max"][1]):
                    continue
                matched = True
                over = max(ob["min"][0] - fb["min"][0], fb["max"][0] - ob["max"][0],
                           ob["min"][1] - fb["min"][1], fb["max"][1] - ob["max"][1],
                           ob["min"][2] - fb["min"][2], fb["max"][2] - ob["max"][2])
                if over > tolerance_mm:
                    bad.append(f"{fr.get('name')}: overhangs opening by {over:.2f} mm")
                break
            if not matched:
                bad.append(f"{fr.get('name')}: no containing window_opening")
        # sill below frame
        sills_here = []
        for sl in sills:
            sb = bbox_of(sl)
            if not (sb["max"][0] < fb["min"][0] - tolerance_mm or sb["min"][0] > fb["max"][0] + tolerance_mm or
                    sb["max"][1] < fb["min"][1] - tolerance_mm or sb["min"][1] > fb["max"][1] + tolerance_mm):
                sills_here.append(sb)
        if sills_here:
            if all(sb["max"][2] > fb["min"][2] + tolerance_mm for sb in sills_here):
                bad.append(f"{fr.get('name')}: sill above frame bottom")
        else:
            bad.append(f"{fr.get('name')}: no sill below frame")
    return {"name": "openings", "status": "FAIL" if bad else "PASS",
            "detail": f"{len(frames)} frames checked (fit tol {tolerance_mm} mm, sill below frame)"
                      + (f"; first: {bad[0]}" if bad else ""),
            "data": {"frames": len(frames), "failures": bad, "tolerance_mm": tolerance_mm}}


DETAIL_SUFFIXES = (
    "_Leg", "_Seat", "_Back", "_Door", "_Shelf", "_Top", "_Panel", "_Frame",
    "_Handle", "_Drawer", "_Base", "_Column", "_Beam", "_Rail", "_Counter",
    "_Backsplash", "_Burner", "_Hob", "_Oven", "_Sink", "_Apron",
)
DEFAULT_ALLOWLIST_PREFIXES = ("Loft_", "Pavilion_", "Roof_", "Gazebo_")


def evaluate_hierarchy(rows: list[dict],
                       allowed_prefixes: tuple[str, ...] = DEFAULT_ALLOWLIST_PREFIXES,
                       detail_suffixes: tuple[str, ...] = DETAIL_SUFFIXES,
                       require_detail_children: bool = True) -> dict:
    """Check that detail parts (`*_Leg`, `*_Door`, ...) are not top-level objects.

    Rows may carry depth 0 / parent / parent_id (or children counts). Top-level
    rows with an allowlisted prefix are deliberately flat level sets and pass.
    Parent tags and child tags must stay on the parent: a child with a
    non-default tag (when `tag` is present) fails.
    """
    bad_top = []
    bad_tags = []
    roots_without_children = []
    checked = 0
    for row in rows:
        name = str(row.get("name", ""))
        if not name:
            continue
        if any(name.startswith(p) for p in allowed_prefixes):
            continue
        depth = row.get("depth")
        parent = row.get("parent", row.get("parent_id"))
        is_top = depth in (0, None) if parent in (None, "", 0) else False
        children = row.get("children")
        tag = row.get("tag", row.get("layer"))
        if is_top and any(name.endswith(s) for s in detail_suffixes):
            checked += 1
            bad_top.append(name)
            continue
        if is_top and require_detail_children and children == 0:
            roots_without_children.append(name)
        if not is_top and tag not in (None, "", "Layer0", "Untagged", "Тег") and depth not in (None, 0):
            bad_tags.append(name)
    problems = []
    if bad_top:
        problems.append("top-level detail without parent: " + ", ".join(sorted(bad_top)[:8]))
    if bad_tags:
        problems.append("child detail carries a parent tag: " + ", ".join(sorted(bad_tags)[:8]))
    if roots_without_children:
        problems.append("hollow parent without children: " + ", ".join(sorted(roots_without_children)[:8]))
    if problems:
        return {"name": "hierarchy", "status": "FAIL", "detail": "; ".join(problems)}
    return {"name": "hierarchy", "status": "PASS",
            "detail": f"checked {checked} detail rows; no top-level detail suffixes"}


def evaluate_loft(rows: list[dict], min_volume_mm3: float) -> dict:
    """Closed-solid check for loft_profiles results (self-intersection is not checked)."""
    lofts = [r for r in rows if str(r.get("name", "")).startswith("Loft_")]
    if not lofts:
        return {"name": "loft.closed", "status": "SKIP",
                "detail": "no Loft_ groups in active model",
                "data": {"lofts": 0, "min_volume_mm3": min_volume_mm3}}
    bad: list[str] = []
    volumes: list[float] = []
    risk_count = 0
    for row in lofts:
        name = row.get("name") or row.get("id")
        closed = row.get("closed")
        volume = row.get("volume_mm3")
        if closed is not True:
            bad.append(f"{name}: closed={closed!r}")
        if (isinstance(volume, bool) or not isinstance(volume, (int, float))
                or not math.isfinite(volume) or volume <= min_volume_mm3):
            bad.append(f"{name}: volume_mm3={volume!r} <= {min_volume_mm3:g}")
        else:
            volumes.append(float(volume))
        if row.get("self_intersection_risk") is True:
            risk_count += 1
    return {
        "name": "loft.closed",
        "status": "FAIL" if bad else "PASS",
        "detail": f"{len(lofts)} Loft_ group(s): closed with volume > {min_volume_mm3:g} mm³"
                  + (f"; first: {bad[0]}" if bad else "")
                  + "; self-intersection is not checked automatically",
        "data": {"lofts": len(lofts), "min_volume_mm3": min_volume_mm3,
                 "volumes_mm3": volumes, "self_intersection_risk_groups": risk_count,
                 "failures": bad},
    }


# ---------------------------------------------------------------------------
# Live MCP data access (typed tools only)
# ---------------------------------------------------------------------------
async def call_tool(conn, name: str, args: dict):
    result = await conn.send_command(name, args)
    content = result.get("content") if isinstance(result, dict) else None
    text = content[0].get("text", "") if isinstance(content, list) and content else str(result)
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return text


async def find_layer(conn, layer: str, page_size: int = 500) -> list[dict]:
    if not layer:
        return []
    rows: list[dict] = []
    offset = 0
    while True:
        res = await call_tool(conn, "find_components", {
            "layer": layer, "limit": page_size, "offset": offset, "response_format": "detailed"})
        batch = res.get("components", []) if isinstance(res, dict) else []
        rows.extend(batch)
        total = res.get("total", len(rows)) if isinstance(res, dict) else len(rows)
        offset += len(batch)
        if not batch or offset >= total or not res.get("truncated"):
            break
    return rows


async def find_components_by_name(conn, name: str, page_size: int = 500) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        res = await call_tool(conn, "find_components", {
            "name": name, "limit": page_size, "offset": offset, "response_format": "detailed"})
        batch = res.get("components", []) if isinstance(res, dict) else []
        rows.extend(batch)
        total = res.get("total", len(rows)) if isinstance(res, dict) else len(rows)
        offset += len(batch)
        if not batch or offset >= total or not res.get("truncated"):
            break
    return rows


async def loft_attributes(conn, entity_id) -> dict:
    values: dict = {}
    for key in ("volume_mm3", "closed", "self_intersection_risk"):
        res = await call_tool(conn, "get_attribute", {
            "entity_id": str(entity_id), "dictionary": "MCPforSketchUp_Loft", "key": key})
        found = isinstance(res, dict) and res.get("found") is True
        values[key] = res.get("value") if found else None
    return values


async def lathe_attributes(conn, entity_id) -> dict:
    values: dict = {}
    for key in ("closed", "volume_mm3", "arc_deg", "segments", "prof_segments",
                "close_to_axis", "self_intersection_risk"):
        res = await call_tool(conn, "get_attribute", {
            "entity_id": str(entity_id), "dictionary": "MCPforSketchUp_Lathe", "key": key})
        found = isinstance(res, dict) and res.get("found") is True
        values[key] = res.get("value") if found else None
    return values


def evaluate_lathe(rows: list[dict], min_volume_mm3: float = 0.0) -> dict:
    lathes = [r for r in rows if str(r.get("name", "")).startswith("Lathe_")]
    if not lathes:
        return {"name": "lathe.solid", "status": "SKIP",
                "detail": "no Lathe_ groups in active model", "data": {"lathes": 0}}
    bad: list[str] = []
    warnings = 0
    for row in lathes:
        name = row.get("name") or row.get("id")
        arc = row.get("arc_deg")
        mode = row.get("close_to_axis")
        closed = row.get("closed")
        expected_closed = (mode != "open") and isinstance(arc, (int, float)) and abs(arc - 360.0) <= 1e-9
        if expected_closed:
            if closed is not True:
                bad.append(f"{name}: closed={closed!r}, expected true for full closed lathe")
            vol = row.get("volume_mm3")
            if isinstance(vol, bool) or not isinstance(vol, (int, float)) or not math.isfinite(vol) or vol <= min_volume_mm3:
                bad.append(f"{name}: volume_mm3={vol!r} <= {min_volume_mm3}")
        else:
            if closed is not False:
                bad.append(f"{name}: closed={closed!r}, expected false for open/partial lathe")
            if row.get("volume_mm3") is not None:
                bad.append(f"{name}: volume_mm3 must be null for open/partial lathe")
        if row.get("self_intersection_risk") is True:
            warnings += 1
    if bad:
        return {"name": "lathe.solid", "status": "FAIL", "detail": "; ".join(bad[:8]),
                "data": {"lathes": len(lathes), "risk_warnings": warnings}}
    return {"name": "lathe.solid", "status": "PASS",
            "detail": f"checked {len(lathes)} lathe(s); risk warnings {warnings}",
            "data": {"lathes": len(lathes), "risk_warnings": warnings}}


async def shell_attributes(conn, entity_id) -> dict:
    values: dict = {}
    for key in ("closed", "volume_mm3", "wall_volume_mm3", "expected_wall_volume_mm3",
                "genus", "ring_ends", "algorithm", "levels", "stepped", "caps_json"):
        res = await call_tool(conn, "get_attribute", {
            "entity_id": str(entity_id), "dictionary": "MCPforSketchUp_Shell", "key": key})
        found = isinstance(res, dict) and res.get("found") is True
        values[key] = res.get("value") if found else None
    return values


def evaluate_shell(rows: list[dict], tolerance_ratio: float = 0.01) -> dict:
    """Validate Shell_* group attributes: closed/ring shells vs opt-in open shells."""
    shells = [r for r in rows if str(r.get("name", "")).startswith("Shell_")]
    if not shells:
        return {"name": "shell.solid", "status": "SKIP",
                "detail": "no Shell_ groups in active model",
                "data": {"shells": 0, "tolerance_ratio": tolerance_ratio}}
    bad: list[str] = []
    closed_count = 0
    open_count = 0
    for row in shells:
        name = row.get("name") or row.get("id")
        closed = row.get("closed")
        caps = {}
        raw_caps = row.get("caps_json")
        if isinstance(raw_caps, str) and raw_caps.strip():
            try:
                parsed = json.loads(raw_caps)
                if isinstance(parsed, dict):
                    caps = parsed
            except json.JSONDecodeError:
                bad.append(f"{name}: caps_json is not valid JSON")
        if closed is True:
            closed_count += 1
            volume = row.get("volume_mm3")
            wall = row.get("wall_volume_mm3")
            expected = row.get("expected_wall_volume_mm3")
            if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(volume) or volume <= 0:
                bad.append(f"{name}: volume_mm3={volume!r} <= 0")
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                       for v in (wall, expected)):
                bad.append(f"{name}: wall/expected volume missing or not finite")
            elif expected <= 0 or abs(wall - expected) / expected > tolerance_ratio:
                bad.append(f"{name}: wall_volume_mm3={wall!r} differs from expected {expected!r} beyond {tolerance_ratio:.1%}")
            ring_ends = row.get("ring_ends")
            genus = row.get("genus")
            if not isinstance(ring_ends, int) or isinstance(ring_ends, bool) or not (0 <= ring_ends <= 2):
                bad.append(f"{name}: ring_ends={ring_ends!r} not in 0..2")
            else:
                expected_genus = 1 if ring_ends >= 2 else 0
                if genus != expected_genus:
                    bad.append(f"{name}: genus={genus!r}, expected {expected_genus} for ring_ends={ring_ends}")
            if row.get("algorithm") not in ("extrusion", "sections"):
                bad.append(f"{name}: algorithm={row.get('algorithm')!r} invalid")
        elif closed is False:
            open_count += 1
            if "open" not in (caps.get("top"), caps.get("bottom")):
                bad.append(f"{name}: closed=false but neither cap is open")
            if row.get("genus") is not None:
                bad.append(f"{name}: open shell genus must be null, got {row.get('genus')!r}")
        else:
            bad.append(f"{name}: closed={closed!r} is missing or not boolean")
    if bad:
        return {"name": "shell.solid", "status": "FAIL", "detail": "; ".join(bad[:8]),
                "data": {"shells": len(shells), "closed": closed_count, "open": open_count}}
    return {"name": "shell.solid", "status": "PASS",
            "detail": f"checked {len(shells)} shell(s): {closed_count} closed, {open_count} open opt-in",
            "data": {"shells": len(shells), "closed": closed_count, "open": open_count}}


SCENE_NODE_TYPES = {
    "group", "array", "box", "rect_box", "cylinder", "ellipsoid", "panel",
    "board_deck", "stone_blocks", "glazing", "tree", "bush", "rock",
    "pot_plant", "slab",
}
DEFAULT_TAGS = {"", "Layer0", "Untagged", "Тег"}


def evaluate_scene_attributes(rows: list[dict]) -> dict:
    """Check build_scene v2 attributes are consistent with tags and structure."""
    if not rows:
        return {"name": "scene.attributes", "status": "SKIP",
                "detail": "no compiled scene groups", "data": {"checked": 0}}
    bad = []
    checked = 0
    for row in rows:
        checked += 1
        attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
        nid = attrs.get("spec_node_id", row.get("spec_node_id"))
        stype = attrs.get("spec_type", row.get("spec_type"))
        seq = attrs.get("build_seq", row.get("build_seq"))
        name = row.get("name")
        depth = row.get("depth")
        parent = row.get("parent_id", row.get("parent"))
        tag = row.get("tag", row.get("layer"))
        label = nid or name or row.get("id") or "?"
        if not isinstance(nid, str) or not nid.strip():
            bad.append(f"{label}: missing spec_node_id")
            continue
        if stype not in SCENE_NODE_TYPES:
            bad.append(f"{label}: invalid spec_type {stype!r}")
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
            bad.append(f"{label}: invalid build_seq {seq!r}")
        is_root = (depth in (0, None)) and parent in (None, "", 0) and row.get("root_name")
        if not is_root and isinstance(name, str) and name and name != nid:
            bad.append(f"{label}: name {name!r} disagrees with spec_node_id {nid!r}")
        if is_root:
            if not isinstance(tag, str) or not tag.strip():
                bad.append(f"{label}: root tag must be non-empty")
        else:
            if tag not in DEFAULT_TAGS:
                bad.append(f"{label}: child tag {tag!r} must stay on Layer0")
            if parent in (None, "", 0) and depth not in (0, None):
                bad.append(f"{label}: non-root node has no parent")
    if bad:
        return {"name": "scene.attributes", "status": "FAIL",
                "detail": "; ".join(bad[:8]), "data": {"checked": checked, "bad": len(bad)}}
    return {"name": "scene.attributes", "status": "PASS",
            "detail": f"checked {checked} scene node(s): spec_node_id/spec_type/build_seq and tags consistent",
            "data": {"checked": checked}}


async def _get_attr(conn, entity_id, key: str):
    res = await call_tool(conn, "get_attribute", {
        "entity_id": str(entity_id), "dictionary": "MCPforSketchUp_Scene", "key": key})
    return res.get("value") if isinstance(res, dict) and res.get("found") else None


async def collect_scene_attribute_rows(conn, limit: int = 5000) -> list[dict]:
    """Walk groups under compiled scene roots; read v2 scene attributes."""
    rows: list[dict] = []
    queue: list[tuple[dict, int, object, bool]] = []

    async def root_entities():
        res = await call_tool(conn, "list_entities", {
            "types": ["group"], "limit": 500, "offset": 0, "response_format": "detailed"})
        return res.get("entities", []) if isinstance(res, dict) else []

    for ent in await root_entities():
        eid = ent.get("id")
        if eid is None:
            continue
        root_name = await _get_attr(conn, eid, "root_name")
        node_id = await _get_attr(conn, eid, "spec_node_id")
        if root_name or node_id:
            queue.append((ent, 0, None, True))
    while queue and len(rows) < limit:
        ent, depth, parent_id, is_root = queue.pop(0)
        eid = ent.get("id")
        attrs = {}
        for key in ("spec_node_id", "spec_name", "spec_type", "build_seq", "root_name"):
            attrs[key] = await _get_attr(conn, eid, key)
        rows.append({
            "id": eid,
            "name": ent.get("name"),
            "tag": ent.get("tag", ent.get("layer")),
            "depth": depth,
            "parent_id": parent_id,
            "root_name": attrs.get("root_name"),
            "attributes": {k: attrs[k] for k in ("spec_node_id", "spec_name", "spec_type", "build_seq") if attrs[k] is not None},
        })
        if depth >= 8:
            continue
        children: list[dict] = []
        offset = 0
        while True:
            res = await call_tool(conn, "list_entities", {
                "entity_id": str(eid), "types": ["group"], "limit": 500,
                "offset": offset, "response_format": "detailed"})
            batch = res.get("entities", []) if isinstance(res, dict) else []
            children.extend(batch)
            offset += len(batch)
            if not batch or not res.get("truncated"):
                break
        for child in children:
            queue.append((child, depth + 1, eid, False))
    return rows


async def edges_of(conn, entity_id) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        res = await call_tool(conn, "list_entities", {
            "entity_id": str(entity_id), "types": ["edge"], "limit": 500,
            "offset": offset, "response_format": "detailed"})
        batch = res.get("entities", []) if isinstance(res, dict) else []
        rows.extend(batch)
        offset += len(batch)
        if not batch or not res.get("truncated"):
            break
    return rows


def load_rules(topic: str) -> dict:
    path = kb.KB_DIR / f"{topic}.md"
    meta = kb.parse_meta(path)
    if not meta.get("checked"):
        raise ValueError(f"topic {topic} is unchecked; cannot use as validator rules")
    return meta.get("rules", {})


async def run_live(conn, profile_name: str, phases: list[str]) -> list[dict]:
    profile = PROFILES[profile_name]
    roof_rules = load_rules("roof")
    wall_rules = load_rules("walls")
    opening_rules = load_rules("openings")
    loft_rules = load_rules("solid_modeling")
    results: list[dict] = []

    if "roof" in phases and "roof" in profile["phases"]:
        rafters = await find_layer(conn, profile["rafters_layer"])
        supports_all = await find_layer(conn, profile["roof_support_layer"])
        support_tag = profile["roof_support_tag"]
        supports = [g for g in supports_all if f"__{support_tag}__" in str(g.get("name", ""))]
        common = [g for g in rafters if "__rafter__" in str(g.get("name", ""))]
        hips = [g for g in rafters if "__hip__" in str(g.get("name", ""))]
        ridges = [g for g in rafters if "__ridge__" in str(g.get("name", ""))]
        edge_map = {}
        for g in common:
            edge_map[str(g["id"])] = await edges_of(conn, g["id"])
        results.append(evaluate_roof_bearing(common, supports, edge_map, roof_rules["bearing_tolerance_mm"]))
        ridge = ridges[0] if ridges else None
        ridge_edges = await edges_of(conn, ridge["id"]) if ridge else []
        results.append(evaluate_roof_ridge(ridge, ridge_edges, roof_rules["ridge_tolerance_mm"]))
        results.append(evaluate_roof_hips(hips, ridge, roof_rules["hip_corner_tolerance_mm"]))

    if "walls" in phases and "walls" in profile["phases"]:
        frames = await find_layer(conn, profile["frame_layer"])
        footings = await find_layer(conn, profile["footing_layer"])
        ftag = profile["footing_tag"]
        footings = [g for g in footings if f"__{ftag}__" in str(g.get("name", ""))]
        posts = [g for g in frames if f"__{profile['post_tag']}__" in str(g.get("name", ""))]
        post_edges = {}
        for g in posts:
            post_edges[str(g["id"])] = await edges_of(conn, g["id"])
        results.extend(evaluate_walls(frames, footings, post_edges, profile,
                                      wall_rules["wall_top_tolerance_mm"],
                                      wall_rules["verticality_tolerance_mm"]))

    if "openings" in phases and "openings" in profile["phases"]:
        if profile["demo"]:
            results.append(evaluate_openings([], opening_rules["opening_fit_tolerance_mm"], demo=True))
        else:
            res = await call_tool(conn, "list_components", {
                "limit": 500, "offset": 0, "response_format": "detailed"})
            comps = res.get("components", []) if isinstance(res, dict) else []
            results.append(evaluate_openings(comps, opening_rules["opening_fit_tolerance_mm"], demo=False))

    if "structure" in phases and "structure" in profile["phases"]:
        res = await call_tool(conn, "list_components", {
            "limit": 500, "offset": 0, "response_format": "detailed"})
        comps = res.get("components", []) if isinstance(res, dict) else []
        results.append(evaluate_hierarchy(
            comps, tuple(profile.get("allowlist_prefixes", DEFAULT_ALLOWLIST_PREFIXES))))
        if profile_name == "scene":
            scene_rows = await collect_scene_attribute_rows(conn)
            results.append(evaluate_scene_attributes(scene_rows))

    if "loft" in phases and "loft" in profile["phases"]:
        comps = await find_components_by_name(conn, "Loft_")
        rows = []
        for comp in comps:
            if not str(comp.get("name", "")).startswith("Loft_"):
                continue
            attrs = await loft_attributes(conn, comp.get("id"))
            rows.append({"id": comp.get("id"), "name": comp.get("name"), **attrs})
        results.append(evaluate_loft(rows, float(loft_rules.get("loft_volume_mm3_min", 0.0))))

    if "lathe" in phases and "lathe" in profile["phases"]:
        comps = await find_components_by_name(conn, "Lathe_")
        rows = []
        for comp in comps:
            if not str(comp.get("name", "")).startswith("Lathe_"):
                continue
            attrs = await lathe_attributes(conn, comp.get("id"))
            rows.append({"id": comp.get("id"), "name": comp.get("name"), **attrs})
        results.append(evaluate_lathe(rows, float(loft_rules.get("lathe_volume_mm3_min", 0.0))))

    if "shell" in phases and "shell" in profile["phases"]:
        comps = await find_components_by_name(conn, "Shell_")
        rows = []
        for comp in comps:
            if not str(comp.get("name", "")).startswith("Shell_"):
                continue
            attrs = await shell_attributes(conn, comp.get("id"))
            rows.append({"id": comp.get("id"), "name": comp.get("name"), **attrs})
        results.append(evaluate_shell(
            rows, float(loft_rules.get("shell_volume_tolerance_ratio", 0.01))))

    return results


async def main_async(args) -> int:
    profile = PROFILES[args.profile]
    phases = [p.strip() for p in (args.phases or ",".join(profile["phases"])).split(",") if p.strip()]
    conn = await get_connection()
    try:
        results = await run_live(conn, args.profile, phases)
    finally:
        await close_connection()
    failed = 0
    for item in results:
        print(f"[{item['status']}] {item['name']}: {item['detail']}")
        if item["status"] == "FAIL":
            failed += 1
    passed = sum(1 for r in results if r["status"] == "PASS")
    skipped = sum(1 for r in results if r["status"] == "SKIP")
    print(f"Summary: {passed} passed, {failed} failed, {skipped} skipped (profile={args.profile}, phases={','.join(phases)})")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(
            {"profile": args.profile, "phases": phases, "results": results,
             "passed": passed, "failed": failed, "skipped": skipped},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON written: {args.json_out}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Geometry postcondition validator (typed MCP tools only)")
    parser.add_argument("--profile", choices=sorted(PROFILES), required=True)
    parser.add_argument("--phases", default=None, help="comma-separated: roof,walls,openings,loft")
    parser.add_argument("--json-out", default=None)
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
