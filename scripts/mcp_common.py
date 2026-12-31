#!/usr/bin/env python
"""Generic MCP transport/runner helpers for SketchUp scripts.

Use this module for any task that talks to the live SketchUp MCP bridge:
- persistent connection import/re-export;
- timed Bench.call with JSON extraction;
- offline validation of batch entries;
- lifecycle helpers via eval_ruby (new empty model, save, camera/PNG);
- one-batch smoke test in a fresh model.

Benchmark-specific geometry helpers live in scripts/mcp_bench_common.py.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402,F401
from sketchup_mcp.errors import SketchUpError  # noqa: E402,F401

BATCH_ENTRY_LIMIT = 140


class Bench:
    """Timed MCP caller that records every request in a list."""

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
            if not any(k in args for k in ("move", "rotation", "scale", "mirror")):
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


# ---------------------------------------------------------------------------
# Lifecycle (eval_ruby only; excluded from geometry timing)
# ---------------------------------------------------------------------------
async def new_empty_model(b: Bench, conn, level: str = "") -> dict:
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
    """One small batch in a fresh model: create -> rotate -> delete."""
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
