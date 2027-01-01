# mcp_for_sketchup/mcp_for_sketchup/handlers/shell.rb
module MCPforSketchUp
  module Handlers
    # shell_entities: offset the two cap loops of a vertical extrusion inward
    # and subtract the inner solid from the outer one.
    module Shell
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      G = MCPforSketchUp::Helpers::Geometry
      L = MCPforSketchUp::Handlers::Loft
      SE = MCPforSketchUp::Core::StructuredError

      def self.shell_entities(params)
        model = E.active_model!
        O.run(model, "Shell") { shell_entities_impl(params) }
      end

      def self.shell_entities_impl(params)
        id = V.require_id(params, "entity_id")
        thickness = V.optional_number(params, "thickness_mm", nil)
        unless thickness.is_a?(Numeric) && thickness.finite? && thickness > 0
          raise SE.new(-32602, "field thickness_mm must be a finite number > 0")
        end
        model = E.active_model!
        entity = E.find_deep!(id)
        unless entity.is_a?(Sketchup::Group)
          raise SE.new(-32602, "shell_entities MVP supports closed Group solids only")
        end
        F.require_unshared!(entity, "entity #{id}")
        outer = G.shell_metrics(entity)
        unless outer[:closed] && outer[:volume_mm3].to_f > 0.0
          raise SE.new(-32602, "entity #{id} is not a closed solid")
        end
        rings, zmin, zmax = extract_rings(entity, thickness)
        if (zmax - zmin) <= 2.0 * thickness
          raise SE.new(-32602, "thickness_mm #{thickness} is too large for height #{zmax - zmin} mm")
        end
        inner_rings = rings.map { |ring| offset_ring(ring, thickness) }
        inner_zmin = zmin + thickness
        inner_zmax = zmax - thickness
        inner = build_inner_group(model, inner_rings, inner_zmin, inner_zmax)
        inner_metrics = G.shell_metrics(inner)
        inner_volume = inner_metrics[:volume_mm3]
        raise SE.new(-32603, "shell inner solid is not closed") unless inner_metrics[:closed]
        inner.erase! if inner.respond_to?(:erase!) && inner.valid?

        source_layer = entity.layer rescue nil
        shell = entity.parent.entities.add_group
        add_solid_faces(shell.entities, rings, zmin, zmax, false)
        add_solid_faces(shell.entities, inner_rings, inner_zmin, inner_zmax, true)
        shell.name = "Shell_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        shell.layer = source_layer if source_layer && shell.respond_to?(:layer=)
        entity.erase! if entity.respond_to?(:erase!) && entity.valid?
        shell_metrics = G.shell_metrics(shell)
        expected = outer[:volume_mm3].to_f - inner_volume.to_f
        actual = shell_metrics[:volume_mm3].to_f
        unless shell_metrics[:closed] && actual > 0.0
          raise SE.new(-32603, "shell result is not a closed solid")
        end
        unless expected > 0.0 && (actual - expected).abs / expected <= 0.005
          raise SE.new(-32603,
            "shell wall volume mismatch: expected #{expected.round(1)} mm³, got #{actual.round(1)} mm³")
        end
        if shell.respond_to?(:set_attribute)
          shell.set_attribute("MCPforSketchUp_Shell", "volume_mm3", actual)
          shell.set_attribute("MCPforSketchUp_Shell", "wall_volume_mm3", expected)
          shell.set_attribute("MCPforSketchUp_Shell", "thickness_mm", thickness.to_f)
          shell.set_attribute("MCPforSketchUp_Shell", "expected_wall_volume_mm3", expected)
          shell.set_attribute("MCPforSketchUp_Shell", "closed", true)
        end
        {
          "id" => shell.entityID, "type" => "group", "volume_mm3" => actual,
          "wall_volume_mm3" => expected, "thickness_mm" => thickness.to_f,
          "bbox_mm" => F.world_bbox_mm(shell), "closed" => true,
          "warnings" => []
        }
      end

      def self.extract_rings(entity, thickness)
        entities = E.entity_collection(entity)
        faces = entities.grep(Sketchup::Face)
        caps = faces.select { |f| f.normal.z.abs > 0.9 }
        raise SE.new(-32602, "shell MVP supports only vertical extrusions along Z") if caps.length < 2
        cap_data = caps.map do |face|
          outer_loop = face.outer_loop
          pts = outer_loop.vertices.map do |v|
            p = v.position
            [U.inch_to_mm(p.x), U.inch_to_mm(p.y), U.inch_to_mm(p.z)]
          end
          z = pts.sum { |p| p[2] } / pts.length
          [face, pts, z]
        end
        by_z = cap_data.group_by { |_, _, z| z.round(4) }
        sorted = by_z.keys.sort
        raise SE.new(-32602, "shell MVP needs exactly two cap levels") unless sorted.length == 2
        bottom = by_z[sorted.first].max_by { |f, _, _| f.area }
        top = by_z[sorted.last].max_by { |f, _, _| f.area }
        rings = [bottom[1], top[1]].map do |pts|
          ring = pts.map { |p| [p[0], p[1], 0.0] }
          ring = L.clean_ring_points(ring, "shell cap")
          ring = ring[0...-1] while ring.length > 3 && ring.first[0, 2] == ring.last[0, 2]
          ring.reverse! if signed_area_2d(ring) < 0.0
          ring
        end
        if rings[0].length == rings[1].length
          n = rings[0].length
          best = (0...n).min_by do |k|
            (0...n).sum do |i|
              dx = rings[0][i][0] - rings[1][(i + k) % n][0]
              dy = rings[0][i][1] - rings[1][(i + k) % n][1]
              dx * dx + dy * dy
            end
          end
          rings[1] = rings[1].rotate(best) if best && best != 0
        end
        [rings, sorted.first, sorted.last]
      end

      def self.offset_ring(ring, t)
        n = ring.length
        lines = Array.new(n) do |i|
          a = ring[i]
          b = ring[(i + 1) % n]
          dx = b[0] - a[0]
          dy = b[1] - a[1]
          len = Math.hypot(dx, dy)
          raise SE.new(-32602, "shell profile has a zero-length edge") if len < 1e-9
          nx = -dy / len
          ny = dx / len
          x0 = a[0] + nx * t
          y0 = a[1] + ny * t
          vx = dx / len
          vy = dy / len
          [x0, y0, vx, vy]
        end
        out = Array.new(n) do |i|
          l1 = lines[(i - 1) % n]
          l2 = lines[i]
          det = l1[2] * (-l2[3]) - l1[3] * (-l2[2])
          raise SE.new(-32602, "shell profile has collinear edges at vertex #{i}") if det.abs < 1e-9
          dx = l2[0] - l1[0]
          dy = l2[1] - l1[1]
          u = (dx * (-l2[3]) - dy * (-l2[2])) / det
          [l1[0] + l1[2] * u, l1[1] + l1[3] * u, 0.0]
        end
        if signed_area_2d(out) * signed_area_2d(ring) <= 0.0 ||
           self_intersect?(out)
          raise SE.new(-32602, "offset for thickness #{t} mm collapses or self-intersects the profile")
        end
        out
      end

      def self.signed_area_2d(pts)
        0.5 * pts.each_with_index.sum do |a, i|
          b = pts[(i + 1) % pts.length]
          a[0] * b[1] - b[0] * a[1]
        end
      end

      def self.self_intersect?(pts)
        n = pts.length
        n.times do |i|
          a = pts[i]; b = pts[(i + 1) % n]
          (i + 2...n).each do |j|
            next if j == (i + 1) % n || (j + 1) % n == i
            c = pts[j]; d = pts[(j + 1) % n]
            return true if seg_intersect?(a, b, c, d)
          end
        end
        false
      end

      def self.seg_intersect?(a, b, c, d)
        orient = lambda do |p, q, r|
          (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        end
        o1 = orient.call(a, b, c); o2 = orient.call(a, b, d)
        o3 = orient.call(c, d, a); o4 = orient.call(c, d, b)
        (o1 * o2 < 0) && (o3 * o4 < 0)
      end

      def self.to3d(p, z)
        Geom::Point3d.new(U.mm_to_inch(p[0]), U.mm_to_inch(p[1]), U.mm_to_inch(z))
      end

      def self.add_solid_faces(ents, rings, zmin, zmax, reverse_faces)
        bottom, top = rings
        raise SE.new(-32602, "shell cap loops differ in vertex count") unless bottom.length == top.length
        bf = ents.add_face(bottom.map { |p| to3d(p, zmin) })
        tf = ents.add_face(top.map { |p| to3d(p, zmax) })
        raise SE.new(-32603, "shell cap failed") if bf.nil? || tf.nil?
        bf.reverse! if bf.normal.z > 0
        tf.reverse! if tf.normal.z < 0
        faces = [bf, tf]
        n = bottom.length
        n.times do |i|
          j = (i + 1) % n
          quad = ents.add_face(
            to3d(bottom[i], zmin), to3d(bottom[j], zmin),
            to3d(top[j], zmax), to3d(top[i], zmax)
          )
          raise SE.new(-32603, "shell side failed") if quad.nil?
          faces << quad
        end
        faces.each(&:reverse!) if reverse_faces
        faces
      end

      def self.build_inner_group(model, rings, zmin, zmax)
        group = model.active_entities.add_group
        add_solid_faces(group.entities, rings, zmin, zmax, false)
        group
      end
    end
  end
end
