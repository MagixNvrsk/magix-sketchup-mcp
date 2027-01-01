# examples/ruby/primitives.rb
#
# Starter primitives for eval_ruby / benchmark scripts.
# Copy/paste or load from an MCP eval_ruby call. All coordinates and sizes are
# in millimetres (the MCP convention); SketchUp geometry is built in inches.
# The caller owns the undo operation (start_operation/commit_operation).
#
# Example:
#   load "C:/path/to/examples/ruby/primitives.rb"
#   m = Sketchup.active_model
#   tag = MCPPrimitives.ensure_tag(m, "Walls")
#   mat = MCPPrimitives.ensure_material(m, "Plaster", [230, 225, 215])
#   g = MCPPrimitives.box(m.active_entities, 0, 0, 0, 4000, 200, 2700,
#                         material: mat, tag: tag, name: "Wall_01")
module MCPPrimitives
  MM_PER_INCH = 25.4

  module_function

  def mm(value)
    value.to_f / MM_PER_INCH
  end

  def point_mm(x, y, z)
    Geom::Point3d.new(mm(x), mm(y), mm(z))
  end

  def ensure_tag(model, name, color = nil)
    tag = model.layers[name] || model.layers.add(name)
    if color && tag.respond_to?(:color=)
      tag.color = Sketchup::Color.new(*color)
    end
    tag
  end

  def ensure_material(model, name, rgb = [200, 200, 200])
    material = model.materials[name] || model.materials.add(name)
    material.color = Sketchup::Color.new(*rgb)
    material
  end

  # Axis-aligned box: x, y, z is the minimum corner; w/d/h in mm along X/Y/Z.
  def box(entities, x, y, z, w, d, h, material: nil, tag: nil, name: nil)
    group = entities.add_group
    group.name = name if name
    pts = [[x, y, z], [x + w, y, z], [x + w, y + d, z], [x, y + d, z]]
    face = group.entities.add_face(pts.map { |p| point_mm(*p) })
    raise "box: could not create base face" if face.nil?
    face.reverse! if face.normal.z < 0
    face.pushpull(mm(h))
    group.material = material if material
    group.layer = tag if tag
    group
  end

  # Alias used by some benchmark scripts.
  def slab(entities, x, y, z, w, d, h, **opts)
    box(entities, x, y, z, w, d, h, **opts)
  end

  # Vertical extrusion of a closed XY footprint (points [[x, y], ...] in mm).
  def prism(entities, footprint, z, h, material: nil, tag: nil, name: nil)
    raise "prism: footprint needs at least 3 points" if footprint.length < 3
    group = entities.add_group
    group.name = name if name
    pts = footprint.map { |px, py| point_mm(px, py, z) }
    face = group.entities.add_face(pts)
    raise "prism: could not create base face" if face.nil?
    face.reverse! if face.normal.z < 0
    face.pushpull(mm(h))
    group.material = material if material
    group.layer = tag if tag
    group
  end

  # Vertical cylinder (Z axis) centred at (cx, cy, z), radius and height in mm.
  def cyl_z(entities, cx, cy, z, radius, h, segments = 24, material: nil, tag: nil, name: nil)
    group = entities.add_group
    group.name = name if name
    circle_edges = group.entities.add_circle(
      point_mm(cx, cy, z), Geom::Vector3d.new(0, 0, 1), mm(radius), segments
    )
    face = group.entities.add_face(circle_edges)
    raise "cyl_z: could not create base face" if face.nil?
    face.reverse! if face.normal.z < 0
    face.pushpull(mm(h))
    group.material = material if material
    group.layer = tag if tag
    group
  end
end
