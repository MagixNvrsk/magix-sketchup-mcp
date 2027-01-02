"""Python-side input validators and response normalisers (before the wire).

Validators run before a tools/call frame is sent to SketchUp and return a
-32602 error with an actionable ``hint`` instead of a Ruby exception. The map
is intentionally small and explicit: tool -> callable(arguments) -> None.
"""
from __future__ import annotations

import math
from typing import Any, Callable


class ToolInputError(Exception):
    """A -32602 validation error raised before any SketchUp call."""

    def __init__(self, message: str, hint: str):
        super().__init__(message)
        self.message = message
        self.hint = hint


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_lathe_profile(args: dict[str, Any]) -> None:
    profile = args.get("profile")
    if not isinstance(profile, dict):
        return  # schema/Ruby report the shape error
    points = profile.get("points")
    if points is None:
        points = profile.get("points3d")
    if not isinstance(points, list):
        return
    required = len(points) - 1
    if required < 1:
        return
    raw = args.get("prof_segments", 24)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return
    if raw < required:
        if required > 128:
            hint = (f"profile has {len(points)} points; prof_segments is capped at 128 — "
                    "reduce the profile to at most 129 points or split the profile")
        else:
            hint = f"set prof_segments to at least {required} (got {raw})"
        raise ToolInputError(
            f"prof_segments must be >= len(profile.points) - 1 "
            f"(required {required}, got {raw})",
            hint,
        )


def _validate_sweep_profile(args: dict[str, Any]) -> None:
    corner = args.get("corner", "miter")
    radius = args.get("corner_radius_mm")
    if corner == "smooth" and not (_finite_number(radius) and radius > 0):
        raise ToolInputError(
            'corner="smooth" requires corner_radius_mm > 0',
            "pass corner_radius_mm > 0 or use corner=\"miter\"",
        )

    path = args.get("path")
    if not isinstance(path, dict):
        return
    points = path.get("points")
    if not isinstance(points, list) or len(points) < 4:
        return
    parsed: list[tuple[float, float, float]] = []
    for point in points:
        if (not isinstance(point, (list, tuple)) or len(point) != 3
                or not all(_finite_number(v) for v in point)):
            return  # schema/Ruby report the point error
        parsed.append((float(point[0]), float(point[1]), float(point[2])))
    # A closed path must be planar: a non-planar closed loop produces twisted
    # quads and SketchUp rejects them with "Points are not planar".
    if args.get("closed_path") is True and not _points_coplanar(parsed):
        raise ToolInputError(
            "Points are not planar: closed_path points must lie in one plane",
            "project the path points to one plane, or use closed_path=false "
            "and connect the ends explicitly",
        )


def _points_coplanar(points: list[tuple[float, float, float]], eps: float = 1e-6) -> bool:
    p0 = points[0]
    p1 = next((p for p in points[1:] if _dist(p, p0) > eps), None)
    if p1 is None:
        return True
    axis = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    p2 = next((p for p in points[1:] if _norm(_cross(axis, (p[0] - p0[0], p[1] - p0[1], p[2] - p0[2]))) > eps), None)
    if p2 is None:
        return True
    normal = _cross(axis, (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]))
    length = _norm(normal)
    if length <= eps:
        return True
    for p in points:
        distance = abs(_dot(normal, (p[0] - p0[0], p[1] - p0[1], p[2] - p0[2]))) / length
        if distance > eps:
            return False
    return True


def _dist(a, b) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _dot(a, b) -> float:
    return sum(a[i] * b[i] for i in range(3))


def _norm(a) -> float:
    return math.sqrt(_dot(a, a))


VALIDATORS: dict[str, list[Callable[[dict[str, Any]], None]]] = {
    "lathe_profile": [_validate_lathe_profile],
    "sweep_profile": [_validate_sweep_profile],
}


def validate_before_call(tool_name: str, arguments: dict[str, Any]) -> None:
    for validator in VALIDATORS.get(tool_name, ()):
        validator(arguments)


def _normalize_created(created: Any) -> list[Any]:
    if isinstance(created, (int, str)) and not isinstance(created, bool):
        return [{"id": created}]
    if isinstance(created, dict):
        return [created]
    if isinstance(created, list):
        out = []
        for item in created:
            if isinstance(item, dict):
                out.append(item)
            elif isinstance(item, (int, str)) and not isinstance(item, bool):
                out.append({"id": item})
            else:
                out.append(item)
        return out
    return created


def normalize_result(tool_name: str, text: str) -> str:
    """Normalise a successful tool text payload without touching errors."""
    if tool_name != "mirror_entities":
        return text
    import json  # local import keeps module import cheap

    try:
        payload = json.loads(text)
    except (TypeError, ValueError):
        return text
    if not isinstance(payload, dict) or "created" not in payload:
        return text
    payload["created"] = _normalize_created(payload.get("created"))
    return json.dumps(payload, ensure_ascii=False)
