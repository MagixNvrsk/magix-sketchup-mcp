#!/usr/bin/env python3
"""Validate a declarative scene spec (scene-spec-v1) without SketchUp."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

ARCHETYPES = {
    "box", "rect_box", "cylinder", "ellipsoid", "panel",
    "board_deck", "stone_blocks", "glazing", "tree", "bush", "rock", "pot_plant", "slab",
}
CONTAINERS = {"group", "array"}
MAX_DEPTH = 8
MAX_EXPANDED_NODES = 5000
MAX_ARRAY_COUNT = 256


def _num(value, label, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    if positive and value <= 0:
        raise ValueError(f"{label} must be > 0")
    return float(value)


def validate_spec(spec, max_nodes=MAX_EXPANDED_NODES):
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"], warnings, 0
    if spec.get("spec_version") != 1:
        errors.append("spec_version must be 1")
    scene = spec.get("scene")
    if not isinstance(scene, dict):
        errors.append("scene must be an object")
        scene = {}
    else:
        if not isinstance(scene.get("name"), str) or not scene.get("name", "").strip():
            errors.append("scene.name must be a non-empty string")
        if scene.get("units", "mm") != "mm":
            errors.append("scene.units must be 'mm'")
        if "seed" in scene and (isinstance(scene["seed"], bool) or not isinstance(scene["seed"], int)):
            errors.append("scene.seed must be an integer")
    materials = spec.get("materials", [])
    if not isinstance(materials, list):
        errors.append("materials must be an array")
        materials = []
    mat_names = set()
    for i, mat in enumerate(materials):
        if not isinstance(mat, dict):
            errors.append(f"materials[{i}] must be an object")
            continue
        name = mat.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"materials[{i}].name must be a non-empty string")
        elif name in mat_names:
            errors.append(f"duplicate material name: {name}")
        else:
            mat_names.add(name)
        color = mat.get("color")
        if not isinstance(color, list) or len(color) not in (3, 4) or any(
                isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 255 for c in color):
            errors.append(f"materials[{i}].color must be [r,g,b] or [r,g,b,a] in 0..255")
        if "alpha" in mat:
            try:
                _num(mat["alpha"], f"materials[{i}].alpha")
            except ValueError as exc:
                errors.append(str(exc))
    nodes = spec.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array")
        return errors, warnings, 0
    ids: dict[str, dict] = {}
    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"nodes[{i}] must be an object")
            continue
        nid = node.get("id")
        if not isinstance(nid, str) or not nid.strip():
            errors.append(f"nodes[{i}].id must be a non-empty string")
            continue
        if nid in ids:
            errors.append(f"duplicate node id: {nid}")
            continue
        ids[nid] = node
        ntype = node.get("type")
        if not isinstance(ntype, str) or (ntype not in ARCHETYPES and ntype not in CONTAINERS):
            errors.append(f"nodes[{i}] ({nid}) has unknown archetype/type: {ntype!r}")
        params = node.get("params", {})
        if not isinstance(params, dict):
            errors.append(f"nodes[{i}] ({nid}).params must be an object")
        if "position" in node:
            pos = node["position"]
            if not isinstance(pos, list) or len(pos) != 3:
                errors.append(f"{nid}.position must be [x,y,z]")
            else:
                for j, v in enumerate(pos):
                    try:
                        _num(v, f"{nid}.position[{j}]")
                    except ValueError as exc:
                        errors.append(str(exc))
        if "rotation" in node:
            rot = node["rotation"]
            if not isinstance(rot, list) or len(rot) != 3:
                errors.append(f"{nid}.rotation must be [rx,ry,rz] degrees")
            else:
                for j, v in enumerate(rot):
                    try:
                        _num(v, f"{nid}.rotation[{j}]")
                    except ValueError as exc:
                        errors.append(str(exc))
        if "scale" in node:
            sc = node["scale"]
            values = [sc] if isinstance(sc, (int, float)) and not isinstance(sc, bool) else sc
            if not isinstance(values, list) or len(values) not in (1, 3):
                errors.append(f"{nid}.scale must be a number or [sx,sy,sz]")
            else:
                for j, v in enumerate(values):
                    try:
                        _num(v, f"{nid}.scale[{j}]", positive=True)
                    except ValueError as exc:
                        errors.append(str(exc))
        parent = node.get("parent")
        if parent is not None and (not isinstance(parent, str) or parent not in ids and parent not in {
            n.get("id") for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), str)
        }):
            errors.append(f"{nid}.parent references unknown node: {parent!r}")
        if ntype == "array":
            count = params.get("count", 1)
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                errors.append(f"{nid}.params.count must be an integer >= 1")
            elif count > MAX_ARRAY_COUNT:
                errors.append(f"{nid}.params.count {count} exceeds {MAX_ARRAY_COUNT}")
            arch = params.get("archetype")
            if arch not in ARCHETYPES:
                errors.append(f"{nid}.params.archetype must be a known archetype, got {arch!r}")
    # cycles and roots
    roots = [nid for nid, n in ids.items() if not n.get("parent")]
    if len(roots) != 1:
        errors.append(f"exactly one root node is required, got {len(roots)}: {roots}")
    for nid, node in ids.items():
        seen = set()
        cur = nid
        depth = 0
        while cur:
            if cur in seen:
                errors.append(f"cycle in parent chain at {nid}")
                break
            seen.add(cur)
            cur = ids.get(cur, {}).get("parent")
            depth += 1
            if depth > MAX_DEPTH:
                errors.append(f"node {nid} exceeds max depth {MAX_DEPTH}")
                break
    for nid, node in ids.items():
        parent = node.get("parent")
        if parent is None:
            if not isinstance(node.get("tag"), str) or not node.get("tag", "").strip():
                errors.append(f"root node {nid} requires a non-empty tag")
        else:
            tag = node.get("tag")
            if tag not in (None, "", "Layer0", "Untagged", "Тег"):
                errors.append(f"child node {nid} must stay on Layer0 (tag on parent only), got {tag!r}")
    expanded = 0
    for nid, node in ids.items():
        expanded += 1
        if node.get("type") == "array":
            expanded += int(node.get("params", {}).get("count", 1))
    if expanded > max_nodes:
        errors.append(f"expanded node count {expanded} exceeds limit {max_nodes}")
    if errors:
        return errors, warnings, expanded
    return [], warnings, expanded


def _canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _strip_material(value):
    if isinstance(value, dict):
        return {k: _strip_material(v) for k, v in value.items() if k != "material"}
    if isinstance(value, list):
        return [_strip_material(v) for v in value]
    return value


def structural_hash(node: dict) -> str:
    payload = {
        "type": node.get("type"),
        "parent": node.get("parent"),
        "params": _strip_material(node.get("params", {}) if isinstance(node.get("params", {}), dict) else {}),
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def appearance_signature(node: dict) -> str:
    params = node.get("params", {}) if isinstance(node.get("params", {}), dict) else {}
    payload = {
        "position": node.get("position", [0.0, 0.0, 0.0]),
        "rotation": node.get("rotation", [0.0, 0.0, 0.0]),
        "scale": node.get("scale", 1.0),
        "tag": node.get("tag"),
        "material": params.get("material") or node.get("material"),
    }
    return _canonical_json(payload)


def spec_hash(spec: dict) -> str:
    nodes = [{k: v for k, v in n.items() if k not in ("position", "rotation", "scale")}
             for n in spec.get("nodes", []) if isinstance(n, dict)]
    return hashlib.sha256(_canonical_json(nodes).encode("utf-8")).hexdigest()


def predict_increment(previous: dict, new: dict) -> dict:
    """Offline prediction mirroring build_scene(mode=increment)."""
    errs, warnings, _ = validate_spec(new)
    if errs:
        return {"ok": False, "errors": errs, "warnings": warnings}
    old_nodes = {n["id"]: n for n in previous.get("nodes", []) if isinstance(n, dict) and isinstance(n.get("id"), str)}
    new_nodes = {n["id"]: n for n in new.get("nodes", []) if isinstance(n, dict) and isinstance(n.get("id"), str)}
    children: dict[str, list] = {}
    for node in new.get("nodes", []):
        if isinstance(node, dict) and node.get("parent"):
            children.setdefault(node["parent"], []).append(node)
    root = next((n for n in new.get("nodes", []) if isinstance(n, dict) and not n.get("parent")), None)
    old_root = next((n for n in previous.get("nodes", []) if isinstance(n, dict) and not n.get("parent")), None)

    def subtree_count(node: dict) -> int:
        return 1 + sum(subtree_count(c) for c in children.get(node["id"], []))

    counts = {"added": 0, "updated_transform": 0, "updated_params": 0,
              "removed": len(set(old_nodes) - set(new_nodes)), "unchanged": 0}
    if root and old_root and old_root.get("id") != root.get("id"):
        return {"ok": False, "errors": ["root node id changed; use mode=replace"],
                "warnings": warnings}
    if root and old_root and structural_hash(old_root) != structural_hash(root):
        return {"ok": False, "errors": ["root node type/params changed; use mode=replace"],
                "warnings": warnings}

    def visit(node: dict) -> None:
        nid = node["id"]
        old = old_nodes.get(nid)
        if old is None:
            counts["added"] += subtree_count(node)
            return
        same = (old.get("type") == node.get("type") and old.get("parent") == node.get("parent")
                and structural_hash(old) == structural_hash(node))
        if not same:
            counts["updated_params"] += 1
            return
        if appearance_signature(old) != appearance_signature(node):
            counts["updated_transform"] += 1
        else:
            counts["unchanged"] += 1
        for child in children.get(nid, []):
            visit(child)

    if root:
        visit(root)
    return {
        "ok": True,
        "mode": "predict",
        "root_node_id": root.get("id") if root else None,
        "spec_hash": spec_hash(new),
        "added": counts["added"],
        "updated_transform": counts["updated_transform"],
        "updated_params": counts["updated_params"],
        "updated": counts["updated_transform"] + counts["updated_params"],
        "removed": counts["removed"],
        "unchanged": counts["unchanged"],
        "warnings": warnings,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="Path to scene spec JSON")
    parser.add_argument("--max-nodes", type=int, default=MAX_EXPANDED_NODES)
    parser.add_argument("--predict", action="store_true",
                        help="Predict build_scene(mode=increment) diff against --previous")
    parser.add_argument("--previous", type=Path, help="Previous spec JSON for --predict")
    args = parser.parse_args(argv)
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.predict:
        if args.previous is None:
            print("ERROR: --predict requires --previous PREVIOUS_SPEC.json", file=sys.stderr)
            return 2
        try:
            previous = json.loads(args.previous.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        prediction = predict_increment(previous, spec)
        print(json.dumps(prediction, ensure_ascii=False, indent=2))
        return 0 if prediction.get("ok") else 2
    errors, warnings, expanded = validate_spec(spec, args.max_nodes)
    for w in warnings:
        print(f"WARNING: {w}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(f"OK: spec valid, expanded_nodes={expanded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
