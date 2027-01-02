# mcp_for_sketchup/mcp_for_sketchup/helpers/geometry.rb
module MCPforSketchUp
  module Helpers
    module Geometry
      # Helpers operate in SketchUp internal coordinates (inches). Callers do
      # mm→inch conversion via Helpers::Units before invoking these.

      # Box in SketchUp internal coordinates (inches). Always extrudes UP by +Z
      # regardless of the auto-selected face.normal direction. See
      # docs/sketchup-ruby-cookbook.md (make_box recipe) for context.
      def self.make_box(entities, x, y, z, w, d, h)
        grp = entities.add_group
        face = grp.entities.add_face(
          [x,     y,     z],
          [x + w, y,     z],
          [x + w, y + d, z],
          [x,     y + d, z]
        )
        sign = face.normal.z >= 0 ? 1 : -1
        face.pushpull(sign * h)
        grp
      end

      def self.circle_points(center, radius, segments)
        segments.times.map do |i|
          angle = Math::PI * 2 * i / segments
          [center[0] + radius * Math.cos(angle),
           center[1] + radius * Math.sin(angle),
           center[2]]
        end
      end

      # Bounding box that unions only visible top-level entities of the
      # current model — i.e. honors `entity.hidden?` and the visibility
      # of the entity's layer (`Sketchup::Layer#visible?`). Used by the
      # viewport screenshot tool for `view_preset` framing so the camera
      # frames what the user currently sees (consistent with screenshot
      # not unhiding anything; see design §5.2 / §5.6).
      #
      # Returns `model.bounds` (the global bbox of all entities, hidden
      # or not) when nothing is visible — degrade gracefully rather than
      # produce a degenerate camera.
      def self.visible_bounds(model)
        bb = Geom::BoundingBox.new
        model.entities.each do |e|
          next if e.respond_to?(:hidden?) && e.hidden?
          if e.respond_to?(:layer)
            layer = e.layer
            next if layer && layer.respond_to?(:visible?) && !layer.visible?
          end
          bb.add(e.bounds) if e.respond_to?(:bounds)
        end
        return model.bounds if bb.empty? || bb.diagonal.to_f <= 0.0
        bb
      end

      # T-55: пустой Geom::BoundingBox SketchUp — «инвертированный» сентинел
      # (min = +1e30 дюймов, max = −1e30 по каждой оси). Проверяем все оси:
      # частичная инверсия — тоже «пусто», одноосевая проверка кодировала бы
      # частный вид сентинела. Строгое `>` осознанно: вырожденный, но валидный
      # bbox (min == max — точка/линия/плоскость) НЕ пуст; закреплено
      # end-to-end в test_model_empty_bbox.rb (Task 14).
      def self.empty_bbox?(bb)
        bb.min.x > bb.max.x || bb.min.y > bb.max.y || bb.min.z > bb.max.z
      end

      # Closed-solid metrics shared by measure_volume, get_component_info and
      # shell/sweep/mirror. Inspects direct geometry only; nested containers are
      # assemblies, not single solids. Returns volume in mm³ (null when open).
      def self.shell_metrics(entity)
        ents = MCPforSketchUp::Helpers::Entities.entity_collection(entity)
        all_edges = ents.grep(Sketchup::Edge)
        marker = defined?(MCPforSketchUp::Helpers::Marker) ? MCPforSketchUp::Helpers::Marker : nil
        edges = marker ? all_edges.reject { |e| marker.marker_edge?(e) } : all_edges
        faces = ents.grep(Sketchup::Face)
        closed = !edges.empty? &&
                 edges.all? { |e| e.respond_to?(:faces) && e.faces.length == 2 }
        volume_mm3 = nil
        if closed
          raw = nil
          if entity.respond_to?(:volume)
            begin
              raw = entity.volume
            rescue StandardError
              raw = nil
            end
          end
          if raw.is_a?(Numeric) && raw.finite? && raw.to_f != 0.0
            value = raw.to_f.abs
            volume_mm3 = value * (MCPforSketchUp::Helpers::Units::MM ** 3)
          elsif edges.length != all_edges.length
            value = signed_volume_faces_in3(faces).abs
            volume_mm3 = value * (MCPforSketchUp::Helpers::Units::MM ** 3) if value > 0.0
          end
        end
        { closed: closed, volume_mm3: volume_mm3, faces: faces.length, edges: edges.length }
      end

      # Signed volume of a closed shell from its faces in SketchUp inches.
      # Used when a marker edge makes Group#volume return 0/unavailable. Face
      # vertices are in the group's local coordinates.
      def self.signed_volume_faces_in3(faces)
        corners = faces.map { |face| face.vertices.map { |v| v.position.to_a.first(3).map(&:to_f) } }
        count = corners.sum(&:length)
        return 0.0 if count.zero?
        cx, cy, cz = (0..2).map { |axis| corners.sum { |pts| pts.sum { |p| p[axis] } } / count.to_f }
        total = 0.0
        faces.each_with_index do |face, index|
          pts = corners[index]
          next if pts.length < 3
          nx, ny, nz = face.normal.to_a.first(3).map(&:to_f)
          p0 = pts[0]
          area = face.respond_to?(:area) ? face.area.to_f : 0.0
          total += (nx * (p0[0] - cx) + ny * (p0[1] - cy) + nz * (p0[2] - cz)) * area / 3.0
        end
        total
      rescue StandardError
        0.0
      end
    end
  end
end
