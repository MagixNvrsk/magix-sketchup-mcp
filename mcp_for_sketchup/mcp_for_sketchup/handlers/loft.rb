# mcp_for_sketchup/mcp_for_sketchup/handlers/loft.rb
require_relative "../helpers/marker" unless defined?(MCPforSketchUp::Helpers::Marker)
module MCPforSketchUp
  module Handlers
    # loft_profiles: a closed solid (or an open shell when a cap is disabled)
    # between 2..16 closed profiles. All coordinates cross the MCP boundary in
    # millimetres in the world frame; SketchUp geometry is built in inches.
    module Loft
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      M = MCPforSketchUp::Helpers::Marker
      SE = MCPforSketchUp::Core::StructuredError

      PROFILES_MIN = 2
      PROFILES_MAX = 16
      SEGMENTS_DEFAULT = 32
      SEGMENTS_MIN = 8
      SEGMENTS_MAX = 256
      POWER_START_DEFAULT = 2.0
      POWER_END_DEFAULT = 6.0
      TWIST_MAX_DEG = 300.0
      TWIST_CLAMP_DEG = 360.0
      SELF_INTERSECTION_TWIST_DEG = 90.0
      SELF_INTERSECTION_SEGMENTS = 48
      # SketchUp refuses non-planar polygons in fill_from_mesh (it creates the
      # edges and silently drops every face). Side panels that are not planar
      # within this inch tolerance are split into two triangles; planar panels
      # stay single quads.
      PLANAR_TOLERANCE_IN = 1.0e-6
      ATTR_DICTIONARY = "MCPforSketchUp_Loft".freeze
      SUPERELLIPSE_HINT =
        "use morphing=linear with intermediate sections; superellipse accepts only " \
        "two profiles that are a circle, ellipse, rectangle or square"
      EPS = 1.0e-9

      # ===== Input parsing ====================================================

      def self.loft_profiles(params)
        opts = parse_params(params)
        marker = M.enabled?(params)
        model = E.active_model!
        profiles_mm = opts[:profiles].each_with_index.map do |spec, index|
          spec.key?(:points) ? spec[:points] : extract_loop_profile(spec[:entity_id], index)
        end
        F.require_open_path_unshared!(model)
        rotator_factory = lambda { |axis_start, axis_dir| geom_rotator(axis_start, axis_dir) }
        plan = build_rings(profiles_mm, opts, rotator_factory: rotator_factory)
        O.run(model, "Loft Profiles") do
          group = build_group(model, plan, opts)
          row = describe_group(group, plan, opts)
          marker_id = M.add(group, model, enabled: marker)
          row["marker_edge"] = marker_id if marker_id
          row
        end
      end

      def self.parse_params(params)
        raw_profiles = params["profiles"]
        unless raw_profiles.is_a?(Array)
          raise SE.new(-32602, "field profiles must be an array of 2..#{PROFILES_MAX} contours")
        end
        unless raw_profiles.length.between?(PROFILES_MIN, PROFILES_MAX)
          raise SE.new(-32602,
            "field profiles must contain #{PROFILES_MIN}..#{PROFILES_MAX} contours, " \
            "got #{raw_profiles.length}")
        end
        profiles = raw_profiles.each_with_index.map { |raw, i| parse_profile_spec(raw, i) }

        segments = if params.key?("segments") && !params["segments"].nil?
                     raw = params["segments"]
                     unless raw.is_a?(Integer)
                       raise SE.new(-32602, "field segments must be an integer, got #{raw.inspect}")
                     end
                     [[raw, SEGMENTS_MIN].max, SEGMENTS_MAX].min
                   else
                     SEGMENTS_DEFAULT
                   end

        morphing = params["morphing"]
        unless morphing.nil? || %w[linear superellipse].include?(morphing)
          raise SE.new(-32602,
            "field morphing must be 'linear' or 'superellipse', got #{morphing.inspect}")
        end

        power_start = positive_number(params, "superellipse_power_start", POWER_START_DEFAULT)
        power_end = positive_number(params, "superellipse_power_end", POWER_END_DEFAULT)

        raw_twist = number_param(params, "twist_deg", 0.0)
        twist = [[raw_twist, -TWIST_CLAMP_DEG].max, TWIST_CLAMP_DEG].min
        if twist.abs > TWIST_MAX_DEG
          raise SE.new(-32602,
            "|twist_deg| must be <= #{TWIST_MAX_DEG.to_i}, got #{raw_twist}; larger twists " \
            "almost certainly self-intersect — build the transition with multi-stage lofts")
        end

        distribution = if params.key?("twist_distribution") && !params["twist_distribution"].nil?
                         V.require_enum(params, "twist_distribution", %w[linear ease])
                       else
                         "linear"
                       end

        caps = if params.key?("caps") && !params["caps"].nil?
                 raw_caps = params["caps"]
                 unless raw_caps.is_a?(Array) && raw_caps.length == 2 &&
                        raw_caps.all? { |v| v == true || v == false }
                   raise SE.new(-32602,
                     "field caps must be an array of two booleans [first, last], got #{raw_caps.inspect}")
                 end
                 raw_caps.dup
               else
                 [true, true]
               end

        {
          profiles: profiles,
          segments: segments,
          morphing: morphing,
          power_start: power_start,
          power_end: power_end,
          twist_deg: twist,
          twist_distribution: distribution,
          caps: caps
        }
      end

      def self.parse_profile_spec(raw, index)
        unless raw.is_a?(Hash)
          raise SE.new(-32602, "profile #{index} must be an object with points or entity_id")
        end
        has_points = raw.key?("points") && !raw["points"].nil?
        has_id = raw.key?("entity_id") && !raw["entity_id"].nil?
        if has_points == has_id
          raise SE.new(-32602,
            "profile #{index} must provide exactly one of points or entity_id, not both/neither")
        end
        if has_id
          id = V.require_id(raw, "entity_id")
          return { entity_id: id }
        end

        points = raw["points"]
        unless points.is_a?(Array) && points.length >= 3
          raise SE.new(-32602, "profile #{index} points must be an array of at least 3 [x,y,z] points")
        end
        parsed = points.each_with_index.map do |point, point_index|
          unless point.is_a?(Array) && point.length == 3 && point.all? { |v| v.is_a?(Numeric) }
            raise SE.new(-32602,
              "profile #{index} point #{point_index} must be [x,y,z] numbers in mm")
          end
          p = point.map { |v| v.to_f }
          unless p.all?(&:finite?)
            raise SE.new(-32602, "profile #{index} point #{point_index} must be finite")
          end
          p
        end
        { points: clean_ring_points(parsed, "profile #{index}") }
      end

      def self.number_param(params, key, default)
        return default unless params.key?(key) && !params[key].nil?
        raw = params[key]
        unless raw.is_a?(Numeric)
          raise SE.new(-32602, "field #{key} must be a number, got #{raw.inspect}")
        end
        value = raw.to_f
        raise SE.new(-32602, "field #{key} must be finite, got #{raw.inspect}") unless value.finite?
        value
      end

      def self.positive_number(params, key, default)
        value = number_param(params, key, default)
        unless value > 0
          raise SE.new(-32602, "field #{key} must be > 0, got #{value}")
        end
        value
      end

      # ===== Entity profile extraction =======================================

      def self.extract_loop_profile(entity_id, index)
        entity = E.find_deep!(entity_id)
        edges =
          if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
            E.entity_collection(entity).grep(Sketchup::Edge)
          elsif entity.is_a?(Sketchup::Edge)
            connected_edges(entity)
          else
            raise SE.new(-32602,
              "profile #{index} entity #{entity_id} must be a closed edge loop or a group/component " \
              "containing one (got #{entity.typename})")
          end
        segments = edges.map { |edge| edge_world_segment_mm(edge) }
        closed_loop_from_segments(segments, "profile #{index} entity #{entity_id}")
      end

      def self.connected_edges(start_edge)
        seen = {}
        queue = [start_edge]
        until queue.empty?
          edge = queue.pop
          next if seen[edge.object_id]
          seen[edge.object_id] = edge
          edge.vertices.each do |vertex|
            vertex.edges.each { |other| queue << other unless seen[other.object_id] }
          end
        end
        seen.values
      end

      def self.edge_world_segment_mm(edge)
        matrix = F.placement(edge).matrix
        edge.vertices.first(2).map do |vertex|
          local = vertex.position.to_a.first(3).map(&:to_f)
          world = F.apply(matrix, local)
          world.map { |v| U.inch_to_mm(v) }
        end
      end

      # Pure loop builder: `segments` is an array of unordered endpoint pairs in
      # mm. Requires exactly one connected cycle, every vertex degree 2.
      def self.closed_loop_from_segments(segments, label = "profile")
        unless segments.is_a?(Array) && segments.length >= 3
          raise SE.new(-32602, "#{label} must contain at least 3 edges forming a closed loop")
        end
        coordinates = {}
        adjacency = Hash.new { |hash, key| hash[key] = [] }
        key_for = lambda do |point|
          [point[0].round(6), point[1].round(6), point[2].round(6)]
        end
        segments.each do |pair|
          unless pair.is_a?(Array) && pair.length == 2
            raise SE.new(-32602, "#{label} has a malformed edge")
          end
          a = key_for.call(pair[0])
          b = key_for.call(pair[1])
          next if a == b
          coordinates[a] ||= pair[0]
          coordinates[b] ||= pair[1]
          adjacency[a] << b
          adjacency[b] << a
        end
        if adjacency.empty?
          raise SE.new(-32602, "#{label} has no nonzero edges")
        end
        bad = adjacency.find { |_key, neighbours| neighbours.length != 2 }
        if bad
          raise SE.new(-32602,
            "#{label} edges must form one closed loop (vertex degree #{bad.last.length} at " \
            "#{bad.first.inspect}); an open or branching loop cannot be lofted")
        end
        start = adjacency.keys.first
        ordered = [start]
        previous = nil
        current = start
        loop do
          neighbours = adjacency[current]
          following = neighbours.find { |neighbour| neighbour != previous }
          break if following.nil?
          break if following == start
          if ordered.include?(following)
            raise SE.new(-32602, "#{label} edges contain more than one loop")
          end
          ordered << following
          previous = current
          current = following
        end
        if ordered.length != adjacency.length || ordered.length < 3
          raise SE.new(-32602, "#{label} edges do not form one closed loop")
        end
        ordered.map { |key| coordinates[key].dup }
      end

      # ===== Pure vector / ring helpers ======================================

      def self.add(a, b)
        [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
      end

      def self.sub(a, b)
        [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
      end

      def self.scale(a, factor)
        [a[0] * factor, a[1] * factor, a[2] * factor]
      end

      def self.dot(a, b)
        a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
      end

      def self.cross(a, b)
        [a[1] * b[2] - a[2] * b[1],
         a[2] * b[0] - a[0] * b[2],
         a[0] * b[1] - a[1] * b[0]]
      end

      def self.length(a)
        Math.sqrt(dot(a, a))
      end

      def self.dist(a, b)
        length(sub(a, b))
      end

      def self.dist2(a, b)
        d = sub(a, b)
        dot(d, d)
      end

      def self.normalized(a)
        len = length(a)
        return nil if len <= EPS
        scale(a, 1.0 / len)
      end

      def self.clean_ring_points(points, label = "profile")
        unless points.is_a?(Array)
          raise SE.new(-32602, "#{label} points must be an array")
        end
        cleaned = []
        points.each do |point|
          unless point.is_a?(Array) && point.length == 3 && point.all? { |v| v.is_a?(Numeric) }
            raise SE.new(-32602, "#{label} points must be [x,y,z] numbers")
          end
          candidate = point.map(&:to_f)
          next if !cleaned.empty? && dist(cleaned.last, candidate) <= EPS
          cleaned << candidate
        end
        cleaned.pop if cleaned.length > 1 && dist(cleaned.first, cleaned.last) <= EPS
        if cleaned.length < 3
          raise SE.new(-32602, "#{label} needs at least 3 distinct points")
        end
        cleaned
      end

      def self.resample_ring(points, segments, label = "profile")
        ring = clean_ring_points(points, label)
        cumulative = [0.0]
        (0...ring.length).each do |i|
          cumulative << cumulative.last + dist(ring[i], ring[(i + 1) % ring.length])
        end
        perimeter = cumulative.last
        if perimeter <= EPS
          raise SE.new(-32602, "#{label} has zero perimeter")
        end
        out = []
        edge = 0
        segments.times do |i|
          target = perimeter * i / segments.to_f
          edge += 1 while edge < ring.length - 1 && cumulative[edge + 1] < target - EPS
          a = ring[edge]
          b = ring[(edge + 1) % ring.length]
          seg_len = cumulative[edge + 1] - cumulative[edge]
          t = seg_len > EPS ? (target - cumulative[edge]) / seg_len : 0.0
          t = [[t, 0.0].max, 1.0].min
          out << [a[0] + (b[0] - a[0]) * t,
                  a[1] + (b[1] - a[1]) * t,
                  a[2] + (b[2] - a[2]) * t]
        end
        out
      end

      def self.centroid(points)
        n = points.length.to_f
        points.reduce([0.0, 0.0, 0.0]) do |sum, p|
          [sum[0] + p[0], sum[1] + p[1], sum[2] + p[2]]
        end.map { |v| v / n }
      end

      def self.signed_area_around_axis(ring, axis_dir)
        center = centroid(ring)
        sum = 0.0
        ring.each_with_index do |point, i|
          nxt = ring[(i + 1) % ring.length]
          sum += dot(cross(sub(point, center), sub(nxt, center)), axis_dir)
        end
        sum / 2.0
      end

      def self.orient_ring_ccw(ring, axis_dir)
        return ring if signed_area_around_axis(ring, axis_dir) >= 0.0
        [ring.first] + ring[1..-1].reverse
      end

      # Sorts rings by centroid projection on the loft axis. The axis is the
      # line between the farthest centroid pair, oriented canonically (largest
      # absolute component positive) so input order does not flip the loft.
      def self.sort_rings_by_axis(rings)
        centroids = rings.map { |ring| centroid(ring) }
        best = nil
        best_d2 = -1.0
        (0...centroids.length).each do |i|
          ((i + 1)...centroids.length).each do |j|
            value = dist2(centroids[i], centroids[j])
            if value > best_d2
              best_d2 = value
              best = [i, j]
            end
          end
        end
        if best.nil? || best_d2 <= EPS * EPS
          raise SE.new(-32602,
            "profiles have no separation along the loft axis (their centroids coincide); " \
            "space the profiles apart to loft them")
        end
        vector = sub(centroids[best[1]], centroids[best[0]])
        dominant = (0..2).max_by { |axis| vector[axis].abs }
        vector = scale(vector, -1.0) if vector[dominant] < 0
        unit = normalized(vector)
        base = centroids[0]
        projections = centroids.map { |c| dot(sub(c, base), unit) }
        order = (0...rings.length).sort_by { |i| [projections[i], i] }
        sorted_projections = order.map { |i| projections[i] }
        min_proj = sorted_projections.first
        max_proj = sorted_projections.last
        span = max_proj - min_proj
        if span <= EPS
          raise SE.new(-32602, "profiles have no separation along the loft axis")
        end
        levels = sorted_projections.map { |value| (value - min_proj) / span }
        sorted_rings = order.map { |i| rings[i] }
        axis_start = centroids[order.first]
        axis_end = centroids[order.last]
        axis_dir = normalized(sub(axis_end, axis_start))
        {
          rings: sorted_rings,
          levels: levels,
          order: order,
          axis_start: axis_start,
          axis_end: axis_end,
          axis_dir: axis_dir
        }
      end

      # Anti-twist base alignment: align every neighbouring ring to the
      # previous one by the cyclic shift with the smallest sum of squared
      # distances. This happens before the requested twist.
      def self.align_rings_phases(rings, segments)
        aligned = [rings.first.map(&:dup)]
        shifts = []
        (1...rings.length).each do |i|
          previous = aligned[i - 1]
          current = rings[i]
          best_shift = 0
          best_cost = nil
          segments.times do |shift|
            cost = 0.0
            segments.times do |k|
              cost += dist2(previous[k], current[(k + shift) % segments])
            end
            if best_cost.nil? || cost < best_cost - 1e-12
              best_cost = cost
              best_shift = shift
            end
          end
          shifted = Array.new(segments) { |k| current[(k + best_shift) % segments] }
          aligned << shifted
          shifts << best_shift
        end
        [aligned, shifts, shifts.sum]
      end

      def self.superellipse_distribution_value(t, kind)
        t = [[t, 0.0].max, 1.0].min
        return t if kind != "ease"
        t * t * (3.0 - 2.0 * t)
      end

      def self.rotate_point_about_axis(point, origin, axis_unit, angle_rad)
        return point.dup if angle_rad.abs <= 1e-15
        v = sub(point, origin)
        cos_a = Math.cos(angle_rad)
        sin_a = Math.sin(angle_rad)
        term1 = scale(v, cos_a)
        term2 = scale(cross(axis_unit, v), sin_a)
        term3 = scale(axis_unit, dot(axis_unit, v) * (1.0 - cos_a))
        add(origin, add(add(term1, term2), term3))
      end

      def self.twist_rings(rings, levels, axis_start, axis_dir, twist_deg, distribution, rotator: nil)
        rings.each_with_index.map do |ring, i|
          angle_deg = twist_deg * superellipse_distribution_value(levels[i], distribution)
          angle_rad = angle_deg * Math::PI / 180.0
          if angle_rad.abs <= 1e-15
            ring.map(&:dup)
          elsif rotator
            ring.map { |point| rotator.call(point, angle_rad) }
          else
            ring.map { |point| rotate_point_about_axis(point, axis_start, axis_dir, angle_rad) }
          end
        end
      end

      def self.basis_perpendicular(axis_dir)
        reference = axis_dir[0].abs < 0.9 ? [1.0, 0.0, 0.0] : [0.0, 1.0, 0.0]
        u = normalized(sub(reference, scale(axis_dir, dot(reference, axis_dir))))
        v = cross(axis_dir, u)
        [u, v]
      end

      def self.newell_normal(points)
        n = [0.0, 0.0, 0.0]
        points.each_with_index do |a, i|
          b = points[(i + 1) % points.length]
          n[0] += (a[1] - b[1]) * (a[2] + b[2])
          n[1] += (a[2] - b[2]) * (a[0] + b[0])
          n[2] += (a[0] - b[0]) * (a[1] + b[1])
        end
        n
      end

      def self.convex_polygon_2d?(pts)
        signs = []
        pts.each_with_index do |a, i|
          b = pts[(i + 1) % pts.length]
          c = pts[(i + 2) % pts.length]
          cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
          signs << cross if cross.abs > 1e-9
        end
        return false if signs.empty?
        signs.all? { |s| s > 0 } || signs.all? { |s| s < 0 }
      end

      def self.simplify_collinear_2d(points)
        pts = points.dup
        loop do
          changed = false
          out = []
          n = pts.length
          n.times do |i|
            prev = pts[(i - 1) % n]
            cur = pts[i]
            nxt = pts[(i + 1) % n]
            v1 = [cur[0] - prev[0], cur[1] - prev[1]]
            v2 = [nxt[0] - cur[0], nxt[1] - cur[1]]
            cross = v1[0] * v2[1] - v1[1] * v2[0]
            len = Math.sqrt(v1[0] * v1[0] + v1[1] * v1[1]) *
                  Math.sqrt(v2[0] * v2[0] + v2[1] * v2[1])
            if len > 1e-12 && cross.abs <= 1e-8 * len && (v1[0] * v2[0] + v1[1] * v2[1]) > 0
              changed = true
              next
            end
            out << cur
          end
          break unless changed && out.length >= 3
          pts = out
        end
        pts
      end

      def self.fit_rectangle_2d(corners)
        return nil unless corners.length == 4
        edges = (0...4).map do |i|
          [corners[(i + 1) % 4][0] - corners[i][0],
           corners[(i + 1) % 4][1] - corners[i][1]]
        end
        lens = edges.map { |e| Math.sqrt(e[0] * e[0] + e[1] * e[1]) }
        return nil if lens.any? { |l| l <= EPS }
        unit = lambda do |v|
          l = Math.sqrt(v[0] * v[0] + v[1] * v[1])
          [v[0] / l, v[1] / l]
        end
        e1 = unit.call(edges[0])
        e2 = unit.call(edges[1])
        return nil if (e1[0] * e2[0] + e1[1] * e2[1]).abs > 0.02
        return nil if (lens[0] - lens[2]).abs > 1e-3 * [lens[0], lens[2]].max
        return nil if (lens[1] - lens[3]).abs > 1e-3 * [lens[1], lens[3]].max
        o1 = unit.call(edges[2])
        o2 = unit.call(edges[3])
        return nil if (o1[0] * e1[0] + o1[1] * e1[1]).abs < 0.999
        return nil if (o2[0] * e2[0] + o2[1] * e2[1]).abs < 0.999
        center = [
          corners.sum { |p| p[0] } / 4.0,
          corners.sum { |p| p[1] } / 4.0
        ]
        [center, e1, e2, lens[0] / 2.0, lens[1] / 2.0]
      end

      def self.fit_ellipse_2d(pts)
        return nil if pts.length < 4
        n = pts.length.to_f
        sxx = pts.sum { |p| p[0] * p[0] } / n
        sxy = pts.sum { |p| p[0] * p[1] } / n
        syy = pts.sum { |p| p[1] * p[1] } / n
        theta = 0.5 * Math.atan2(2.0 * sxy, sxx - syy)
        cos_t = Math.cos(theta)
        sin_t = Math.sin(theta)
        e1 = [cos_t, sin_t]
        e2 = [-sin_t, cos_t]
        radii = pts.map { |x, y| Math.sqrt(x * x + y * y) }
        r_avg = radii.sum / n
        circle_dev = radii.map { |r| (r / r_avg - 1.0).abs }.max
        if circle_dev <= 0.03
          return [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], r_avg, r_avg]
        end
        proj1 = pts.map { |x, y| x * cos_t + y * sin_t }
        proj2 = pts.map { |x, y| -x * sin_t + y * cos_t }
        a = proj1.map(&:abs).max
        b = proj2.map(&:abs).max
        return nil if a <= EPS || b <= EPS
        max_dev = 0.0
        pts.each_with_index do |_p, i|
          r = Math.sqrt((proj1[i] / a)**2 + (proj2[i] / b)**2)
          max_dev = [max_dev, (r - 1.0).abs].max
        end
        return nil if max_dev > 0.12
        [[0.0, 0.0], e1, e2, a, b]
      end

      # Returns a superellipse fit for circle/ellipse/rectangle/square profiles
      # perpendicular to the loft axis, or nil for anything else (triangle,
      # star, L-shape, non-planar or tilted profile).
      def self.fit_superellipse(ring, axis_dir)
        pts = clean_ring_points(ring)
        return nil if pts.length < 3
        axis_unit = normalized(axis_dir)
        return nil if axis_unit.nil?
        normal = normalized(newell_normal(pts))
        return nil if normal.nil?
        return nil if dot(normal, axis_unit).abs < 0.95
        center = centroid(pts)
        diameter = pts.map { |p| dist(p, center) }.max * 2.0
        tol_plane = [1e-3 * diameter, 1e-4].max
        return nil if pts.any? { |p| dot(sub(p, center), normal).abs > tol_plane }
        u, v = basis_perpendicular(axis_unit)
        pts2 = pts.map do |p|
          d = sub(p, center)
          [dot(d, u), dot(d, v)]
        end
        return nil unless convex_polygon_2d?(pts2)
        corners = simplify_collinear_2d(pts2)
        return nil if corners.length < 3
        if corners.length == 3
          return nil
        end
        if corners.length == 4
          rect = fit_rectangle_2d(corners)
          return nil if rect.nil?
          center2, e1_2d, e2_2d, a, b = rect
          center = add(center, add(scale(u, center2[0]), scale(v, center2[1])))
          e1 = add(scale(u, e1_2d[0]), scale(v, e1_2d[1]))
          e2 = add(scale(u, e2_2d[0]), scale(v, e2_2d[1]))
          if dot(cross(e1, e2), axis_unit) < 0
            e1, e2 = e2, e1
            a, b = b, a
          end
          return { type: "rectangle", center: center, e1: e1, e2: e2, a: a, b: b }
        end
        ellipse = fit_ellipse_2d(pts2)
        return nil if ellipse.nil?
        _center2, e1_2d, e2_2d, a, b = ellipse
        e1 = add(scale(u, e1_2d[0]), scale(v, e1_2d[1]))
        e2 = add(scale(u, e2_2d[0]), scale(v, e2_2d[1]))
        if dot(cross(e1, e2), axis_unit) < 0
          e1, e2 = e2, e1
          a, b = b, a
        end
        type = (a - b).abs <= 0.03 * [a, b].max ? "circle" : "ellipse"
        { type: type, center: center, e1: e1, e2: e2, a: a, b: b }
      end

      def self.superellipse_ring(center, e1, e2, a, b, power, segments)
        exponent = 2.0 / power
        segments.times.map do |k|
          theta = 2.0 * Math::PI * k / segments
          cos_t = Math.cos(theta)
          sin_t = Math.sin(theta)
          x = a * (cos_t <=> 0.0) * (cos_t.abs**exponent)
          y = b * (sin_t <=> 0.0) * (sin_t.abs**exponent)
          [center[0] + e1[0] * x + e2[0] * y,
           center[1] + e1[1] * x + e2[1] * y,
           center[2] + e1[2] * x + e2[2] * y]
        end
      end

      def self.build_superellipse_rings(rings, fits, axis_info, opts)
        circle_like = fits.map do |fit|
          (fit[:a] - fit[:b]).abs <= 0.03 * [fit[:a], fit[:b]].max
        end
        basis_fit = if circle_like.all?
                      nil
                    elsif circle_like[0] && !circle_like[1]
                      fits[1]
                    elsif circle_like[1] && !circle_like[0]
                      fits[0]
                    else
                      fits[0]
                    end
        if basis_fit
          e1 = basis_fit[:e1]
          e2 = basis_fit[:e2]
        else
          e1, e2 = basis_perpendicular(axis_info[:axis_dir])
        end
        semis = fits.each_with_index.map do |fit, i|
          if circle_like[i]
            radius = (fit[:a] + fit[:b]) / 2.0
            [radius, radius]
          elsif (dot(fit[:e1], e1).abs > 0.999 && dot(fit[:e2], e2).abs > 0.999)
            [fit[:a], fit[:b]]
          else
            center = centroid(rings[i])
            a = rings[i].map { |p| dot(sub(p, center), e1).abs }.max
            b = rings[i].map { |p| dot(sub(p, center), e2).abs }.max
            [a, b]
          end
        end
        rings.each_with_index.map do |ring, i|
          t = axis_info[:levels][i]
          center = centroid(ring)
          a0, b0 = semis[0]
          a1, b1 = semis[1]
          a = a0 + (a1 - a0) * t
          b = b0 + (b1 - b0) * t
          power = opts[:power_start] + (opts[:power_end] - opts[:power_start]) * t
          superellipse_ring(center, e1, e2, a, b, power, opts[:segments])
        end
      end

      # Pure loft ring plan. Input profiles are arrays of [x,y,z] mm points;
      # returns rings in mm plus axis/level/morphing metadata.
      def self.build_rings(profiles_mm, opts, rotator_factory: nil)
        cleaned = profiles_mm.each_with_index.map do |points, i|
          clean_ring_points(points, "profile #{i}")
        end
        resampled = cleaned.each_with_index.map do |points, i|
          resample_ring(points, opts[:segments], "profile #{i}")
        end
        axis_info = sort_rings_by_axis(resampled)
        rings = axis_info[:rings].map { |ring| orient_ring_ccw(ring, axis_info[:axis_dir]) }
        aligned, shifts, shift_total = align_rings_phases(rings, opts[:segments])
        # Shape classification and inscribed semi-axes come from the original
        # contours, not the arc-length resample: resampling a rectangle cuts
        # its corners when the side lengths are not multiples of the sample
        # step, so it would stop being recognizable as a rectangle.
        sorted_cleaned = axis_info[:order].map { |i| cleaned[i] }
        fits = sorted_cleaned.map { |ring| fit_superellipse(ring, axis_info[:axis_dir]) }
        requested = opts[:morphing]
        if requested == "superellipse"
          if rings.length != 2
            raise SE.new(-32602,
              "morphing=superellipse supports exactly 2 profiles, got #{rings.length}; " \
              "#{SUPERELLIPSE_HINT}")
          end
          unless fits.all?
            raise SE.new(-32602,
              "morphing=superellipse requires both profiles to be a circle, ellipse, " \
              "rectangle or square; #{SUPERELLIPSE_HINT}")
          end
        end
        morphing =
          if requested == "linear"
            "linear"
          elsif requested == "superellipse"
            "superellipse"
          elsif rings.length == 2 && fits.all?
            "superellipse"
          else
            "linear"
          end
        base_rings =
          if morphing == "superellipse"
            build_superellipse_rings(rings, fits, axis_info, opts)
          else
            aligned
          end
        rotator = rotator_factory ? rotator_factory.call(axis_info[:axis_start], axis_info[:axis_dir]) : nil
        twisted = twist_rings(base_rings, axis_info[:levels], axis_info[:axis_start],
                              axis_info[:axis_dir], opts[:twist_deg],
                              opts[:twist_distribution], rotator: rotator)
        {
          rings: twisted,
          morphing: morphing,
          levels: axis_info[:levels],
          axis_mm: [axis_info[:axis_start], axis_info[:axis_end]],
          axis_dir: axis_info[:axis_dir],
          twist_deg_applied: opts[:twist_deg],
          self_intersection_risk: opts[:twist_deg].abs > SELF_INTERSECTION_TWIST_DEG &&
                                  opts[:segments] < SELF_INTERSECTION_SEGMENTS,
          phase_shifts: shifts,
          phase_shift_total: shift_total
        }
      end

      # ===== SketchUp geometry ===============================================

      def self.geom_rotator(axis_start, axis_dir)
        origin = Geom::Point3d.new(*axis_start.map { |v| U.mm_to_inch(v) })
        vector = Geom::Vector3d.new(*axis_dir)
        lambda do |point, angle_rad|
          next point.dup if angle_rad.abs <= 1e-15
          transformation = Geom::Transformation.rotation(origin, vector, angle_rad)
          local = Geom::Point3d.new(*point.map { |v| U.mm_to_inch(v) })
          transformed = transformation * local
          transformed.to_a.first(3).map { |v| U.inch_to_mm(v) }
        end
      end

      def self.build_group(model, plan, opts)
        group = model.active_entities.add_group
        group.name = "Loft_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        entities = group.entities
        rings_in = plan[:rings].map do |ring|
          ring.map { |point| point.map { |v| U.mm_to_inch(v) } }
        end
        mesh = Geom::PolygonMesh.new(rings_in.length * opts[:segments])
        indices = rings_in.map do |ring|
          ring.map { |point| mesh.add_point(Geom::Point3d.new(*point)) }
        end
        (0...(rings_in.length - 1)).each do |i|
          lower = indices[i]
          upper = indices[i + 1]
          lower_pts = rings_in[i]
          upper_pts = rings_in[i + 1]
          opts[:segments].times do |k|
            next_k = (k + 1) % opts[:segments]
            quad = [lower_pts[k], lower_pts[next_k], upper_pts[next_k], upper_pts[k]]
            if planar_quad?(quad)
              mesh.add_polygon(lower[k], lower[next_k], upper[next_k], upper[k])
            else
              # Non-planar quad: two planar triangles preserve the closed shell.
              mesh.add_polygon(lower[k], lower[next_k], upper[next_k])
              mesh.add_polygon(lower[k], upper[next_k], upper[k])
            end
          end
        end
        filled = entities.fill_from_mesh(mesh, true, 0)
        unless filled
          raise SE.new(-32603, "loft mesh could not be created: fill_from_mesh returned false")
        end
        weld_group_edges(entities)
        if opts[:caps][0]
          face = entities.add_face(rings_in.first.reverse)
          if face.nil?
            raise SE.new(-32603, "loft first cap could not be created")
          end
        end
        if opts[:caps][1]
          face = entities.add_face(rings_in.last)
          if face.nil?
            raise SE.new(-32603, "loft last cap could not be created")
          end
        end

        faces = entities.grep(Sketchup::Face)
        if opts[:caps][0] && opts[:caps][1]
          signed = signed_volume_faces(faces)
          faces.each(&:reverse!) if signed < 0.0
          volume_in3 = group_volume_in3(group)
          if volume_in3 <= 0.0
            raise SE.new(-32603,
              "loft result is not a closed positive-volume solid (volume=#{volume_in3} in³); " \
              "check that profiles do not intersect and are distinct along the loft axis")
          end
        else
          volume_in3 = group_volume_in3(group)
        end
        closed = opts[:caps][0] && opts[:caps][1] && volume_in3 > 0.0
        volume_mm3 = volume_in3 * (U::MM**3)
        group.instance_variable_set(:@loft_volume_in3, volume_in3)
        group.instance_variable_set(:@loft_volume_mm3, volume_mm3)
        group.instance_variable_set(:@loft_closed, closed)
        if group.respond_to?(:set_attribute)
          group.set_attribute(ATTR_DICTIONARY, "volume_mm3", volume_mm3)
          group.set_attribute(ATTR_DICTIONARY, "closed", closed)
          group.set_attribute(ATTR_DICTIONARY, "self_intersection_risk", plan[:self_intersection_risk])
        end
        group
      end

      # True when all four points lie within PLANAR_TOLERANCE_IN of one plane.
      def self.planar_quad?(points)
        normal = newell_normal(points)
        normal_length = length(normal)
        return true if normal_length <= 1e-18
        base = points.first
        max_distance = points.map do |point|
          dot(sub(point, base), normal).abs / normal_length
        end.max
        max_distance <= PLANAR_TOLERANCE_IN
      end

      # Logical loft panels: one side panel per segment per band plus caps.
      # Non-planar panels may be split into triangles inside SketchUp, but the
      # public faces count follows the loft topology (segments*(levels-1)+caps).
      def self.logical_face_count(plan, opts)
        opts[:segments] * (plan[:rings].length - 1) + opts[:caps].count(true)
      end

      def self.weld_group_edges(entities)
        return unless entities.respond_to?(:weld)
        edges = entities.grep(Sketchup::Edge)
        return if edges.empty?
        entities.weld(edges)
      rescue StandardError => e
        MCPforSketchUp::Core::Logger.log("DEBUG",
          "Loft weld_group_edges: #{e.class}: #{e.message}")
      end

      def self.group_volume_in3(group)
        entities = group.entities
        return entities.volume.to_f if entities.respond_to?(:volume)
        return group.volume.to_f if group.respond_to?(:volume)
        0.0
      end

      # Signed volume of a closed body from its faces, in SketchUp inches.
      # Matches Operations.signed_volume: positive when faces point outward.
      def self.signed_volume_faces(faces)
        corners = faces.map { |face| face.vertices.map(&:position) }
        count = corners.sum(&:length)
        return 0.0 if count.zero?
        cx, cy, cz = %i[x y z].map do |axis|
          corners.sum { |points| points.sum(&axis) } / count.to_f
        end
        faces.zip(corners).sum(0.0) do |face, points|
          n = face.normal
          point = points.first
          (n.x * (point.x - cx) + n.y * (point.y - cy) + n.z * (point.z - cz)) *
            face.area / 3.0
        end
      end

      def self.describe_group(group, plan, opts)
        entities = group.entities
        volume_mm3 = group.instance_variable_get(:@loft_volume_mm3).to_f
        closed = group.instance_variable_get(:@loft_closed) == true
        payload = {
          "id" => group.entityID,
          "type" => "group",
          "volume_mm3" => volume_mm3,
          "bbox_mm" => F.world_bbox_mm(group),
          "faces" => logical_face_count(plan, opts),
          "edges" => M.edge_count(entities),
          "segments" => opts[:segments],
          "morphing" => plan[:morphing],
          "twist_deg_applied" => plan[:twist_deg_applied],
          "twist_axis" => plan[:axis_mm],
          "closed" => closed,
          "twisted" => plan[:twist_deg_applied].abs > 1e-9,
          "self_intersection_risk" => plan[:self_intersection_risk]
        }
        if plan[:self_intersection_risk]
          payload["warning"] =
            "self-intersection risk: |twist_deg|=#{plan[:twist_deg_applied].abs.round(3)} > " \
            "#{SELF_INTERSECTION_TWIST_DEG.to_i} and segments=#{opts[:segments]} < " \
            "#{SELF_INTERSECTION_SEGMENTS}; the loft may self-intersect"
        end
        payload
      end
    end
  end
end