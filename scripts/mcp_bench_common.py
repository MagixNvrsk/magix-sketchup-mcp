#!/usr/bin/env python
"""Shared MCP benchmark runner for SketchUp.

Used by scripts/bench_colosseum.py and other landmark benchmarks:
- persistent connection and timed MCP calls;
- batch chunking with offline validation before anything is sent;
- model lifecycle helpers (new empty model, smoke test, save, camera/screenshot);
- material creation/painting (timed separately from geometry);
- primitive/oriented-box/beam part helpers and bbox estimates.

Geometry is built only with MCP tools; eval_ruby is used only for lifecycle
(new model, save, camera/screenshot) and excluded from geometry timing.
"""
from __future__ import annotations

import asyncio
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402,F401
from sketchup_mcp.errors import SketchUpError  # noqa: E402,F401

BATCH_ENTRY_LIMIT = 140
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


# ---------------------------------------------------------------------------
# MCP call / validation helpers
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


def json_from_ruby(text) -> dict:
    if isinstance(text, dict):
        return text
    if isinstance(text, str):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}
    return {"raw": text}


def _is_num3(value) -> bool:
    return (isinstance(value, (list, tuple)) and len(value) == 3 and
            all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value))


def validate_entries(entries: list[dict], known_tools: set[str]) -> list[str]:
    """Offline validation of batch calls before they reach SketchUp."""
    errors: list[str] = []
    env: set[str] = set()
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"entry #{i}: not an object")
            continue
        tool = entry.get("tool")
        args = entry.get("arguments")
        if tool not in known_tools:
            errors.append(f"entry #{i}: unknown tool {tool!r}")
            continue
        if not isinstance(args, dict):
            errors.append(f"entry #{i} ({tool}): arguments must be an object")
            continue
        as_name = entry.get("as")
        if as_name is not None:
            if not isinstance(as_name, str) or not as_name:
                errors.append(f"entry #{i} ({tool}): bad 'as' name")
            elif as_name in env:
                errors.append(f"entry #{i} ({tool}): duplicate 'as' name {as_name!r}")
            else:
                env.add(as_name)

        if tool == "create_component":
            typ = args.get("type")
            if typ not in ("cube", "cylinder", "cone", "sphere"):
                errors.append(f"entry #{i}: create_component type must be cube/cylinder/cone/sphere, got {typ!r}")
            pos, dims = args.get("position"), args.get("dimensions")
            if not _is_num3(pos) or not _is_num3(dims):
                errors.append(f"entry #{i}: create_component position/dimensions must be 3 numbers")
            else:
                if typ == "cube" and any(v < 0.1 for v in dims):
                    errors.append(f"entry #{i}: cube dimensions must be >= 0.1 mm, got {dims}")
                if typ == "cylinder" and (dims[0] < 1.0 or dims[2] < 1.0):
                    errors.append(f"entry #{i}: cylinder dims[0]/dims[2] must be >= 1 mm, got {dims}")
                if typ == "cone" and (dims[0] < 1.0 or dims[2] < 1.0):
                    errors.append(f"entry #{i}: cone dims[0]/dims[2] must be >= 1 mm, got {dims}")
                if typ == "sphere" and dims[0] < 1.0:
                    errors.append(f"entry #{i}: sphere dims[0] must be >= 1 mm, got {dims}")
            if typ in ("cylinder", "cone", "sphere"):
                seg = args.get("segments", 24)
                if not isinstance(seg, int) or isinstance(seg, bool) or not (3 <= seg <= 128):
                    errors.append(f"entry #{i}: segments must be int in 3..128, got {seg!r}")
        elif tool == "transform_entities":
            ids = args.get("ids")
            if not isinstance(ids, list) or not ids:
                errors.append(f"entry #{i}: transform_entities ids must be non-empty")
            else:
                for raw in ids:
                    if isinstance(raw, dict) and "$ref" in raw:
                        name = str(raw["$ref"]).split(".", 1)[0]
                        if name not in env:
                            errors.append(f"entry #{i}: unresolved $ref {raw['$ref']!r}")
                    elif not isinstance(raw, (str, int)):
                        errors.append(f"entry #{i}: bad transform id {raw!r}")
            has_action = any(k in args for k in ("move", "rotation", "scale", "mirror"))
            if not has_action:
                errors.append(f"entry #{i}: transform_entities needs move/rotation/scale/mirror")
            if "rotation" in args and not _is_num3(args["rotation"]):
                errors.append(f"entry #{i}: rotation must be 3 numbers")
            if "scale" in args:
                if not _is_num3(args["scale"]):
                    errors.append(f"entry #{i}: scale must be 3 numbers")
                elif any(abs(v) <= 1e-9 for v in args["scale"]):
                    errors.append(f"entry #{i}: scale values must be non-zero")
        elif tool == "set_material":
            if "id" not in args or "material" not in args:
                errors.append(f"entry #{i}: set_material needs id and material")
        elif tool == "delete_entities":
            if not isinstance(args.get("ids"), list) or not args["ids"]:
                errors.append(f"entry #{i}: delete_entities ids must be non-empty list")
    return errors


def plan_dry_run(phases: list[tuple[str, list[dict]]], materials: list[tuple[str, str]]) -> dict:
    """Validate a benchmark plan without connecting to SketchUp."""
    known_tools = {"create_component", "transform_entities", "set_material", "delete_entities"}
    all_entries: list[dict] = []
    errors: list[str] = []
    phase_stats = {}
    total_parts = 0
    mins = [1e18, 1e18, 1e18]
    maxs = [-1e18, -1e18, -1e18]
    for phase_name, parts in phases:
        entries = []
        idx = 0
        for part in parts:
            idx += 1
            entries.extend(part_to_entries(part, f"{phase_name}_{idx}"))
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
        "inner_calls": len(all_entries),
        "batches": (len(all_entries) + BATCH_ENTRY_LIMIT - 1) // BATCH_ENTRY_LIMIT,
        "phases": phase_stats,
        "materials": [m[0] for m in materials],
        "bbox_estimate_mm": {"min": mins, "max": maxs},
        "errors": errors[:30],
    }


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


# ---------------------------------------------------------------------------
# Lifecycle (eval_ruby only; excluded from geometry timing)
# ---------------------------------------------------------------------------
async def new_empty_model(b: Bench, conn, level: str) -> dict:
    b.phase = "lifecycle"
    code = r'''
require 'json'
ok = Sketchup.file_new
m = Sketchup.active_model
m.start_operation("Clear template", true)
m.entities.clear!
m.commit_operation
{ok: ok.to_s, title: m.title, path: m.path, entities: m.entities.length}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    return json_from_ruby(res)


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
    return json_from_ruby(res)


async def render_png(b: Bench, conn, path: str, width: int = 1400, height: int = 1000,
                     camera_vec=(0.8, -1.7, 0.45), distance_factor: float = 1.95,
                     fov: float = 35.0) -> dict:
    b.phase = "screenshot"
    safe = path.replace("\\", "/")
    vx, vy, vz = camera_vec
    code = f'''
require 'json'
m = Sketchup.active_model
bb = Geom::BoundingBox.new
m.entities.each {{ |e| bb.add(e.bounds) if e.respond_to?(:bounds) && e.bounds.valid? }}
center = bb.center
diag = bb.diagonal
v = Geom::Vector3d.new({vx}, {vy}, {vz})
v.length = diag * {distance_factor}
cam = Sketchup::Camera.new(center + v, center, Geom::Vector3d.new(0, 0, 1))
cam.perspective = true
cam.fov = {fov}
m.active_view.camera = cam
m.selection.clear
m.active_view.refresh
ok = m.active_view.write_image(filename: "{safe}", width: {width}, height: {height}, antialias: true)
{{ok: ok, width: {width}, height: {height}, entities: m.entities.length,
  bbox_min: [bb.min.x.to_mm, bb.min.y.to_mm, bb.min.z.to_mm],
  bbox_max: [bb.max.x.to_mm, bb.max.y.to_mm, bb.max.z.to_mm]}}.to_json
'''
    res, _ = await b.call(conn, "eval_ruby", {"code": code})
    return json_from_ruby(res)


async def smoke_test_model(conn, b: Bench) -> dict:
    """One small batch in the fresh model: create -> rotate -> delete."""
    b.phase = "smoke"
    calls = [
        {"tool": "create_component", "as": "smoke", "arguments": {
            "type": "cube", "position": [0, 0, 0],
            "dimensions": [200, 20, 20], "name": "BENCH_SMOKE"}},
        {"tool": "transform_entities", "arguments": {
            "ids": [{"$ref": "smoke.id"}], "rotation": [0, -90, 0]}},
    ]
    res, _ = await b.call(conn, "batch", {"calls": calls})
    if not isinstance(res, dict) or res.get("ok") is not True:
        return {"ok": False, "batch": res}
    smoke_id = res["results"][0]["result"]["id"]
    transform_result = res["results"][1].get("result") if len(res["results"]) > 1 else None
    deleted, _ = await b.call(conn, "delete_entities", {
        "ids": [str(smoke_id)], "ignore_missing": True})
    after, _ = await b.call(conn, "get_model_info", {})
    return {"ok": True, "id": smoke_id, "transform_result": transform_result,
            "deleted": deleted, "entities_after": after.get("entity_count")}


async def build_phase(b: Bench, conn, phase_name: str, parts: list[dict],
                      created: list[dict], stats: dict) -> None:
    b.phase = phase_name
    started = time.perf_counter()
    pending_entries: list[dict] = []
    pending_meta: list[tuple[str, str]] = []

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
                created.append({"id": payload["id"], "mat": meta[1], "name": payload.get("name")})
        pending_entries = []
        pending_meta = []

    idx = 0
    for part in parts:
        idx += 1
        entries = part_to_entries(part, f"{phase_name}_{idx}")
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


async def paint_materials(b: Bench, conn, created: list[dict],
                          materials: list[tuple[str, str]]) -> dict:
    b.phase = "materials"
    started = time.perf_counter()
    create_t = 0.0
    for name, color in materials:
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
            "painted": painted, "materials": [m[0] for m in materials]}


async def build_scene_level(conn, level: str, phases: list[tuple[str, list[dict]]],
                            materials: list[tuple[str, str]], out_dir: Path,
                            prefix: str, smoke: bool = False,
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
    material_stats = await paint_materials(b, conn, created, materials)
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
        "materials": material_stats,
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
