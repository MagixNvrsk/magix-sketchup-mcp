#!/usr/bin/env python
"""Benchmark layer over scripts/mcp_common.py.

Contains geometry part helpers, offline plan validation, batched build phases,
material painting and the generic build_scene_level() workflow.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mcp_common import (  # noqa: E402,F401
    BATCH_ENTRY_LIMIT,
    Bench,
    close_connection,
    get_connection,
    json_from_ruby,
    new_empty_model,
    render_png,
    save_model,
    SketchUpError,
    smoke_test_model,
    validate_entries,
)

PAINT_CHUNK = 250


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# Geometry part helpers (all coordinates in mm)
# ---------------------------------------------------------------------------
def beam_part(name: str, mat: str, p1, p2, thickness: float) -> dict | None:
    """Square-section beam from p1 to p2 (cube along X + rotation)."""
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-6:
        return None
    cx, cy, cz = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, (p1[2] + p2[2]) / 2.0)
    # Local X axis -> unit direction (dx, dy, dz); world_action = Rz(rz)*Ry(ry)*Rx(rx)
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


def oriented_box_part(name: str, mat: str, cx: float, cy: float, cz: float,
                      sx: float, sy: float, sz: float,
                      rotation=(0.0, 0.0, 0.0)) -> dict:
    """Box centered at (cx,cy,cz) with full XYZ rotation about its center."""
    return {
        "name": name,
        "mat": mat,
        "kind": "rbox",
        "position": [cx - sx / 2.0, cy - sy / 2.0, cz - sz / 2.0],
        "dimensions": [sx, sy, sz],
        "rotation": [float(rotation[0]), float(rotation[1]), float(rotation[2])],
    }


def cylinder_part(name: str, mat: str, cx: float, cy: float, z0: float,
                  diameter: float, height: float, segments: int = 24,
                  scale=None) -> dict:
    part = {
        "name": name,
        "mat": mat,
        "kind": "cylinder",
        "position": [cx - diameter / 2.0, cy - diameter / 2.0, z0],
        "dimensions": [diameter, 0.0, height],
        "segments": segments,
    }
    if scale is not None:
        part["scale"] = [float(scale[0]), float(scale[1]), float(scale[2])]
    return part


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


def sphere_part(name: str, mat: str, cx: float, cy: float, cz: float,
                diameter: float, segments: int = 24) -> dict:
    r = diameter / 2.0
    return {
        "name": name,
        "mat": mat,
        "kind": "sphere",
        "position": [cx - r, cy - r, cz - r],
        "dimensions": [diameter, 0.0, 0.0],
        "segments": segments,
    }


def ellipse_point(theta: float, a: float, b: float) -> tuple[float, float]:
    return (a * math.cos(theta), b * math.sin(theta))


def ellipse_normal(theta: float, a: float, b: float) -> tuple[float, float]:
    nx, ny = math.cos(theta) / a, math.sin(theta) / b
    length = math.hypot(nx, ny) or 1.0
    return (nx / length, ny / length)


def part_to_entries(part: dict, as_name: str) -> list[dict]:
    kind = part["kind"]
    create_type = "cube" if kind in ("beam", "rbox") else kind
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
    if kind in ("cylinder", "cone", "sphere") and "segments" in part:
        create["arguments"]["segments"] = int(part["segments"])
    entries = [create]
    rotation = part.get("rotation")
    if kind == "beam" and rotation:
        entries.append({
            "tool": "transform_entities",
            "arguments": {
                "ids": [{"$ref": f"{as_name}.id"}],
                "rotation": [round(v, 4) for v in rotation],
            },
        })
    elif kind == "rbox" and rotation and any(abs(v) > 1e-9 for v in rotation):
        entries.append({
            "tool": "transform_entities",
            "arguments": {
                "ids": [{"$ref": f"{as_name}.id"}],
                "rotation": [round(v, 4) for v in rotation],
            },
        })
    scale = part.get("scale")
    if scale is not None:
        entries.append({
            "tool": "transform_entities",
            "arguments": {
                "ids": [{"$ref": f"{as_name}.id"}],
                "scale": [round(v, 6) for v in scale],
            },
        })
    return entries


def plan_dry_run(phases: list[tuple[str, list[dict]]],
                 materials: list[tuple[str, str]]) -> dict:
    """Validate a benchmark plan without connecting to SketchUp."""
    known_tools = {"create_component", "transform_entities", "set_material", "delete_entities"}
    all_entries: list[dict] = []
    errors: list[str] = []
    phase_stats = {}
    total_parts = 0
    textured_parts = 0
    mins = [1e18, 1e18, 1e18]
    maxs = [-1e18, -1e18, -1e18]
    for phase_name, parts in phases:
        entries = []
        for idx, part in enumerate(parts, start=1):
            entries.extend(part_to_entries(part, f"{phase_name}_{idx}"))
            tex = part.get("tex")
            if tex:
                textured_parts += 1
                for key in ("file", "material", "width_mm", "height_mm"):
                    if key not in tex:
                        errors.append(f"{phase_name}: part {part.get('name')} tex missing {key}")
                if "file" in tex and not Path(str(tex["file"])).exists():
                    errors.append(f"{phase_name}: texture file not found: {tex['file']}")
            x, y, z = part["position"]
            sx, sy, sz = part["dimensions"]
            mins = [min(mins[0], x), min(mins[1], y), min(mins[2], z)]
            maxs = [max(maxs[0], x + sx), max(maxs[1], y + sy), max(maxs[2], z + sz)]
        errors.extend(f"{phase_name}: {e}" for e in validate_entries(entries, known_tools))
        batches = (len(entries) + BATCH_ENTRY_LIMIT - 1) // BATCH_ENTRY_LIMIT
        phase_stats[phase_name] = {"parts": len(parts), "entries": len(entries), "batches": batches}
        all_entries.extend(entries)
        total_parts += len(parts)
    return {
        "ok": not errors,
        "parts": total_parts,
        "textured_parts": textured_parts,
        "inner_calls": len(all_entries),
        "batches": (len(all_entries) + BATCH_ENTRY_LIMIT - 1) // BATCH_ENTRY_LIMIT,
        "phases": phase_stats,
        "materials": [m[0] for m in materials],
        "bbox_estimate_mm": {"min": mins, "max": maxs},
        "errors": errors[:30],
    }


async def build_phase(b: Bench, conn, phase_name: str, parts: list[dict],
                      created: list[dict], stats: dict) -> None:
    b.phase = phase_name
    started = time.perf_counter()
    pending_entries: list[dict] = []
    pending_meta: list[tuple[str, str, dict | None, bool]] = []

    async def flush():
        nonlocal pending_entries, pending_meta
        if not pending_entries:
            return
        errors = validate_entries(pending_entries, {"create_component", "transform_entities"})
        if errors:
            raise ValueError(f"offline validation failed in {phase_name}: {errors[:5]}")
        res, _ = await b.call(conn, "batch", {"calls": pending_entries})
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
                created.append({"id": payload["id"], "mat": meta[1],
                                "name": payload.get("name"), "tex": meta[2],
                                "smooth": meta[3]})
        pending_entries = []
        pending_meta = []

    for idx, part in enumerate(parts, start=1):
        entries = part_to_entries(part, f"{phase_name}_{idx}")
        if len(pending_entries) + len(entries) > BATCH_ENTRY_LIMIT:
            await flush()
        for e in entries:
            pending_entries.append(e)
            pending_meta.append(("create" if e["tool"] == "create_component" else "transform",
                                 part["mat"], part.get("tex"), bool(part.get("smooth"))))
    await flush()
    elapsed = time.perf_counter() - started
    stats["phase_seconds"][phase_name] = elapsed
    stats["phase_parts"][phase_name] = len(parts)


async def paint_materials(b: Bench, conn, created: list[dict],
                          materials: list[tuple]) -> dict:
    b.phase = "materials"
    started = time.perf_counter()
    create_t = 0.0
    for item in materials:
        name, color = item[0], item[1]
        args = {"name": name, "color": color}
        if len(item) > 2 and item[2] is not None:
            args["alpha"] = float(item[2])
        _, dt = await b.call(conn, "create_material", args)
        create_t += dt
    # Textured groups get their textured material in paint_textures; skip base colour paint there.
    targets = [c for c in created if not c.get("tex")]
    paint_t = 0.0
    painted = 0
    for i in range(0, len(targets), PAINT_CHUNK):
        chunk = targets[i:i + PAINT_CHUNK]
        calls = [{"tool": "set_material", "arguments": {"id": str(c["id"]), "material": c["mat"]}}
                 for c in chunk]
        res, dt = await b.call(conn, "batch", {"calls": calls})
        paint_t += dt
        if not isinstance(res, dict) or res.get("ok") is not True:
            raise RuntimeError(f"paint batch failed: {res!r}")
        painted += len(chunk)
    total = time.perf_counter() - started
    return {"seconds": total, "create_seconds": create_t, "paint_seconds": paint_t,
            "painted": painted, "materials": [m[0] for m in materials]}


async def paint_textures(b: Bench, conn, created: list[dict]) -> dict:
    """Create each texture material once, then reuse it via batched set_material."""
    b.phase = "textures"
    started = time.perf_counter()
    groups: dict[str, list[tuple[dict, dict]]] = {}
    for item in created:
        tex = item.get("tex")
        if tex:
            groups.setdefault(tex["material"], []).append((item, tex))
    textured = 0
    mats = list(groups.keys())
    for mat, items in groups.items():
        first_item, first_tex = items[0]
        await b.call(conn, "set_texture", {
            "id": str(first_item["id"]),
            "texture": first_tex["file"],
            "material": mat,
            "width_mm": first_tex["width_mm"],
            "height_mm": first_tex["height_mm"],
        })
        textured += 1
        rest = [it for it, _ in items[1:]]
        for i in range(0, len(rest), PAINT_CHUNK):
            chunk = rest[i:i + PAINT_CHUNK]
            calls = [{"tool": "set_material", "arguments": {"id": str(c["id"]), "material": mat}}
                     for c in chunk]
            res, _ = await b.call(conn, "batch", {"calls": calls})
            if not isinstance(res, dict) or res.get("ok") is not True:
                raise RuntimeError(f"texture paint batch failed: {res!r}")
            textured += len(chunk)
    elapsed = time.perf_counter() - started
    return {"seconds": round(elapsed, 3), "textured": textured, "materials": mats}


async def smooth_curved(b: Bench, conn, created: list[dict], chunk: int = 80) -> dict:
    """Soften/smooth curved groups (spheres, cylinders, cones) via soften_smooth."""
    b.phase = "smoothing"
    started = time.perf_counter()
    ids = [str(item["id"]) for item in created if item.get("smooth")]
    edges_total = 0
    calls_count = 0
    for i in range(0, len(ids), chunk):
        part = ids[i:i + chunk]
        calls = [{"tool": "soften_smooth", "arguments": {
            "id": eid, "angle_deg": 45.0, "soft": True, "smooth": True}} for eid in part]
        res, _ = await b.call(conn, "batch", {"calls": calls})
        if not isinstance(res, dict) or res.get("ok") is not True:
            raise RuntimeError(f"smoothing batch failed: {res!r}")
        calls_count += len(part)
        for out in res.get("results", []):
            r = out.get("result") if isinstance(out, dict) else None
            if isinstance(r, dict):
                edges_total += int(r.get("edges", 0))
    elapsed = time.perf_counter() - started
    return {"seconds": round(elapsed, 3), "smoothed": len(ids), "edges": edges_total}


async def assign_layers_by_prefix(b: Bench, conn, layer_names: list[str]) -> dict:
    """Create layers via MCP and bulk-assign top-level groups by `<Layer>__` name prefix.

    Benchmark-only bulk helper: for 5208 groups one eval_ruby call is much faster
    than thousands of RPC undo steps. The canonical general-purpose MCP tool is
    `set_entity_layer` (M6); use it for single/small updates. This helper relies
    on the generator's naming convention `<Layer>__<tag>__<counter>` and returns
    {assigned, total_groups, missing, layers} for verification.
    """
    b.phase = "layers"
    started = time.perf_counter()
    create_t = 0.0
    for name in layer_names:
        _, dt = await b.call(conn, "create_layer", {"name": name})
        create_t += dt
    code = r'''
require 'json'
m = Sketchup.active_model
assigned = 0
missing_layers = []
groups = m.entities.grep(Sketchup::Group)
groups.each do |g|
  prefix = g.name.to_s.split("__", 2)[0]
  layer = prefix.empty? ? nil : m.layers[prefix]
  if layer
    g.layer = layer
    assigned += 1
  else
    missing_layers << g.name unless g.name.to_s.empty?
  end
end
{assigned: assigned, total_groups: groups.length, missing: missing_layers.first(10),
 layers: m.layers.map { |l| l.name }}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    info = json_from_ruby(res)
    elapsed = time.perf_counter() - started
    info["seconds"] = round(elapsed, 3)
    info["create_seconds"] = round(create_t, 3)
    return info


async def build_scene_level(conn, level: str, phases: list[tuple[str, list[dict]]],
                            materials: list[tuple], out_dir: Path,
                            prefix: str, smoke: bool = False,
                            layers: list[str] | None = None,
                            transparent_back_material: bool = False,
                            rendering_options: dict | None = None,
                            camera_vec=(0.8, -1.7, 0.45), camera_distance_factor: float = 1.95,
                            camera_fov: float = 35.0, width: int = 1400,
                            height: int = 1000) -> dict:
    b = Bench()
    total_parts = sum(len(parts) for _, parts in phases)
    new_info = await new_empty_model(b, conn, level)
    info0, _ = await b.call(conn, "get_model_info", {})
    smoke_info = None
    if smoke:
        try:
            smoke_info = await smoke_test_model(conn, b)
        except Exception as exc:  # noqa: BLE001
            smoke_info = {"ok": False, "error": str(exc)}
        info0, _ = await b.call(conn, "get_model_info", {})

    created: list[dict] = []
    stats = {"batches": 0, "inner_calls": 0, "phase_seconds": {}, "phase_parts": {}}
    geom_start = time.perf_counter()
    for phase_name, parts in phases:
        await build_phase(b, conn, phase_name, parts, created, stats)
    geom_elapsed = time.perf_counter() - geom_start

    info1, _ = await b.call(conn, "get_model_info", {})
    layer_stats = await assign_layers_by_prefix(b, conn, layers) if layers else None
    smooth_stats = await smooth_curved(b, conn, created)
    material_stats = await paint_materials(b, conn, created, materials)
    texture_stats = await paint_textures(b, conn, created)
    transparency_stats = None
    if transparent_back_material or rendering_options:
        transparency_stats = {}
        if transparent_back_material:
            b.phase = "transparency"
            code = r'''
require 'json'
m = Sketchup.active_model
count = 0
m.entities.grep(Sketchup::Group).each do |g|
  g.entities.grep(Sketchup::Face).each do |f|
    mat = f.material
    if mat && mat.alpha < 0.999
      f.back_material = mat
      count += 1
    end
  end
end
{faces: count}.to_json
'''
            res, _ = await b.call(conn, "eval_ruby", {"code": code})
            transparency_stats["back_faces"] = json_from_ruby(res)
        if rendering_options:
            b.phase = "rendering_options"
            res, _ = await b.call(conn, "set_rendering_options", {"options": rendering_options})
            transparency_stats["rendering_options"] = res
            await b.call(conn, "eval_ruby", {
                "code": "m=Sketchup.active_model; m.styles.update_selected_style if m.styles.respond_to?(:update_selected_style); {ok: true}.to_json"})
    info2, _ = await b.call(conn, "get_model_info", {})

    skp_path = out_dir / f"{prefix}-{level}.skp"
    png_path = out_dir / f"{prefix}-{level}.png"
    save_info = await save_model(b, conn, str(skp_path))
    shot_info = await render_png(b, conn, str(png_path), width=width, height=height,
                                 camera_vec=camera_vec, distance_factor=camera_distance_factor,
                                 fov=camera_fov)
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
        "layers": layer_stats,
        "smoothing": smooth_stats,
        "materials": material_stats,
        "textures": texture_stats,
        "transparency": transparency_stats,
        "smoke": smoke_info,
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
