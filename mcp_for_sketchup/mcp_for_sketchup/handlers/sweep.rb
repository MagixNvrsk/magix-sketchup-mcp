# mcp_for_sketchup/mcp_for_sketchup/handlers/sweep.rb
module MCPforSketchUp
  module Handlers
    module Sweep
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      G = MCPforSketchUp::Helpers::Geometry
      SE = MCPforSketchUp::Core::StructuredError

      def self.sub(a, b); [a[0]-b[0], a[1]-b[1], a[2]-b[2]]; end
      def self.add(a, b); [a[0]+b[0], a[1]+b[1], a[2]+b[2]]; end
      def self.mul(a, k); [a[0]*k, a[1]*k, a[2]*k]; end
      def self.dot(a, b); a[0]*b[0]+a[1]*b[1]+a[2]*b[2]; end
      def self.cross(a, b); [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; end
      def self.len(a); Math.sqrt(dot(a, a)); end
      def self.norm(a)
        l = len(a)
        raise SE.new(-32602, "degenerate path or profile") if l < 1e-9
        mul(a, 1.0 / l)
      end

      def self.sweep_profile(params)
        model = E.active_model!
        O.run(model, "Sweep Profile") { sweep_profile_impl(params) }
      end

      def self.sweep_profile_impl(params)
        closed_path = V.optional_bool(params, "closed_path", false)
        corner = V.optional_enum(params, "corner", %w[miter smooth], "miter")
        radius = V.optional_number(params, "corner_radius_mm", nil)
        if corner == "smooth" && !(radius.is_a?(Numeric) && radius.finite? && radius > 0)
          raise SE.new(-32602, "corner=\"smooth\" requires corner_radius_mm > 0")
        end
        psegs = nil
        unless params["profile_segments"].nil?
          psegs = V.optional_int_range(params, "profile_segments", min: 3, max: 256, default: 24)
        end
        segs = V.optional_int_range(params, "segments", min: 4, max: 256, default: 32)
        path = extract_path_value(params["path"])
        profile = extract_profile(params, psegs)
        raise SE.new(-32602, "profile must have at least 3 non-collinear points") if profile.length < 3
        if params["profile_segments"] && profile.length != psegs && params.dig("profile", "type") != "circle"
          profile = resample(profile, psegs)
        end
        pts = path[:points]
        pts = pts[0...-1] if closed_path && pts.length > 2 && dist(pts.first, pts.last) < 1e-6
        if closed_path
          raise SE.new(-32602, "closed_path needs at least 3 points") if pts.length < 3
          tangents = pts.each_with_index.map do |_, i|
            norm(sub(pts[(i + 1) % pts.length], pts[(i - 1 + pts.length) % pts.length]))
          end
        else
          raise SE.new(-32602, "path must have at least 2 points") if pts.length < 2
          tangents = pts.each_with_index.map do |_, i|
            if i.zero?
              norm(sub(pts[1], pts[0]))
            elsif i == pts.length - 1
              norm(sub(pts[-1], pts[-2]))
            else
              n1 = norm(sub(pts[i], pts[i - 1]))
              n2 = norm(sub(pts[i + 1], pts[i]))
              norm(add(n1, n2))
            end
          end
        end
        t0 = tangents.first
        ref = t0[0].abs < 0.9 ? [1.0, 0.0, 0.0] : [0.0, 1.0, 0.0]
        nrm = norm(sub(ref, mul(t0, dot(ref, t0))))
        frames = [[nrm, cross(t0, nrm)]]
        tangents.each_cons(2) do |a, b|
          prev_n, prev_b = frames.last
          axis = cross(a, b)
          sin = len(axis)
          denom = 1.0 + dot(a, b)
          if sin < 1e-9
            frames << [prev_n, cross(b, prev_n)]
          elsif denom < 1e-9
            frames << [prev_n, cross(b, prev_n)]
          else
            ax = norm(axis)
            # Rodrigues rotation of the normal from tangent a to tangent b.
            k = ax
            c = dot(a, b)
            s = sin
            rot = add(add(mul(prev_n, c), mul(cross(k, prev_n), s)), mul(k, dot(k, prev_n) * (1.0 - c)))
            frames << [norm(rot), cross(b, norm(rot))]
          end
        end
        sections = pts.each_with_index.map do |p, i|
          n, bn = frames[i]
          profile.map do |q|
            ((q[2] || 0.0) == 0.0 ? add(p, add(mul(n, q[0]), mul(bn, q[1]))) :
              add(p, add(mul(n, q[0]), add(mul(bn, q[1]), mul(tangents[i], q[2]))))).map { |v| v.to_f }
          end
        end
        # Corner-radius heuristic warning: local half-width vs turn radius.
        warnings = []
        if radius
          half = profile.map { |q| Math.hypot(q[0], q[1]) }.max
          if radius < 1.5 * half
            warnings << "corner_radius_mm #{radius} is less than 1.5 x profile half-width (#{(1.5*half).round(1)} mm)"
          end
        end
        if sin_at_sharp?(pts, closed_path)
          warnings << "sharp corner detected; miter stretches material by 1/cos(delta/2)"
        end
        result = nil
        model = E.active_model!
        O.run(model, "Sweep Profile") do
          group = model.active_entities.add_group
          group.name = V.optional_string(params, "name") || "Sweep_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
          ents = group.entities
          n = profile.length
          sections.each_with_index do |ring, si|
            if si.zero? && !closed_path
              f = ents.add_face(ring.map { |p| to_pt(p) })
              raise SE.new(-32603, "sweep start cap failed") if f.nil?
              f.reverse! if f.normal.dot(Geom::Vector3d.new(*tangents.first)) > 0
            end
            nxt = (si + 1) % sections.length
            next_ring = sections[nxt]
            next if nxt.zero? && !closed_path
            n.times do |j|
              k = (j + 1) % n
              ents.add_face(to_pt(ring[j]), to_pt(ring[k]), to_pt(next_ring[k]), to_pt(next_ring[j]))
            end
            if nxt.zero? && !closed_path
              # end cap is created below
            end
          end
          unless closed_path
            f = ents.add_face(sections.last.map { |p| to_pt(p) })
            raise SE.new(-32603, "sweep end cap failed") if f.nil?
            f.reverse! if f.normal.dot(Geom::Vector3d.new(*tangents.last)) < 0
          end
          covered = 0
          sections.each_cons(2) { |a, b| covered += dist_avg(a, b) }
          covered += dist_avg(sections.last, sections.first) if closed_path
          metrics = G.shell_metrics(group)
          path_len = 0.0
          (closed_path ? pts.length : pts.length - 1).times do |i|
            path_len += dist(pts[i], pts[(i + 1) % pts.length])
          end
          if group.respond_to?(:set_attribute)
            group.set_attribute("MCPforSketchUp_Sweep", "path_length_mm", path_len)
            group.set_attribute("MCPforSketchUp_Sweep", "sections", sections.length)
            group.set_attribute("MCPforSketchUp_Sweep", "self_intersection_risk", !warnings.empty?)
          end
          result = {
            "id" => group.entityID, "type" => "group",
            "volume_mm3" => metrics[:volume_mm3], "bbox_mm" => F.world_bbox_mm(group),
            "faces" => group.entities.grep(Sketchup::Face).length,
            "edges" => group.entities.grep(Sketchup::Edge).length,
            "path_length_mm" => path_len.round(3), "sections" => sections.length,
            "closed" => metrics[:closed] ? true : false,
            "self_intersection_risk" => !warnings.empty?,
            "warnings" => warnings
          }
        end
        result
      end

      def self.to_pt(p)
        Geom::Point3d.new(U.mm_to_inch(p[0]), U.mm_to_inch(p[1]), U.mm_to_inch(p[2]))
      end

      def self.dist(a, b); len(sub(a, b)); end

      def self.dist_avg(a, b)
        a.each_with_index.sum { |p, i| dist(p, b[i]) } / [a.length, 1].max
      end

      def self.sin_at_sharp?(pts, closed)
        n = pts.length
        (closed ? n : n - 2).times do |i|
          a = pts[i]; b = pts[(i + 1) % n]; c = pts[(i + 2) % n]
          v1 = norm(sub(b, a)); v2 = norm(sub(c, b))
          return true if dot(v1, v2) < 0.5
        end
        false
      end

      def self.extract_path_value(raw)
        unless raw.is_a?(Hash)
          raise SE.new(-32602, "field path must be an object with points or entity_id")
        end
        has_points = raw.key?("points")
        has_entity = raw.key?("entity_id")
        unless has_points ^ has_entity
          raise SE.new(-32602, "field path must contain exactly one of points or entity_id")
        end
        if has_points
          pts = raw["points"]
          unless pts.is_a?(Array) && pts.length >= 2
            raise SE.new(-32602, "path.points must contain at least 2 points")
          end
          out = []
          pts.each do |q|
            unless q.is_a?(Array) && q.length == 3 && q.all? { |v| v.is_a?(Numeric) && v.finite? }
              raise SE.new(-32602, "each path point must be [x,y,z] with finite numbers in mm")
            end
            p = q.map(&:to_f)
            if !out.empty? && dist(out.last, p) < 1e-9
              raise SE.new(-32602, "path.points contains consecutive duplicate points")
            end
            out << p
          end
          { points: out }
        else
          eid = V.require_id({ "id" => raw["entity_id"] }, "id")
          ent = E.find_deep!(eid)
          ids =
            if ent.is_a?(Sketchup::Edge)
              [ent.entityID]
            elsif ent.is_a?(Sketchup::Group) || ent.is_a?(Sketchup::ComponentInstance)
              E.entity_collection(ent).grep(Sketchup::Edge).map(&:entityID)
            elsif defined?(Sketchup::Curve) && ent.is_a?(Sketchup::Curve)
              ent.edges.map(&:entityID)
            else
              raise SE.new(-32602, "path.entity_id must reference an edge, curve or group of edges")
            end
          raise SE.new(-32602, "path.entity_id references no edges") if ids.empty?
          extract_path(ids)
        end
      end

      def self.extract_path(ids)
        ids = [ids] unless ids.is_a?(Array)
        edges = ids.map { |id| E.find_deep!(V.require_id({ "id" => id }, "id")) }
        pts = []
        edges.each do |edge|
          next unless edge.is_a?(Sketchup::Edge)
          a, b = edge.vertices.map { |v| p3(v.position) }
          if pts.empty?
            pts << a << b
          elsif dist(pts.last, a) < 1e-4
            pts << b
          elsif dist(pts.last, b) < 1e-4
            pts << a
          elsif dist(pts.first, b) < 1e-4
            pts.unshift(a)
          elsif dist(pts.first, a) < 1e-4
            pts.unshift(b)
          else
            raise SE.new(-32602, "path edges must form one continuous chain")
          end
        end
        { points: pts }
      end

      def self.p3(pt)
        [U.inch_to_mm(pt.x), U.inch_to_mm(pt.y), U.inch_to_mm(pt.z)]
      end

      def self.extract_profile(params, psegments)
        raw = params["profile"]
        unless raw.is_a?(Hash)
          raise SE.new(-32602, "field profile must be an object")
        end
        if raw.key?("type")
          case raw["type"].to_s
          when "circle"
            r = raw["radius_mm"]
            unless r.is_a?(Numeric) && r.finite? && r > 0
              raise SE.new(-32602, "profile.radius_mm must be a finite number > 0")
            end
            n = psegments || 24
            return Array.new(n) do |i|
              a = 2.0 * Math::PI * i / n
              [r.to_f * Math.cos(a), r.to_f * Math.sin(a), 0.0]
            end
          when "rect"
            w = raw["width_mm"]
            h = raw["height_mm"]
            unless w.is_a?(Numeric) && w.finite? && w > 0 && h.is_a?(Numeric) && h.finite? && h > 0
              raise SE.new(-32602, "profile.width_mm and profile.height_mm must be finite numbers > 0")
            end
            ang = raw.key?("angle_deg") ? raw["angle_deg"] : 0.0
            unless ang.is_a?(Numeric) && ang.finite?
              raise SE.new(-32602, "profile.angle_deg must be a finite number")
            end
            rad = ang.to_f * Math::PI / 180.0
            base = [[-w / 2.0, -h / 2.0], [w / 2.0, -h / 2.0],
                    [w / 2.0, h / 2.0], [-w / 2.0, h / 2.0]]
            return base.map do |x, y|
              [x * Math.cos(rad) - y * Math.sin(rad), x * Math.sin(rad) + y * Math.cos(rad), 0.0]
            end
          else
            raise SE.new(-32602, "profile.type must be circle or rect")
          end
        end
        raw_pts = raw["points"]
        unless raw_pts.is_a?(Array) && raw_pts.length >= 3
          raise SE.new(-32602, "profile.points must contain at least 3 points")
        end
        pts = raw_pts.map do |q|
          unless q.is_a?(Array) && q.length == 2 && q.all? { |v| v.is_a?(Numeric) && v.finite? }
            raise SE.new(-32602, "each profile point must be [u,v] with finite numbers in mm")
          end
          [q[0].to_f, q[1].to_f, 0.0]
        end
        pts.pop if pts.length > 3 && dist(pts.first, pts.last) < 1e-9
        area = 0.0
        pts.each_with_index do |a, i|
          b = pts[(i + 1) % pts.length]
          area += a[0] * b[1] - b[0] * a[1]
        end
        raise SE.new(-32602, "profile polygon is degenerate") if area.abs < 1e-9
        pts.reverse! if area < 0.0
        pts
      end

      def self.resample(pts, count)
        n = pts.length
        return pts if n == count
        out = []
        count.times do |i|
          t = i.to_f * n / count
          i0 = t.floor % n
          out << pts[i0]
        end
        out
      end
    end
  end
end
