# mcp_for_sketchup/mcp_for_sketchup/handlers/measure.rb
#
# Read-only measuring tools: point-to-point distance (world mm), face area
# (world mm²) and angle (degrees). They never mutate the model, add no undo
# step, and are listed in Dispatch::READ_ONLY_TOOLS (see dispatch.rb).
module MCPforSketchUp
  module Handlers
    module Measure
      V  = MCPforSketchUp::Helpers::Validation
      E  = MCPforSketchUp::Helpers::Entities
      F  = MCPforSketchUp::Helpers::Frames
      U  = MCPforSketchUp::Helpers::Units
      SE = MCPforSketchUp::Core::StructuredError

      # Straight-line distance between two world points given in mm.
      def self.measure_distance(params)
        point_a = V.require_coords3(params, "point_a")
        point_b = V.require_coords3(params, "point_b")
        E.active_model!
        dx = point_b[0].to_f - point_a[0].to_f
        dy = point_b[1].to_f - point_a[1].to_f
        dz = point_b[2].to_f - point_a[2].to_f
        {
          "distance_mm" => Math.sqrt(dx * dx + dy * dy + dz * dz),
          "delta_mm" => [dx, dy, dz]
        }
      end

      # Area of a face in world mm² (vertex positions of every loop mapped
      # through the parents' matrices; inner loops are holes and subtract).
      def self.face_area(params)
        id = V.require_id(params)
        E.active_model!
        face = E.find_deep!(id)
        unless face.is_a?(Sketchup::Face)
          raise SE.new(-32602,
            "face_area needs a face; entity #{id} is a #{face.typename}")
        end
        matrix = F.placement(face).matrix
        area_in2 = 0.0
        face.loops.each do |loop_obj|
          ring = loop_obj.vertices.map do |v|
            p = v.position
            F.apply(matrix, [p.x.to_f, p.y.to_f, p.z.to_f])
          end
          a = polygon_area_in2(ring)
          area_in2 += loop_obj.outer? ? a : -a
        end
        area_mm2 = area_in2.abs * U::MM * U::MM
        {
          "id" => face.entityID,
          "type" => "face",
          "area_mm2" => area_mm2,
          "area_m2" => area_mm2 / 1_000_000.0
        }
      end

      # Angle in degrees. Two modes:
      #   * vertex/point_a/point_b (world mm points): angle at vertex (0..180);
      #   * id_a/id_b (both edges or both faces): angle between two edge
      #     direction lines (0..90) or between two face normals (0..180).
      def self.measure_angle(params)
        point_keys = %w[vertex point_a point_b]
        has_points = point_keys.any? { |k| params.key?(k) }
        has_ids = params.key?("id_a") || params.key?("id_b")
        if has_points && has_ids
          raise SE.new(-32602,
            "measure_angle takes either vertex/point_a/point_b or id_a/id_b, not both")
        end
        if has_ids
          measure_angle_between_entities(params)
        else
          measure_angle_at_vertex(params)
        end
      end

      def self.measure_angle_at_vertex(params)
        vertex  = V.require_coords3(params, "vertex")
        point_a = V.require_coords3(params, "point_a")
        point_b = V.require_coords3(params, "point_b")
        E.active_model!
        va = [point_a[0].to_f - vertex[0].to_f,
              point_a[1].to_f - vertex[1].to_f,
              point_a[2].to_f - vertex[2].to_f]
        vb = [point_b[0].to_f - vertex[0].to_f,
              point_b[1].to_f - vertex[1].to_f,
              point_b[2].to_f - vertex[2].to_f]
        {
          "angle_deg" => angle_between(va, vb),
          "mode" => "points"
        }
      end

      def self.measure_angle_between_entities(params)
        id_a = V.require_id(params, "id_a")
        id_b = V.require_id(params, "id_b")
        E.active_model!
        a = E.find_deep!(id_a)
        b = E.find_deep!(id_b)
        if a.is_a?(Sketchup::Edge) && b.is_a?(Sketchup::Edge)
          va = world_edge_dir(a)
          vb = world_edge_dir(b)
          # An edge is an undirected line: report the 0..90 angle between lines.
          {
            "angle_deg" => angle_between(va, vb, acute: true),
            "mode" => "edges"
          }
        elsif a.is_a?(Sketchup::Face) && b.is_a?(Sketchup::Face)
          na = world_face_normal(a)
          nb = world_face_normal(b)
          {
            "angle_deg" => angle_between(na, nb),
            "mode" => "faces"
          }
        else
          raise SE.new(-32602,
            "measure_angle needs two edges or two faces; got #{a.typename} (id #{id_a}) " \
            "and #{b.typename} (id #{id_b})")
        end
      end

      # Newell's method: area of a planar polygon in in² from world points.
      def self.polygon_area_in2(points)
        n = points.length
        return 0.0 if n < 3
        nx = ny = nz = 0.0
        n.times do |i|
          a = points[i]
          b = points[(i + 1) % n]
          nx += (a[1] - b[1]) * (a[2] + b[2])
          ny += (a[2] - b[2]) * (a[0] + b[0])
          nz += (a[0] - b[0]) * (a[1] + b[1])
        end
        0.5 * Math.sqrt(nx * nx + ny * ny + nz * nz)
      end

      # Unsigned angle between two vectors in degrees; acute: true folds
      # 180-θ into 0..90 (for undirected lines).
      def self.angle_between(a, b, acute: false)
        la = Math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        lb = Math.sqrt(b[0] * b[0] + b[1] * b[1] + b[2] * b[2])
        if la < 1e-12 || lb < 1e-12
          raise SE.new(-32602, "measure_angle needs non-zero directions")
        end
        c = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (la * lb)
        c = c.abs if acute
        c = [[c, -1.0].max, 1.0].min
        Math.acos(c) * 180.0 / Math::PI
      end

      # Edge direction in world coordinates (inches, vector start→end).
      def self.world_edge_dir(edge)
        matrix = F.placement(edge).matrix
        s = edge.start.position
        e = edge.end.position
        ps = F.apply(matrix, [s.x.to_f, s.y.to_f, s.z.to_f])
        pe = F.apply(matrix, [e.x.to_f, e.y.to_f, e.z.to_f])
        [pe[0] - ps[0], pe[1] - ps[1], pe[2] - ps[2]]
      end

      # Unit normal of a face in world coordinates (inverse-transpose of the
      # placement matrix's linear part applied to the local normal).
      def self.world_face_normal(face)
        inv = F.inverse(F.placement(face).matrix)
        n = face.normal
        x = inv[0] * n.x + inv[1] * n.y + inv[2] * n.z
        y = inv[4] * n.x + inv[5] * n.y + inv[6] * n.z
        z = inv[8] * n.x + inv[9] * n.y + inv[10] * n.z
        len = Math.sqrt(x * x + y * y + z * z)
        raise SE.new(-32602, "face #{face.entityID} has a zero-length normal") if len < 1e-12
        [x / len, y / len, z / len]
      end
    end
  end
end
