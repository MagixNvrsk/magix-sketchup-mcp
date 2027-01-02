# mcp_for_sketchup/mcp_for_sketchup/handlers/lathe.rb
require_relative "../helpers/marker" unless defined?(MCPforSketchUp::Helpers::Marker)
module MCPforSketchUp
  module Handlers
    # lathe_profile: revolve a planar profile (r,s) around an axis with
    # optional twist, full/partial arc and open/fan/auto end caps.
    module Lathe
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      G = MCPforSketchUp::Helpers::Geometry
      L = MCPforSketchUp::Handlers::Loft
      M = MCPforSketchUp::Helpers::Marker
      SE = MCPforSketchUp::Core::StructuredError

      ATTR_DICT = "MCPforSketchUp_Lathe".freeze
      CLOSE_MODES = %w[auto fan open].freeze
      TWIST_DISTRIBUTIONS = %w[linear ease].freeze
      TOL = 1.0e-6

      def self.lathe_profile(params)
        model = E.active_model!
        O.run(model, "Lathe Profile") do
          plan = plan_lathe(params)
          build_group(model, plan)
        end
      end

      # ===== parsing and plan (pure) ========================================

      def self.plan_lathe(params)
        warnings = []
        profile_info = parse_profile(params)
        arc = clamp_number(params, "arc_deg", 360.0, 10.0, 360.0, warnings)
        segments_req = clamp_int(params, "segments", 32, 6, 128, warnings)
        prof_segments = clamp_int(params, "prof_segments", 24, 4, 128, warnings)
        twist_deg = clamp_number(params, "twist_deg", 0.0, -300.0, 300.0, warnings)
        twist_dist = V.optional_enum(params, "twist_distribution", TWIST_DISTRIBUTIONS, "linear")
        close_mode = V.optional_enum(params, "close_to_axis", CLOSE_MODES, "auto")
        points = profile_info[:points]
        closed_profile = profile_info[:closed]
        if closed_profile
          if close_mode == "fan"
            raise SE.new(-32602, "close_to_axis=fan is invalid for an already closed profile")
          end
          if twist_deg.abs > 1.0e-9
            raise SE.new(-32602, "twist_deg must be 0 for a closed profile (a torus seam would tear)")
          end
        end
        total_length = profile_length(points, closed_profile)
        if total_length <= TOL
          raise SE.new(-32602, "profile has zero length")
        end
        if points.all? { |p| p[0] <= TOL }
          raise SE.new(-32602, "all profile points lie on the lathe axis")
        end
        segment_count = closed_profile ? points.length : points.length - 1
        if segment_count > prof_segments
          raise SE.new(-32602,
            "profile has #{segment_count} segments, more than prof_segments=#{prof_segments}; " \
            "raise prof_segments or simplify the profile")
        end
        resampled = resample_profile(points, prof_segments, closed_profile)
        n_steps = if (arc - 360.0).abs <= 1.0e-9
                    segments_req
                  else
                    steps = (segments_req * arc / 360.0).round
                    steps = 1 if steps < 1
                    proportional = segments_req * arc / 360.0
                    if (steps - proportional).abs > 1.0e-9
                      warnings << "partial arc rounded angular steps from #{proportional.round(3)} to #{steps}"
                    end
                    steps
                  end
        full_arc = (arc - 360.0).abs <= 1.0e-9
        open_mode = close_mode == "open"
        if open_mode
          closed = false
          volume = nil
          risk = nil
          warnings << "open shell excluded from solid policy"
        else
          closed = full_arc && full_closed_topology?(closed_profile, points)
          volume = nil
          risk = profile_self_intersection?(points, closed_profile) ||
                 (twist_deg.abs > 90.0 && n_steps < 48)
          warnings << "profile self-intersection or twist risk" if risk
        end
        if !full_arc && !open_mode
          warnings << "partial arc #{arc} is open along meridional cuts; closed=false"
          closed = false
        end
        # Effective profile stations after resampling, and twist fractions.
        stations = build_stations(resampled, closed_profile, prof_segments)
        profile_twist = stations.map do |st|
          t = st[:t]
          value = twist_dist == "ease" ? t * t * (3.0 - 2.0 * t) : t
          twist_deg * value * Math::PI / 180.0
        end
        cap_flags = []
        unless closed_profile || open_mode
          cap_flags << true if resampled.first[0] > TOL
          cap_flags << true if resampled.last[0] > TOL
        end
        caps = cap_flags.count(true)
        logical_faces = prof_segments * n_steps + caps
        {
          axis_point: profile_info[:axis_point], axis_dir: profile_info[:axis_dir],
          basis_u: profile_info[:basis_u], basis_v: profile_info[:basis_v],
          points: points, closed_profile: closed_profile, resampled: resampled,
          stations: stations, profile_twist: profile_twist, arc_deg: arc,
          full_arc: full_arc, angular_steps: n_steps, segments: n_steps,
          segments_requested: segments_req, prof_segments: prof_segments,
          close_to_axis: close_mode, twist_deg: twist_deg,
          twist_distribution: twist_dist, caps: caps,
          logical_faces: logical_faces, closed: closed, volume_mm3: volume,
          self_intersection_risk: risk, warnings: warnings,
          name: optional_name(params), marker: M.enabled?(params)
        }
      end

      def self.optional_name(params)
        return nil unless params.key?("name") && !params["name"].nil?
        V.require_string(params, "name")
      end

      def self.clamp_number(params, key, default, min, max, warnings)
        return default unless params.key?(key) && !params[key].nil?
        raw = params[key]
        unless raw.is_a?(Numeric) && raw.finite?
          raise SE.new(-32602, "field #{key} must be a finite number")
        end
        value = raw.to_f
        if value < min
          warnings << "#{key} clamped from #{value} to #{min}"
          min
        elsif value > max
          warnings << "#{key} clamped from #{value} to #{max}"
          max
        else
          value
        end
      end

      def self.clamp_int(params, key, default, min, max, warnings)
        return default unless params.key?(key) && !params[key].nil?
        raw = params[key]
        unless raw.is_a?(Integer)
          raise SE.new(-32602, "field #{key} must be an integer")
        end
        if raw < min
          warnings << "#{key} clamped from #{raw} to #{min}"
          min
        elsif raw > max
          warnings << "#{key} clamped from #{raw} to #{max}"
          max
        else
          raw
        end
      end

      def self.parse_axis(raw, required:, default_point:, default_dir:)
        if raw.nil?
          raise SE.new(-32602, "field axis is required for profile.points3d") if required
          return [default_point, default_dir]
        end
        raise SE.new(-32602, "field axis must be an object with point and dir") unless raw.is_a?(Hash)
        point = parse_vec3(raw["point"], "axis.point")
        dir = parse_vec3(raw["dir"], "axis.dir")
        length = Math.sqrt(dir.sum { |v| v * v })
        raise SE.new(-32602, "axis.dir must be non-zero") if length <= 1.0e-9
        [point, dir.map { |v| v / length }]
      end

      def self.parse_vec3(raw, label)
        unless raw.is_a?(Array) && raw.length == 3 &&
               raw.all? { |v| v.is_a?(Numeric) && v.finite? }
          raise SE.new(-32602, "field #{label} must be [x,y,z] finite numbers")
        end
        raw.map(&:to_f)
      end

      def self.parse_profile(params)
        raw = params["profile"]
        raise SE.new(-32602, "field profile must be an object") unless raw.is_a?(Hash)
        has_points = raw.key?("points")
        has_points3d = raw.key?("points3d")
        unless has_points ^ has_points3d
          raise SE.new(-32602, "profile must contain exactly one of points or points3d")
        end
        if has_points
          pts = parse_profile_2d(raw["points"])
          axis_point, axis_dir = parse_axis(params["axis"], required: false,
                                           default_point: [0.0, 0.0, 0.0], default_dir: [0.0, 0.0, 1.0])
          basis_u, basis_v = basis_for(axis_dir, nil)
          cleaned, closed = close_profile_points(pts)
          return { points: cleaned, closed: closed, axis_point: axis_point,
                   axis_dir: axis_dir, basis_u: basis_u, basis_v: basis_v }
        end
        pts3 = parse_points3d(raw["points3d"])
        axis_point, axis_dir = parse_axis(params["axis"], required: true,
                                         default_point: [0, 0, 0], default_dir: [0, 0, 1])
        basis_u, basis_v, local = points3d_to_profile(pts3, axis_point, axis_dir)
        cleaned, closed = close_profile_points(local)
        { points: cleaned, closed: closed, axis_point: axis_point,
          axis_dir: axis_dir, basis_u: basis_u, basis_v: basis_v }
      end

      def self.parse_profile_2d(raw)
        unless raw.is_a?(Array) && raw.length >= 2
          raise SE.new(-32602, "profile.points must contain at least 2 points [r,z]")
        end
        raw.map.with_index do |p, i|
          unless p.is_a?(Array) && p.length == 2 &&
                 p.all? { |v| v.is_a?(Numeric) && v.finite? }
            raise SE.new(-32602, "profile.points[#{i}] must be [r,z] finite numbers")
          end
          r = p[0].to_f
          unless r >= -1.0e-9
            raise SE.new(-32602, "profile.points[#{i}].r must be >= 0, got #{r}")
          end
          [r < 0 ? 0.0 : r, p[1].to_f]
        end
      end

      def self.parse_points3d(raw)
        unless raw.is_a?(Array) && raw.length >= 2
          raise SE.new(-32602, "profile.points3d must contain at least 2 points [x,y,z]")
        end
        raw.map.with_index do |p, i|
          unless p.is_a?(Array) && p.length == 3 &&
                 p.all? { |v| v.is_a?(Numeric) && v.finite? }
            raise SE.new(-32602, "profile.points3d[#{i}] must be [x,y,z] finite numbers")
          end
          p.map(&:to_f)
        end
      end

      def self.basis_for(dir, preferred_u)
        if preferred_u
          u = preferred_u
          d = u.sum { |x| x * 0.0 } # keep u as given, project just in case
          dot = u.each_with_index.sum { |v, i| v * dir[i] }
          u = u.each_with_index.map { |v, i| v - dir[i] * dot }
          len = Math.sqrt(u.sum { |v| v * v })
          if len > 1.0e-9
            u = u.map { |v| v / len }
            v = cross3(dir, u)
            vlen = Math.sqrt(v.sum { |x| x * x })
            return [u, v.map { |x| x / vlen }]
          end
        end
        ref = dir[0].abs < 0.9 ? [1.0, 0.0, 0.0] : [0.0, 1.0, 0.0]
        dot = ref.each_with_index.sum { |v, i| v * dir[i] }
        u = ref.each_with_index.map { |v, i| v - dir[i] * dot }
        len = Math.sqrt(u.sum { |v| v * v })
        u = u.map { |v| v / len }
        v = cross3(dir, u)
        vlen = Math.sqrt(v.sum { |x| x * x })
        [u, v.map { |x| x / vlen }]
      end

      def self.points3d_to_profile(points, axis_point, axis_dir)
        # Plane normal from the first non-collinear triple.
        normal = nil
        (1...(points.length - 1)).each do |i|
          a = sub3(points[0], points[i])
          b = sub3(points[0], points[i + 1])
          n = cross3(a, b)
          if length3(n) > 1.0e-9
            normal = normalize3(n)
            break
          end
        end
        raise SE.new(-32602, "profile.points3d points are collinear/degenerate") if normal.nil?
        points.each do |p|
          dist = dot3(sub3(p, points[0]), normal).abs
          raise SE.new(-32602, "profile.points3d must be coplanar") if dist > 1.0e-3
        end
        if dot3(sub3(axis_point, points[0]), normal).abs > 1.0e-3
          raise SE.new(-32602, "axis.point must lie in the profile plane")
        end
        if dot3(axis_dir, normal).abs > 1.0e-3
          raise SE.new(-32602, "axis.dir must lie in the profile plane")
        end
        rel = points.map { |p| sub3(p, axis_point) }
        first_radial = nil
        rel.each do |w|
          dot = dot3(w, axis_dir)
          rad = sub3(w, scale3(axis_dir, dot))
          if length3(rad) > 1.0e-6
            first_radial = normalize3(rad)
            break
          end
        end
        raise SE.new(-32602, "profile.points3d points all lie on the lathe axis") if first_radial.nil?
        basis_u, basis_v = basis_for(axis_dir, first_radial)
        local = rel.map do |w|
          s = dot3(w, axis_dir)
          r = dot3(w, basis_u)
          if r < -1.0e-3
            raise SE.new(-32602, "profile.points3d crosses to the negative side of the lathe axis")
          end
          [r < 0.0 ? 0.0 : r, s]
        end
        [basis_u, basis_v, local]
      end

      def self.close_profile_points(points)
        cleaned = []
        points.each do |p|
          next if !cleaned.empty? && Math.hypot(cleaned.last[0] - p[0], cleaned.last[1] - p[1]) <= TOL
          cleaned << p
        end
        closed = false
        if cleaned.length > 1 &&
           Math.hypot(cleaned.first[0] - cleaned.last[0],
                      cleaned.first[1] - cleaned.last[1]) <= TOL
          cleaned.pop
          closed = true
        end
        raise SE.new(-32602, "profile needs at least 2 distinct points") if cleaned.length < 2
        [cleaned, closed]
      end

      def self.profile_length(points, closed)
        n = points.length
        segs = closed ? n : n - 1
        (0...segs).sum do |i|
          a = points[i]
          b = points[(i + 1) % n]
          Math.hypot(b[0] - a[0], b[1] - a[1])
        end
      end

      # Resamples each source segment minimally and distributes the interval
      # budget proportionally by arc length.
      def self.resample_profile(points, intervals, closed)
        n = points.length
        seg_count = closed ? n : n - 1
        lengths = (0...seg_count).map do |i|
          a = points[i]
          b = points[(i + 1) % n]
          Math.hypot(b[0] - a[0], b[1] - a[1])
        end
        total = lengths.sum
        raise SE.new(-32602, "profile has zero length") if total <= TOL
        k = lengths.map { |len| len <= 1.0e-9 ? 1 : [1, (intervals * len / total).round].max }
        while k.sum < intervals
          idx = (0...seg_count).max_by { |i| intervals * lengths[i] / total - k[i] }
          k[idx] += 1
        end
        while k.sum > intervals
          idx = (0...seg_count).select { |i| k[i] > 1 }.max_by { |i| k[i] - intervals * lengths[i] / total }
          break if idx.nil?
          k[idx] -= 1
        end
        out = []
        seg_count.times do |i|
          a = points[i]
          b = points[(i + 1) % n]
          count = k[i]
          count.times do |j|
            t = j.to_f / count
            out << [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
          end
        end
        out << points.last.dup unless closed
        out
      end

      def self.build_stations(resampled, closed_profile, prof_segments)
        return resampled.each_with_index.map { |p, i| { r: p[0], s: p[1], t: i.to_f / prof_segments } } if closed_profile
        # normalized cumulative arc length of the resampled open profile
        n = resampled.length
        cum = [0.0]
        (0...(n - 1)).each do |i|
          cum << cum.last + Math.hypot(resampled[i + 1][0] - resampled[i][0],
                                       resampled[i + 1][1] - resampled[i][1])
        end
        total = cum.last
        resampled.each_with_index.map do |p, i|
          { r: p[0], s: p[1], t: total > 0 ? cum[i] / total : 0.0 }
        end
      end

      def self.logical_face_count(plan)
        plan[:logical_faces]
      end

      def self.full_closed_topology?(closed_profile, points)
        closed_profile || true
      end

      def self.profile_self_intersection?(points, closed)
        # Build the effective 2D profile polygon: for an open profile with
        # auto/fan caps the closure through the axis is [0,z_last]...[0,z_first].
        poly = points.map(&:dup)
        unless closed
          first = poly.first
          last = poly.last
          poly = [[0.0, first[1]]] + poly + [[0.0, last[1]]]
        end
        n = poly.length
        return false if n < 4
        edges = (0...n).map { |i| [poly[i], poly[(i + 1) % n]] }
        edges.each_with_index do |e1, i|
          ((i + 2)...n).each do |j|
            next if (j == (i + 1) % n) || ((j + 1) % n == i)
            e2 = edges[j]
            return true if segments_intersect_2d?(e1[0], e1[1], e2[0], e2[1])
          end
        end
        false
      end

      def self.segments_intersect_2d?(a, b, c, d)
        orient = lambda do |p, q, r|
          (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        end
        o1 = orient.call(a, b, c)
        o2 = orient.call(a, b, d)
        o3 = orient.call(c, d, a)
        o4 = orient.call(c, d, b)
        (o1 * o2 < 0) && (o3 * o4 < 0)
      end

      # ===== SketchUp group builder =========================================

      def self.build_group(model, plan)
        group = model.active_entities.add_group
        group.name = plan[:name] || "Lathe_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        ents = group.entities
        angular_count = plan[:full_arc] ? plan[:angular_steps] : plan[:angular_steps] + 1
        arc_rad = plan[:arc_deg] * Math::PI / 180.0
        step_rad = arc_rad / plan[:angular_steps].to_f
        mesh = Geom::PolygonMesh.new
        station_data = []
        plan[:stations].each_with_index do |st, i|
          r = st[:r]
          s = st[:s]
          tw = plan[:profile_twist][i]
          point_on_axis = axis_world(plan, st[:s])
          if r <= 1.0e-9
            idx = mesh.add_point(to_pt(point_on_axis))
            station_data << { pole: true, indices: [idx], point: point_on_axis }
          else
            indices = []
            points = []
            angular_count.times do |k|
              phi = step_rad * k + tw
              pt = ring_point(plan, r, s, phi)
              points << pt
              indices << mesh.add_point(to_pt(pt))
            end
            station_data << { pole: false, indices: indices, points: points }
          end
        end
        segments_count = plan[:stations].length
        band_count = plan[:closed_profile] ? segments_count : segments_count - 1
        band_count.times do |i|
          a = station_data[i]
          b = station_data[(i + 1) % segments_count]
          k_count = plan[:full_arc] ? plan[:angular_steps] : plan[:angular_steps]
          k_count.times do |k|
            nk = plan[:full_arc] ? (k + 1) % plan[:angular_steps] : k + 1
            if a[:pole] && b[:pole]
              next
            elsif a[:pole]
              add_polygon(mesh, [a[:indices][0], b[:indices][nk], b[:indices][k]])
            elsif b[:pole]
              add_polygon(mesh, [a[:indices][k], a[:indices][nk], b[:indices][0]])
            else
              quad = [a[:points][k], a[:points][nk], b[:points][nk], b[:points][k]]
              if L.planar_quad?(quad)
                add_polygon(mesh, [a[:indices][k], a[:indices][nk], b[:indices][nk], b[:indices][k]])
              else
                add_polygon(mesh, [a[:indices][k], a[:indices][nk], b[:indices][nk]])
                add_polygon(mesh, [a[:indices][k], b[:indices][nk], b[:indices][k]])
              end
            end
          end
        end
        # End caps for open profiles (auto/fan): fans from the ring to the axis.
        if !plan[:closed_profile] && plan[:close_to_axis] != "open"
          cap_stations = [station_data.first, station_data.last]
          cap_stations.each_with_index do |st, ci|
            next if st[:pole]
            profile_st = ci.zero? ? plan[:stations].first : plan[:stations].last
            center_pt = axis_world(plan, profile_st[:s])
            center_idx = mesh.add_point(to_pt(center_pt))
            n = plan[:angular_steps]
            n.times do |k|
              nk = plan[:full_arc] ? (k + 1) % planar_count(plan) : k + 1
              ring_indices = st[:indices]
              if ci.zero?
                add_polygon(mesh, [center_idx, ring_indices[nk], ring_indices[k]])
              else
                add_polygon(mesh, [center_idx, ring_indices[k], ring_indices[nk]])
              end
            end
          end
        end
        filled = ents.fill_from_mesh(mesh, true, 0)
        raise SE.new(-32603, "lathe mesh could not be created") unless filled
        L.weld_group_edges(ents) if L.respond_to?(:weld_group_edges)
        faces = ents.grep(Sketchup::Face)
        if plan[:closed]
          signed = L.signed_volume_faces(faces)
          if signed < 0.0
            faces.each(&:reverse!)
          end
          metrics = G.shell_metrics(group)
          unless metrics[:closed] && metrics[:volume_mm3].to_f > 0.0
            raise SE.new(-32603, "lathe result is not a closed positive-volume solid")
          end
          volume_mm3 = metrics[:volume_mm3].to_f
        else
          volume_mm3 = nil
        end
        if plan[:self_intersection_risk] == true
          plan[:warnings] << "self-intersection risk: profile or twist heuristic flagged"
        end
        write_attributes(group, plan, volume_mm3)
        marker_id = M.add(group, model, enabled: plan[:marker] != false)
        payload = {
          "id" => group.entityID, "name" => group.name, "type" => "group",
          "volume_mm3" => volume_mm3, "bbox_mm" => F.world_bbox_mm(group),
          "faces" => faces.length, "edges" => M.edge_count(ents),
          "logical_faces" => plan[:logical_faces], "segments" => plan[:segments],
          "prof_segments" => plan[:prof_segments], "arc_deg" => plan[:arc_deg],
          "closed" => plan[:closed],
          "self_intersection_risk" => plan[:self_intersection_risk],
          "twist_deg" => plan[:twist_deg],
          "twist_distribution" => plan[:twist_distribution],
          "warnings" => plan[:warnings]
        }
        payload["marker_edge"] = marker_id if marker_id
        payload
      end

      def self.planar_count(plan)
        plan[:full_arc] ? plan[:angular_steps] : plan[:angular_steps] + 1
      end

      def self.axis_world(plan, s)
        o = plan[:axis_point]
        d = plan[:axis_dir]
        [o[0] + d[0] * s, o[1] + d[1] * s, o[2] + d[2] * s]
      end

      def self.ring_point(plan, r, s, phi)
        base = axis_world(plan, s)
        u = plan[:basis_u]
        v = plan[:basis_v]
        cos_p = Math.cos(phi)
        sin_p = Math.sin(phi)
        [base[0] + r * (u[0] * cos_p + v[0] * sin_p),
         base[1] + r * (u[1] * cos_p + v[1] * sin_p),
         base[2] + r * (u[2] * cos_p + v[2] * sin_p)]
      end

      def self.add_polygon(mesh, indices)
        unique = indices.uniq
        return if unique.length < 3
        mesh.add_polygon(*indices)
      end

      def self.to_pt(p)
        Geom::Point3d.new(U.mm_to_inch(p[0]), U.mm_to_inch(p[1]), U.mm_to_inch(p[2]))
      end

      def self.write_attributes(group, plan, volume_mm3)
        return unless group.respond_to?(:set_attribute)
        group.set_attribute(ATTR_DICT, "closed", plan[:closed])
        group.set_attribute(ATTR_DICT, "volume_mm3", volume_mm3) unless volume_mm3.nil?
        group.set_attribute(ATTR_DICT, "arc_deg", plan[:arc_deg])
        group.set_attribute(ATTR_DICT, "segments", plan[:segments])
        group.set_attribute(ATTR_DICT, "prof_segments", plan[:prof_segments])
        group.set_attribute(ATTR_DICT, "close_to_axis", plan[:close_to_axis])
        group.set_attribute(ATTR_DICT, "self_intersection_risk", plan[:self_intersection_risk]) unless plan[:self_intersection_risk].nil?
      end

      def self.sub3(a, b); [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; end
      def self.scale3(a, k); [a[0] * k, a[1] * k, a[2] * k]; end
      def self.dot3(a, b); a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; end
      def self.cross3(a, b)
        [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
      end
      def self.length3(a); Math.sqrt(dot3(a, a)); end
      def self.normalize3(a)
        l = length3(a)
        [a[0] / l, a[1] / l, a[2] / l]
      end
    end
  end
end