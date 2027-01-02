"""MCP tool annotations: one table, read by ``tools.py`` and ``connection.py``.

Every tool gets its hints from ``TOOL_ANNOTATIONS`` (spec §6.6, M-18): a tool
is read-only when it changes neither the model nor any file; destructive when
it may change or remove what exists rather than only add; idempotent when
repeating it with the same arguments changes nothing more; open-world when it
can reach beyond SketchUp. Only ``eval_ruby`` is open-world: it runs arbitrary
Ruby, with the file system, the network and the shell in reach.

The stale-socket retry set (``connection._RETRY_SAFE_TOOLS``) is derived from
the read-only hints, so a tool cannot be re-sent after a dropped connection
unless it is annotated read-only. The retry set holds wire names: three tools
are called by another name on the wire (``WIRE_NAMES``).

This module imports nothing from the package, so ``connection.py`` can read it
without importing ``tools.py`` (which imports ``connection.py``).
"""
from mcp.types import ToolAnnotations


def _hints(read_only: bool, destructive: bool = False, idempotent: bool = False,
           open_world: bool = False) -> ToolAnnotations:
    return ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive,
                           idempotentHint=idempotent, openWorldHint=open_world)


_READ = _hints(True, idempotent=True)

# Tools served by the Python MCP server itself: they never open a socket
# and are not routed by the Ruby Dispatch table (get_guide reads the
# generated knowledge snapshot). They stay read-only in the hints, but the
# wire-level retry set excludes them because there is no wire command.
LOCAL_TOOLS: frozenset[str] = frozenset({"get_guide"})

# MCP tool name -> hints.
TOOL_ANNOTATIONS: dict[str, ToolAnnotations] = {
    "get_model_info": _READ,
    # Lazy knowledge topic on demand (R3); local to the Python server.
    "get_guide": _READ,
    "list_components": _READ,
    "get_component_info": _READ,
    "find_components": _READ,
    # Compact selectable-field scene summary (R4): reads only, no undo step.
    "summarize_scene": _READ,
    # R7: plugin-side reflection index of the SketchUp Ruby API (read-only).
    "ruby_api_lookup": _READ,
    "describe_sketchup_type": _READ,
    # R8: viewport pick and state snapshot/diff (read-only, no model changes).
    "pick_entity": _READ,
    "state_snapshot": _READ,
    # R8 tail: observer-recorded activity log. Read-only and cursor-based
    # (since_seq): no model or buffer changes, so a retry returns the same page.
    "activity_log": _READ,
    "list_layers": _READ,
    "get_selection": _READ,
    # Read-only for the model and the files: it writes neither. With
    # restore_view (the default) the camera and the style are put back after
    # the snapshot; restore_view=false leaves the view where the call put it,
    # which is what that argument asks for. A repeat with the same arguments
    # gives the same view, so the retry set may hold it, and Ruby's
    # READ_ONLY_TOOLS (dispatch.rb) lists it too.
    "get_viewport_screenshot": _READ,
    # Visual check in one call (viewport / auto-framed angles / orthographic
    # plan). Read-only for the model and the files: it writes no files, and
    # the camera and RenderMode are always restored in ensure. Same retry
    # rationale as get_viewport_screenshot; Ruby's READ_ONLY_TOOLS lists it.
    "look": _READ,
    "get_version": _READ,
    "list_entities": _READ,
    "create_component": _hints(False),
    # Writes a new file on the SketchUp host each time.
    "export_scene": _hints(False),
    # Read-only for the model (never saves or changes tags/selection/scenes;
    # the PNG camera is restored in ensure) and retry-safe like
    # get_viewport_screenshot. It writes only a new export file (json/png) in
    # the host's temp export directory, the same way an export is derived
    # from the unchanged model; Ruby's READ_ONLY_TOOLS lists it too.
    "export_plan_projection": _READ,
    # Adding a layer that exists returns it.
    "create_layer": _hints(False, idempotent=True),
    "delete_component": _hints(False, destructive=True, idempotent=True),
    "set_material": _hints(False, destructive=True, idempotent=True),
    "transform_component": _hints(False, destructive=True),
    "boolean_operation": _hints(False, destructive=True),
    "chamfer_edge": _hints(False, destructive=True),
    "fillet_edge": _hints(False, destructive=True),
    "create_mortise_tenon": _hints(False, destructive=True),
    # Loft creates a new group; it reads profiles and never edits existing entities.
    "loft_profiles": _hints(False),
    "undo": _hints(False, destructive=True),
    "eval_ruby": _hints(False, destructive=True, open_world=True),
    # M1 tools (foundation batch).
    "set_selection": _hints(False),
    "open_context": _hints(False, idempotent=True),
    "close_context": _hints(False, idempotent=True),
    "transform_entities": _hints(False, destructive=True),
    "copy_entities": _hints(False),
    "rename_entity": _hints(False, idempotent=True),
    "make_unique": _hints(False),
    "explode": _hints(False, destructive=True),
    "redo": _hints(False, destructive=True),
    "batch": _hints(False, destructive=True),
    # M2 tools (drawing and solid editing).
    "draw_entity": _hints(False),
    "push_pull": _hints(False, destructive=True),
    "follow_me": _hints(False, destructive=True),
    "weld_edges": _hints(False, destructive=True),
    "soften_smooth": _hints(False, destructive=True),
    "outer_shell": _hints(False, destructive=True),
    "delete_entities": _hints(False, destructive=True),
    # M2 finish + M3a materials.
    "list_materials": _READ,
    "offset_edges": _hints(False, destructive=True),
    "intersect_entities": _hints(False, destructive=True),
    "create_guide": _hints(False),
    "create_material": _hints(False),
    "edit_material": _hints(False, idempotent=True),
    "unpaint": _hints(False, destructive=True, idempotent=True),
    "purge_materials": _hints(False, destructive=True),
    # M2 finish: read-only measuring tools (no undo step).
    "measure_distance": _READ,
    "measure_area": _READ,
    "measure_angle": _READ,
    "measure_volume": _READ,
    "mirror_entities": _hints(False, destructive=True),
    "shell_entities": _hints(False, destructive=True),
    "sweep_profile": _hints(False),
    "lathe_profile": _hints(False),
    "build_scene": _hints(False, destructive=True),
    # M3b: textures, rendering options and styles.
    "set_texture": _hints(False, destructive=True, idempotent=True),
    "position_texture": _hints(False, destructive=True, idempotent=True),
    "get_face_texture": _READ,
    "get_rendering_options": _READ,
    "set_rendering_options": _hints(False, idempotent=True),
    "list_styles": _READ,
    "set_style": _hints(False, idempotent=True),
    # M4: camera, scenes, section planes and shadow info.
    "get_camera": _READ,
    "set_camera": _hints(False, idempotent=True),
    "zoom_to": _hints(False, idempotent=True),
    "list_scenes": _READ,
    "create_scene": _hints(False),
    "update_scene": _hints(False, idempotent=True),
    "select_scene": _hints(False, idempotent=True),
    "create_section_plane": _hints(False),
    "set_section_plane": _hints(False, idempotent=True),
    "list_section_planes": _READ,
    "shadow_info": _hints(False, idempotent=True),
    # M5: files, export reading, save/open and import.
    "read_export_file": _READ,
    "save_model": _hints(False, idempotent=True),
    "save_as": _hints(False),
    "open_model": _hints(False, destructive=True),
    "import_scene": _hints(False),
    # M6: tags/layers, attributes, annotations, model settings, visibility.
    "rename_layer": _hints(False, idempotent=True),
    "delete_layer": _hints(False, destructive=True, idempotent=True),
    "set_layer_color": _hints(False, idempotent=True),
    "set_layer_visible": _hints(False, idempotent=True),
    "set_entity_layer": _hints(False, idempotent=True),
    "get_attribute": _READ,
    "set_attribute": _hints(False, idempotent=True),
    "list_attributes": _READ,
    "delete_attribute": _hints(False, destructive=True, idempotent=True),
    "add_text": _hints(False),
    "add_3d_text": _hints(False),
    "add_dimension_linear": _hints(False),
    "add_dimension_radial": _hints(False),
    "model_settings": _hints(False, idempotent=True),
    "get_statistics": _READ,
    "purge_model": _hints(False, destructive=True),
    "set_visibility": _hints(False, idempotent=True),
    "isolate": _hints(False, idempotent=True),
    "show_all": _hints(False, idempotent=True),
    # M6 remainder: tag folders and hatching.
    "list_layer_folders": _READ,
    "create_layer_folder": _hints(False),
    "set_layer_folder": _hints(False, idempotent=True),
    "list_hatch_patterns": _READ,
    "add_hatch_pattern": _hints(False),
    "set_hatch_pattern": _hints(False, idempotent=True),
    "get_hatch_pattern": _READ,
}

# MCP tool name -> wire name, where they differ.
WIRE_NAMES: dict[str, str] = {
    "chamfer_edge": "chamfer_edges",
    "fillet_edge": "fillet_edges",
    "export_scene": "export",
}


def read_only_wire_names() -> frozenset[str]:
    """The wire names of the read-only tools that go to SketchUp.

    ``LOCAL_TOOLS`` never open a socket, so they are not wire commands and
    stay out of the connection's retry set.
    """
    return frozenset(WIRE_NAMES.get(name, name)
                     for name, hints in TOOL_ANNOTATIONS.items()
                     if hints.readOnlyHint and name not in LOCAL_TOOLS)
