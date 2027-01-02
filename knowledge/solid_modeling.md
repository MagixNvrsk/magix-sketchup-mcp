<!-- kb-meta
{
  "id": "solid_modeling",
  "title": "Solid modeling policy, CSG and non-overlapping construction",
  "triggers": ["solid", "boolean", "csg", "monolith", "overlap", "intersection", "mortar", "joint", "arch", "voussoir", "loft", "profiles", "superellipse", "twist", "transition", "сплошной", "монолит", "пересечение", "булева", "шов", "раствор", "арка", "клин", "лофт", "закрутка", "суперэллипс", "переход"],
  "applies_to": ["demo", "normative"],
  "checked": true,
  "rules": {
    "overlap_tolerance_mm": 0.01,
    "overlap_volume_mm3_max": 0.0,
    "default_arch_joint_mm": 8.0,
    "loft_volume_mm3_min": 0.0,
    "shell_volume_tolerance_ratio": 0.01,
    "lathe_volume_mm3_min": 0.0
  },
  "sources": [
    {"ref": "internal: solid modeling policy for this repository (monolithic components, CSG, disjoint joints); helpers in scripts/solid_model.py", "checked": true}
  ]
}
-->
# Solid modeling policy, CSG and non-overlapping construction

## Load this topic when

Complex assemblies are built from multiple solids: foundations, walls, masonry, arches, roof covering, trim or any boolean/CSG work. Load `roof.md`/`walls.md` too when the task is a specific roof or wall construction.

## Core rules (checked)

- **Monolithic by default.** Unless the user explicitly asks for individual bricks/blocks, build a functional element (foundation, wall, roof face, window block, trim, arch ring) as **one closed manifold solid/component**. Component boundaries follow functional roles, not arbitrary primitives.
- **No overlapping volumes.** Two solid components must not occupy the same volume. Overlap tolerance is `0.01 mm`; allowed overlap volume is `0 mm³`. Where parts must become one mass, use `boolean_operation(operation="union")`; for holes/notches use `difference`; for trimming use `intersection`.
- **Joints are gaps or disjoint fillers.** Mortar joints must fill only the space between bricks/blocks. Never place a solid mortar core through the brick volume. For rectilinear masonry either generate joint strips exactly between bricks or compute `wall_envelope − bricks`; verify brick ∩ mortar = ∅.
- **Closed solids for CSG.** Boolean operands must be watertight manifold solids with positive volume. Temporary cutters stay on a temporary layer/group, are used only for the operation and are deleted afterwards; never leave overlapping helper volumes in the model.
- **Lofted transitions (`loft_profiles`).** With both caps enabled, a loft must be one closed positive-volume solid (`closed: true`, `volume_mm3 > 0`; `loft_volume_mm3_min` is 0 mm³). The result follows the same non-overlap rule as any solid: overlap volume with other solids is limited by `overlap_volume_mm3_max` (0 mm³, tolerance `overlap_tolerance_mm`). The requested twist is part of the contract — report `twist_deg_applied` and `twist_axis`; `self_intersection_risk` (|twist_deg| > 90 with segments < 48) is a warning only and self-intersection is not detected automatically: inspect the twisted geometry or split it into multi-stage lofts. `geometry_check --profile loft` checks closed positive volume only.
- **Roof covering from surfaces, not fudged strips.** Generate hip-roof faces from exact planar polygons (`roof_plan_faces` in `scripts/solid_model.py`), clip courses/battens to those polygons, and derive ridge/hip caps from the roof surface with a defined cap lap. Do not use scale fudge factors such as `1.03`/`0.98` to hide gaps or overlaps; do not leave gaps at hips, ridges or eaves.
- **Brick arches use wedge voussoirs.** Build each arch stone as an annular-sector prism between intrados and extrados radii, separated by radial joints. Default radial joint width is `8 mm` measured on the mid-radius (`default_arch_joint_mm`), with an odd number of voussoirs and a central keystone. Rotated rectangular boxes are not acceptable voussoirs.
- **Monolithic foundation.** A perimeter plinth and footings merge into one closed solid (ring extrusion union footings); no overlapping corner boxes.
- **One component per role.** Name components by functional role (`Pavilion_Plinth__monolith`, `Roof_Finish__face`, `BBQ_Arch__voussoir__NN`, etc.) and assign layer/material; do not split a wall into 1000 unrelated groups unless individual units are explicitly requested.
- **Lathe (`lathe_profile`).** A full 360-degree lathe in `auto`/`fan` mode (`close_to_axis != "open"`) must be one closed positive-volume solid (`closed: true`, `volume_mm3 > 0`; `lathe_volume_mm3_min` = 0 mm³) and obey the same zero-overlap policy as any solid; a vase, column or baluster is one `Lathe_*` group, not a set of rings. `close_to_axis: "open"` and `arc_deg < 360` are opt-in exceptions (`closed: false`, `volume_mm3: null`, warnings); partial arcs have no meridional caps. `self_intersection_risk` is a warning-only heuristic (profile crossing or |twist| > 90 with < 48 angular segments), and `geometry_check --profile lathe` checks closedness/volume/expected mode.
- **Shell v2 (`shell_entities`).** `caps` selects each end independently: `closed` keeps the end closed (default, enclosed cavity or solid wall); `ring` leaves an annular wall-section face (vase/cup/tube end, still a closed solid; `ring_ends` counts 0..2 and genus is 0 for a cup or 1 for a two-ring through tube); `open` omits the end face and is an opt-in non-manifold exception: `closed=false`, `genus=null`, warnings contains `"open shell is not a solid"` and closed-solid checks/policy do not apply to it. `ends` is a shorthand preset over both caps (`caps` = closed/closed, `rings` = ring/ring through tube with genus 1, `open` = open/open; conflicting `caps` + `ends` is -32602); mixed caps belong to the `caps` contract. Boolean union of a `rings` shell with a body overlapping an end closes the passage with that body (SketchUp solid semantics, not a defect); the passage stays open only if the attached body has a matching opening or before the union. `wall_mm`/`thickness_mm` are aliases and `bottom_mm` defaults to wall thickness. Section walls use inward offset in each horizontal section, so thickness is measured in the section plane (on sloped walls normal thickness is smaller); cavity is a subtraction with zero overlap from the trimmed outer body (`wall_volume_mm3` within `shell_volume_tolerance_ratio` = 1% of `expected_wall_volume_mm3`). The validator profile `shell` checks closed/ring shells and reports open shells as expected warnings rather than FAIL. Ring/vase cuts are intentional wall closures, not defects; an open shell is never used as a monolithic CSG operand.

## Helpers

`scripts/solid_model.py` provides pure-Python geometry primitives for these rules:

- `roof_plan_faces` / `roof_face_polygons_3d` — exact hip-roof plan and 3D face polygons;
- `clip_polygon_to_convex` / `roof_clipped_course` — 2D polygon clipping for roof courses and battens;
- `arch_voussoirs` — true segmental-arch wedge polygons with radial joints and keystone;
- `running_bond_layout` — bricks and disjoint mortar joint rectangles for a straight wall;
- `monolith_ring_spec` — outer/hole boxes for a monolithic perimeter foundation ring.

## Verification expectations

- Pairwise solid overlap volume = 0; mortar/brick overlap = 0.
- Roof faces partition the plan area without gaps; caps overlap covering by design and contact it without floating.
- Arch voussoirs: odd count, central keystone, constant angular joint gap, inner/outer arcs correct, no overlapping stones.
- Foundation ring is one closed solid; footings unioned, not overlapped.
- Loft result: `closed == true` and `volume_mm3 > 0`; self-intersection is not checked automatically (see `self_intersection_risk`).
