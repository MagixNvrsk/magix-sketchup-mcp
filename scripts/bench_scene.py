#!/usr/bin/env python
"""Build a complex SketchUp scene through one persistent MCP connection and time it.

Usage (from the fork root, SketchUp running with the plugin server):
    uv run python scripts/bench_scene.py
    uv run python scripts/bench_scene.py --report docs/benchmark-scene-2026-12-31.md

The scene is placed at X=15000 mm (away from existing model objects), named
with BENCH_ prefix, and left in the active model for visual review. The model
is not saved. Each phase is timed; failures are collected and reported.
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402

PHASES = [
    ("primitives", "Примитивы: плита, стена, колонна + массив, стол, цилиндр/конус/сфера"),
    ("batch", "Batch: 3 объекта + $ref-перемещение"),
    ("selection_transform", "Выделение, transform_entities, copy_entities"),
    ("fillet_chamfer", "chamfer_edges и fillet_edges (по 12 рёбер)"),
    ("materials_textures", "Материалы, текстуры, позиционирование текстуры"),
    ("render_style", "rendering_options и стили"),
    ("measure", "measure_distance / measure_area / measure_angle"),
    ("explode_delete", "explode + delete_entities с ignore_missing"),
    ("purge", "purge_materials"),
]


class Bench:
    def __init__(self):
        self.calls = []
        self.phases = {}
        self.errors = []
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

    def start(self, phase):
        self.phase = phase
        self._phase_start = time.perf_counter()

    def end(self):
        self.phases[self.phase] = time.perf_counter() - self._phase_start


def _extract_id(payload):
    if isinstance(payload, dict) and "id" in payload:
        return payload["id"]
    raise ValueError(f"no id in response: {payload!r}")


def _first_face_id(payload):
    text = json.dumps(payload)
    # list_entities returns {"entities": [{"id": ..., "type": "face"}, ...]}
    if isinstance(payload, dict):
        for item in payload.get("entities", []):
            if isinstance(item, dict) and item.get("type") == "face" and "id" in item:
                return item["id"]
    raise ValueError(f"no face id in response: {text[:300]}")


async def main_async(args):
    conn = await get_connection()
    b = Bench()
    try:
        info0, _ = await b.call(conn, "get_model_info", {})
        prefix = "BENCH_"
        base_x = 15000.0

        # ---------- primitives ----------
        b.start("primitives")
        base, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x, 0, 0],
            "dimensions": [3200, 2200, 150], "name": prefix + "BASE_SLAB"})
        base_id = _extract_id(base)
        wall, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x, 2080, 150],
            "dimensions": [3200, 120, 1600], "name": prefix + "BACK_WALL"})
        col1, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 300, 200, 150],
            "dimensions": [260, 260, 1500], "name": prefix + "COLUMN_1"})
        col1_id = _extract_id(col1)
        cols, _ = await b.call(conn, "copy_entities", {
            "ids": [str(col1_id)], "count": 3, "offset": [700, 0, 0]})
        await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 100, 800, 1150],
            "dimensions": [2600, 900, 100], "name": prefix + "TABLETOP"})
        cyl, _ = await b.call(conn, "create_component", {
            "type": "cylinder", "position": [base_x + 1000, 550, 150],
            "dimensions": [260, 0, 700], "name": prefix + "CYLINDER_260x700"})
        cone, _ = await b.call(conn, "create_component", {
            "type": "cone", "position": [base_x + 1450, 550, 150],
            "dimensions": [300, 0, 620], "name": prefix + "CONE_300x620"})
        sphere, _ = await b.call(conn, "create_component", {
            "type": "sphere", "position": [base_x + 1900, 550, 150],
            "dimensions": [300, 0, 0], "name": prefix + "SPHERE_300"})
        b.end()

        # ---------- batch + $ref ----------
        b.start("batch")
        batch_res, _ = await b.call(conn, "batch", {"calls": [
            {"tool": "create_component", "as": "a", "arguments": {
                "type": "cube", "position": [base_x + 250, 1000, 1250],
                "dimensions": [260, 260, 180], "name": prefix + "BOX_A"}},
            {"tool": "create_component", "as": "b", "arguments": {
                "type": "cube", "position": [base_x + 650, 1000, 1250],
                "dimensions": [260, 260, 180], "name": prefix + "BOX_B"}},
            {"tool": "create_component", "as": "c", "arguments": {
                "type": "cube", "position": [base_x + 1050, 1000, 1250],
                "dimensions": [260, 260, 180], "name": prefix + "BOX_C"}},
            {"tool": "transform_entities", "arguments": {
                "ids": [{"$ref": "a.id"}], "move": [0, 0, 80]}},
        ]})
        batch_ok = isinstance(batch_res, dict) and batch_res.get("ok") is True
        if not batch_ok:
            raise RuntimeError(f"batch failed: {batch_res!r}")
        box_a_id = batch_res["results"][0]["result"]["id"]
        box_b_id = batch_res["results"][1]["result"]["id"]
        b.end()

        # ---------- selection / transform / copy ----------
        b.start("selection_transform")
        await b.call(conn, "set_selection", {"ids": [str(base_id)], "mode": "replace"})
        sel, _ = await b.call(conn, "get_selection", {})
        await b.call(conn, "set_selection", {"mode": "replace"})
        await b.call(conn, "transform_entities", {
            "ids": [str(box_b_id)], "move": [0, 350, 0], "rotation": [0, 0, 15]})
        copied, _ = await b.call(conn, "copy_entities", {
            "ids": [str(box_b_id)], "count": 2, "offset": [220, 0, 0]})
        b.end()

        # ---------- chamfer / fillet ----------
        b.start("fillet_chamfer")
        ch, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 2150, 1000, 1250],
            "dimensions": [200, 200, 180], "name": prefix + "CHAMFER_BLOCK"})
        ch_id = _extract_id(ch)
        ch_res, ch_time = await b.call(conn, "chamfer_edges", {
            "entity_id": str(ch_id), "distance": 15})
        fi, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 2420, 1000, 1250],
            "dimensions": [200, 200, 180], "name": prefix + "FILLET_BLOCK"})
        fi_id = _extract_id(fi)
        fi_res, fi_time = await b.call(conn, "fillet_edges", {
            "entity_id": str(fi_id), "radius": 20, "segments": 8})
        if ch_res.get("edges_chamfered") != 12:
            raise RuntimeError(f"chamfer expected 12 edges: {ch_res!r}")
        if fi_res.get("edges_filleted") != 12:
            raise RuntimeError(f"fillet expected 12 edges: {fi_res!r}")
        if not (fi_res.get("stats", {}).get("softened_edges", 0) > 0):
            raise RuntimeError(f"fillet did not soften edges: {fi_res.get('stats')}")
        b.end()

        # ---------- materials / textures ----------
        b.start("materials_textures")
        await b.call(conn, "create_material", {
            "name": "BENCH_WALNUT", "color": "#8B5A2B"})
        await b.call(conn, "create_material", {
            "name": "BENCH_STONE", "color": "#778899", "roughness": 0.8})
        await b.call(conn, "set_material", {"id": str(base_id), "material": "BENCH_STONE"})
        await b.call(conn, "set_material", {"id": str(col1_id), "material": "BENCH_WALNUT"})
        tex_cube, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 2850, 600, 150],
            "dimensions": [240, 240, 240], "name": prefix + "TEXTURE_CUBE"})
        tex_id = _extract_id(tex_cube)
        faces, _ = await b.call(conn, "list_entities", {
            "entity_id": str(tex_id), "types": ["face"], "limit": 10})
        face_id = _first_face_id(faces)
        st, _ = await b.call(conn, "set_texture", {
            "id": str(face_id), "texture": "C:/skwork/tex-probe.png",
            "material": "BENCH_TEX", "width_mm": 120, "height_mm": 120})
        gt1, _ = await b.call(conn, "get_face_texture", {"id": str(face_id)})
        pt, _ = await b.call(conn, "position_texture", {
            "id": str(face_id), "rotation_deg": 30, "front": True})
        gt2, _ = await b.call(conn, "get_face_texture", {"id": str(face_id)})
        if not gt2.get("positioned"):
            raise RuntimeError(f"position_texture not active: {gt2!r}")
        b.end()

        # ---------- rendering / styles ----------
        b.start("render_style")
        ro1, _ = await b.call(conn, "get_rendering_options", {"keys": ["RenderMode", "Texture"]})
        await b.call(conn, "set_rendering_options", {"options": {"RenderMode": 3}})
        await b.call(conn, "set_rendering_options", {"options": {"RenderMode": 2}})
        styles, _ = await b.call(conn, "list_styles", {})
        selected = styles.get("selected") if isinstance(styles, dict) else None
        if selected:
            await b.call(conn, "set_style", {"name": selected})
        b.end()

        # ---------- measure ----------
        b.start("measure")
        md, md_t = await b.call(conn, "measure_distance", {
            "p1": [base_x, 0, 0], "p2": [base_x + 3200, 0, 0]})
        ma, _ = await b.call(conn, "measure_area", {"id": str(face_id)})
        mg, _ = await b.call(conn, "measure_angle", {
            "p1": [base_x + 200, 0, 0], "apex": [base_x, 0, 0],
            "p2": [base_x, 0, 200]})
        if abs(float(md) - 3200.0) > 1e-6:
            raise RuntimeError(f"measure_distance expected 3200, got {md}")
        b.end()

        # ---------- explode / delete ----------
        b.start("explode_delete")
        ex, _ = await b.call(conn, "create_component", {
            "type": "cube", "position": [base_x + 2500, 1550, 150],
            "dimensions": [160, 160, 160], "name": prefix + "EXPLODE_CUBE"})
        ex_id = _extract_id(ex)
        ex_res, _ = await b.call(conn, "explode", {"id": str(ex_id)})
        new_ids = ex_res.get("new_entity_ids") or []
        if not new_ids:
            raise RuntimeError(f"explode returned no ids: {ex_res!r}")
        del_res, _ = await b.call(conn, "delete_entities", {
            "ids": [str(new_ids[0]), "999999999"], "ignore_missing": True})
        if del_res.get("deleted") != 1 or 999999999 not in del_res.get("missing", []):
            raise RuntimeError(f"delete_entities ignore_missing unexpected: {del_res!r}")
        await b.call(conn, "delete_entities", {
            "ids": [str(i) for i in new_ids[1:]], "ignore_missing": True})
        b.end()

        # ---------- purge ----------
        b.start("purge")
        await b.call(conn, "purge_materials", {})
        b.end()

        # frame the benchmark scene and save a screenshot for verification
        cam_code = r'''
m = Sketchup.active_model
groups = m.entities.grep(Sketchup::Group).select { |g| g.name.to_s.start_with?("BENCH_") }
bb = Geom::BoundingBox.new
groups.each { |g| bb.add(g.bounds) }
center = bb.center
diag = bb.diagonal
v = Geom::Vector3d.new(1.1, -1.6, 0.8); v.length = diag * 1.35
cam = Sketchup::Camera.new(center + v, center, Geom::Vector3d.new(0, 0, 1))
cam.perspective = true; cam.fov = 35
m.active_view.camera = cam
m.selection.clear
ok = m.active_view.write_image(filename: "C:/skwork/bench-scene.png", width: 1600, height: 1000, antialias: true)
{ groups: groups.size, image_ok: ok }.to_json
'''
        b.phase = "camera"
        cam_res, _ = await b.call(conn, "eval_ruby", {"code": cam_code})
        info1, _ = await b.call(conn, "get_model_info", {})
        total = sum(c[2] for c in b.calls)
        result = {
            "ok": not b.errors,
            "total_calls": len(b.calls),
            "total_seconds": round(total, 3),
            "phase_seconds": {k: round(v, 3) for k, v in b.phases.items()},
            "errors": b.errors,
            "entities_before": info0.get("entity_count"),
            "entities_after": info1.get("entity_count"),
            "chamfer": {"id": ch_res.get("id"), "edges": ch_res.get("edges_chamfered"),
                        "seconds": round(ch_time, 3), "stats": ch_res.get("stats")},
            "fillet": {"id": fi_res.get("id"), "edges": fi_res.get("edges_filleted"),
                       "seconds": round(fi_time, 3), "stats": fi_res.get("stats")},
            "measure": {"distance": md, "area": ma, "angle": mg},
            "texture": {"set": st, "before": gt1, "after": gt2},
            "batch": {"ok": batch_ok, "count": batch_res.get("count")},
            "selection": sel,
            "render_options": ro1,
            "styles": styles,
            "camera": cam_res,
            "model": {"path": info1.get("path"), "title": info1.get("title"),
                      "bbox_mm": info1.get("bounding_box_mm")},
            "calls": [
                {"phase": ph, "tool": tool, "seconds": round(dt, 3), "ok": ok, "error": err}
                for ph, tool, dt, ok, err in b.calls
            ],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.report:
            lines = [
                "# Benchmark-сцена SketchUp — 2026-12-31",
                "",
                "Сцена построена через одно постоянное MCP-соединение в модели "
                f"`{info1.get('path')}` (не сохранялась), объекты с префиксом `BENCH_`.",
                "",
                f"- Вызовов: **{result['total_calls']}**, суммарное время: **{result['total_seconds']} с**",
                f"- Сущностей в модели: {result['entities_before']} → {result['entities_after']}",
                f"- Ошибок: {len(result['errors'])}",
                "",
                "## Время по фазам",
                "",
                "| Фаза | Время, с | Вызовов |",
                "|---|---:|---:|",
            ]
            for key, label in PHASES:
                count = sum(1 for c in b.calls if c[0] == key)
                lines.append(f"| {label} | {result['phase_seconds'].get(key, 0):.3f} | {count} |")
            lines += [
                "",
                "## Проверки функций",
                "",
                f"- batch с `$ref`: ok={batch_ok}, шагов={batch_res.get('count')}",
                f"- copy_entities (3 колонны + 2 копии): выполнено",
                f"- chamfer_edges: id={ch_res.get('id')}, рёбер={ch_res.get('edges_chamfered')}, "
                f"{ch_time:.3f} с, stats={ch_res.get('stats')}",
                f"- fillet_edges: id={fi_res.get('id')}, рёбер={fi_res.get('edges_filleted')}, "
                f"{fi_time:.3f} с, stats={fi_res.get('stats')}",
                f"- texture: material={gt2.get('material')}, positioned={gt2.get('positioned')}, "
                f"width_mm={gt2.get('texture', {}).get('width_mm')}",
                f"- measure: distance={md}, area={ma}, angle={mg}",
                f"- explode: {len(new_ids)} новых id; delete_entities ignore_missing: {del_res}",
                f"- rendering_options до: {ro1}",
                f"- стиль: {styles}",
                f"- камера/скриншот: {cam_res} (C:/skwork/bench-scene.png)",
                "",
                "## Ошибки",
                "",
            ]
            lines += [f"- {e}" for e in result["errors"]] or ["- нет"]
            lines += ["", "Полный список вызовов — в JSON-выводе скрипта."]
            Path(args.report).write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"\nReport written: {args.report}")
        return 0 if result["ok"] else 1
    finally:
        await close_connection()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default=None, help="Write markdown report to this path")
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
