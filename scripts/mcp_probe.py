#!/usr/bin/env python
"""One consolidated read-only probe of the live SketchUp MCP bridge.

Replaces several exploratory calls with a single eval_ruby JSON request and
prints model/plugin/API facts. Usage:

    python scripts/mcp_probe.py
    python scripts/mcp_probe.py --active-model-only
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sketchup_mcp.connection import close_connection, get_connection  # noqa: E402
from sketchup_mcp.errors import SketchUpError  # noqa: E402


PROBE_CODE = r'''
require 'json'
m = Sketchup.active_model
{
  sketchup: Sketchup.version,
  plugin_loaded: defined?(MCPforSketchUp) ? true : false,
  plugin_version: (defined?(MCPforSketchUp::Core::Config::DEFAULTS) ? "loaded" : nil),
  server_running: (defined?(MCPforSketchUp::Core::Application) ? MCPforSketchUp::Core::Application.running? : nil),
  model_title: m.title,
  model_path: m.path,
  model_modified: m.modified?,
  entity_count: m.entities.length,
  units: m.options["UnitsOptions"]["LengthUnit"],
  tool_count_unknown: true,
  has_eval: Sketchup.respond_to?(:file_new),
  save_arity: m.method(:save).arity,
  camera_perspective: m.active_view.camera.perspective?,
  camera_fov: m.active_view.camera.fov,
  active_view_width: m.active_view.vpwidth,
  active_view_height: m.active_view.vpheight
}.to_json
'''


async def main_async(args):
    conn = await get_connection()
    try:
        result = await conn.send_command("eval_ruby", {"code": PROBE_CODE})
        content = result.get("content") if isinstance(result, dict) else None
        text = content[0].get("text", "") if isinstance(content, list) and content else str(result)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = {"raw": text}
        if args.active_model_only:
            payload = {k: payload.get(k) for k in
                       ("sketchup", "model_title", "model_path", "model_modified",
                        "entity_count", "camera_perspective")}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    finally:
        await close_connection()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--active-model-only", action="store_true")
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
