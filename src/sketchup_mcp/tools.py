"""FastMCP tool handlers for SketchUp.

Most tools are thin wrappers that delegate to :func:`_call`, which centralises
connection acquisition, error handling, and response unwrapping; a few
(`eval_ruby`, `get_viewport_screenshot`, `get_version`) use :func:`_raw_call`
directly.
"""
import base64
import json
import logging
import math
from typing import Annotated, Any, Literal, Optional

from mcp.server.fastmcp import Context, Image
from mcp.types import CallToolResult, TextContent
from pydantic import AfterValidator, Field

from sketchup_mcp import compat, config, context_log, guides
from sketchup_mcp.annotations import TOOL_ANNOTATIONS
from sketchup_mcp.app import mcp
from sketchup_mcp.connection import get_connection
from sketchup_mcp.errors import (
    AuthenticationError,
    IncompatibleVersionError,
    SketchUpError,
    format_error,
)
from sketchup_mcp.validators import (
    ToolInputError,
    normalize_result,
    validate_before_call,
)

logger = logging.getLogger("sketchup_mcp.tools")

# T-06: хендлеры возвращают id как JSON-число (entity.entityID), а схемы
# требовали строго str — модель, отдающая {"id": 12345} обратно как int,
# получала ValidationError (клиентская коэрция это часто маскирует, но
# прямой call_tool — нет). Принимаем оба типа; на провод уходит str(id),
# wire-формат неизменен (Ruby require_id парсит строку).
# P-05: int-ветка СТРОГАЯ — bool является подклассом int, и без strict
# True тихо коэрсился бы в id "1" (валидная операция над чужой сущностью
# из мусорного вызова). Строка "3" при этом спокойно проходит str-веткой.
# T-05: description запечён в alias — все девять id-параметров получают
# единый LLM-видимый текст по построению.
EntityId = Annotated[
    Annotated[int, Field(strict=True)] | Annotated[str, Field(min_length=1)],
    Field(description="Entity ID from a previous response (integer or its string form)"),
]


def _validate_scale_nonzero(v: list[float]) -> list[float]:
    # T-17 (зеркало Ruby): |s| <= 1e-9 — сингулярная матрица; SU2026
    # Transformation#inverse на ней кидает ArgumentError.
    for i, s in enumerate(v):
        if abs(s) <= 1e-9:
            raise ValueError(f"scale[{i}] must be non-zero (|s| > 1e-9)")
    return v


def _tool(fn):
    """Register ``fn`` as an MCP tool, with the annotations annotations.py gives
    it and without structured output: FastMCP would also send a ``str`` return
    as ``{"result": ...}`` structured content, the same text twice (M-18)."""
    return mcp.tool(annotations=TOOL_ANNOTATIONS[fn.__name__], structured_output=False)(fn)


def _error(text: str) -> CallToolResult:
    """An error result: ``isError`` true and ``text`` as it is (M-12). It is
    returned, not raised: FastMCP prefixes a raised error with "Error
    executing tool …", and the client should see the text unchanged."""
    return CallToolResult(content=[TextContent(type="text", text=text)], isError=True)


def _not_running(e: ConnectionError) -> CallToolResult:
    return _error(f"SketchUp not running or extension not started: {e}")


def _tool_error(e: SketchUpError, tool_name: str) -> CallToolResult:
    """``format_error``'s "[code] message" as an error result. Locally raised
    transport errors (timeout, stale socket, oversize) carry no ``tool`` in
    data, and format_error would render ``tool=?``: backfill it. setdefault
    never overrides a Ruby-origin error that carries its own ``tool``.

    An ``AuthenticationError`` is the exception: its message is an instruction
    only the user can carry out (copy the token), so it goes out verbatim, like
    the eval-gate message (M-06)."""
    if isinstance(e, AuthenticationError):
        return _error(e.message)
    e.data.setdefault("tool", tool_name)
    return _error(format_error(e, debug=config.LOG_LEVEL == "DEBUG"))


async def _raw_call(ctx: Context, tool_name: str, /, **kwargs) -> dict:
    """Acquire the connection and execute one tools/call.

    Returns the raw MCP-shaped result dict
    (``{"content": [...], "isError": False}``).

    ``tool_name`` is positional-only (PEP 570) so wrappers can forward
    user kwargs containing a ``name`` key via ``**args`` without
    colliding with this parameter — see ``find_components`` /
    ``create_layer`` callers below for the pattern.

    Raises :class:`ConnectionError` when SketchUp cannot be reached and
    :class:`SketchUpError` for an error reply, and leaves turning them into
    what the client sees to each caller, since the callers differ:
    :func:`_call` and ``get_viewport_screenshot`` return error results
    (M-12) with the canonical texts, ``eval_ruby`` passes the eval gate's
    message on verbatim, and ``get_version`` folds any failure into its
    always-returned payload.
    """
    validate_before_call(tool_name, kwargs)
    sketchup = await get_connection()
    # ConnectionError при недоступном SketchUp поднимает send_command
    # (ленивый connect под conn._lock, T-08), не get_connection — callers
    # ловят её как раньше.
    try:
        result = await sketchup.send_command(tool_name, kwargs)  # raises SketchUpError
    except SketchUpError as e:
        context_log.record_tool_error(tool_name, getattr(e, "code", None))
        raise
    context_log.record_tool_result(tool_name, result)
    return result


def _extract_text(result: object) -> str:
    """Unwrap a Ruby handler's MCP content envelope to its text payload.

    Both :func:`_call` and the ``eval_ruby`` tool share the same response
    shape — ``{"content": [{"text": ...}], ...}``. Falls back to a JSON
    dump for any result that isn't a well-formed text-content envelope.
    """
    content = result.get("content") if isinstance(result, dict) else None
    if (
        isinstance(content, list)
        and content
        and isinstance(content[0], dict)
        and "text" in content[0]
    ):
        return content[0]["text"]
    return json.dumps(result)


async def _call(ctx: Context, tool_name: str, /, **kwargs) -> str | CallToolResult:
    """Dispatch a tool call to SketchUp and shape the response for Claude.

    A success is the handler's text (via :func:`_raw_call`). A failure is an
    error result (M-12) whose text is the canonical one: "SketchUp not running
    or extension not started: …" when no connection can be made, so the LLM
    sees a stable, actionable hint, and format_error's "[code] message" for a
    SketchUpError.
    """
    try:
        result = await _raw_call(ctx, tool_name, **kwargs)
    except ToolInputError as e:
        return _error(format_error(SketchUpError(
            -32602, e.message, {"tool": tool_name, "params": kwargs, "hint": e.hint})))
    except ConnectionError as e:
        return _not_running(e)
    except SketchUpError as e:
        return _tool_error(e, tool_name)
    return normalize_result(tool_name, _extract_text(result))


_COMPONENT_DIM_FLOORS = {"cube": 0.1, "cylinder": 1.0, "cone": 1.0, "sphere": 1.0}
_COMPONENT_CONSUMED_DIMS = {
    "cube": (0, 1, 2),
    "cylinder": (0, 2),
    "cone": (0, 2),
    "sphere": (0,),
}


def _validate_component_dimensions(kind: str, dimensions: list[float]) -> None:
    """Validate only the axes the given primitive consumes (mirrors Ruby).

    cylinder/cone ignore [1]; sphere ignores [1] and [2] — they may be zero
    or any other number. Consumed axes use the per-type floor: 0.1 mm for a
    cube, 1.0 mm for curved primitives (see validate_min_dimensions! in Ruby).
    """
    floor = _COMPONENT_DIM_FLOORS[kind]
    for index in _COMPONENT_CONSUMED_DIMS[kind]:
        value = dimensions[index]
        if not math.isfinite(value) or value < floor:
            raise ValueError(
                f"dimensions[{index}] must be >= {floor} mm for type {kind}, "
                f"got {value} — sub-millimeter geometry collapses into SketchUp's merge tolerance"
            )


@_tool
async def create_component(
    ctx: Context,
    type: Annotated[
        Literal["cube", "cylinder", "cone", "sphere"],
        Field(description="Primitive type to create"),
    ] = "cube",
    position: Annotated[
        list[float],
        Field(min_length=3, max_length=3,
              description="Bounding-box MIN corner [x, y, z] in mm (not the center)"),
    ] = [0, 0, 0],
    dimensions: Annotated[
        list[float],
        Field(min_length=3, max_length=3,
              description="Sizes [x, y, z] in mm; cube uses all three (>=0.1 each); "
                          "cylinder/cone use [0]=diameter, [2]=height (>=1.0 each; "
                          "[1] is ignored and may be 0); sphere uses [0]=diameter "
                          "(>=1.0; [1]/[2] ignored and may be 0)"),
    ] = [100, 100, 100],
    name: Annotated[
        Optional[Annotated[str, Field(min_length=1)]],
        Field(description="Optional name for the new group so "
                          "find_components can locate it later"),
    ] = None,
    marker: Annotated[
        bool,
        Field(description="Add a 1 mm marker edge on the marker layer so the "
                          "container survives commit_operation; the response "
                          "includes marker_edge (default true)"),
    ] = True,
) -> str | CallToolResult:
    """Create a primitive (cube / cylinder / cone / sphere) in SketchUp.

    All linear values are millimeters (mm). Minimum size per dimension:
    0.1 mm for cube (thin stock like veneer is fine), 1.0 mm for sphere /
    cylinder / cone (tessellated types degenerate earlier). position is the
    bounding-box MIN corner (not the center), in world (model) coordinates;
    the same anchor is used by transform_component.position. Per-type
    dimensions: cube uses [x, y, z]; cylinder and cone use [0]=diameter,
    [2]=height ([1] is ignored); sphere uses [0]=diameter only. New geometry
    is wrapped in a SketchUp Group.

    When the user has a group or component open for editing in SketchUp, the
    new object goes inside it, as with SketchUp's own tools
    (get_model_info.editing shows the open path). If that group or component,
    or one holding it, is placed more than once in the model, the call is
    refused with -32602: the object would appear in every copy.

    Returns: JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to
    verify the result before the next step.
    """
    _validate_component_dimensions(type, dimensions)
    args: dict = {"type": type, "position": position, "dimensions": dimensions}
    if name is not None:
        args["name"] = name
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "create_component", **args)


@_tool
async def delete_component(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Delete a group or component instance by entity ID. Raw faces, edges and
    other entities fail with -32602.

    An entity inside a component or group that is placed more than once is
    refused with -32602: deleting it would delete it from every copy. A
    top-level copy itself can be deleted.

    Returns: JSON {ok: true}.
    """
    return await _call(ctx, "delete_component", id=str(id))


@_tool
async def transform_component(
    ctx: Context,
    id: EntityId,
    position: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="ABSOLUTE world target for the bbox-min corner, mm"),
    ] = None,
    rotation: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="relative degrees about the world axes through the "
                          "world bbox center, applied X then Y then Z"),
    ] = None,
    scale: Annotated[
        Optional[
            Annotated[list[float], Field(min_length=3, max_length=3),
                      AfterValidator(_validate_scale_nonzero)]
        ],
        Field(description="relative factors along the world axes about the world "
                          "bbox center, each |s| > 1e-9"),
    ] = None,
) -> str | CallToolResult:
    """Move, rotate and/or scale a group or component (mm / degrees).

    Groups and component instances only; other entities fail with -32602.

    - position: ABSOLUTE target for the entity's bounding-box MIN corner,
      in world (model) coordinates, in mm — the same anchor create_component
      uses and the same frame bbox_mm reports, for nested entities too.
      Applied LAST (after rotation/scale), so the final bbox-min lands
      exactly at [x, y, z] even in combined calls. It is NOT a relative
      offset: repeating the same position is idempotent.
    - rotation: RELATIVE rotation in degrees about the world X, then Y,
      then Z axis, through the center of the world bbox.
    - scale: RELATIVE scale factors along the world axes, about the center
      of the world bbox.

    An entity inside a component or group that is placed more than once is
    refused with -32602: moving it would move it in every copy.

    These validations (3-element lists, non-zero scale) apply only to this
    typed tool — raw Ruby driven through eval_ruby bypasses them.

    Returns: JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to
    verify the result; it is null for empty geometry.
    """
    args: dict = {"id": str(id)}
    if position is not None:
        args["position"] = position
    if rotation is not None:
        args["rotation"] = rotation
    if scale is not None:
        args["scale"] = scale
    return await _call(ctx, "transform_component", **args)


@_tool
async def get_selection(ctx: Context) -> str | CallToolResult:
    """Get the entities currently selected in the SketchUp UI.

    Returns: JSON {entities: [...]} — groups/components are {id, name, type,
    layer, depth, shared, definition (components only), bbox_mm|null}, as
    get_component_info reports them, with bbox_mm in world coordinates; other
    selected entities (edges, faces, ...) are {id, type} only.
    """
    return await _call(ctx, "get_selection")


@_tool
async def set_material(
    ctx: Context,
    id: EntityId,
    material: Annotated[
        str,
        Field(min_length=1,
              description="Name of a material already in the model, named "
                          "color, or 6-digit hex string like #a05030"),
    ],
) -> str | CallToolResult:
    """Assign a material (color) to a group, component instance, face or edge.

    material: a material already in the model, matched by name without regard
    to case, is used as is (so an existing "Red" is used for "red"). Otherwise
    a named color — red, green, blue, yellow, cyan, turquoise, magenta, purple,
    white, black, brown, wood, orange, gray, grey — or a 6-digit hex string like
    "#a05030" (#rrggbb), in any case, maps to one lower-case material, found or
    created. Anything else fails with -32602. Painting a group/component affects
    only this instance (it is made unique first). A face or edge (an id from
    get_selection) is painted where it is; one inside a component or group that
    is placed more than once is refused with -32602, since every copy would
    change.

    Returns: JSON {id, name, type, bbox_mm{min,max}|null}, bbox_mm in world
    coordinates. For a face or edge, type is "face" or "edge" and name is
    null.
    """
    return await _call(ctx, "set_material", id=str(id), material=material)


# Note: Ruby tool name is 'export' (wire mapping pinned in tests/test_tools.py).
@_tool
async def export_scene(
    ctx: Context,
    format: Annotated[
        Literal["skp", "obj", "dae", "stl", "png", "jpg", "dwg", "dxf", "pdf"],
        Field(description="skp (native), obj / dae / stl (geometry), "
                          "dwg / dxf / pdf (CAD and 2D CAD/PDF), png / jpg (viewport render)"),
    ] = "skp",
    scope: Annotated[
        Literal["all", "selection"],
        Field(description="all (default) or selection (obj, dae, stl, dwg, dxf, pdf only)"),
    ] = "all",
) -> str | CallToolResult:
    """Export the current scene to a temp file on the SketchUp host.

    Formats: skp (native), obj / dae / stl (geometry), dwg / dxf / pdf (CAD
    and 2D), png / jpg (viewport render, default 1920×1080). scope=selection
    exports only selected entities and is supported for obj, dae, stl, dwg,
    dxf and pdf; it is refused for skp, png and jpg (-32602). The file is
    written on the machine running SketchUp — on a split-host setup the path
    is not directly readable here (use read_export_file). An untitled model
    cannot be exported to skp (-32602) — the user must save it first; other
    formats work.

    Returns: JSON {path, format}.
    """
    args: dict = {"format": format}
    if scope != "all":
        args["scope"] = scope
    return await _call(ctx, "export", **args)


@_tool
async def export_plan_projection(
    ctx: Context,
    format: Annotated[
        Literal["json", "png", "both"],
        Field(description="json = canonical plan geometry (default), "
                          "png = orthographic top view (parallel projection), "
                          "both = one JSON file and one PNG per call"),
    ] = "json",
    detail: Annotated[
        Literal["containers", "geometry"],
        Field(description="containers = container tree with bounds only; "
                          "geometry (default) adds faces and edges"),
    ] = "geometry",
    z_range_mm: Annotated[
        Optional[list[float]],
        Field(min_length=2, max_length=2,
              description="Optional [min, max] world-Z filter in mm: keeps elements "
                          "whose world Z interval intersects it inclusively; "
                          "geometry is listed whole and never clipped"),
    ] = None,
    tag_filter: Annotated[
        Optional[list[str]],
        Field(min_length=1,
              description="Optional tag and/or tag folder names; a tag folder "
                          "includes all descendant tags; never includes hidden "
                          "tags or hidden entities"),
    ] = None,
    include_hidden: Annotated[
        bool,
        Field(description="If true, include hidden entities and tags with explicit "
                          "visibility flags and hidden_reasons"),
    ] = False,
    max_entities: Annotated[
        Optional[int],
        Field(ge=1, le=1_000_000,
              description="Optional cap on exported container records; when hit the "
                          "JSON is marked truncated=true with containers_omitted and a warning"),
    ] = None,
    width: Annotated[
        int,
        Field(ge=16, le=16384,
              description="PNG width in pixels for format png/both (default 1600)"),
    ] = 1600,
    height: Annotated[
        int,
        Field(ge=16, le=16384,
              description="PNG height in pixels for format png/both (default 1200)"),
    ] = 1200,
) -> str | CallToolResult:
    """Export a reproducible orthographic top-view plan projection of the active model.

    Read-only: never saves, never changes editing context, selection, tags,
    scenes, style or camera (temporary camera is restored in ensure), no
    eval_ruby. The walk starts at model.entities (an open group is ignored);
    JSON coordinates are world millimetres (view along -Z: X right, Y up);
    outer face contours CCW, holes CW. Effective visibility combines
    hidden?, tag visibility, all ancestor tag folders and containers; shared
    definitions are emitted per instance with their own world matrix.
    detail=containers keeps container bounds only; detail=geometry adds faces
    and edges (degenerate-in-projection items omitted and counted).
    z_range_mm is an attribute filter, not a section cut; the other filters
    follow their Fields; truncated JSON carries truncated=true and
    stats.containers_omitted. No hidden-line removal. format=png renders a
    parallel top-view PNG (perspective=false) framed on effectively visible
    geometry with a 4% margin (filters affect JSON only and add warnings; an
    active section plane warns; a 2D/match-photo camera is refused -32602).

    Returns: JSON {ok, format, schema: "sketchup-plan-projection/1", units,
    projection, filters, files[], stats, truncated, warnings,
    containers_preview}; files land in the host temp sketchup_exports dir and
    are read with read_export_file.
    """
    args: dict = {"format": format, "detail": detail, "include_hidden": include_hidden,
                  "width": width, "height": height}
    if z_range_mm is not None:
        args["z_range_mm"] = z_range_mm
    if tag_filter is not None:
        args["tag_filter"] = tag_filter
    if max_entities is not None:
        args["max_entities"] = max_entities
    return await _call(ctx, "export_plan_projection", **args)


# Pydantic always sends the sized defaults (50/25/10 mm) on the wire, so they
# override Ruby's V.optional_positive defaults — keep the two sides in sync
# (see mcp_for_sketchup/mcp_for_sketchup/handlers/joints.rb).
@_tool
async def create_mortise_tenon(
    ctx: Context,
    mortise_id: EntityId,
    tenon_id: EntityId,
    width: Annotated[float, Field(gt=0, description="Joint width in mm")] = 50.0,
    height: Annotated[float, Field(gt=0, description="Joint height in mm")] = 25.0,
    depth: Annotated[float, Field(gt=0, description="Joint depth in mm")] = 10.0,
    offset_x: Annotated[float, Field(
        description="Joint offset from the center of the contact area along X, mm")] = 0.0,
    offset_y: Annotated[float, Field(
        description="Joint offset from the center of the contact area along Y, mm")] = 0.0,
    offset_z: Annotated[float, Field(
        description="Joint offset from the center of the contact area along Z, mm")] = 0.0,
) -> str | CallToolResult:
    """Create a mortise-and-tenon joint between two boards that touch face to face.

    All dimensions in millimeters. The boards must be solid groups or
    component instances in the same parent, touching along one face (no gap,
    no overlap), with rotation a multiple of 90°; a board open for editing,
    or inside a group/component placed more than once, is refused. The joint
    is centred on the contact area; offsets move it across the joint. width
    and height follow the two cross axes (X joint: width Y, height Z; Y:
    width X, height Z; Z: width X, height Y); depth reaches into the mortise
    board and may pass through, leaving the tenon sticking out. A depth equal
    to the board thickness or a joint reaching the contact edge puts a cut
    face on a board face and can fail (-32603); avoid both. Defaults fit
    ~100 mm boards.

    The mortise is cut into the mortise board and the tenon joined to the
    tenon board as one solid. Both come back as new groups with new ids,
    keeping their names, tags and material; added faces carry no material.
    Unsuitable boards are refused (-32602), solid-operation failures give
    -32603. Nothing is half-built.

    Returns: JSON {mortise: {id, name, type, bbox_mm|null}, tenon: {...}}.
    """
    return await _call(
        ctx,
        "create_mortise_tenon",
        mortise_id=str(mortise_id),
        tenon_id=str(tenon_id),
        width=width,
        height=height,
        depth=depth,
        offset_x=offset_x,
        offset_y=offset_y,
        offset_z=offset_z,
    )


@_tool
async def loft_profiles(
    ctx: Context,
    profiles: Annotated[
        list[dict],
        Field(min_length=2, max_length=16,
              description="2..16 closed contours in world mm: each is "
                          "{points: [[x,y,z], ...]} (>=3 points) or {entity_id} of a closed edge "
                          "loop; profiles are sorted along the loft axis"),
    ],
    segments: Annotated[
        int,
        Field(description="Points per ring (clamped to 8..256; default 32)"),
    ] = 32,
    morphing: Annotated[
        Optional[Literal["linear", "superellipse"]],
        Field(description="linear (any profile count) or superellipse (exactly two "
                          "circle/ellipse/rectangle/square profiles); omit to choose automatically"),
    ] = None,
    superellipse_power_start: Annotated[
        float,
        Field(description="Superellipse exponent of the first profile (default 2, circle/ellipse)"),
    ] = 2.0,
    superellipse_power_end: Annotated[
        float,
        Field(description="Superellipse exponent of the last profile (default 6, rounded rectangle)"),
    ] = 6.0,
    twist_deg: Annotated[
        float,
        Field(description="Total twist of the last ring relative to the first, degrees "
                          "(default 0; |twist_deg| <= 300)"),
    ] = 0.0,
    twist_distribution: Annotated[
        Literal["linear", "ease"],
        Field(description="Twist distribution along the loft: linear or ease (cubic smoothstep)"),
    ] = "linear",
    caps: Annotated[
        Optional[list[bool]],
        Field(min_length=2, max_length=2,
              description="[first, last] cap flags (default [true, true]); false leaves the "
                          "corresponding end open"),
    ] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the new group (default true)")] = True,
) -> str | CallToolResult:
    """Loft closed profiles into a solid group with an optional twist.

    All profile coordinates and results are in millimetres in WORLD coordinates.
    profiles holds 2..16 contours, each either {points: [[x,y,z], ...]} (>=3 points)
    or {entity_id} of a closed loop of edges; contours are resampled uniformly by
    arc length to segments points, sorted by centroid projection on the loft axis
    and phase-aligned by minimal total point distance before twist. morphing=linear
    builds bands between every neighbouring pair (any profile count);
    morphing=superellipse (only two circle/ellipse/rectangle/square profiles)
    interpolates the superellipse power and inscribed semi-axes, combining the
    morph with twist. twist_deg rotates the ring at level t around the centroid
    axis by twist_deg * distribution(t); |twist_deg| > 90 with segments < 48
    reports self_intersection_risk=true and a warning (it is still built).
    Both caps default true; one loft call is one undo step and creates one group
    named Loft_<stamp> without changing layers. A closed result must have
    positive volume, otherwise -32603; invalid profiles or parameters give -32602.

    Returns: JSON {id, type: "group", volume_mm3, bbox_mm, faces, edges, segments,
    morphing, twist_deg_applied, twist_axis: [[x,y,z],[x,y,z]], closed: true/false,
    self_intersection_risk}.
    """
    args: dict = {
        "profiles": profiles,
        "segments": segments,
        "superellipse_power_start": superellipse_power_start,
        "superellipse_power_end": superellipse_power_end,
        "twist_deg": twist_deg,
        "twist_distribution": twist_distribution,
    }
    if morphing is not None:
        args["morphing"] = morphing
    if caps is not None:
        args["caps"] = caps
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "loft_profiles", **args)


@_tool
async def eval_ruby(
    ctx: Context,
    code: Annotated[
        str,
        Field(min_length=1, description="Ruby code to evaluate inside SketchUp"),
    ],
) -> str | CallToolResult:
    """Evaluate arbitrary Ruby code in SketchUp.

    Enabled by default; the user can close the gate in the SketchUp
    extension's Settings. When closed, the SketchUp side returns JSON-RPC
    code -32010 with a user-facing message explaining how to re-enable it.
    This tool returns that message as an error result, verbatim — without
    the `[code]` prefix that other errors carry — so the LLM can repeat it
    to the user.

    Code works in inches (SketchUp's internal unit), not mm, and opens no
    undo operation of its own: wrap edits in model.start_operation(...) /
    model.commit_operation to make them one undo step. Its def and constant
    definitions become global in SketchUp's Ruby session and stay there.

    With SKETCHUP_MCP_SAFE_MODE=1 the plugin first statically checks the code
    (Ripper AST, else token deny-list) and refuses eval/system/backticks/
    require/file writes/sockets/exit/ObjectSpace with -32602; it guards the
    MCP path against prompt-injected code, not a sandbox. Default: off.

    Returns the .to_s of the LAST evaluated expression; stdout (puts) is NOT
    captured. End scripts with an explicit expression — e.g. a final
    `result.to_json` — to get structured data back. Other errors come back
    as error results with the text "[code] message", carrying the Ruby
    exception class and message.
    """
    args: dict = {"code": code}
    if config.SAFE_MODE:
        args["safe_mode"] = True
    try:
        result = await _raw_call(ctx, "eval_ruby", **args)
    except ConnectionError as e:
        return _not_running(e)
    except SketchUpError as e:
        if e.code == compat.EVAL_DISABLED_CODE:
            return _error(e.message)
        # The tool-name backfill comes AFTER the -32010 verbatim path, so the
        # eval-disabled message stays untouched.
        return _tool_error(e, "eval_ruby")

    return _extract_text(result)


@_tool
async def boolean_operation(
    ctx: Context,
    target_id: EntityId,
    tool_id: EntityId,
    operation: Annotated[
        Literal["union", "difference", "intersection"],
        Field(description="union, difference (target minus tool), "
                          "or intersection"),
    ] = "union",
    delete_originals: Annotated[
        bool,
        Field(description="erase the two source bodies after a "
                          "successful operation"),
    ] = False,
) -> str | CallToolResult:
    """Perform a boolean operation (union / difference / intersection) on two solids.

    difference = target minus tool. Operating on an instance of a shared
    definition consumes only that instance — the result is a new group,
    sibling instances are untouched. Unreliable on non-manifold geometry.

    The result is a new group with a new id. With delete_originals=true it
    takes the target's name, tag and material; otherwise the target stays and
    the result keeps SketchUp's name (Union, Difference or Intersection). An
    operand inside a component or group that is placed more than once is
    refused with -32602.

    Returns: JSON {id, name, type, bbox_mm{min,max}|null}. Read bbox_mm to
    verify the result; it is null for empty geometry (e.g. a difference that
    consumed the whole body).
    """
    return await _call(
        ctx,
        "boolean_operation",
        target_id=str(target_id),
        tool_id=str(tool_id),
        operation=operation,
        delete_originals=delete_originals,
    )


# Ruby tool name is `chamfer_edges` (plural); Python parameter `id` maps to
# Ruby `entity_id`. Default 5 mm is visible on the documented 100 mm-cube
# use case.
@_tool
async def chamfer_edge(
    ctx: Context,
    id: EntityId,
    distance: Annotated[
        float, Field(gt=0, description="Chamfer distance in mm"),
    ] = 5.0,
) -> str | CallToolResult:
    """Chamfer (bevel) every feature edge of a group/component by ``distance`` mm.

    Seams of curved surfaces — edges where the surface bends by less than 25°
    (the two face normals differ by under 25°), such as a cylinder's vertical
    facet edges or every edge of a sphere — are skipped; the rims of curved
    surfaces are chamfered segment by segment. Concave (inside-corner) edges,
    such as the base of a post or the inner corner of an L-shaped block, are
    skipped too: chamfering them would need added material. A body with no
    feature edges fails with -32602, as does an inside-out body (faces
    pointing inward): reverse its faces first. A call starts no new cut after
    30 s inside SketchUp and then rolls back, changing nothing. Unreliable on
    non-manifold geometry. The body comes back as a new group with a new id
    and keeps its name, tag and material. A body inside a component or group
    that is placed more than once is refused with -32602.

    Returns: JSON {id, name, type, bbox_mm|null, edges_chamfered,
    stats{attempted, succeeded, subtract_failed, skipped_no_match, skipped_seam,
    skipped_concave, skipped_curved}} — check stats.subtract_failed == 0 (failed
    cuts) and stats.skipped_no_match == 0 (edges consumed by earlier cuts).
    """
    return await _call(ctx, "chamfer_edges", entity_id=str(id), distance=distance)


# Ruby tool name is `fillet_edges` (plural); Python parameter `id` maps to
# Ruby parameter `entity_id`.
@_tool
async def fillet_edge(
    ctx: Context,
    id: EntityId,
    radius: Annotated[
        float, Field(gt=0, description="Fillet radius in mm"),
    ] = 5.0,
    segments: Annotated[
        int, Field(ge=1, le=32, description="Arc segments per rounded edge, 1–32"),
    ] = 8,
) -> str | CallToolResult:
    """Round (fillet) every straight feature edge of a group/component by
    ``radius`` mm with ``segments`` arc segments.

    Skips seams of curved surfaces (edges where the surface bends by less than
    25°: the two face normals differ by under 25°) and the rims of curved
    surfaces, such as a cylinder's top and bottom circles: fillet cannot round a
    tessellated curve. Also skips concave (inside-corner) edges, such as the
    base of a post or the inner corner of an L-shaped block: rounding them would
    need added material. A body with no straight feature edges (cylinder, cone,
    sphere) fails with -32602, as does an inside-out body (faces pointing
    inward): reverse its faces first. A call starts no new cut after 30 s
    inside SketchUp and then rolls back, changing nothing. Unreliable on
    non-manifold geometry. The body comes back as a new group with a new id
    and keeps its name, tag and material. A body inside a component or group
    that is placed more than once is refused with -32602.

    Returns: JSON {id, name, type, bbox_mm|null, edges_filleted,
    stats{attempted, succeeded, subtract_failed, skipped_no_match, skipped_seam,
    skipped_concave, skipped_curved}} — check stats.subtract_failed == 0 (failed
    cuts) and stats.skipped_no_match == 0 (edges consumed by earlier cuts).
    """
    return await _call(
        ctx, "fillet_edges", entity_id=str(id), radius=radius, segments=segments
    )


# Note on operation order (Ruby handler): snapshot → preset → style →
# zoom_extents → write_image → restore. Restore runs in an outer `ensure`
# block, so an exception anywhere between snapshot and write_image still
# leaves the viewport in its original state.
@_tool
async def get_viewport_screenshot(
    ctx: Context,
    max_size: Annotated[
        int,
        Field(ge=64, le=2000,
              description="Largest side of the returned PNG in pixels (at most "
                          "2000); the other side follows the viewport aspect ratio"),
    ] = 800,
    view_preset: Annotated[
        Literal[
            "current", "front", "back", "left", "right",
            "top", "bottom", "iso",
        ],
        Field(description="Camera preset to switch to before snapping; "
                          "'current' leaves the camera alone"),
    ] = "current",
    zoom_extents: Annotated[
        bool,
        Field(description="Zoom to fit the whole model before snapping"),
    ] = False,
    style: Annotated[
        Literal["default", "shaded", "hidden_line", "wireframe"],
        Field(description="Temporary rendering style for the shot; "
                          "'default' leaves rendering options alone"),
    ] = "default",
    restore_view: Annotated[
        bool,
        Field(description="Restore the camera and rendering options after "
                          "the shot, leaving the user's viewport unchanged"),
    ] = True,
    # NB: bare `list` on purpose — `list[Image | str]` crashes FastMCP tool
    # registration on mcp 1.27 and 1.30.
) -> list | CallToolResult:
    """Capture the current SketchUp viewport; returns the PNG image plus a JSON text block {width, height, preset_used, style_used}.

    Useful for letting Claude visually verify the scene between steps.

    Parameters
    - max_size: largest side of the returned PNG (64..2000). Aspect ratio is
      taken from the current viewport; the smaller side is scaled proportionally.
    - view_preset: switch the camera to a standard view before snapping.
      ``current`` leaves the camera alone.
    - zoom_extents: call view.zoom_extents before snapping.
    - style: temporarily flip a small set of rendering_options keys.
      ``default`` leaves them alone.
    - restore_view: when true (default), camera and rendering_options are
      snapshotted before mutation and restored after the snapshot, so the
      user's viewport is unchanged.

    If the connection drops mid-response the call is retried automatically;
    the viewport may briefly flicker in that rare case. Errors come back as
    error results with the text "[code] message", as for every tool.
    """
    # Delegate connection + send_command to _raw_call so we don't duplicate
    # the transport logic of _call. Every failure — no connection, a Ruby
    # error, or a response this wrapper cannot decode — comes back as an
    # error result, like the text tools' (M-12).
    try:
        raw = await _raw_call(
            ctx,
            "get_viewport_screenshot",
            max_size=max_size,
            view_preset=view_preset,
            zoom_extents=zoom_extents,
            style=style,
            restore_view=restore_view,
        )
        return _screenshot_content(raw)
    except ConnectionError as e:
        return _not_running(e)
    except SketchUpError as e:
        return _tool_error(e, "get_viewport_screenshot")


def _screenshot_content(raw: object) -> list:
    """The PNG and the metadata text block of a screenshot response; raises
    SketchUpError(-32603) for a response it cannot decode."""
    # Ruby returns MCP-shaped {content: [{type: "text", text: JSON-blob}], ...}.
    # Extract the JSON blob and decode the base64 PNG into raw bytes.
    text: Optional[str] = None
    if isinstance(raw, dict):
        content = raw.get("content")
        if (
            isinstance(content, list)
            and content
            and isinstance(content[0], dict)
        ):
            text = content[0].get("text")
    if not isinstance(text, str):
        raise SketchUpError(
            -32603, f"unexpected screenshot response shape: {raw!r}"
        )
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as e:
        raise SketchUpError(-32603, f"screenshot response not JSON: {e}") from e
    # Guard before .get(): a JSON scalar/array decodes fine but has no .get,
    # which would leak an AttributeError to the MCP client instead of a clean
    # SketchUpError (mirrors the isinstance(text, str) guard above).
    if not isinstance(payload, dict):
        raise SketchUpError(
            -32603,
            f"screenshot payload is not a JSON object: {type(payload).__name__}",
        )
    b64 = payload.get("png_base64")
    if not isinstance(b64, str):
        raise SketchUpError(-32603, "screenshot response missing png_base64")
    try:
        png_bytes = base64.b64decode(b64, validate=True)
    except (ValueError, base64.binascii.Error) as e:
        raise SketchUpError(-32603, f"png_base64 decode failed: {e}") from e
    # T-28: Ruby отдаёт размеры и фактически применённые preset/style —
    # пробрасываем их текстовым блоком рядом с картинкой, чтобы модель могла
    # проверить параметры захвата (а не выбрасываем, как раньше).
    meta = {
        "width": payload.get("width"),
        "height": payload.get("height"),
        "preset_used": payload.get("preset_used"),
        "style_used": payload.get("style_used"),
    }
    return [Image(data=png_bytes, format="png"), json.dumps(meta)]


@_tool
async def look(
    ctx: Context,
    mode: Annotated[
        Literal["viewport", "angles", "plan", "scene_views"],
        Field(description="What to show: viewport = the current viewport (default); "
                          "angles = auto-framed views around the target/visible geometry "
                          "(see views); plan = orthographic top view framed on the target; "
                          "scene_views = read-only 3 bbox-framed views (iso, front, right) plus plan in one call"),
    ] = "viewport",
    views: Annotated[
        Optional[list[str | list[float]]],
        Field(description="For mode=angles: up to 6 views, each a name (front, back, "
                          "left, right, top, bottom, three_quarter, iso) or an [x, y, z] "
                          "direction from the target towards the eye; default "
                          "front, right, top, three_quarter"),
    ] = None,
    target_ids: Annotated[
        Optional[list[EntityId]],
        Field(description="Entity IDs to frame (mode=angles, plan or scene_views); default: all "
                          "visibly shown geometry"),
    ] = None,
    distance: Annotated[
        Optional[float],
        Field(gt=0, description="Mode=angles or scene_views: eye distance from the target centre in mm; "
                                "default: far enough to fit the target"),
    ] = None,
    shading: Annotated[
        Literal["default", "rendered", "shaded", "hidden_line", "wireframe", "xray"],
        Field(description="Temporary rendering style for the shots: 'default' leaves "
                          "rendering options alone; rendered = textured shaded, then "
                          "shaded, hidden_line, wireframe, xray"),
    ] = "default",
    max_size: Annotated[
        int,
        Field(ge=200, le=2000,
              description="Largest side of each returned PNG in pixels (200..2000); "
                          "smaller keeps long sessions cheap"),
    ] = 768,
) -> list | CallToolResult:
    """See the model as images in one call: viewport, auto-framed angles, top plan, or scene_views.

    scene_views is a read-only acceptance preset returning iso/front/right
    plus orthographic plan framed on target_ids or visible geometry; it never
    saves the camera or scenes (use create_scene/update_scene explicitly).
    Other modes: viewport (camera untouched), angles
    (target_ids or all visibly shown geometry; preset names or [x, y, z]
    directions from target to eye; distance in mm), or plan (parallel top
    view, up [0,1,0], 4% margin). shading changes RenderMode for the shots
    only; camera, perspective height and RenderMode are restored in ensure.
    The model is never modified. A 2D/match-photo camera is refused for
    angles/plan (-32602).

    Returns: PNG images (one per view) and a JSON text block
    {mode, shading_used, bounds_mm, views: [{view, width, height}]}.
    """
    args: dict = {"mode": mode, "shading": shading, "max_size": max_size}
    if views is not None:
        args["views"] = views
    if target_ids is not None:
        args["target_ids"] = target_ids
    if distance is not None:
        args["distance"] = distance
    try:
        raw = await _raw_call(ctx, "look", **args)
        return _look_content(raw)
    except ConnectionError as e:
        return _not_running(e)
    except SketchUpError as e:
        return _tool_error(e, "look")


def _look_content(raw: object) -> list:
    """The PNG images and metadata text block of a look response; raises
    SketchUpError(-32603) for a response it cannot decode."""
    text: Optional[str] = None
    if isinstance(raw, dict):
        content = raw.get("content")
        if (
            isinstance(content, list)
            and content
            and isinstance(content[0], dict)
        ):
            text = content[0].get("text")
    if not isinstance(text, str):
        raise SketchUpError(-32603, f"unexpected look response shape: {raw!r}")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as e:
        raise SketchUpError(-32603, f"look response not JSON: {e}") from e
    if not isinstance(payload, dict):
        raise SketchUpError(
            -32603, f"look payload is not a JSON object: {type(payload).__name__}")
    views = payload.get("views")
    if not isinstance(views, list) or not views:
        raise SketchUpError(-32603, "look response missing views")
    blocks: list = []
    meta_views: list[dict] = []
    for i, item in enumerate(views):
        if not isinstance(item, dict):
            raise SketchUpError(-32603, f"look views[{i}] is not a JSON object")
        b64 = item.get("png_base64")
        if not isinstance(b64, str):
            raise SketchUpError(-32603, f"look views[{i}] missing png_base64")
        try:
            png_bytes = base64.b64decode(b64, validate=True)
        except (ValueError, base64.binascii.Error) as e:
            raise SketchUpError(
                -32603, f"look views[{i}] png_base64 decode failed: {e}") from e
        blocks.append(Image(data=png_bytes, format="png"))
        meta_views.append({
            "view": item.get("view"),
            "width": item.get("width"),
            "height": item.get("height"),
        })
    meta = {
        "mode": payload.get("mode"),
        "shading_used": payload.get("shading_used"),
        "views": meta_views,
        "bounds_mm": payload.get("bounds_mm"),
    }
    blocks.append(json.dumps(meta))
    return blocks


@_tool
async def get_model_info(ctx: Context) -> str | CallToolResult:
    """Get current SketchUp model info: file path, title, units, bounding box, entity count, layer list, open edit path.

    entity_count counts top-level entities only. editing lists the groups and
    components open for editing in SketchUp, outermost first, as
    [{id, name, shared}]; create_component puts new objects into the last
    one. shared is true when the contents of that group or component are
    shared — it, or one holding it, is placed more than once — so the
    entities inside it are listed with shared: true as well, and
    create_component refuses while the last one is shared: the new object
    would appear in every copy.

    Returns: JSON {path, title, units: "mm", bounding_box_mm|null,
    entity_count, layers[], editing[]}.
    """
    return await _call(ctx, "get_model_info")


@_tool
async def get_guide(
    ctx: Context,
    topic: Annotated[
        Optional[str],
        Field(description="Knowledge topic id (e.g. roof, walls, openings, textures); "
                          "omit for the index of all topics"),
    ] = None,
) -> str | CallToolResult:
    """Load one lazy knowledge-base topic on demand, or list all topics.

    Without topic: the index of the 11 knowledge topics — {count, topics:
    [{topic, title, summary, checked, triggers}]}. With topic: the
    Markdown text of knowledge/<topic>.md (accepts "roof" or "roof.md",
    case-insensitive). Load a topic only when the task matches its
    triggers; use its checked=true rules as acceptance thresholds. An
    unknown topic returns an error result listing the available topics.
    This tool runs inside the MCP server and needs no SketchUp connection.

    Returns: JSON {count, topics[]} without a topic; the topic's Markdown
    text with a topic.
    """
    if topic is None:
        payload = {"count": len(guides.topic_ids()), "topics": guides.guide_index()}
        text = json.dumps(payload, ensure_ascii=False)
        context_log.record_tool_result("get_guide", text)
        return text
    key = guides.normalize_topic(topic)
    if key is None:
        error = _error(
            f"[-32602] unknown guide topic {topic!r}; available: "
            f"{', '.join(guides.topic_ids())}"
        )
        context_log.record_tool_result("get_guide", error)
        return error
    text = guides.guide_text(key)
    assert text is not None
    context_log.record_tool_result("get_guide", text)
    return text


@_tool
async def list_components(
    ctx: Context,
    recursive: Annotated[
        bool, Field(description="Descend into nested groups/components"),
    ] = False,
    max_depth: Annotated[
        int,
        Field(ge=1, le=10,
              description="Maximum nesting depth to descend when recursive"),
    ] = 3,
    limit: Annotated[
        int,
        Field(ge=1, le=500,
              description="Page size — maximum components per response"),
    ] = 50,
    offset: Annotated[
        int,
        Field(ge=0, description="How many components to skip (pagination)"),
    ] = 0,
    response_format: Annotated[
        Literal["concise", "detailed"],
        Field(description="detailed includes bbox_mm per component; "
                          "concise omits it"),
    ] = "detailed",
) -> str | CallToolResult:
    """List groups and component instances in the model (paginated).

    Each component is {id, name, type, layer, depth, shared, definition,
    bbox_mm} (detailed) or the same without bbox_mm (concise); bounds are
    world-coordinate mm. shared is true for an entity inside a component or
    group placed more than once: typed edits to it are refused. definition,
    on component rows only, is the component's definition name. Set
    recursive=true to descend into nested components (bounded by max_depth,
    default 3); a component placed several times lists its contents once per
    placement.

    Returns: JSON {components[], total, offset, truncated} — if truncated,
    request the next page with offset += limit.
    """
    return await _call(ctx, "list_components", recursive=recursive,
                       max_depth=max_depth, limit=limit, offset=offset,
                       response_format=response_format)


@_tool
async def get_component_info(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Detailed info for a single group or component instance by entity ID.

    bbox_mm is in world coordinates, worked out through the entity's parents,
    whether or not a group is open for editing. For an entity inside a
    component or group placed more than once, shared is true and bbox_mm is
    that of the copy open for editing when there is one, else of the first
    placed copy (list_components lists every copy).

    Returns: JSON {id, name, type, layer, depth, shared, definition
    (components only), bbox_mm|null}.
    """
    return await _call(ctx, "get_component_info", id=str(id))


@_tool
async def find_components(
    ctx: Context,
    name: Annotated[
        Annotated[str, Field(min_length=1)] | None,
        Field(description="Case-insensitive substring to match against the "
                          "instance name or a component's definition name"),
    ] = None,
    layer: Annotated[
        Annotated[str, Field(min_length=1)] | None,
        Field(description="Exact layer (tag) name to filter by"),
    ] = None,
    type: Annotated[
        Literal["group", "component"] | None,
        Field(description="Restrict results to groups or component instances"),
    ] = None,
    max_depth: Annotated[
        int,
        Field(ge=1, le=10, description="Maximum nesting depth to search"),
    ] = 3,
    limit: Annotated[
        int,
        Field(ge=1, le=500,
              description="Page size — maximum components per response"),
    ] = 50,
    offset: Annotated[
        int,
        Field(ge=0, description="How many components to skip (pagination)"),
    ] = 0,
    response_format: Annotated[
        Literal["concise", "detailed"],
        Field(description="detailed includes bbox_mm per component; "
                          "concise omits it"),
    ] = "detailed",
) -> str | CallToolResult:
    """Find components matching name substring, layer, and/or type.

    Name matching is a case-insensitive substring of the instance name or,
    for component instances, the definition name — the name the Outliner
    shows for components from the 3D Warehouse or an import; layer must match
    exactly. Searches recursively (bounded by max_depth). With no filters it
    returns all components up to max_depth (paginated) — same traversal and
    rows as list_components: world-coordinate bounds, shared, definition.

    Returns: JSON {components[], total, offset, truncated} — if truncated,
    request the next page with offset += limit.
    """
    args: dict = {"max_depth": max_depth, "limit": limit, "offset": offset,
                  "response_format": response_format}
    if name is not None:
        args["name"] = name
    if layer is not None:
        args["layer"] = layer
    if type is not None:
        args["type"] = type
    return await _call(ctx, "find_components", **args)


@_tool
async def summarize_scene(
    ctx: Context,
    fields: Annotated[
        Optional[list[str]],
        Field(description="Row fields besides id: name, type, tag, hidden, bbox, "
                          "location, size, children, children_count, materials, "
                          "topology, shared, depth, definition; default "
                          "name, type, tag, hidden, bbox"),
    ] = None,
    query: Annotated[
        Optional[str | dict[str, Any]],
        Field(description="String: case-insensitive substring match on the entity name or "
                          "a component definition name. Object: filters {layer, layer_glob, "
                          "material, visible, bbox}; combined by AND with each other"),
    ] = None,
    filters: Annotated[
        Optional[dict[str, Any]],
        Field(description="Optional filter object {layer, layer_glob, material, visible, bbox} "
                          "(alternative to query object)"),
    ] = None,
    root: Annotated[
        Optional[EntityId],
        Field(description="Container (group or component) id whose direct child "
                          "objects to summarize; default: the model's top-level objects"),
    ] = None,
    limit: Annotated[
        int,
        Field(ge=1, le=500, description="Maximum rows in the response"),
    ] = 50,
    offset: Annotated[
        int,
        Field(ge=0, description="Rows to skip (pagination)"),
    ] = 0,
) -> str | CallToolResult:
    """Compact one-row-per-object summary of groups/components (direct children of the model or of root=id).

    id is always present (drill down with get_component_info, list_entities
    or summarize_scene(root=id)); fields adds the other columns (default
    name, type, tag, hidden, bbox; location/size are world mm; children,
    children_count, materials, topology, shared, depth, definition are
    opt-in). query matches name or definition name, case-insensitive;
    limit/offset paginate and truncated=true says more rows match.

    Returns: JSON {root: {id|null, name, type}, fields[], rows[], total,
    offset, returned, truncated}.
    """
    args: dict = {"limit": limit, "offset": offset}
    if fields is not None:
        args["fields"] = fields
    if query is not None:
        args["query"] = query
    if filters is not None:
        args["filters"] = filters
    if root is not None:
        args["root"] = str(root)
    return await _call(ctx, "summarize_scene", **args)


@_tool
async def list_layers(ctx: Context) -> str | CallToolResult:
    """List all model layers (tags).

    Returns: JSON {layers: [{name, visible, color, id}]}.
    """
    return await _call(ctx, "list_layers")


@_tool
async def create_layer(
    ctx: Context,
    name: Annotated[
        str, Field(min_length=1, description="Name for the new layer"),
    ],
) -> str | CallToolResult:
    """Create a new layer (tag) with the given name.

    Returns: JSON {id, name, visible}.
    """
    return await _call(ctx, "create_layer", name=name)


@_tool
async def undo(ctx: Context) -> str | CallToolResult:
    """Undo the last step of SketchUp's shared undo stack.

    One MCP tool-call is one undo step, but the stack is shared with the
    user: the last step may be the user's own edit rather than the last MCP
    call. undo answers before SketchUp has processed it, so check the model
    afterwards (get_component_info / list_components).

    Returns: JSON {ok: true}.
    """
    return await _call(ctx, "undo")


@_tool
async def get_version(ctx: Context) -> str:
    """Return the server version and Python↔Ruby compatibility verdict.

    Useful as a runtime sanity probe — always returns a payload, even
    when the connection or other tools surface errors. The result is a
    JSON string with fields: python_version, ruby_version,
    min_compatible_ruby, ruby_min_compatible_python, compatible (bool),
    error (string | null).
    """
    def _payload(ruby_version, ruby_min, compatible, error_msg):
        return json.dumps({
            "python_version": compat.CLIENT_VERSION,
            "ruby_version": ruby_version,
            "min_compatible_ruby": compat.MIN_RUBY,
            "ruby_min_compatible_python": ruby_min,
            "compatible": compatible,
            "error": error_msg,
        })

    try:
        raw = await _raw_call(ctx, "get_version")
    except ConnectionError as e:
        return _payload(None, None, False,
                        f"SketchUp not running or extension not started: {e}")
    except SketchUpError as e:
        # Covers old Ruby returning -32601 "unknown tool: get_version"
        # and any other JSON-RPC error envelope. Version compatibility is
        # validated once at connect-time in ``_handshake``; once a
        # connection survives that, tool-level errors here come from the
        # Ruby handler itself (not from per-request version checks).
        return _payload(None, None, False, str(e))

    # Defensive parse: any unexpected shape (missing keys, non-list content,
    # non-string text, invalid JSON, non-dict payload) must STILL produce a
    # payload — the tool's contract is "always returns a payload even on
    # mismatch / error", so a KeyError/IndexError/TypeError/JSONDecodeError
    # escaping here would violate it.
    try:
        ruby_payload = json.loads(raw["content"][0]["text"])
        if not isinstance(ruby_payload, dict):
            raise TypeError(
                f"ruby payload is {type(ruby_payload).__name__}, expected dict"
            )
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
        return _payload(None, None, False,
                        f"unexpected get_version response shape: {e}")
    ruby_version = ruby_payload.get("ruby_version")
    # Plugins up to 0.3.1 also send max_compatible_python. Ignore it: those
    # plugins reject any newer client at the handshake, so a client that got
    # this far is inside their range anyway.
    ruby_min = ruby_payload.get("min_compatible_python")

    # Two-way compatibility: each side's floor must admit the counterpart.
    # There is no upper bound — the newer side of a pair decides.
    try:
        compat.check_ruby_version(ruby_version)
        python_accepts_ruby, py_error = True, None
    except IncompatibleVersionError as e:
        python_accepts_ruby, py_error = False, str(e)

    try:
        ruby_accepts_python = (
            compat.parse(ruby_min) <= compat.parse(compat.CLIENT_VERSION)
        )
        ruby_error = None if ruby_accepts_python else (
            f"SketchUp plugin v{ruby_version} requires magix-sketchup-mcp "
            f"v{ruby_min} or newer."
        )
    except ValueError:
        ruby_accepts_python = False
        ruby_error = (
            f"SketchUp plugin v{ruby_version} sent no valid "
            f"min_compatible_python ({ruby_min!r})."
        )

    compatible = python_accepts_ruby and ruby_accepts_python
    return _payload(ruby_version, ruby_min, compatible, py_error or ruby_error)


# ---------------------------------------------------------------------------
# M1 tools: selection, editing context, transforms, copies, metadata, batch
# ---------------------------------------------------------------------------

@_tool
async def list_entities(
    ctx: Context,
    entity_id: Annotated[
        Optional[EntityId],
        Field(description="Group or component instance whose contents to list; omit to "
                          "list the current edit context (model root or open group)"),
    ] = None,
    types: Annotated[
        Optional[list[Literal["face", "edge", "vertex", "group", "component"]]],
        Field(description="Only these entity types; omit for all five"),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=500,
                                description="Max rows per page (1..500)")] = 100,
    offset: Annotated[int, Field(ge=0, description="Row offset for pagination")] = 0,
    response_format: Annotated[
        Literal["concise", "detailed"],
        Field(description="concise: id/type/name/bbox_mm; detailed adds length_mm, depth, "
                          "shared, definition"),
    ] = "detailed",
) -> str | CallToolResult:
    """List the entities inside a container: faces, edges, vertices, groups, components.

    Read-only. With entity_id (a group or component instance) lists that
    container's contents; without it lists the current edit context (the model
    root, or the group/component open for editing). Rows are in WORLD
    coordinates: bbox_mm is the world bounding box, edges also have length_mm,
    groups/components carry the same row as get_component_info (depth, shared,
    definition, bbox_mm); vertices are {id, type} only. Use the ids with
    set_selection, transform_entities and set_material.

    Returns: JSON {entities[], total, offset, truncated} — if truncated,
    request the next page with offset += limit.
    """
    args: dict = {"limit": limit, "offset": offset, "response_format": response_format}
    if entity_id is not None:
        args["entity_id"] = str(entity_id)
    if types is not None:
        args["types"] = list(types)
    return await _call(ctx, "list_entities", **args)


@_tool
async def set_selection(
    ctx: Context,
    ids: Annotated[
        Optional[list[EntityId]],
        Field(description="Entity IDs to select (from list_entities / get_selection / "
                          "list_components); omit or empty with mode=replace to clear"),
    ] = None,
    mode: Annotated[
        Literal["replace", "add", "remove", "toggle"],
        Field(description="How to apply ids to the current selection"),
    ] = "replace",
) -> str | CallToolResult:
    """Change the SketchUp UI selection to the given entity IDs.

    Accepts any entity ID: groups, components, faces, edges. mode=replace
    clears first; add, remove and toggle update the existing selection. Works
    in the current edit context only. Not a model edit, so it adds no undo step.

    Returns: JSON {count, ids[]}.
    """
    args: dict = {"mode": mode}
    if ids is not None:
        args["ids"] = [str(i) for i in ids]
    return await _call(ctx, "set_selection", **args)


@_tool
async def open_context(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Open a group or component instance for editing (Model#active_path=).

    The entity becomes the open edit context, as double-clicking it in
    SketchUp does; get_model_info.editing then lists it. A shared instance can
    be opened; mutating tools still refuse edits shared by several copies.

    Returns: JSON {editing[], opened_id}.
    """
    return await _call(ctx, "open_context", id=str(id))


@_tool
async def close_context(ctx: Context) -> str | CallToolResult:
    """Close one level of the open edit context (a no-op at the model root).

    Returns: JSON {editing[]}.
    """
    return await _call(ctx, "close_context")


@_tool
async def transform_entities(
    ctx: Context,
    ids: Annotated[
        list[EntityId],
        Field(min_length=1, description="Entity IDs: groups, components, faces or edges "
                                        "(from list_entities / get_selection)"),
    ],
    move: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="World translation [dx, dy, dz] in mm, relative"),
    ] = None,
    rotation: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Relative degrees about world X, then Y, then Z axes through "
                          "the combined world bbox center"),
    ] = None,
    scale: Annotated[
        Optional[
            Annotated[list[float], Field(min_length=3, max_length=3),
                      AfterValidator(_validate_scale_nonzero)]
        ],
        Field(description="Relative scale factors along world axes about the combined "
                          "world bbox center, each |s| > 1e-9"),
    ] = None,
    mirror: Annotated[
        Optional[Literal["x", "y", "z"]],
        Field(description="Mirror about the world X, Y or Z axis through the combined "
                          "world bbox center (equivalent to scale -1 on that axis)"),
    ] = None,
) -> str | CallToolResult:
    """Move, rotate, scale or mirror entities — whole objects or raw faces and edges.

    Targets: groups and component instances, faces and edges (ids from
    list_entities). The action is one world-space transform about the combined
    world bbox center of the targets, in mm and degrees: rotation first, then
    scale/mirror, then move. Vertices cannot be transformed on their own —
    transform the edge or face that owns them. Editing a face or edge inside a
    component/group placed more than once is refused with -32602 (it would
    change every copy); moving a shared instance itself is allowed.

    Returns: JSON {entities: [{id, name, type, bbox_mm|null}]} in world
    coordinates; read bbox_mm to verify the result.
    """
    args: dict = {"ids": [str(i) for i in ids]}
    if move is not None:
        args["move"] = move
    if rotation is not None:
        args["rotation"] = rotation
    if scale is not None:
        args["scale"] = scale
    if mirror is not None:
        args["mirror"] = mirror
    return await _call(ctx, "transform_entities", **args)


@_tool
async def mirror_entities(
    ctx: Context,
    entity_ids: Annotated[
        list[EntityId],
        Field(min_length=1, max_length=500,
              description="Group or component instance IDs to mirror (1..500, unique)"),
    ],
    plane: Annotated[
        dict[str, Any],
        Field(description="World plane: {axis:'x'|'y'|'z', value:mm}, "
                          "{point:[x,y,z], normal:[dx,dy,dz]} or {through_ids:[id1,id2,id3]}"),
    ],
    mode: Annotated[Literal["copy", "move"], Field(description="copy (default) or move originals")] = "copy",
    marker: Annotated[bool, Field(description="Add marker edges to created copies (default true)")] = True,
) -> str | CallToolResult:
    """Mirror groups/component instances across an arbitrary world plane.

    mode=copy (default) creates mirrored copies; mode=move creates them and
    deletes the originals, all in one undo step. Shared component instances are
    refused with -32602. mode=move is refused inside batch.
    Returns JSON {created, deleted, plane, mirrored_bbox_mm, closed_count, warnings}.
    """
    args: dict[str, Any] = {"entity_ids": [str(i) for i in entity_ids], "plane": plane, "mode": mode}
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "mirror_entities", **args)


@_tool
async def copy_entities(
    ctx: Context,
    ids: Annotated[
        list[EntityId],
        Field(min_length=1, description="Group or component instance IDs to copy"),
    ],
    count: Annotated[int, Field(ge=1, le=100,
                                description="Number of copies to create (1..100)")] = 1,
    offset: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Linear array step [dx, dy, dz] in mm between copies; copy k is "
                          "shifted k*offset from its source"),
    ] = None,
    angle_deg: Annotated[
        Optional[float],
        Field(description="Circular array angle in degrees between adjacent copies about "
                          "axis through pivot"),
    ] = None,
    axis: Annotated[
        Literal["x", "y", "z"],
        Field(description="Rotation axis for a circular array"),
    ] = "z",
    pivot: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Circular array center [x, y, z] in mm world coordinates; "
                          "default: combined world bbox center of the sources"),
    ] = None,
    marker: Annotated[bool, Field(description="Add marker edges to created copies (default true)")] = True,
) -> str | CallToolResult:
    """Copy groups and component instances: a linear or a circular array.

    Use offset (world mm step, linear array) or angle_deg (degrees between
    copies, circular array about axis through pivot) — not both. The whole
    call is one undo step. A group copy is made unique; component copies share
    their definition. A source inside a component/group placed more than once
    is refused with -32602.

    Returns: JSON {created: [{id, name, type, bbox_mm|null}], count}.
    """
    args: dict = {"ids": [str(i) for i in ids], "count": count, "axis": axis}
    if offset is not None:
        args["offset"] = offset
    if angle_deg is not None:
        args["angle_deg"] = angle_deg
    if pivot is not None:
        args["pivot"] = pivot
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "copy_entities", **args)


@_tool
async def rename_entity(
    ctx: Context,
    id: EntityId,
    name: Annotated[
        Optional[str],
        Field(description="New name for the group/component instance"),
    ] = None,
    description: Annotated[
        Optional[str],
        Field(description="New description; for a component instance it belongs to the "
                          "definition and is refused when that definition has other copies"),
    ] = None,
) -> str | CallToolResult:
    """Rename a group/component and/or set its description.

    For a component instance the description lives on the ComponentDefinition;
    a definition placed more than once is refused with -32602 — make the copy
    unique first (make_unique). Groups have no description, so setting one on
    a group fails with -32602.

    Returns: JSON {id, name, type, layer, depth, shared, definition?, bbox_mm|null,
    description}.
    """
    args: dict = {"id": str(id)}
    if name is not None:
        args["name"] = name
    if description is not None:
        args["description"] = description
    return await _call(ctx, "rename_entity", **args)


@_tool
async def make_unique(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Make this group/component instance independent of its copies.

    The instance gets its own definition (SketchUp's Make Unique); edits to it
    no longer affect the other instances. Refused (-32602) for entities inside
    a shared definition (make the outer copy unique first) and non-group ids.

    Returns: JSON {id, name, type, layer, depth, shared, definition?, bbox_mm|null}.
    """
    return await _call(ctx, "make_unique", id=str(id))


@_tool
async def explode(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Explode (ungroup) a group or component instance into its contents.

    The instance is removed and its children are moved into its parent. An
    entity inside a component/group placed more than once is refused (-32602).

    Returns: JSON {ok: true, id, type, name, new_entity_ids[]}.
    """
    return await _call(ctx, "explode", id=str(id))


@_tool
async def redo(ctx: Context) -> str | CallToolResult:
    """Redo the last undone step of SketchUp's shared undo stack.

    Runs Edit → Redo through Sketchup.send_action("editRedo:"); like undo it
    answers before SketchUp processes it, so check the model afterwards.

    Returns: JSON {ok: true}.
    """
    return await _call(ctx, "redo")


@_tool
async def batch(
    ctx: Context,
    calls: Annotated[
        list[dict],
        Field(min_length=1,
              description="Ordered calls: [{tool: '<MCP tool name>', arguments: {...}}, ...]; "
                          "undo/redo/batch are refused inside"),
    ],
) -> str | CallToolResult:
    """Run several tool calls in ONE undo step, all-or-nothing.

    Each entry names a tool (an MCP tool name such as create_component or
    set_material) and its arguments object. The whole list runs inside one
    SketchUp operation: if any call fails, the earlier calls of the batch are
    rolled back too. undo, redo and batch itself are refused inside. Calls run
    in order; an id created by an earlier call is not known when writing the
    later arguments.

    Returns: JSON {ok: true, count, results: [{tool, ok: true, result}]}.
    """
    return await _call(ctx, "batch", calls=calls)


# ---------------------------------------------------------------------------
# M2 tools: drawing and solid editing
# ---------------------------------------------------------------------------

Coords3 = Annotated[list[float], Field(min_length=3, max_length=3)]
OptCoords3 = Optional[Annotated[list[float], Field(min_length=3, max_length=3)]]


@_tool
async def draw_entity(
    ctx: Context,
    type: Annotated[
        Literal["line", "polyline", "rectangle", "circle", "arc", "polygon"],
        Field(description="Shape to draw: line (start/end), polyline (points), "
                          "rectangle (origin/width/height), circle/arc (center/radius), polygon (center/radius/sides)"),
    ],
    start: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Line start point [x, y, z] in mm, world coordinates"),
    ] = None,
    end: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Line end point [x, y, z] in mm, world coordinates"),
    ] = None,
    points: Annotated[
        Optional[list[list[float]]],
        Field(description="Polyline vertices: at least 2 [x, y, z] points in mm"),
    ] = None,
    origin: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Rectangle lower-left corner [x, y, z] in mm (default [0, 0, 0])"),
    ] = None,
    width: Annotated[
        Optional[float], Field(gt=0, description="Rectangle width in mm along the first in-plane axis"),
    ] = None,
    height: Annotated[
        Optional[float], Field(gt=0, description="Rectangle height in mm along the second in-plane axis"),
    ] = None,
    center: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Circle / arc / polygon center [x, y, z] in mm"),
    ] = None,
    radius: Annotated[
        Optional[float], Field(gt=0, description="Circle / arc / polygon radius in mm"),
    ] = None,
    sides: Annotated[
        Optional[int], Field(ge=3, le=64, description="Polygon number of sides (3..64, default 6)"),
    ] = None,
    segments: Annotated[
        Optional[int], Field(ge=3, le=128, description="Circle/arc segment count (3..128)"),
    ] = None,
    start_angle_deg: Annotated[
        Optional[float], Field(description="Arc start angle in degrees (default 0)"),
    ] = None,
    end_angle_deg: Annotated[
        Optional[float], Field(description="Arc end angle in degrees (default 90)"),
    ] = None,
    axis: Annotated[
        Literal["x", "y", "z"],
        Field(description="Plane normal axis for rectangle/circle/arc/polygon (default z)"),
    ] = "z",
    name: Annotated[
        Optional[str], Field(description="Optional name for the new group"),
    ] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the new group (default true)")] = True,
) -> str | CallToolResult:
    """Draw a shape as a new group in the current edit context (mm, world coordinates).

    Types: line (start, end), polyline (points), rectangle (origin, width, height),
    circle (center, radius, segments), arc (center, radius, start_angle_deg,
    end_angle_deg, segments), polygon (center, radius, sides). rectangle, circle
    and polygon add a face; line/polyline/arc add edges. axis selects the plane
    for the in-plane shapes (default z → XY plane). Everything is created in one
    undo step inside a new group named `name` when given.

    Returns: JSON {id, name, type: "group", bbox_mm{min,max}|null}.
    """
    args: dict = {"type": type, "axis": axis}
    for key, value in (("start", start), ("end", end), ("points", points),
                       ("origin", origin), ("width", width), ("height", height),
                       ("center", center), ("radius", radius), ("sides", sides),
                       ("segments", segments), ("start_angle_deg", start_angle_deg),
                       ("end_angle_deg", end_angle_deg), ("name", name)):
        if value is not None:
            args[key] = value
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "draw_entity", **args)


@_tool
async def push_pull(
    ctx: Context,
    id: EntityId,
    distance: Annotated[
        float,
        Field(description="Extrusion distance in mm along the face normal; negative cuts inward, non-zero"),
    ],
) -> str | CallToolResult:
    """Push/pull a face along its normal by distance mm (SketchUp Push/Pull).

    `id` is a face id from list_entities; a face inside a component/group
    placed more than once is refused with -32602. One undo step.

    Returns: JSON {id, type: "face", valid, bbox_mm{min,max}|null}.
    """
    return await _call(ctx, "push_pull", id=str(id), distance=distance)


@_tool
async def follow_me(
    ctx: Context,
    face_id: EntityId,
    edge_ids: Annotated[
        list[EntityId],
        Field(min_length=1, description="Path edge ids (from list_entities) the profile face is extruded along"),
    ],
) -> str | CallToolResult:
    """Follow Me: extrude a profile face along a path of edges (SketchUp Follow Me).

    The face and every path edge must be in the same group/definition; shared
    definitions are refused with -32602. One undo step.

    Returns: JSON {id, type: "face", valid, bbox_mm{min,max}|null}.
    """
    return await _call(ctx, "follow_me", face_id=str(face_id),
                       edge_ids=[str(i) for i in edge_ids])


@_tool
async def weld_edges(
    ctx: Context,
    ids: Annotated[
        list[EntityId],
        Field(min_length=2, description="At least 2 edge ids from the same group/definition to weld into curves"),
    ],
) -> str | CallToolResult:
    """Weld edges into curves (SketchUp Entities#weld).

    Returns: JSON {ok: true, curves}.
    """
    return await _call(ctx, "weld_edges", ids=[str(i) for i in ids])


@_tool
async def soften_smooth(
    ctx: Context,
    id: EntityId,
    angle_deg: Annotated[
        float, Field(gt=0, le=180, description="Soften/smooth edges whose adjacent faces bend by at most this many degrees"),
    ] = 20.0,
    soft: Annotated[
        bool, Field(description="Set edge soft flag"),
    ] = True,
    smooth: Annotated[
        bool, Field(description="Set edge smooth flag"),
    ] = True,
) -> str | CallToolResult:
    """Soften and/or smooth edges of a group/component by dihedral angle.

    Edges with exactly two adjacent faces whose normals differ by at most
    angle_deg get soft = soft and smooth = smooth. A shared copy is made unique
    first; an entity inside a shared definition is refused with -32602.

    Returns: JSON {ok: true, edges}.
    """
    return await _call(ctx, "soften_smooth", id=str(id), angle_deg=angle_deg,
                       soft=soft, smooth=smooth)


@_tool
async def outer_shell(
    ctx: Context,
    target_id: EntityId,
    tool_id: EntityId,
) -> str | CallToolResult:
    """Outer Shell of two groups: the union of their shells as a new group.

    Both entities must be manifold solid Groups and not shared; otherwise
    -32602 / -32603. Consumes target and tool: the original groups are removed
    (originals_deleted: true, consumed_ids lists both input ids).

    Returns: JSON {id, name, type, bbox_mm{min,max}|null, originals_deleted: true,
    consumed_ids[2]}.
    """
    return await _call(ctx, "outer_shell", target_id=str(target_id), tool_id=str(tool_id))


@_tool
async def delete_entities(
    ctx: Context,
    ids: Annotated[
        list[EntityId],
        Field(min_length=1, description="Entity ids to delete (groups, components, faces, edges)"),
    ],
    ignore_missing: Annotated[
        bool,
        Field(description="Skip ids that no longer exist and return them in missing[] (default false: any missing id refuses the whole call)"),
    ] = False,
) -> str | CallToolResult:
    """Delete entities by id (SketchUp erase!).

    Faces and edges that belong to a shared definition are refused with -32602.
    With ignore_missing=true, absent ids are skipped and reported in missing[].

    Returns: JSON {ok: true, deleted, missing[]}.
    """
    return await _call(ctx, "delete_entities", ids=[str(i) for i in ids],
                       ignore_missing=ignore_missing)


# ---------------------------------------------------------------------------
# M2 finish (offset/intersect/guides) and M3a materials
# ---------------------------------------------------------------------------

@_tool
async def offset_edges(
    ctx: Context,
    ids: Annotated[
        list[EntityId],
        Field(min_length=3, description="Edge ids forming one closed planar loop (from list_entities)"),
    ],
    distance: Annotated[
        float,
        Field(description="Offset in mm: positive grows the loop outward, negative shrinks it; non-zero"),
    ],
) -> str | CallToolResult:
    """Offset a closed planar loop of straight edges by distance mm (spike).

    The edges must form a single simple closed loop in one group/definition.
    Positive distance grows the loop outward, negative shrinks it. Curved
    edges, non-planar loops and non-closed sets are refused. One undo step;
    the new loop is added to the same entities collection.

    Returns: JSON {ok: true, edge_ids[]}.
    """
    return await _call(ctx, "offset_edges", ids=[str(i) for i in ids], distance=distance)


@_tool
async def intersect_entities(
    ctx: Context,
    target_id: EntityId,
    tool_id: EntityId,
) -> str | CallToolResult:
    """Solid Tools → Intersect of two overlapping manifold solid groups.

    Consumes target and tool: the original groups are removed
    (originals_deleted: true, consumed_ids lists both input ids).

    Returns: JSON {id, name, type, bbox_mm{min,max}|null, originals_deleted: true,
    consumed_ids[2]}.
    """
    return await _call(ctx, "intersect_entities", target_id=str(target_id), tool_id=str(tool_id))


@_tool
async def create_guide(
    ctx: Context,
    type: Annotated[
        Literal["line", "point"],
        Field(description="line: infinite construction line through start→end; point: construction point at position"),
    ],
    start: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Construction line first point [x, y, z] in mm"),
    ] = None,
    end: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Construction line second point [x, y, z] in mm"),
    ] = None,
    position: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Construction point position [x, y, z] in mm"),
    ] = None,
) -> str | CallToolResult:
    """Create a construction line (type=line: start/end) or point (type=point: position).

    Returns: JSON {ok: true, id, type: "cline"|"cpoint"}.
    """
    args: dict = {"type": type}
    for key, value in (("start", start), ("end", end), ("position", position)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "create_guide", **args)


@_tool
async def list_materials(ctx: Context) -> str | CallToolResult:
    """List all materials in the model (read-only).

    Returns: JSON {materials: [{name, color, rgb[3], alpha, texture|null,
    metallic|null, roughness|null}]}.
    """
    return await _call(ctx, "list_materials")


@_tool
async def create_material(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Unique material name (use edit_material if it exists)")],
    color: Annotated[
        Optional[str],
        Field(description="Hex color '#rrggbb' (optional, default white)"),
    ] = None,
    alpha: Annotated[
        Optional[float], Field(ge=0, le=1, description="Opacity 0..1 (optional)"),
    ] = None,
    metallic: Annotated[
        Optional[float], Field(ge=0, le=1, description="PBR metallic factor 0..1 (optional)"),
    ] = None,
    roughness: Annotated[
        Optional[float], Field(ge=0, le=1, description="PBR roughness factor 0..1 (optional)"),
    ] = None,
) -> str | CallToolResult:
    """Create a material with optional color, opacity and PBR factors.

    One undo step. An existing material name is refused with -32602 (use
    edit_material). PBR factors need SketchUp support for metallic_factor /
    roughness_factor.

    Returns: JSON {name, color, rgb[3], alpha, texture|null, metallic|null, roughness|null}.
    """
    args: dict = {"name": name}
    for key, value in (("color", color), ("alpha", alpha), ("metallic", metallic), ("roughness", roughness)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "create_material", **args)


@_tool
async def edit_material(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Name of an existing material")],
    color: Annotated[
        Optional[str],
        Field(description="New hex color '#rrggbb' (optional)"),
    ] = None,
    alpha: Annotated[
        Optional[float], Field(ge=0, le=1, description="New opacity 0..1 (optional)"),
    ] = None,
    metallic: Annotated[
        Optional[float], Field(ge=0, le=1, description="New PBR metallic factor 0..1 (optional)"),
    ] = None,
    roughness: Annotated[
        Optional[float], Field(ge=0, le=1, description="New PBR roughness factor 0..1 (optional)"),
    ] = None,
) -> str | CallToolResult:
    """Edit color, opacity and/or PBR factors of an existing material.

    Only the given fields change. One undo step. -32602 when the material
    does not exist or a value is out of range.

    Returns: JSON {name, color, rgb[3], alpha, texture|null, metallic|null, roughness|null}.
    """
    args: dict = {"name": name}
    for key, value in (("color", color), ("alpha", alpha), ("metallic", metallic), ("roughness", roughness)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "edit_material", **args)


@_tool
async def unpaint(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Remove the material from a group, component instance, face or edge.

    Direct faces of a group/component are cleared too (the copy is made unique
    first); an entity inside a shared definition is refused with -32602.

    Returns: JSON {id, name, type, bbox_mm{min,max}|null}.
    """
    return await _call(ctx, "unpaint", id=str(id))


@_tool
async def purge_materials(ctx: Context) -> str | CallToolResult:
    """Remove unused materials from the model (Materials#purge_unused).

    Returns: JSON {ok: true, removed, remaining}.
    """
    return await _call(ctx, "purge_materials")


# ---------------------------------------------------------------------------
# M3b: textures, rendering options and styles
# ---------------------------------------------------------------------------

@_tool
async def set_texture(
    ctx: Context,
    id: EntityId,
    texture: Annotated[
        str,
        Field(min_length=1, description="Path to an image file on the SketchUp host (png/jpg/bmp/tif...)"),
    ],
    material: Annotated[
        Optional[str],
        Field(description="Material name to create or reuse (default: image file name without extension)"),
    ] = None,
    width_mm: Annotated[
        Optional[float],
        Field(gt=0, description="Physical tile width in mm (optional; height keeps aspect ratio if omitted)"),
    ] = None,
    height_mm: Annotated[
        Optional[float],
        Field(gt=0, description="Physical tile height in mm (optional; width keeps aspect ratio if omitted)"),
    ] = None,
) -> str | CallToolResult:
    """Load an image as a material texture and paint a face, group or component.

    One undo step. The texture file must exist on the SketchUp host. Without
    material, the material is named after the image file (without extension).
    width_mm/height_mm set the physical tile size in millimetres.

    Returns: JSON {entity{id,name,type,bbox_mm|null}, material{name,color,rgb,
    alpha,texture,metallic,roughness}, texture{filename,width_mm,height_mm,
    image_width,image_height}|null}.
    """
    args: dict = {"id": str(id), "texture": texture}
    if material is not None:
        args["material"] = material
    if width_mm is not None:
        args["width_mm"] = width_mm
    if height_mm is not None:
        args["height_mm"] = height_mm
    return await _call(ctx, "set_texture", **args)


@_tool
async def position_texture(
    ctx: Context,
    id: EntityId,
    material: Annotated[
        Optional[str],
        Field(description="Textured material name (default: the face's front material)"),
    ] = None,
    origin: Annotated[
        Optional[list[float]],
        Field(min_length=3, max_length=3,
              description="World [x, y, z] mm where the texture origin (UV 0,0) sits (optional)"),
    ] = None,
    rotation_deg: Annotated[
        float,
        Field(description="Texture rotation in degrees in the face plane about the face normal"),
    ] = 0.0,
    front: Annotated[
        bool,
        Field(description="Position the texture on the front side (true) or the back side (false)"),
    ] = True,
) -> str | CallToolResult:
    """Place a textured material on a face with a flat projection (one undo step).

    Uses the face plane and its first outer edge as the texture U axis;
    V is the normal cross U. Textures are tiled at the material's physical tile
    size (see set_texture width_mm/height_mm).

    Returns: JSON {id, type: "face", material, texture|null, positioned, projected}.
    """
    args: dict = {"id": str(id), "rotation_deg": rotation_deg, "front": front}
    if material is not None:
        args["material"] = material
    if origin is not None:
        args["origin"] = origin
    return await _call(ctx, "position_texture", **args)


@_tool
async def get_face_texture(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Read the front material and texture mapping of a face (read-only).

    Returns: JSON {id, type: "face", material|null, texture|null, positioned, projected};
    texture is {filename, width_mm, height_mm, image_width, image_height}.
    """
    return await _call(ctx, "get_face_texture", id=str(id))


@_tool
async def get_rendering_options(
    ctx: Context,
    keys: Annotated[
        Optional[list[str]],
        Field(description="Optional list of rendering_options keys; all keys when omitted"),
    ] = None,
) -> str | CallToolResult:
    """Read SketchUp rendering_options (read-only).

    Returns: JSON {options: {key: value, ...}}.
    """
    args: dict = {}
    if keys is not None:
        args["keys"] = keys
    return await _call(ctx, "get_rendering_options", **args)


@_tool
async def set_rendering_options(
    ctx: Context,
    options: Annotated[
        dict,
        Field(description="Object of rendering_options key -> value pairs, e.g. {\"RenderMode\": 3}"),
    ],
) -> str | CallToolResult:
    """Set SketchUp rendering_options keys (no undo step; UI state).

    Unknown keys and read-only options are refused with -32602; a failure
    leaves the earlier keys of the same call restored.

    Returns: JSON {ok: true, options: {key: applied_value, ...}}.
    """
    return await _call(ctx, "set_rendering_options", options=options)


@_tool
async def list_styles(ctx: Context) -> str | CallToolResult:
    """List styles in the model and the selected one (read-only).

    Returns: JSON {styles: [{index, name, description, selected}], selected: name|null}.
    """
    return await _call(ctx, "list_styles")


@_tool
async def set_style(
    ctx: Context,
    name: Annotated[
        Optional[str],
        Field(description="Style name to select (case-insensitive)"),
    ] = None,
    index: Annotated[
        Optional[int],
        Field(description="Style index from list_styles (0-based)"),
    ] = None,
) -> str | CallToolResult:
    """Select an existing style in the model (no undo step; UI state).

    Pass exactly one of name or index. Returns: JSON {ok: true, selected{index,
    name, description, selected}}.
    """
    args: dict = {}
    if name is not None:
        args["name"] = name
    if index is not None:
        args["index"] = index
    return await _call(ctx, "set_style", **args)


# ---------------------------------------------------------------------------
# M2 finish: read-only measuring tools (no undo step)
# ---------------------------------------------------------------------------

@_tool
async def measure_distance(
    ctx: Context,
    p1: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="First point [x, y, z] in world (model) coordinates, mm"),
    ],
    p2: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Second point [x, y, z] in world (model) coordinates, mm"),
    ],
) -> str | CallToolResult:
    """Measure the straight-line distance between two world points, in mm.

    Read-only: changes nothing and adds no undo step. Points are [x, y, z] in
    world (model) coordinates, in mm — the same frame as bbox_mm from
    get_component_info / list_entities.

    Returns: distance in mm as a JSON number.
    """
    return await _call(ctx, "measure_distance", p1=p1, p2=p2)


@_tool
async def measure_area(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Measure the area of a face, in world mm².

    Read-only: changes nothing and adds no undo step. id must be a face (from
    list_entities or get_selection); any other entity fails with -32602. The
    area is computed in world coordinates from the face's loops mapped through
    its parents' transformations; inner loops (holes) are subtracted.

    Returns: area in mm² as a JSON number.
    """
    return await _call(ctx, "measure_area", id=str(id))


@_tool
async def measure_volume(
    ctx: Context,
    id: EntityId,
) -> str | CallToolResult:
    """Measure the volume of a closed group or component instance, in mm³.

    Read-only: changes nothing and adds no undo step. The entity must be a group
    or component instance. `closed` is true only when every direct edge belongs
    to exactly two faces (nested children are not traversed). When the shell is
    open, volume_mm3 is null.

    Returns: JSON {id, type, volume_mm3|null, closed, faces, edges}.
    """
    return await _call(ctx, "measure_volume", id=str(id))


@_tool
async def measure_angle(
    ctx: Context,
    p1: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="First ray point [x, y, z] in world mm (apex mode)"),
    ] = None,
    apex: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Vertex point [x, y, z] in world mm (apex mode)"),
    ] = None,
    p2: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Second ray point [x, y, z] in world mm (apex mode)"),
    ] = None,
    edge_id1: Annotated[
        Optional[EntityId],
        Field(description="First edge id (edge mode)"),
    ] = None,
    edge_id2: Annotated[
        Optional[EntityId],
        Field(description="Second edge id (edge mode)"),
    ] = None,
) -> str | CallToolResult:
    """Measure an angle in degrees (0..180), read-only (no undo step).

    Two modes, not combinable:
    - Points p1, apex, p2 (world mm): angle at apex between the rays to p1 and p2.
    - Two edges edge_id1, edge_id2: angle between their world directions.

    Returns: angle in degrees as a JSON number.
    """
    args: dict = {}
    if p1 is not None:
        args["p1"] = p1
    if apex is not None:
        args["apex"] = apex
    if p2 is not None:
        args["p2"] = p2
    if edge_id1 is not None:
        args["edge_id1"] = str(edge_id1)
    if edge_id2 is not None:
        args["edge_id2"] = str(edge_id2)
    return await _call(ctx, "measure_angle", **args)


# ---------------------------------------------------------------------------
# M4: camera, scenes, section planes and shadow info
# ---------------------------------------------------------------------------

@_tool
async def get_camera(ctx: Context) -> str | CallToolResult:
    """Read the active view camera (read-only).

    Returns: JSON {camera: {eye[3], target[3], up[3], perspective, fov|null,
    height_mm|null}}. Eye and target are world millimetres; fov is degrees;
    height_mm is the visible vertical extent for an orthographic camera.
    """
    return await _call(ctx, "get_camera")


@_tool
async def set_camera(
    ctx: Context,
    eye: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Camera eye position [x, y, z] in world mm"),
    ] = None,
    target: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Camera look-at target [x, y, z] in world mm"),
    ] = None,
    up: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="Camera up direction vector [x, y, z], not parallel to eye-target"),
    ] = None,
    perspective: Annotated[
        Optional[bool],
        Field(description="true for perspective camera, false for orthographic"),
    ] = None,
    fov: Annotated[
        Optional[float],
        Field(gt=0, lt=180, description="Field of view in degrees for a perspective camera"),
    ] = None,
    height_mm: Annotated[
        Optional[float],
        Field(gt=0, description="Visible vertical extent in mm for an orthographic camera"),
    ] = None,
) -> str | CallToolResult:
    """Change the active view camera (no undo step; UI state).

    Only the given fields change; the rest are kept from the current camera.
    At least one field is required. Returns: JSON {ok: true, camera{...}}.
    """
    args: dict = {}
    for key, value in (("eye", eye), ("target", target), ("up", up),
                       ("perspective", perspective), ("fov", fov),
                       ("height_mm", height_mm)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "set_camera", **args)


@_tool
async def zoom_to(
    ctx: Context,
    ids: Annotated[
        Optional[list[EntityId]],
        Field(description="Entity IDs to frame; when omitted, frames the selection or whole model"),
    ] = None,
) -> str | CallToolResult:
    """Frame given entities, the current selection, or the whole model (no undo step).

    Returns: JSON {ok: true, mode: "entities"|"selection"|"extents", count,
    camera{...}}.
    """
    args: dict = {}
    if ids is not None:
        args["ids"] = [str(v) for v in ids]
    return await _call(ctx, "zoom_to", **args)


@_tool
async def list_scenes(ctx: Context) -> str | CallToolResult:
    """List model scenes/pages (read-only).

    Returns: JSON {scenes: [{index, name, description, selected}],
    selected: name|null}.
    """
    return await _call(ctx, "list_scenes")


@_tool
async def create_scene(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="New scene name (must be unique)")],
    description: Annotated[
        Optional[str],
        Field(min_length=1, description="Optional scene description"),
    ] = None,
    select: Annotated[
        bool,
        Field(description="Select the new scene after creating it"),
    ] = True,
) -> str | CallToolResult:
    """Create a scene capturing the current view and style (one undo step).

    Returns: JSON {ok: true, scene{index, name, description, selected}}.
    """
    args: dict = {"name": name, "select": select}
    if description is not None:
        args["description"] = description
    return await _call(ctx, "create_scene", **args)


@_tool
async def update_scene(
    ctx: Context,
    index: Annotated[Optional[int], Field(description="Scene index from list_scenes")] = None,
    name: Annotated[Optional[str], Field(min_length=1, description="Existing scene name")] = None,
    new_name: Annotated[Optional[str], Field(min_length=1, description="New scene name")] = None,
    description: Annotated[
        Optional[str],
        Field(min_length=1, description="New scene description"),
    ] = None,
    recapture: Annotated[
        bool,
        Field(description="Update the scene snapshot from the current view"),
    ] = True,
) -> str | CallToolResult:
    """Rename, describe or recapture an existing scene (one undo step).

    Identify the scene by index or current name (not both). Returns:
    JSON {ok: true, scene{index, name, description, selected}}.
    """
    args: dict = {"recapture": recapture}
    for key, value in (("index", index), ("name", name),
                       ("new_name", new_name), ("description", description)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "update_scene", **args)


@_tool
async def select_scene(
    ctx: Context,
    index: Annotated[Optional[int], Field(description="Scene index from list_scenes")] = None,
    name: Annotated[Optional[str], Field(min_length=1, description="Scene name")] = None,
) -> str | CallToolResult:
    """Make an existing scene the selected scene (no undo step; UI state).

    Pass exactly one of index or name. Returns: JSON {ok: true, scene{...}}.
    """
    args: dict = {}
    if index is not None:
        args["index"] = index
    if name is not None:
        args["name"] = name
    return await _call(ctx, "select_scene", **args)


@_tool
async def create_section_plane(
    ctx: Context,
    origin: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="A point on the section plane [x, y, z] in world mm"),
    ],
    normal: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Section plane normal direction [x, y, z] (non-zero)"),
    ],
    name: Annotated[Optional[str], Field(min_length=1, description="Optional section plane name")] = None,
    activate: Annotated[
        bool,
        Field(description="Make the new section plane active"),
    ] = True,
) -> str | CallToolResult:
    """Create a section plane through origin with the given normal (one undo step).

    Returns: JSON {ok: true, section_plane{id, name, active, origin[3],
    normal[3]}}.
    """
    args: dict = {"origin": origin, "normal": normal, "activate": activate}
    if name is not None:
        args["name"] = name
    return await _call(ctx, "create_section_plane", **args)


@_tool
async def set_section_plane(
    ctx: Context,
    id: EntityId,
    origin: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="New point on the section plane [x, y, z] in world mm"),
    ] = None,
    normal: Annotated[
        Optional[Annotated[list[float], Field(min_length=3, max_length=3)]],
        Field(description="New section plane normal direction [x, y, z]"),
    ] = None,
    name: Annotated[Optional[str], Field(min_length=1, description="New section plane name")] = None,
    active: Annotated[Optional[bool], Field(description="Activate or deactivate the section plane")] = None,
) -> str | CallToolResult:
    """Update a section plane's plane, name or active state (one undo step).

    Returns: JSON {ok: true, section_plane{id, name, active, origin, normal}}.
    """
    args: dict = {"id": str(id)}
    for key, value in (("origin", origin), ("normal", normal),
                       ("name", name), ("active", active)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "set_section_plane", **args)


@_tool
async def list_section_planes(ctx: Context) -> str | CallToolResult:
    """List section planes in the model (read-only).

    Returns: JSON {section_planes: [{id, name, active, origin[3], normal[3]}],
    active_id: id|null}.
    """
    return await _call(ctx, "list_section_planes")


@_tool
async def shadow_info(
    ctx: Context,
    options: Annotated[
        Optional[dict],
        Field(description="Optional shadow_info key -> value map to update; omit to read all"),
    ] = None,
) -> str | CallToolResult:
    """Read or update SketchUp shadow info (no undo step; UI state).

    Unknown keys are refused with -32602; a failure restores earlier keys set
    by the same call. ShadowTime accepts an ISO 8601 string.

    Returns: JSON {options: {key: value, ...}} (read) or {ok: true, options:
    {key: applied_value, ...}} (write).
    """
    args: dict = {}
    if options is not None:
        args["options"] = options
    return await _call(ctx, "shadow_info", **args)


# ---------------------------------------------------------------------------
# M5: files, export reading, save/open and import
# ---------------------------------------------------------------------------

@_tool
async def read_export_file(
    ctx: Context,
    path: Annotated[
        str,
        Field(min_length=1, description="Path to an exported file on the SketchUp host"),
    ],
    max_bytes: Annotated[
        Optional[int],
        Field(gt=0, le=20 * 1024 * 1024, description="Maximum bytes to read (default 5 MiB, cap 20 MiB)"),
    ] = None,
) -> str | CallToolResult:
    """Read an exported file from the SketchUp host as base64 (read-only).

    Only files with an export extension (skp, obj, dae, stl, png, jpg, jpeg,
    dwg, dxf, pdf, json - json is written by export_plan_projection) and up
    to max_bytes are readable; the extension is checked from the path and the
    size limit applies to every format. For split-host setups.

    Returns: JSON {path, format, size, encoding: "base64", base64}.
    """
    args: dict = {"path": path}
    if max_bytes is not None:
        args["max_bytes"] = max_bytes
    return await _call(ctx, "read_export_file", **args)


@_tool
async def save_model(ctx: Context) -> str | CallToolResult:
    """Save the active model to its current path (no overwrite prompt).

    Refused with -32602 when the model has never been saved (no path); use
    save_as for an untitled model.

    Returns: JSON {ok: true, path}.
    """
    return await _call(ctx, "save_model")


@_tool
async def save_as(
    ctx: Context,
    path: Annotated[
        str,
        Field(min_length=1, description="Explicit destination path ending with .skp"),
    ],
) -> str | CallToolResult:
    """Save the active model under a new explicit path, without overwriting.

    Refused with -32602 when the file already exists, the directory is
    missing, or the path does not end with .skp.

    Returns: JSON {ok: true, path}.
    """
    return await _call(ctx, "save_as", path=path)


@_tool
async def open_model(
    ctx: Context,
    path: Annotated[
        str,
        Field(min_length=1, description="Path to an existing .skp model on the SketchUp host"),
    ],
    force: Annotated[
        bool,
        Field(description="Open even when the active model has unsaved changes"),
    ] = False,
) -> str | CallToolResult:
    """Open a .skp model in SketchUp with protection for unsaved changes.

    Refused with -32602 when the active model has unsaved changes unless
    force=true. Entity IDs change after opening; re-read the model.

    Returns: JSON {ok: true, path, note}.
    """
    return await _call(ctx, "open_model", path=path, force=force)


@_tool
async def import_scene(
    ctx: Context,
    path: Annotated[
        str,
        Field(min_length=1, description="Path to a file to import on the SketchUp host"),
    ],
    options: Annotated[
        Optional[dict],
        Field(description="Optional SketchUp import options object (provider-specific)"),
    ] = None,
) -> str | CallToolResult:
    """Import a model or image into the active model as one undo step.

    Allowed extensions: skp, dae, dwg, dxf, stl, obj, png, jpg, jpeg. The
    file must exist on the SketchUp host.

    Returns: JSON {ok: true, path, format}.
    """
    args: dict = {"path": path}
    if options is not None:
        args["options"] = options
    return await _call(ctx, "import_scene", **args)


# ---------------------------------------------------------------------------
# M6: tags/layers, attributes, annotations, model settings, visibility
# ---------------------------------------------------------------------------

@_tool
async def rename_layer(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Existing layer/tag name")],
    new_name: Annotated[str, Field(min_length=1, description="New layer/tag name")],
) -> str | CallToolResult:
    """Rename a layer/tag (one undo step). Returns JSON {ok, name}."""
    return await _call(ctx, "rename_layer", name=name, new_name=new_name)


@_tool
async def delete_layer(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Layer/tag name to delete")],
) -> str | CallToolResult:
    """Delete a layer/tag except the default Untagged layer (one undo step)."""
    return await _call(ctx, "delete_layer", name=name)


@_tool
async def set_layer_color(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Layer/tag name")],
    color: Annotated[str, Field(description="Hex color '#rrggbb'")],
) -> str | CallToolResult:
    """Set a layer/tag color (one undo step). Returns JSON {ok, name, color}."""
    return await _call(ctx, "set_layer_color", name=name, color=color)


@_tool
async def set_layer_visible(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Layer/tag name")],
    visible: Annotated[bool, Field(description="Show or hide the layer/tag")],
) -> str | CallToolResult:
    """Show or hide a layer/tag (one undo step). Returns JSON {ok, name, visible}."""
    return await _call(ctx, "set_layer_visible", name=name, visible=visible)


@_tool
async def set_entity_layer(
    ctx: Context,
    id: EntityId,
    layer: Annotated[str, Field(min_length=1, description="Existing target layer/tag name")],
) -> str | CallToolResult:
    """Assign an entity to an existing layer/tag (one undo step)."""
    return await _call(ctx, "set_entity_layer", id=str(id), layer=layer)


@_tool
async def get_attribute(
    ctx: Context,
    dictionary: Annotated[str, Field(min_length=1, description="Attribute dictionary name")],
    key: Annotated[str, Field(min_length=1, description="Attribute key")],
    entity_id: Annotated[
        Optional[EntityId],
        Field(description="Entity ID; omit to read the model's own attribute dictionary"),
    ] = None,
) -> str | CallToolResult:
    """Read one attribute value (read-only). Returns JSON {dictionary, key, found, value}."""
    args: dict = {"dictionary": dictionary, "key": key}
    if entity_id is not None:
        args["entity_id"] = str(entity_id)
    return await _call(ctx, "get_attribute", **args)


@_tool
async def set_attribute(
    ctx: Context,
    dictionary: Annotated[str, Field(min_length=1, description="Attribute dictionary name")],
    key: Annotated[str, Field(min_length=1, description="Attribute key")],
    value: Annotated[
        Any,
        Field(description="Attribute value: string, number, boolean, time or array; "
                          "objects must be stored as a JSON string"),
    ],
    entity_id: Annotated[
        Optional[EntityId],
        Field(description="Entity ID; omit to write to the model"),
    ] = None,
) -> str | CallToolResult:
    """Set an attribute on an entity or the model (one undo step).

    SketchUp attribute dictionaries do not support Hash values; such values
    are refused with -32602 instead of being silently ignored.
    """
    args: dict = {"dictionary": dictionary, "key": key, "value": value}
    if entity_id is not None:
        args["entity_id"] = str(entity_id)
    return await _call(ctx, "set_attribute", **args)


@_tool
async def list_attributes(
    ctx: Context,
    entity_id: Annotated[
        Optional[EntityId],
        Field(description="Entity ID; omit to list the model's dictionaries"),
    ] = None,
    dictionary: Annotated[
        Optional[str],
        Field(min_length=1, description="Optional dictionary name filter"),
    ] = None,
) -> str | CallToolResult:
    """List attribute dictionaries and values (read-only). Returns JSON {dictionaries}."""
    args: dict = {}
    if entity_id is not None:
        args["entity_id"] = str(entity_id)
    if dictionary is not None:
        args["dictionary"] = dictionary
    return await _call(ctx, "list_attributes", **args)


@_tool
async def delete_attribute(
    ctx: Context,
    dictionary: Annotated[str, Field(min_length=1, description="Attribute dictionary name")],
    key: Annotated[
        Optional[str],
        Field(min_length=1, description="Attribute key; omit to clear the whole dictionary"),
    ] = None,
    entity_id: Annotated[
        Optional[EntityId],
        Field(description="Entity ID; omit for the model"),
    ] = None,
) -> str | CallToolResult:
    """Delete one attribute or a whole dictionary (one undo step)."""
    args: dict = {"dictionary": dictionary}
    if key is not None:
        args["key"] = key
    if entity_id is not None:
        args["entity_id"] = str(entity_id)
    return await _call(ctx, "delete_attribute", **args)


@_tool
async def add_text(
    ctx: Context,
    text: Annotated[str, Field(min_length=1, description="Annotation text")],
    position: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Text anchor [x, y, z] in world mm"),
    ],
) -> str | CallToolResult:
    """Add a text annotation to the active editing context (one undo step)."""
    return await _call(ctx, "add_text", text=text, position=position)


@_tool
async def add_3d_text(
    ctx: Context,
    text: Annotated[str, Field(min_length=1, description="3D text string")],
    height_mm: Annotated[float, Field(gt=0, description="Letter height in mm")],
    depth_mm: Annotated[float, Field(ge=0, description="Extrusion depth in mm")] = 0.0,
    alignment: Annotated[
        Literal["left", "center", "right"],
        Field(description="Text alignment"),
    ] = "center",
    font: Annotated[str, Field(min_length=1, description="Font name")] = "Arial",
    bold: Annotated[bool, Field(description="Bold text")] = False,
    italic: Annotated[bool, Field(description="Italic text")] = False,
) -> str | CallToolResult:
    """Create filled 3D text in the active editing context (one undo step)."""
    return await _call(ctx, "add_3d_text", text=text, height_mm=height_mm,
                       depth_mm=depth_mm, alignment=alignment, font=font,
                       bold=bold, italic=italic)


@_tool
async def add_dimension_linear(
    ctx: Context,
    p1: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="First measured point [x, y, z] in world mm"),
    ],
    p2: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Second measured point [x, y, z] in world mm"),
    ],
    offset: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Dimension line offset vector [x, y, z] in mm"),
    ],
) -> str | CallToolResult:
    """Add a linear dimension between two points (one undo step)."""
    return await _call(ctx, "add_dimension_linear", p1=p1, p2=p2, offset=offset)


@_tool
async def add_dimension_radial(
    ctx: Context,
    arc_id: EntityId,
    leader_break_point: Annotated[
        Annotated[list[float], Field(min_length=3, max_length=3)],
        Field(description="Radial dimension leader break point [x, y, z] in mm"),
    ],
) -> str | CallToolResult:
    """Add a radial dimension to an ArcCurve (one undo step)."""
    return await _call(ctx, "add_dimension_radial", arc_id=str(arc_id),
                       leader_break_point=leader_break_point)


@_tool
async def model_settings(
    ctx: Context,
    units: Annotated[
        Optional[Literal["inches", "cm", "mm", "m", "feet"]],
        Field(description="Length unit to set"),
    ] = None,
    precision: Annotated[
        Optional[int],
        Field(ge=0, le=6, description="Length display precision 0..6"),
    ] = None,
    latitude: Annotated[
        Optional[float],
        Field(ge=-90, le=90, description="Georeference latitude in degrees (pass with longitude)"),
    ] = None,
    longitude: Annotated[
        Optional[float],
        Field(ge=-180, le=180, description="Georeference longitude in degrees (pass with latitude)"),
    ] = None,
    north_angle: Annotated[
        Optional[float],
        Field(description="North angle in degrees"),
    ] = None,
    axes: Annotated[
        Optional[dict],
        Field(description="Axes object {origin, x_axis, y_axis, z_axis} in mm/vectors"),
    ] = None,
) -> str | CallToolResult:
    """Read or update model units, precision, geolocation, north angle and axes.

    With no arguments returns JSON {settings}. Otherwise applies the given
    fields in one undo step and returns {ok, settings}.
    """
    args: dict = {}
    for key, value in (("units", units), ("precision", precision),
                       ("latitude", latitude), ("longitude", longitude),
                       ("north_angle", north_angle), ("axes", axes)):
        if value is not None:
            args[key] = value
    return await _call(ctx, "model_settings", **args)


@_tool
async def get_statistics(ctx: Context) -> str | CallToolResult:
    """Count entities, definitions, materials, layers and scenes (read-only)."""
    return await _call(ctx, "get_statistics")


@_tool
async def purge_model(ctx: Context) -> str | CallToolResult:
    """Purge unused definitions, materials and layers (one undo step)."""
    return await _call(ctx, "purge_model")


@_tool
async def set_visibility(
    ctx: Context,
    ids: Annotated[list[EntityId], Field(min_length=1, description="Entity IDs to change")],
    hidden: Annotated[Optional[bool], Field(description="Hide (true) or show (false)")] = None,
    locked: Annotated[Optional[bool], Field(description="Lock (true) or unlock (false)")] = None,
) -> str | CallToolResult:
    """Set hidden and/or locked flags on entities (one undo step)."""
    args: dict = {"ids": [str(v) for v in ids]}
    if hidden is not None:
        args["hidden"] = hidden
    if locked is not None:
        args["locked"] = locked
    return await _call(ctx, "set_visibility", **args)


@_tool
async def isolate(
    ctx: Context,
    ids: Annotated[
        Optional[list[EntityId]],
        Field(description="Top-level entities to keep visible; omit to use the current selection"),
    ] = None,
) -> str | CallToolResult:
    """Hide all top-level entities except the given ones or current selection (one undo step)."""
    args: dict = {}
    if ids is not None:
        args["ids"] = [str(v) for v in ids]
    return await _call(ctx, "isolate", **args)


@_tool
async def show_all(ctx: Context) -> str | CallToolResult:
    """Unhide all hidden top-level entities (one undo step). Returns JSON {ok, shown}."""
    return await _call(ctx, "show_all")


# ---------------------------------------------------------------------------
# M6 remainder: tag folders and hatching
# ---------------------------------------------------------------------------

@_tool
async def list_layer_folders(ctx: Context) -> str | CallToolResult:
    """List tag/layer folders as a tree (read-only). Returns JSON {folders}."""
    return await _call(ctx, "list_layer_folders")


@_tool
async def create_layer_folder(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Folder name")],
    parent: Annotated[Optional[str], Field(min_length=1, description="Optional parent folder name")] = None,
) -> str | CallToolResult:
    """Create a tag/layer folder, optionally inside a parent folder (one undo step)."""
    args: dict = {"name": name}
    if parent is not None:
        args["parent"] = parent
    return await _call(ctx, "create_layer_folder", **args)


@_tool
async def set_layer_folder(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Layer/tag name")],
    folder: Annotated[
        Optional[str],
        Field(min_length=1, description="Folder name; omit or null to move the layer to the root"),
    ] = None,
) -> str | CallToolResult:
    """Put a tag/layer into a folder or remove it from one (one undo step)."""
    args: dict = {"name": name}
    if folder is not None:
        args["folder"] = folder
    return await _call(ctx, "set_layer_folder", **args)


@_tool
async def list_hatch_patterns(ctx: Context) -> str | CallToolResult:
    """List hatch patterns in the model (read-only). Returns JSON {patterns, selected}."""
    return await _call(ctx, "list_hatch_patterns")


@_tool
async def add_hatch_pattern(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Unique hatch pattern name")],
    path: Annotated[str, Field(min_length=1, description="Path to a .skh hatch pattern file on the SketchUp host")],
) -> str | CallToolResult:
    """Load a .skh hatch pattern into the model (one undo step)."""
    return await _call(ctx, "add_hatch_pattern", name=name, path=path)


@_tool
async def set_hatch_pattern(
    ctx: Context,
    material: Annotated[str, Field(min_length=1, description="Existing material name")],
    pattern: Annotated[
        Optional[str],
        Field(min_length=1, description="Hatch pattern name; omit or null to clear"),
    ] = None,
) -> str | CallToolResult:
    """Assign or clear a hatch pattern on a material (one undo step)."""
    args: dict = {"material": material}
    if pattern is not None:
        args["pattern"] = pattern
    return await _call(ctx, "set_hatch_pattern", **args)


@_tool
async def get_hatch_pattern(
    ctx: Context,
    material: Annotated[str, Field(min_length=1, description="Existing material name")],
) -> str | CallToolResult:
    """Read the hatch pattern assigned to a material (read-only)."""
    return await _call(ctx, "get_hatch_pattern", material=material)


@_tool
async def ruby_api_lookup(
    ctx: Context,
    query: Annotated[str, Field(min_length=1, description="Class, method or constant name to search (e.g. pushpull, Sketchup::Face)")],
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum results")] = 20,
) -> str | CallToolResult:
    """Search the SketchUp Ruby API reflection index built inside the plugin.

    Read-only and offline: real reflection (instance_methods, arity,
    parameters, constants) across 37 key SketchUp/Geom classes; no network,
    no eval_ruby. A class, method or constant name or substring can be
    searched. Unknown names return an empty results list plus up to 5
    suggestions instead of an error. For a type's full method list use
    describe_sketchup_type.

    Returns: JSON {query, indexed_classes, total, returned, truncated,
    results[] (kind/name/class/arity/parameters/own), suggestions[]}.
    """
    return await _call(ctx, "ruby_api_lookup", query=query, limit=limit)


@_tool
async def describe_sketchup_type(
    ctx: Context,
    type: Annotated[str, Field(min_length=1, description="SketchUp Ruby type name, e.g. Sketchup::Face or short Face")],
) -> str | CallToolResult:
    """List methods (arity, parameters), constants and superclass of a SketchUp Ruby type.

    Accepts the full name (Sketchup::Face) or a unique short name (Face,
    case-insensitive). Unknown types return {found: false, suggestions[]}
    with up to 5 nearest type names, not an error. Read-only reflection
    inside the plugin; no network, no eval_ruby.

    Returns: JSON {type, found, kind, superclass, ancestors[], methods:
    [{name, arity, parameters, own}], constants[]}.
    """
    return await _call(ctx, "describe_sketchup_type", type=type)


@_tool
async def pick_entity(
    ctx: Context,
    x: Annotated[float, Field(description="Viewport x in pixels from the top-left corner")],
    y: Annotated[float, Field(description="Viewport y in pixels from the top-left corner")],
) -> str | CallToolResult:
    """Pick the entity at a viewport pixel position without changing the model.

    Uses View#pick_helper at (x, y) in viewport pixels (top-left origin; the
    current viewport size is returned). Read-only: selection, camera and
    modified? stay unchanged. Coordinates outside the viewport are refused
    (-32602). The reply carries the best leaf entity {id, name, type} (a
    group/component row also has tag and shared) and the pick path from the
    top level down to the leaf when the helper provides one.

    Returns: JSON {x, y, viewport, count, picked, entity|null, path[]}.
    """
    return await _call(ctx, "pick_entity", x=x, y=y)


@_tool
async def state_snapshot(
    ctx: Context,
    compare: Annotated[bool, Field(description="Compare with the previous snapshot from this session (default true)")] = True,
) -> str | CallToolResult:
    """Lightweight model state snapshot with a before/after diff between calls.

    Read-only: the model is not changed. Fingerprints top-level groups and
    components (ids and names), hidden layers, selection, active edit path
    and modified?. With compare=true the reply also carries `changes`
    against the previous snapshot of the same model path/title:
    added/removed/renamed container counts and the first 50 entries each,
    plus changed modified?, selection, active path and hidden layers. This
    compares call snapshots; for observer-recorded changes between calls
    (including edits made in the SketchUp UI) use activity_log.

    Returns: JSON {snapshot: {fingerprint, title, path, modified,
    entity_count, top_level_containers, layers, selection_count, active_path},
    compared_to_previous, changes|null}.
    """
    return await _call(ctx, "state_snapshot", compare=compare)


@_tool
async def activity_log(
    ctx: Context,
    origin: Annotated[
        Literal["all", "user", "mcp"],
        Field(description="Origin filter: user (SketchUp UI edits), mcp (tool calls), or all (default)"),
    ] = "all",
    since_seq: Annotated[
        int,
        Field(ge=0, description="Cursor: return events with seq greater than this (default 0; pass next_since_seq from the previous reply)"),
    ] = 0,
    limit: Annotated[
        int,
        Field(ge=1, le=200, description="Maximum events to return (default 50, max 200)"),
    ] = 50,
) -> str | CallToolResult:
    """Read what changed in the model since a previous call, without changing the model.

    Resident SketchUp observers (model transactions, entities, selection) record
    lightweight events in an in-memory 200-event ring buffer. Events caused by
    MCP tool calls are tagged origin "mcp"; edits the user makes in the
    SketchUp UI are tagged origin "user". Read-only and cursor-based: the model
    is not touched and repeating the call with the same since_seq returns the
    same page. Page forward with next_since_seq while truncated is true.

    Returns: JSON {tracked, origin, since_seq, latest_seq, next_since_seq,
    buffered, buffer_limit, dropped, total_matching, returned, truncated,
    counts, origins, last_event_at, model{title, modified}, events[]}; each
    event is {seq, kind, origin, at, ...}.
    """
    return await _call(ctx, "activity_log", origin=origin, since_seq=since_seq, limit=limit)
@_tool
async def shell_entities(
    ctx: Context,
    entity_id: Annotated[str, Field(min_length=1, description="Entity ID of the closed Group solid")],
    thickness_mm: Annotated[Optional[float], Field(gt=0, description="Wall thickness in mm (> 0); alias wall_mm")] = None,
    wall_mm: Annotated[Optional[float], Field(gt=0, description="Wall thickness in mm (> 0); alias thickness_mm")] = None,
    caps: Annotated[Optional[dict[str, Literal["closed", "ring", "open"]]], Field(description="Cap modes {top, bottom}: closed (default), ring (annular wall cut), open (no cap; opt-in non-solid)")] = None,
    ends: Annotated[Optional[Literal["caps", "rings", "open"]], Field(description="Preset over both caps: caps=closed/closed (default), rings=ring/ring through tube, open=open/open open shell")] = None,
    bottom_mm: Annotated[Optional[float], Field(gt=0, description="Bottom wall thickness in mm (> 0); default = wall thickness")] = None,
    algorithm: Annotated[Literal["auto", "extrusion", "sections"], Field(description="Hollowing algorithm: auto (default), extrusion (vertical Z extrusion), sections (horizontal cross-sections)")] = "auto",
    levels: Annotated[int, Field(ge=6, le=64, description="Number of section intervals for algorithm=sections (6..64, default 16)")] = 16,
    open_z: Annotated[Optional[float], Field(description="World Z cut plane in mm for caps.top=ring/open; default: top planar face")] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the new shell group (default true)")] = True,
) -> str | CallToolResult:
    """Hollow a closed solid with a uniform wall thickness (v2).

    Uses the vertical-extrusion fast path when possible and horizontal
    cross-sections otherwise. caps {top,bottom} may be closed, ring (annular
    wall section: vase/tube end) or open (no end face; opt-in non-manifold
    shell with closed=false and a warning). ends is a preset over both caps:
    caps=closed/closed, rings=ring/ring (through tube, genus 1), open=open/open
    (warning "open shell is not a solid"). thickness_mm and wall_mm are aliases;
    bottom_mm defaults to wall thickness. open_z is valid only for
    caps.top=ring/open. Returns JSON {id, type, volume_mm3, wall_volume_mm3,
    thickness_mm, bbox_mm, closed, warnings, algorithm, levels, ends, caps,
    ring_ends, genus, cavity_volume_mm3, volume_outer_mm3, stepped}.
    """
    args: dict[str, Any] = {"entity_id": str(entity_id), "algorithm": algorithm, "levels": levels}
    if thickness_mm is not None:
        args["thickness_mm"] = thickness_mm
    if wall_mm is not None:
        args["wall_mm"] = wall_mm
    if caps is not None:
        args["caps"] = caps
    if ends is not None:
        args["ends"] = ends
    if bottom_mm is not None:
        args["bottom_mm"] = bottom_mm
    if open_z is not None:
        args["open_z"] = open_z
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "shell_entities", **args)


@_tool
async def lathe_profile(
    ctx: Context,
    profile: Annotated[dict[str, Any], Field(description="Profile object: {points:[[r,z],...]} or {points3d:[[x,y,z],...]} (planar, >=2 points)")],
    axis: Annotated[Optional[dict[str, Any]], Field(description="Axis {point:[x,y,z], dir:[x,y,z]}; required for points3d, default vertical Z through origin for points")] = None,
    arc_deg: Annotated[float, Field(description="Revolve arc in degrees (clamped 10..360, default 360)")] = 360.0,
    segments: Annotated[int, Field(description="Angular segment budget (clamped 6..128, default 32)")] = 32,
    prof_segments: Annotated[int, Field(description="Profile resampling intervals (clamped 4..128, default 24)")] = 24,
    close_to_axis: Annotated[Literal["auto", "fan", "open"], Field(description="End closure: auto/fan closes open profiles through the axis; open leaves an open shell")] = "auto",
    twist_deg: Annotated[float, Field(description="Twist around the axis along the profile (clamped -300..300, default 0)")] = 0.0,
    twist_distribution: Annotated[Literal["linear", "ease"], Field(description="Twist distribution: linear (default) or cubic ease")] = "linear",
    name: Annotated[Optional[str], Field(description="Optional group name")] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the new group (default true)")] = True,
) -> str | CallToolResult:
    """Revolve a planar profile around an axis into a lathe solid (vase, column, cup, torus).

    Points profiles are [r, z] around the axis; points3d profiles are planar
    with the axis lying in the profile plane. Full 360-degree auto/fan lathes
    are closed positive-volume solids with disk/fan caps at open ends (poles
    where r=0 need no cap). Partial arcs return closed=false and volume null;
    close_to_axis=open leaves an open shell excluded from solid policy.
    Returns JSON {id, name, type, volume_mm3, bbox_mm, faces, edges,
    logical_faces, segments, prof_segments, arc_deg, closed,
    self_intersection_risk, twist_deg, twist_distribution, warnings}.
    """
    args: dict[str, Any] = {
        "profile": profile,
        "arc_deg": arc_deg,
        "segments": segments,
        "prof_segments": prof_segments,
        "close_to_axis": close_to_axis,
        "twist_deg": twist_deg,
        "twist_distribution": twist_distribution,
    }
    if axis is not None:
        args["axis"] = axis
    if name is not None:
        args["name"] = name
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "lathe_profile", **args)


@_tool
async def build_scene(
    ctx: Context,
    spec: Annotated[Optional[dict[str, Any]], Field(description="Inline scene-spec-v1 JSON object (hierarchy/archetypes/materials/transforms)")] = None,
    spec_path: Annotated[Optional[str], Field(description="Path to a scene-spec-v1 JSON file inside the allowed workspace root")] = None,
    mode: Annotated[Literal["append", "replace", "increment"], Field(description="append (default) creates a new root; replace removes only a previously compiled root with the same root_name; increment diffs node_id against the existing root")] = "append",
    root_name: Annotated[Optional[str], Field(description="Root group name; defaults to scene.name")] = None,
    root_id: Annotated[Optional[int], Field(description="Existing compiled root entity id for mode=increment")] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the compiled root (default true)")] = True,
) -> str | CallToolResult:
    """Compile a declarative scene spec (spec_version 1) into SketchUp groups.

    Provide exactly one of spec (inline object) or spec_path (file inside the
    workspace root). Validation happens before any mutation; errors are
    -32602. Uses deterministic archetypes (box, cylinder, ellipsoid, panel,
    board_deck, stone_blocks, glazing, tree, bush, rock, pot_plant, slab),
    group/array containers, materials and local transforms (position mm,
    rotation degrees XYZ, scale). Returns JSON {root_id, root_name,
    counts_by_type, groups, components, faces, edges, materials, parse_ms,
    validate_ms, build_ms, warnings, stats}.
    """
    args: dict[str, Any] = {"mode": mode}
    if spec is not None:
        args["spec"] = spec
    if spec_path is not None:
        args["spec_path"] = spec_path
    if root_name is not None:
        args["root_name"] = root_name
    if root_id is not None:
        args["root_id"] = root_id
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "build_scene", **args)


@_tool
async def sweep_profile(
    ctx: Context,
    path: Annotated[dict[str, Any], Field(description="Path object: {points:[[x,y,z],...]} (>=2) or {entity_id: id}")],
    profile: Annotated[dict[str, Any], Field(description="Profile object: {type:'circle', radius_mm} | {type:'rect', width_mm, height_mm, angle_deg?} | {points:[[u,v],...]}")],
    closed_path: Annotated[bool, Field(description="Connect the last path point back to the first")] = False,
    corner: Annotated[Literal["miter", "smooth"], Field(description="Corner treatment: miter (default) or smooth")] = "miter",
    corner_radius_mm: Annotated[Optional[float], Field(description="Bend radius for smooth corners (> 0)")] = None,
    segments: Annotated[int, Field(ge=4, le=256, description="Interval budget along the path")] = 32,
    profile_segments: Annotated[Optional[int], Field(ge=3, le=256, description="Segments for a circle profile")] = None,
    scale: Annotated[Optional[float | list[dict[str, float]]], Field(description="Section scale: scalar end scale 1.0->value, or 2..16 nodes {t,scale} with t=0 and t=1, scales 0.01..10; linear/piecewise-linear along path length")] = None,
    name: Annotated[Optional[str], Field(description="Optional group name")] = None,
    marker: Annotated[bool, Field(description="Add a 1 mm marker edge to the new group (default true)")] = True,
) -> str | CallToolResult:
    """Sweep a closed profile along a path with parallel-transport frames.

    scale optionally varies the section in its local plane along normalized
    path length: a scalar gives 1.0->value, an array of {t, scale} nodes gives
    piecewise-linear interpolation (first t=0, last t=1, scales 0.01..10).
    Returns JSON {id, type, volume_mm3, bbox_mm, faces, edges,
    path_length_mm, sections, scale, closed, self_intersection_risk, warnings}.
    """
    args = dict(
        path=path,
        profile=profile,
        closed_path=closed_path,
        corner=corner,
        segments=segments,
    )
    if corner_radius_mm is not None:
        args["corner_radius_mm"] = corner_radius_mm
    if profile_segments is not None:
        args["profile_segments"] = profile_segments
    if scale is not None:
        args["scale"] = scale
    if name is not None:
        args["name"] = name
    if marker is False:
        args["marker"] = False
    return await _call(ctx, "sweep_profile", **args)
