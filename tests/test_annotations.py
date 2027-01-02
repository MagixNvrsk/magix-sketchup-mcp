"""M-12, M-18 (spec §6.6): the MCP surface.

One table (``sketchup_mcp.annotations``) gives every tool its annotations and
derives the retry set from the read-only ones, so a tool cannot be retried
after a stale socket unless it is annotated read-only. No tool returns
structured content beside its text (FastMCP wraps a ``str`` return in
``{"result": ...}`` unless told not to). The server reports its own package
version, not the ``mcp`` library's.
"""
import sketchup_mcp
from sketchup_mcp import connection
from sketchup_mcp.annotations import TOOL_ANNOTATIONS, WIRE_NAMES, read_only_wire_names
from sketchup_mcp.app import mcp

# The decisions, one row per tool: (readOnly, destructive, idempotent,
# openWorld). Read-only means it changes neither the model nor any file;
# destructive, that it may change or remove what exists (not only add);
# idempotent, that repeating it changes nothing more; open world, that it can
# reach beyond SketchUp (eval_ruby runs arbitrary Ruby: files, network,
# shell).
EXPECTED = {
    "get_model_info": (True, False, True, False),
    "get_guide": (True, False, True, False),
    "list_components": (True, False, True, False),
    "get_component_info": (True, False, True, False),
    "find_components": (True, False, True, False),
    "summarize_scene": (True, False, True, False),
    "ruby_api_lookup": (True, False, True, False),
    "describe_sketchup_type": (True, False, True, False),
    "pick_entity": (True, False, True, False),
    "state_snapshot": (True, False, True, False),
    "activity_log": (True, False, True, False),
    "list_layers": (True, False, True, False),
    "get_selection": (True, False, True, False),
    "get_viewport_screenshot": (True, False, True, False),
    "look": (True, False, True, False),
    "get_version": (True, False, True, False),
    "list_entities": (True, False, True, False),
    "create_component": (False, False, False, False),
    "export_scene": (False, False, False, False),
    "export_plan_projection": (True, False, True, False),
    "create_layer": (False, False, True, False),
    "delete_component": (False, True, True, False),
    "set_material": (False, True, True, False),
    "transform_component": (False, True, False, False),
    "boolean_operation": (False, True, False, False),
    "chamfer_edge": (False, True, False, False),
    "fillet_edge": (False, True, False, False),
    "create_mortise_tenon": (False, True, False, False),
    "loft_profiles": (False, False, False, False),
    "shell_entities": (False, True, False, False),
    "sweep_profile": (False, False, False, False),
    "lathe_profile": (False, False, False, False),
    "build_scene": (False, True, False, False),
    "measure_volume": (True, False, True, False),
    "mirror_entities": (False, True, False, False),
    "undo": (False, True, False, False),
    "eval_ruby": (False, True, False, True),
    "set_selection": (False, False, False, False),
    "open_context": (False, False, True, False),
    "close_context": (False, False, True, False),
    "transform_entities": (False, True, False, False),
    "copy_entities": (False, False, False, False),
    "rename_entity": (False, False, True, False),
    "make_unique": (False, False, False, False),
    "explode": (False, True, False, False),
    "redo": (False, True, False, False),
    "batch": (False, True, False, False),
    "draw_entity": (False, False, False, False),
    "push_pull": (False, True, False, False),
    "follow_me": (False, True, False, False),
    "weld_edges": (False, True, False, False),
    "soften_smooth": (False, True, False, False),
    "outer_shell": (False, True, False, False),
    "delete_entities": (False, True, False, False),
    "list_materials": (True, False, True, False),
    "offset_edges": (False, True, False, False),
    "intersect_entities": (False, True, False, False),
    "create_guide": (False, False, False, False),
    "create_material": (False, False, False, False),
    "edit_material": (False, False, True, False),
    "unpaint": (False, True, True, False),
    "purge_materials": (False, True, False, False),
    "measure_distance": (True, False, True, False),
    "measure_area": (True, False, True, False),
    "measure_angle": (True, False, True, False),
    "set_texture": (False, True, True, False),
    "position_texture": (False, True, True, False),
    "get_face_texture": (True, False, True, False),
    "get_rendering_options": (True, False, True, False),
    "set_rendering_options": (False, False, True, False),
    "list_styles": (True, False, True, False),
    "set_style": (False, False, True, False),
    "get_camera": (True, False, True, False),
    "set_camera": (False, False, True, False),
    "zoom_to": (False, False, True, False),
    "list_scenes": (True, False, True, False),
    "create_scene": (False, False, False, False),
    "update_scene": (False, False, True, False),
    "select_scene": (False, False, True, False),
    "create_section_plane": (False, False, False, False),
    "set_section_plane": (False, False, True, False),
    "list_section_planes": (True, False, True, False),
    "shadow_info": (False, False, True, False),
    "read_export_file": (True, False, True, False),
    "save_model": (False, False, True, False),
    "save_as": (False, False, False, False),
    "open_model": (False, True, False, False),
    "import_scene": (False, False, False, False),
    "rename_layer": (False, False, True, False),
    "delete_layer": (False, True, True, False),
    "set_layer_color": (False, False, True, False),
    "set_layer_visible": (False, False, True, False),
    "set_entity_layer": (False, False, True, False),
    "get_attribute": (True, False, True, False),
    "set_attribute": (False, False, True, False),
    "list_attributes": (True, False, True, False),
    "delete_attribute": (False, True, True, False),
    "add_text": (False, False, False, False),
    "add_3d_text": (False, False, False, False),
    "add_dimension_linear": (False, False, False, False),
    "add_dimension_radial": (False, False, False, False),
    "model_settings": (False, False, True, False),
    "get_statistics": (True, False, True, False),
    "purge_model": (False, True, False, False),
    "set_visibility": (False, False, True, False),
    "isolate": (False, False, True, False),
    "show_all": (False, False, True, False),
    "list_layer_folders": (True, False, True, False),
    "create_layer_folder": (False, False, False, False),
    "set_layer_folder": (False, False, True, False),
    "list_hatch_patterns": (True, False, True, False),
    "add_hatch_pattern": (False, False, False, False),
    "set_hatch_pattern": (False, False, True, False),
    "get_hatch_pattern": (True, False, True, False),
}


def _hints(annotations):
    return (annotations.readOnlyHint, annotations.destructiveHint,
            annotations.idempotentHint, annotations.openWorldHint)


async def test_every_tool_carries_its_annotations():
    tools = {t.name: t.annotations for t in await mcp.list_tools()}
    assert tools == TOOL_ANNOTATIONS


def test_the_annotations_are_the_decided_ones():
    assert {name: _hints(a) for name, a in TOOL_ANNOTATIONS.items()} == EXPECTED


def test_retry_safe_tools_are_the_read_only_ones():
    assert connection._RETRY_SAFE_TOOLS == read_only_wire_names() == {
        "get_model_info", "list_components", "get_component_info", "find_components",
        "summarize_scene", "ruby_api_lookup", "describe_sketchup_type",
        "pick_entity", "state_snapshot", "activity_log",
        "list_layers", "list_entities", "list_materials", "get_selection",
        "get_face_texture", "get_rendering_options", "list_styles",
        "get_viewport_screenshot", "look", "get_version",
        "measure_distance", "measure_area", "measure_angle", "measure_volume",
        "get_camera", "list_scenes", "list_section_planes", "export_plan_projection",
        "read_export_file",
        "get_attribute", "list_attributes", "get_statistics",
        "list_layer_folders", "list_hatch_patterns", "get_hatch_pattern"}


def test_local_tools_are_read_only_but_not_wire_commands():
    from sketchup_mcp.annotations import LOCAL_TOOLS
    assert LOCAL_TOOLS == {"get_guide"}
    for name in LOCAL_TOOLS:
        assert TOOL_ANNOTATIONS[name].readOnlyHint is True
        assert name not in read_only_wire_names()


def test_wire_names_cover_the_renamed_tools_only():
    assert WIRE_NAMES == {"chamfer_edge": "chamfer_edges", "fillet_edge": "fillet_edges",
                          "export_scene": "export"}


async def test_tools_return_no_structured_content():
    assert all(t.outputSchema is None for t in await mcp.list_tools())


def test_server_info_reports_the_package_version():
    assert mcp._mcp_server.create_initialization_options().server_version == sketchup_mcp.__version__
