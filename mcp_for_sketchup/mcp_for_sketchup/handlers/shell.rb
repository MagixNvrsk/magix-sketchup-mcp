# mcp_for_sketchup/mcp_for_sketchup/handlers/shell.rb
require_relative "../helpers/marker" unless defined?(MCPforSketchUp::Helpers::Marker)
require "json" unless defined?(JSON)

module MCPforSketchUp
  module Handlers
    # shell_entities v2: hollow a closed solid either by the vertical-extrusion
    # fast path (two horizontal cap loops) or by horizontal cross-sections.
    module Shell
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      G = MCPforSketchUp::Helpers::Geometry
      L = MCPforSketchUp::Handlers::Loft
      M = MCPforSketchUp::Helpers::Marker
      SE = MCPforSketchUp::Core::StructuredError

      CAP_VALUES = %w[closed ring open].freeze
      ALGORITHMS = %w[auto extrusion sections].freeze
      LEVELS_MIN = 6
      LEVELS_MAX = 64
      LEVELS_DEFAULT = 16
      VOLUME_TOLERANCE = 0.01
      LEGACY_TOLERANCE = 0.005
      SECTION_TOL = 1.0e-3
      PROBE_MM = 1.0e-4
      EXTEND_MM = 0.05
      SECTION_HINT = "split the solid or use extrusion algorithm"

      def self.shell_entities(params)
        model = E.active_model!
        O.run(model, "Shell") { shell_entities_impl(params) }
      end

      def self.shell_entities_impl(params)
        id = V.require_id(params, "entity_id")
        marker = M.enabled?(params)
        wall = parse_wall(params)
        bottom = optional_positive_number(params, "bottom_mm", wall)
        caps = parse_caps(params)
        caps, _ends = resolve_ends(params, caps, params.key?("caps") && !params["caps"].nil?)
        top_cap = caps["top"]
        bottom_cap = caps["bottom"]
        algorithm = V.optional_enum(params, "algorithm", ALGORITHMS, "auto")
        levels = V.optional_int_range(params, "levels", min: LEVELS_MIN, max: LEVELS_MAX,
                                      default: LEVELS_DEFAULT)
        open_z_param = optional_finite_number(params, "open_z")
        model = E.active_model!
        entity = E.find_deep!(id)
        unless entity.is_a?(Sketchup::Group)
          raise SE.new(-32602, "shell_entities supports closed Group solids only")
        end
        F.require_unshared!(entity, "entity #{id}")
        reject_nested_children!(entity, id)
        outer = G.shell_metrics(entity)
        unless outer[:closed] && outer[:volume_mm3].to_f > 0.0
          raise SE.new(-32602, "entity #{id} is not a closed solid")
        end
        ext = detect_extrusion(entity)
        resolved = resolve_algorithm(algorithm, ext)
        if resolved == "extrusion" && !ext
          raise SE.new(-32602, "entity #{id} is not a vertical extrusion along Z")
        end
        payload =
          if resolved == "extrusion"
            result = shell_by_extrusion(model, entity, ext, wall, bottom, caps,
                                        levels, open_z_param, outer,
                                        algorithm == "auto")
            result
          else
            shell_by_sections(model, entity, wall, bottom, caps, levels,
                              open_z_param, outer, algorithm == "auto")
          end
        if marker && payload.is_a?(Hash) && payload["id"]
          begin
            shell = E.find_deep!(payload["id"])
            marker_id = M.add(shell, model, enabled: true)
            payload["marker_edge"] = marker_id if marker_id
          rescue StandardError
            nil
          end
        end
        payload
      end

      # ===== parameter parsing =============================================

      def self.parse_wall(params)
        has_thickness = params.key?("thickness_mm")
        has_wall = params.key?("wall_mm")
        unless has_thickness || has_wall
          raise SE.new(-32602, "missing required field: thickness_mm (or wall_mm)")
        end
        t = has_thickness ? positive_number!(params["thickness_mm"], "thickness_mm") : nil
        w = has_wall ? positive_number!(params["wall_mm"], "wall_mm") : nil
        if t && w && (t - w).abs > 1.0e-9
          raise SE.new(-32602, "fields thickness_mm and wall_mm must match when both are given")
        end
        t || w
      end

      def self.positive_number!(value, name)
        unless value.is_a?(Numeric) && value.finite? && value > 0.0
          raise SE.new(-32602, "field #{name} must be a finite number > 0")
        end
        value.to_f
      end

      def self.optional_positive_number(params, key, default)
        return default unless params.key?(key)
        positive_number!(params[key], key)
      end

      def self.optional_finite_number(params, key)
        return nil unless params.key?(key)
        value = params[key]
        unless value.is_a?(Numeric) && value.finite?
          raise SE.new(-32602, "field #{key} must be a finite number")
        end
        value.to_f
      end

      def self.parse_caps(params)
        raw = params["caps"]
        top = "closed"
        bottom = "closed"
        unless raw.nil?
          raise SE.new(-32602, "field caps must be an object {top, bottom}") unless raw.is_a?(Hash)
          extra = raw.keys.map(&:to_s) - %w[top bottom]
          unless extra.empty?
            raise SE.new(-32602, "field caps has unknown keys: #{extra.join(', ')}")
          end
          top = raw.key?("top") ? raw["top"] : "closed"
          bottom = raw.key?("bottom") ? raw["bottom"] : "closed"
          [["top", top], ["bottom", bottom]].each do |name, value|
            unless value.is_a?(String) && CAP_VALUES.include?(value)
              raise SE.new(-32602,
                "field caps.#{name} must be one of #{CAP_VALUES.join('|')}, got #{value.inspect}")
            end
          end
        end
        { "top" => top, "bottom" => bottom }
      end

      # ends is a shorthand preset over the two caps:
      # caps -> closed/closed, rings -> ring/ring, open -> open/open.
      def self.resolve_ends(params, caps, caps_given)
        return [caps, ends_label(caps)] unless params.key?("ends")
        raw = params["ends"]
        unless raw.is_a?(String) && %w[caps rings open].include?(raw)
          raise SE.new(-32602,
            "field ends must be one of caps|rings|open, got #{raw.inspect}")
        end
        mapped = case raw
                 when "caps" then { "top" => "closed", "bottom" => "closed" }
                 when "rings" then { "top" => "ring", "bottom" => "ring" }
                 when "open" then { "top" => "open", "bottom" => "open" }
                 end
        if caps_given && caps != mapped
          raise SE.new(-32602,
            "fields ends=#{raw.inspect} and caps=#{caps.inspect} conflict")
        end
        [mapped, raw]
      end

      def self.ends_label(caps)
        return "rings" if caps["top"] == "ring" && caps["bottom"] == "ring"
        return "open" if caps["top"] == "open" && caps["bottom"] == "open"
        "caps"
      end

      def self.genus_for(closed, ring_ends)
        return nil unless closed
        ring_ends >= 2 ? 1 : 0
      end

      def self.resolve_algorithm(algorithm, ext)
        if algorithm == "extrusion"
          raise SE.new(-32602, "algorithm=extrusion requires a vertical extrusion along Z") unless ext
          "extrusion"
        elsif algorithm == "sections"
          "sections"
        elsif ext
          "extrusion"
        else
          "sections"
        end
      end

      def self.reject_nested_children!(entity, id)
        ents = E.entity_collection(entity)
        nested = ents.any? do |e|
          e.is_a?(Sketchup::Group) || (defined?(Sketchup::ComponentInstance) && e.is_a?(Sketchup::ComponentInstance))
        end
        raise SE.new(-32602, "entity #{id} has nested groups or components; shell_entities needs a single closed solid") if nested
      end

      # ===== extrusion detection / builder =================================

      # Returns {rings: [bottom_2d, top_2d], zmin:, zmax:} when entity is a
      # vertical extrusion with exactly two horizontal cap faces and vertical
      # side faces; nil otherwise.
      def self.detect_extrusion(entity)
        data = entity_faces_data(entity)
        return nil if data.empty?
        return nil if data.any? { |f| f[:loops].length > 1 }
        cap_faces = data.select { |f| f[:normal][2].abs > 0.9 }
        return nil if cap_faces.length < 2
        by_z = cap_faces.group_by { |f| face_z_value(f).round(4) }
        return nil unless by_z.keys.length == 2
        return nil unless by_z.values.all? { |arr| arr.length == 1 }
        sorted = by_z.keys.sort
        zmin, zmax = sorted
        return nil unless zmax - zmin > 1.0e-6
        data.each do |f|
          nz = f[:normal][2].abs
          if nz > 0.9
            z = face_z_value(f)
            return nil unless [zmin, zmax].any? { |zz| (z - zz).abs <= 1.0e-3 }
          elsif nz > 0.05
            return nil
          end
        end
        all_zs = data.flat_map { |f| f[:loops].flatten(1).map { |p| p[2] } }
        return nil unless all_zs.all? { |z| (z - zmin).abs <= 1.0e-3 || (z - zmax).abs <= 1.0e-3 }
        bottom_pts = by_z[zmin].first[:loops].first
        top_pts = by_z[zmax].first[:loops].first
        r0 = rings_from_loop(bottom_pts)
        r1 = rings_from_loop(top_pts)
        return nil unless r0 && r1
        return nil unless r0.length == r1.length
        n = r0.length
        best = nil
        best_cost = nil
        n.times do |shift|
          cost = 0.0
          n.times do |i|
            a = r0[i]
            b = r1[(i + shift) % n]
            cost += (a[0] - b[0])**2 + (a[1] - b[1])**2
          end
          if best_cost.nil? || cost < best_cost - 1.0e-12
            best_cost = cost
            best = shift
          end
        end
        r1 = r1.rotate(best) if best && best != 0
        # Strict vertical sides: corresponding bottom/top vertices share XY.
        n.times do |i|
          dx = r0[i][0] - r1[i][0]
          dy = r0[i][1] - r1[i][1]
          return nil if Math.hypot(dx, dy) > 1.0e-2
        end
        { rings: [r0, r1], zmin: zmin, zmax: zmax }
      rescue SE
        nil
      end

      def self.rings_from_loop(points)
        ring = points.map { |p| [p[0], p[1], 0.0] }
        ring = L.clean_ring_points(ring, "shell cap")
        ring = ring[0...-1] while ring.length > 3 && ring.first[0, 2] == ring.last[0, 2]
        return nil if ring.length < 3
        ring.reverse! if signed_area_2d(ring) < 0.0
        ring
      end

      def self.face_z_value(face_data)
        zs = face_data[:loops].flatten(1).map { |p| p[2] }
        zs.sum / zs.length.to_f
      end

      def self.extract_rings(entity, _thickness = nil)
        ext = detect_extrusion(entity)
        raise SE.new(-32602, "shell MVP supports only vertical extrusions along Z") unless ext
        [ext[:rings], ext[:zmin], ext[:zmax]]
      end

      def self.shell_by_extrusion(model, entity, ext, wall, bottom_mm, caps,
                                   levels, open_z_param, outer, auto_selected)
        top_cap = caps["top"]
        bottom_cap = caps["bottom"]
        zmin = ext[:zmin]
        zmax = ext[:zmax]
        outer_ring = ext[:rings][0]
        inner_ring = offset_ring(outer_ring, wall)
        warnings = []
        if top_cap == "closed" && !open_z_param.nil?
          raise SE.new(-32602, "open_z is only valid when caps.top is ring or open")
        end
        if top_cap != "closed"
          open_z = open_z_param.nil? ? zmax : open_z_param
          unless open_z > zmin + 1.0e-6 && open_z <= zmax + 1.0e-9
            raise SE.new(-32602, "field open_z must be in (#{zmin}, #{zmax}] mm for this solid")
          end
        else
          open_z = zmax
        end
        if open_z_param && top_cap != "closed" && open_z < zmin + 1.0e-6
          raise SE.new(-32602, "field open_z must be above the solid bottom #{zmin} mm")
        end
        if bottom_cap == "closed"
          cavity_bottom_z = zmin + bottom_mm
        else
          cavity_bottom_z = zmin
        end
        if top_cap == "closed"
          cavity_top_z = zmax - wall
          outer_top_z = zmax
        else
          cavity_top_z = open_z
          outer_top_z = open_z
        end
        if cavity_top_z <= cavity_bottom_z + 1.0e-6
          raise SE.new(-32602,
            "wall/bottom thickness is too large: cavity height #{cavity_top_z - cavity_bottom_z} mm")
        end
        if outer_top_z <= zmin + 1.0e-6
          raise SE.new(-32602, "open_z must be above the solid bottom #{zmin} mm")
        end
        closed_caps = top_cap != "open" && bottom_cap != "open"
        if top_cap == "closed" && bottom_cap == "closed"
          return build_extrusion_closed(model, entity, ext, wall, bottom_mm, caps, levels,
                                        outer, warnings, auto_selected)
        end
        ring_ends = [top_cap, bottom_cap].count("ring")
        unless closed_caps
          warnings << "open shell is not a solid"
        end
        area_outer = signed_area_2d(outer_ring).abs
        area_inner = signed_area_2d(inner_ring).abs
        outer_top_z = (top_cap == "closed") ? zmax : open_z
        outer_volume = area_outer * (outer_top_z - zmin)
        cavity_volume = area_inner * (cavity_top_z - cavity_bottom_z)
        expected = outer_volume - cavity_volume
        if expected <= 0.0
          raise SE.new(-32602, "shell wall volume is not positive for the requested thickness")
        end
        source_layer = entity.layer rescue nil
        source_material = entity.material rescue nil
        parent_entities = entity.parent.entities
        shell = parent_entities.add_group
        shell.name = "Shell_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        ents = shell.entities
        add_wall_faces(ents, outer_ring, zmin, outer_top_z, false)
        add_wall_faces(ents, inner_ring, cavity_bottom_z, cavity_top_z, true)
        if top_cap == "closed"
          add_cap_face(ents, outer_ring, zmax, 1.0)
          add_cap_face(ents, inner_ring, cavity_top_z, -1.0)
        elsif top_cap == "ring"
          add_annulus_faces(ents, outer_ring, inner_ring, outer_top_z, 1.0)
        end
        if bottom_cap == "closed"
          add_cap_face(ents, outer_ring, zmin, -1.0)
          add_cap_face(ents, inner_ring, cavity_bottom_z, 1.0)
        elsif bottom_cap == "ring"
          add_annulus_faces(ents, outer_ring, inner_ring, zmin, -1.0)
        end
        metrics = G.shell_metrics(shell)
        if closed_caps
          faces = ents.grep(Sketchup::Face)
          signed = L.signed_volume_faces(faces)
          faces.each(&:reverse!) if signed < 0.0
          metrics = G.shell_metrics(shell)
          unless metrics[:closed] && metrics[:volume_mm3].to_f > 0.0
            raise SE.new(-32603, "shell result is not a closed solid")
          end
          actual = metrics[:volume_mm3].to_f
          unless (actual - expected).abs / expected <= VOLUME_TOLERANCE
            raise SE.new(-32603,
              "shell wall volume mismatch: expected #{expected.round(1)} mm³, got #{actual.round(1)} mm³")
          end
          closed = true
        else
          actual = nil
          closed = false
        end
        genus = genus_for(closed, ring_ends)
        shell.layer = source_layer if source_layer
        shell.material = source_material if source_material
        entity.erase! if entity.valid? && entity.respond_to?(:erase!)
        write_shell_attributes(shell, actual, expected, wall, caps, ring_ends, genus,
                               closed, "extrusion", levels, false, cavity_volume,
                               outer_volume, expected)
        result_payload(shell, actual, expected, wall, closed, warnings, "extrusion",
                       levels, caps, ring_ends, genus, cavity_volume, outer_volume, false)
      end

      def self.build_extrusion_closed(model, entity, ext, wall, bottom_mm, caps, levels,
                                      outer, warnings, auto_selected)
        rings = ext[:rings]
        zmin = ext[:zmin]
        zmax = ext[:zmax]
        if (zmax - zmin) <= bottom_mm + wall + 1.0e-6
          raise SE.new(-32602,
            "thickness_mm #{wall} and bottom_mm #{bottom_mm} are too large for height #{zmax - zmin} mm")
        end
        inner_rings = rings.map { |ring| offset_ring(ring, wall) }
        inner_zmin = zmin + bottom_mm
        inner_zmax = zmax - wall
        inner = build_closed_group(model, inner_rings, inner_zmin, inner_zmax)
        inner_metrics = G.shell_metrics(inner)
        unless inner_metrics[:closed] && inner_metrics[:volume_mm3].to_f > 0.0
          safe_erase(inner)
          raise SE.new(-32603, "shell inner solid is not closed")
        end
        inner_volume = inner_metrics[:volume_mm3].to_f
        safe_erase(inner)
        outer_volume = outer[:volume_mm3].to_f
        expected = outer_volume - inner_volume
        if expected <= 0.0
          raise SE.new(-32602, "shell wall volume is not positive for the requested thickness")
        end
        source_layer = entity.layer rescue nil
        source_material = entity.material rescue nil
        parent_entities = entity.parent.entities
        shell = parent_entities.add_group
        add_solid_faces(shell.entities, rings, zmin, zmax, false)
        add_solid_faces(shell.entities, inner_rings, inner_zmin, inner_zmax, true)
        shell.name = "Shell_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        shell.layer = source_layer if source_layer
        shell.material = source_material if source_material
        entity.erase! if entity.valid? && entity.respond_to?(:erase!)
        metrics = G.shell_metrics(shell)
        unless metrics[:closed] && metrics[:volume_mm3].to_f > 0.0
          raise SE.new(-32603, "shell result is not a closed solid")
        end
        actual = metrics[:volume_mm3].to_f
        unless (actual - expected).abs / expected <= LEGACY_TOLERANCE
          raise SE.new(-32603,
            "shell wall volume mismatch: expected #{expected.round(1)} mm³, got #{actual.round(1)} mm³")
        end
        cavity_volume = inner_volume
        ring_ends = 0
        genus = 0
        write_shell_attributes(shell, actual, expected, wall, caps, ring_ends, genus,
                               true, "extrusion", levels, false, cavity_volume,
                               outer_volume, expected)
        result_payload(shell, actual, expected, wall, true, warnings, "extrusion",
                       levels, caps, ring_ends, genus, cavity_volume, outer_volume, false)
      end

      def self.build_closed_group(model, rings, zmin, zmax)
        group = model.active_entities.add_group
        add_solid_faces(group.entities, rings, zmin, zmax, false)
        group
      end

      def self.safe_erase(entity)
        entity.erase! if entity && entity.valid? && entity.respond_to?(:erase!)
      rescue StandardError
        nil
      end

      # ===== section algorithm =============================================

      def self.shell_by_sections(model, entity, wall, bottom_mm, caps, levels,
                                 open_z_param, outer, auto_selected)
        top_cap = caps["top"]
        bottom_cap = caps["bottom"]
        faces_data = entity_faces_data(entity)
        if faces_data.empty?
          raise SE.new(-32602, "entity has no faces for section algorithm")
        end
        if faces_data.any? { |f| f[:loops].length > 1 }
          raise SE.new(-32602,
            "section algorithm does not support faces with inner loops/holes; #{SECTION_HINT}")
        end
        all_zs = faces_data.flat_map { |f| f[:loops].flatten(1).map { |p| p[2] } }
        zmin_body = all_zs.min
        zmax_body = all_zs.max
        horizontal_zs = faces_data.select { |f| f[:normal][2].abs > 0.9 }
          .map { |f| face_z_value(f) }
        if top_cap == "closed" && !open_z_param.nil?
          raise SE.new(-32602, "open_z is only valid when caps.top is ring or open")
        end
        if top_cap != "closed"
          open_z = open_z_param.nil? ? zmax_body : open_z_param
          unless open_z > zmin_body + 1.0e-6 && open_z <= zmax_body + 1.0e-9
            raise SE.new(-32602,
              "field open_z must be in (#{zmin_body.round(3)}, #{zmax_body.round(3)}] mm for this solid")
          end
          if open_z_param.nil? && !horizontal_zs.any? { |z| (z - zmax_body).abs <= 1.0e-3 }
            raise SE.new(-32602,
              "top #{top_cap} needs a planar top face or an explicit open_z, and this body has no planar top at z=#{zmax_body.round(3)}; #{SECTION_HINT}")
          end
        else
          open_z = zmax_body
        end
        if bottom_cap != "closed"
          unless horizontal_zs.any? { |z| (z - zmin_body).abs <= 1.0e-3 }
            raise SE.new(-32602,
              "bottom #{bottom_cap} requires a planar bottom face at z=#{zmin_body.round(3)}; #{SECTION_HINT}")
          end
        end
        if bottom_cap == "closed"
          z_bottom = zmin_body + bottom_mm
        else
          z_bottom = zmin_body
        end
        z_top = top_cap == "closed" ? zmax_body - wall : open_z
        if z_top <= z_bottom + 1.0e-6
          raise SE.new(-32602,
            "cavity height is not positive: z_bottom=#{z_bottom.round(3)}, z_top=#{z_top.round(3)}")
        end
        step = (z_top - z_bottom) / levels.to_f
        level_zs = (0..levels).map { |i| i == levels ? z_top : z_bottom + step * i }
        outer_rings = level_zs.each_with_index.map do |z, idx|
          begin
            section_ring_at(faces_data, z, all_zs, horizontal_zs, step)
          rescue SE => e
            raise SE.new(-32602,
              "section level #{idx} at z=#{z.round(3)} mm: #{e.message}; #{SECTION_HINT}")
          end
        end
        common_n = outer_rings.map(&:length).max
        resampled = outer_rings.map { |ring| L.resample_ring(ring, common_n, "shell section") }
        aligned, _shifts, _total = L.align_rings_phases(resampled, common_n)
        inner_rings = aligned.each_with_index.map do |ring, idx|
          begin
            offset_ring(ring, wall).map { |p| [p[0], p[1], ring.first[2]] }
          rescue SE => e
            raise SE.new(-32602,
              "section level #{idx} at z=#{level_zs[idx].round(3)} mm: #{e.message}")
          end
        end
        stepped = stepped_inner_rings?(inner_rings, wall)
        warnings = []
        warnings << "algo=sections" if auto_selected
        if stepped
          warnings << "cavity stepped by levels; raise levels or use extrusion for smooth walls"
        end
        cavity_volume = cavity_volume_analytic(inner_rings)
        closed_caps = top_cap != "open" && bottom_cap != "open"
        unless closed_caps
          warnings << "open shell is not a solid"
        end
        ring_ends = [top_cap, bottom_cap].count("ring")
        if closed_caps && top_cap == "closed" && bottom_cap == "closed"
          return shell_sections_closed(entity, outer, aligned, inner_rings, wall, caps,
                                       levels, cavity_volume, warnings, stepped,
                                       ring_ends, auto_selected)
        end
        shell_sections_boolean(model, entity, outer, inner_rings, wall, caps, levels,
                               cavity_volume, warnings, stepped, ring_ends,
                               auto_selected, top_cap, bottom_cap, zmin_body, zmax_body, open_z)
      end

      def self.shell_sections_closed(entity, outer, outer_rings, inner_rings, wall, caps,
                                     levels, cavity_volume, warnings, stepped, ring_ends,
                                     auto_selected)
        shell = entity
        build_loft_faces_into(shell.entities, inner_rings, inward: true)
        L.weld_group_edges(shell.entities) if L.respond_to?(:weld_group_edges)
        metrics = G.shell_metrics(shell)
        unless metrics[:closed] && metrics[:volume_mm3].to_f > 0.0
          raise SE.new(-32603, "shell section cavity did not close the solid")
        end
        outer_volume = outer[:volume_mm3].to_f
        expected = outer_volume - cavity_volume
        actual = metrics[:volume_mm3].to_f
        if expected <= 0.0 || (actual - expected).abs / expected > VOLUME_TOLERANCE
          raise SE.new(-32603,
            "shell wall volume mismatch: expected #{expected.round(1)} mm³, got #{actual.round(1)} mm³")
        end
        shell.name = "Shell_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        genus = genus_for(true, ring_ends)
        write_shell_attributes(shell, actual, expected, wall, caps, ring_ends, genus,
                               true, "sections", levels, stepped, cavity_volume,
                               outer_volume, expected)
        result_payload(shell, actual, expected, wall, true, warnings, "sections",
                       levels, caps, ring_ends, genus, cavity_volume, outer_volume, stepped)
      end

      def self.shell_sections_boolean(model, entity, outer, inner_rings, wall, caps, levels,
                                      cavity_volume, warnings, stepped, ring_ends,
                                      auto_selected, top_cap, bottom_cap, zmin_body,
                                      zmax_body, open_z)
        source_layer = entity.layer rescue nil
        source_material = entity.material rescue nil
        parent_entities = entity.parent.entities
        closed_caps = top_cap != "open" && bottom_cap != "open"
        # Make a working copy so the source survives until every check passes.
        working = duplicate_entity(entity)
        outer_group = working
        outer_volume = G.shell_metrics(outer_group)[:volume_mm3].to_f
        if top_cap != "closed" && open_z < zmax_body - 1.0e-4
          bbox = F.world_bbox_mm(entity)
          cutter = make_trim_cutter(parent_entities, bbox, open_z, zmax_body)
          trimmed = cutter.subtract(working)
          safe_erase(cutter)
          safe_erase(working) unless working.equal?(trimmed)
          if trimmed.nil? || !trimmed.valid?
            raise SE.new(-32603, "top trim at open_z=#{open_z} mm failed")
          end
          outer_group = trimmed
          outer_metrics = G.shell_metrics(outer_group)
          unless outer_metrics[:closed] && outer_metrics[:volume_mm3].to_f > 0.0
            raise SE.new(-32603, "trimmed outer body at open_z=#{open_z} mm is not closed")
          end
          outer_volume = outer_metrics[:volume_mm3].to_f
        end
        # Cutter rings: extend through an open/ring end by EXTEND_MM so the
        # boolean opens that end instead of leaving a closed cap.
        cutter_rings = inner_rings.map(&:dup)
        if top_cap != "closed"
          top_ring = cutter_rings.last
          cutter_rings << top_ring.map { |p| [p[0], p[1], p[2] + EXTEND_MM] }
        end
        if bottom_cap != "closed"
          bottom_ring = cutter_rings.first
          cutter_rings.unshift(bottom_ring.map { |p| [p[0], p[1], p[2] - EXTEND_MM] })
        end
        cutter = parent_entities.add_group
        cutter.name = "ShellCavityTemp"
        build_loft_faces_into(cutter.entities, cutter_rings, inward: false)
        L.weld_group_edges(cutter.entities) if L.respond_to?(:weld_group_edges)
        cutter_metrics = G.shell_metrics(cutter)
        unless cutter_metrics[:closed] && cutter_metrics[:volume_mm3].to_f > 0.0
          raise SE.new(-32603, "cavity cutter is not a closed positive-volume solid")
        end
        result = cutter.subtract(outer_group)
        safe_erase(cutter)
        safe_erase(outer_group) unless outer_group.equal?(result)
        if result.nil? || !result.valid?
          raise SE.new(-32603, "boolean difference failed for the section cavity")
        end
        if top_cap == "open"
          erase_plane_faces(result, open_z)
        end
        if bottom_cap == "open"
          erase_plane_faces(result, zmin_body)
        end
        metrics = G.shell_metrics(result)
        expected = outer_volume - cavity_volume
        if expected <= 0.0
          raise SE.new(-32602, "shell wall volume is not positive for the requested thickness")
        end
        if closed_caps
          unless metrics[:closed] && metrics[:volume_mm3].to_f > 0.0
            raise SE.new(-32603, "shell result is not a closed solid")
          end
          actual = metrics[:volume_mm3].to_f
          unless (actual - expected).abs / expected <= VOLUME_TOLERANCE
            raise SE.new(-32603,
              "shell wall volume mismatch: expected #{expected.round(1)} mm³, got #{actual.round(1)} mm³")
          end
          closed = true
        else
          actual = nil
          closed = false
          if metrics[:closed]
            raise SE.new(-32603, "open shell unexpectedly remained closed")
          end
        end
        result.name = "Shell_#{Time.now.strftime('%Y%m%d_%H%M%S_%L')}"
        result.layer = source_layer if source_layer
        result.material = source_material if source_material
        entity.erase! if entity.valid? && entity.respond_to?(:erase!)
        genus = genus_for(closed, ring_ends)
        write_shell_attributes(result, actual, expected, wall, caps, ring_ends, genus,
                               closed, "sections", levels, stepped, cavity_volume,
                               outer_volume, expected)
        result_payload(result, actual, expected, wall, closed, warnings, "sections",
                       levels, caps, ring_ends, genus, cavity_volume, outer_volume, stepped)
      end

      def self.duplicate_entity(entity)
        parent = entity.parent.entities
        parent.add_instance(entity.definition, entity.transformation)
      end

      def self.make_trim_cutter(parent_entities, bbox_mm, z_from_mm, z_to_mm)
        minx = bbox_mm["min"][0] - 1000.0
        miny = bbox_mm["min"][1] - 1000.0
        maxx = bbox_mm["max"][0] + 1000.0
        maxy = bbox_mm["max"][1] + 1000.0
        height = [z_to_mm + 1000.0 - z_from_mm, 1.0].max
        G.make_box(parent_entities, U.mm_to_inch(minx), U.mm_to_inch(miny),
                   U.mm_to_inch(z_from_mm), U.mm_to_inch(maxx - minx),
                   U.mm_to_inch(maxy - miny), U.mm_to_inch(height))
      end

      def self.erase_plane_faces(entity, z_plane_mm)
        ents = E.entity_collection(entity)
        xform = entity.respond_to?(:transformation) ? entity.transformation : nil
        ents.grep(Sketchup::Face).each do |face|
          loops = face.loops
          loops.flat_map(&:vertices).map { |v| world_point(v.position, xform) }
          zs = loops.flat_map(&:vertices).map { |v| world_point(v.position, xform)[2] }
          next if zs.empty?
          next unless zs.all? { |z| (z - z_plane_mm).abs <= 1.0e-3 }
          n = world_normal(face.normal, xform)
          next if n[2].abs <= 0.9
          face.erase! if face.respond_to?(:erase!) && face.valid?
        end
      end

      # ===== pure section geometry =========================================

      def self.entity_faces_data(entity)
        xform = entity.respond_to?(:transformation) ? entity.transformation : nil
        ents = E.entity_collection(entity)
        ents.grep(Sketchup::Face).map do |face|
          loops = face.loops.map do |loop|
            loop.vertices.map { |v| world_point(v.position, xform) }
          end
          {
            loops: loops,
            normal: world_normal(face.normal, xform),
            face: face
          }
        end
      end

      def self.world_point(point, xform)
        p = xform ? (xform * point) : point
        [U.inch_to_mm(p.x), U.inch_to_mm(p.y), U.inch_to_mm(p.z)]
      end

      def self.world_normal(vector, xform)
        v = xform ? (xform * vector) : vector
        x = v.x.to_f
        y = v.y.to_f
        z = v.z.to_f
        len = Math.sqrt(x * x + y * y + z * z)
        len > 1.0e-12 ? [x / len, y / len, z / len] : [0.0, 0.0, 0.0]
      end

      # Pure: returns an array of 2D contours for the horizontal plane z=zq.
      # Raises StructuredError -32602 when the contour is invalid/non-unique.
      def self.section_contours_at(faces_data, zq, tol = SECTION_TOL)
        segments = []
        faces_data.each do |f|
          next unless f[:loops] && f[:loops].length == 1
          pts = f[:loops].first
          crossings = []
          pts.each_with_index do |a, i|
            b = pts[(i + 1) % pts.length]
            za = a[2]
            zb = b[2]
            da = za - zq
            db = zb - zq
            next if da.abs <= 1.0e-12 && db.abs <= 1.0e-12
            next if da * db >= 0.0
            t = (zq - za) / (zb - za)
            crossings << [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
          end
          if crossings.length.odd?
            raise SE.new(-32602,
              "section plane at z=#{zq.round(4)} mm touches a vertex or edge; use a nearby plane")
          end
          crossings.each_slice(2) do |p1, p2|
            next if p1.nil? || p2.nil?
            segments << [p1, p2]
          end
        end
        return [] if segments.empty?
        contours = assemble_contours(segments, tol)
        contours
      end

      def self.assemble_contours(segments, tol = SECTION_TOL)
        vertices = []
        adj = {}
        find_vertex = lambda do |pt|
          vertices.each_with_index do |v, i|
            return i if Math.hypot(v[0] - pt[0], v[1] - pt[1]) <= tol
          end
          vertices << pt
          vertices.length - 1
        end
        segments.each do |a, b|
          ia = find_vertex.call(a)
          ib = find_vertex.call(b)
          next if ia == ib
          adj[ia] ||= []
          adj[ib] ||= []
          next if adj[ia].include?(ib)
          adj[ia] << ib
          adj[ib] << ia
        end
        if adj.empty?
          raise SE.new(-32602, "section contour is empty")
        end
        unless adj.values.all? { |neighbors| neighbors.length == 2 }
          raise SE.new(-32602, "section contour is not a closed simple loop (non-manifold crossing)")
        end
        used = {}
        cycles = []
        adj.keys.each do |start|
          next if used[start]
          cycle = []
          prev = nil
          curr = start
          guard = 0
          loop do
            used[curr] = true
            cycle << vertices[curr]
            neighbors = adj[curr]
            nxt = neighbors.find { |v| v != prev }
            nxt = neighbors.first if nxt.nil?
            prev, curr = curr, nxt
            guard += 1
            break if curr == start
            raise SE.new(-32602, "section contour walk did not close") if guard > vertices.length + 2
          end
          cycles << cycle
        end
        raise SE.new(-32602, "multiple contours in section (hole or split body); #{SECTION_HINT}") if cycles.length > 1
        cycles
      end

      def self.section_ring_at(faces_data, z_exact, all_zs, horizontal_zs, step)
        near = lambda do |z, list, eps|
          list.any? { |v| (v - z).abs <= eps }
        end
        safe = !near.call(z_exact, all_zs, PROBE_MM) &&
               !near.call(z_exact, horizontal_zs, PROBE_MM)
        delta = [PROBE_MM, step.to_f.abs * 1.0e-4].max
        candidates = safe ? [z_exact] : []
        candidates << z_exact + delta
        candidates << z_exact - delta
        last_error = nil
        candidates.each do |zq|
          begin
            contours = section_contours_at(faces_data, zq)
            next if contours.empty?
            contour = contours.first
            cleaned = clean_polygon_2d(contour, z_exact)
            return cleaned
          rescue SE => e
            # Multiple contours/non-convex/ambiguous at a shifted plane is a
            # real rejection unless this was the offset probe.
            if zq == z_exact || e.message.include?("multiple contours") ||
               e.message.include?("not convex")
              raise
            end
            last_error = e
          end
        end
        raise(last_error || SE.new(-32602, "section plane produced no contour"))
      end

      def self.clean_polygon_2d(points, z_exact)
        pts = points.map { |p| [p[0].to_f, p[1].to_f] }
        changed = true
        while changed
          changed = false
          pts = pts.each_with_index.reject do |_p, i|
            prev = pts[(i - 1) % pts.length]
            nxt = pts[(i + 1) % pts.length]
            Math.hypot(pts[i][0] - prev[0], pts[i][1] - prev[1]) <= 1.0e-6 ||
              Math.hypot(pts[i][0] - nxt[0], pts[i][1] - nxt[1]) <= 1.0e-6
          end.map(&:first)
          n = pts.length
          break if n < 3
          kept = []
          n.times do |i|
            a = pts[(i - 1) % n]
            b = pts[i]
            c = pts[(i + 1) % n]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            len1 = Math.hypot(b[0] - a[0], b[1] - a[1])
            len2 = Math.hypot(c[0] - b[0], c[1] - b[1])
            if len1 > 1.0e-9 && len2 > 1.0e-9 && cross.abs <= 1.0e-8 * len1 * len2
              changed = true
              next
            end
            kept << b
          end
          pts = kept
        end
        if pts.length < 3
          raise SE.new(-32602, "section contour has fewer than 3 vertices")
        end
        area = signed_area_2d(pts)
        raise SE.new(-32602, "section contour is degenerate (zero area)") if area.abs <= 1.0e-9
        pts.reverse! if area < 0.0
        unless convex_polygon_2d?(pts)
          raise SE.new(-32602, "section contour is not convex; #{SECTION_HINT}")
        end
        pts.map { |p| [p[0], p[1], z_exact] }
      end

      def self.convex_polygon_2d?(pts)
        n = pts.length
        n.times do |i|
          a = pts[i]
          b = pts[(i + 1) % n]
          c = pts[(i + 2) % n]
          cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
          return false if cross < -1.0e-7
        end
        true
      end

      def self.stepped_inner_rings?(inner_rings, wall)
        (0...(inner_rings.length - 1)).any? do |i|
          a = inner_rings[i]
          b = inner_rings[i + 1]
          next false unless a.length == b.length
          max_d = a.each_with_index.map do |p, j|
            Math.hypot(b[j][0] - p[0], b[j][1] - p[1])
          end.max
          max_d > wall * 0.5 + 1.0e-9
        end
      end

      def self.cavity_volume_analytic(rings)
        (0...(rings.length - 1)).sum do |i|
          a = rings[i]
          b = rings[i + 1]
          dz = (b.first[2] - a.first[2]).abs
          a0 = signed_area_2d(a).abs
          a1 = signed_area_2d(b).abs
          dz / 3.0 * (a0 + a1 + Math.sqrt(a0 * a1))
        end
      end

      # ===== SketchUp face builders ========================================

      def self.pt3_mm(x, y, z)
        Geom::Point3d.new(U.mm_to_inch(x), U.mm_to_inch(y), U.mm_to_inch(z))
      end

      def self.to3d(p, z)
        pt3_mm(p[0], p[1], z)
      end

      def self.add_oriented_face(ents, pts_mm, normal_mm)
        face = ents.add_face(pts_mm.map { |p| pt3_mm(p[0], p[1], p[2]) })
        raise SE.new(-32603, "shell face could not be created") if face.nil?
        want = Geom::Vector3d.new(normal_mm[0], normal_mm[1], normal_mm[2])
        face.reverse! if face.normal.dot(want) < 0.0
        face
      end

      def self.add_wall_faces(ents, ring, z_bottom, z_top, inward)
        n = ring.length
        n.times do |i|
          j = (i + 1) % n
          a = [ring[i][0], ring[i][1], z_bottom]
          b = [ring[j][0], ring[j][1], z_bottom]
          c = [ring[j][0], ring[j][1], z_top]
          d = [ring[i][0], ring[i][1], z_top]
          order = inward ? [a, d, c, b] : [a, b, c, d]
          normal = cross3(sub3(order[1], order[0]), sub3(order[2], order[0]))
          add_oriented_face(ents, order, normal)
        end
      end

      def self.add_cap_face(ents, ring, z, normal_z)
        pts = ring.map { |p| [p[0], p[1], z] }
        pts = pts.reverse if normal_z < 0.0
        add_oriented_face(ents, pts, [0.0, 0.0, normal_z])
      end

      def self.add_annulus_faces(ents, outer, inner, z, normal_z)
        n = outer.length
        n.times do |i|
          j = (i + 1) % n
          pts =
            if normal_z > 0.0
              [[outer[i][0], outer[i][1], z], [outer[j][0], outer[j][1], z],
               [inner[j][0], inner[j][1], z], [inner[i][0], inner[i][1], z]]
            else
              [[outer[i][0], outer[i][1], z], [inner[i][0], inner[i][1], z],
               [inner[j][0], inner[j][1], z], [outer[j][0], outer[j][1], z]]
            end
          add_oriented_face(ents, pts, [0.0, 0.0, normal_z])
        end
      end

      def self.sub3(a, b)
        [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
      end

      def self.cross3(a, b)
        [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
      end

      # Builds a closed lofted shell directly into `ents`. Used for the inner
      # cavity shell (inward: true) and for temporary boolean cutters.
      def self.build_loft_faces_into(ents, rings, inward: false)
        return if rings.length < 2
        segments = rings.first.length
        before = ents.grep(Sketchup::Face).map(&:entityID)
        rings_in = rings.map do |ring|
          ring.map { |point| point.map { |v| U.mm_to_inch(v) } }
        end
        mesh = Geom::PolygonMesh.new(rings_in.length * segments)
        indices = rings_in.map do |ring|
          ring.map { |pt| mesh.add_point(Geom::Point3d.new(*pt)) }
        end
        (0...(rings_in.length - 1)).each do |i|
          lower = indices[i]
          upper = indices[i + 1]
          lower_pts = rings_in[i]
          upper_pts = rings_in[i + 1]
          segments.times do |k|
            nk = (k + 1) % segments
            quad = [lower_pts[k], lower_pts[nk], upper_pts[nk], upper_pts[k]]
            if L.planar_quad?(quad)
              mesh.add_polygon(lower[k], lower[nk], upper[nk], upper[k])
            else
              mesh.add_polygon(lower[k], lower[nk], upper[nk])
              mesh.add_polygon(lower[k], upper[nk], upper[k])
            end
          end
        end
        filled = ents.fill_from_mesh(mesh, true, 0)
        raise SE.new(-32603, "shell cavity mesh could not be created") unless filled
        bottom = ents.add_face(rings_in.first.reverse)
        top = ents.add_face(rings_in.last)
        raise SE.new(-32603, "shell cavity caps could not be created") if bottom.nil? || top.nil?
        new_faces = ents.grep(Sketchup::Face).reject { |f| before.include?(f.entityID) }
        signed = L.signed_volume_faces(new_faces)
        if inward
          new_faces.each(&:reverse!) if signed > 0.0
        else
          new_faces.each(&:reverse!) if signed < 0.0
        end
        new_faces
      end

      # Legacy flat-face builders (kept for extrusion closed/closed parity).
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

      # ===== offset helpers =================================================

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
        # An inward offset past the inradius mirrors individual edges even when
        # the resulting vertices still trace a small polygon; reject any edge
        # whose direction reversed relative to the source ring.
        n.times do |i|
          j = (i + 1) % n
          orig_x = ring[j][0] - ring[i][0]
          orig_y = ring[j][1] - ring[i][1]
          off_x = out[j][0] - out[i][0]
          off_y = out[j][1] - out[i][1]
          if orig_x * off_x + orig_y * off_y <= 0.0
            raise SE.new(-32602,
              "offset for thickness #{t} mm collapses or reverses the profile")
          end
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

      # ===== result / attributes ============================================

      def self.write_shell_attributes(shell, actual, expected, wall, caps, ring_ends,
                                      genus, closed, algorithm, levels, stepped,
                                      cavity_volume, outer_volume, expected_wall)
        return unless shell.respond_to?(:set_attribute)
        shell.set_attribute("MCPforSketchUp_Shell", "volume_mm3", actual) unless actual.nil?
        shell.set_attribute("MCPforSketchUp_Shell", "wall_volume_mm3", expected)
        shell.set_attribute("MCPforSketchUp_Shell", "thickness_mm", wall.to_f)
        shell.set_attribute("MCPforSketchUp_Shell", "wall_mm", wall.to_f)
        shell.set_attribute("MCPforSketchUp_Shell", "expected_wall_volume_mm3", expected_wall)
        shell.set_attribute("MCPforSketchUp_Shell", "closed", closed)
        shell.set_attribute("MCPforSketchUp_Shell", "caps_json", JSON.generate(caps))
        shell.set_attribute("MCPforSketchUp_Shell", "ends", ends_label(caps))
        shell.set_attribute("MCPforSketchUp_Shell", "ring_ends", ring_ends)
        shell.set_attribute("MCPforSketchUp_Shell", "genus", genus) unless genus.nil?
        shell.set_attribute("MCPforSketchUp_Shell", "algorithm", algorithm)
        shell.set_attribute("MCPforSketchUp_Shell", "levels", levels)
        shell.set_attribute("MCPforSketchUp_Shell", "stepped", stepped)
        shell.set_attribute("MCPforSketchUp_Shell", "cavity_volume_mm3", cavity_volume)
        shell.set_attribute("MCPforSketchUp_Shell", "volume_outer_mm3", outer_volume)
      end

      def self.result_payload(shell, actual, expected, wall, closed, warnings, algorithm,
                              levels, caps, ring_ends, genus, cavity_volume,
                              outer_volume, stepped)
        {
          "id" => shell.entityID, "type" => "group",
          "volume_mm3" => actual,
          "wall_volume_mm3" => expected,
          "thickness_mm" => wall.to_f,
          "bbox_mm" => F.world_bbox_mm(shell),
          "closed" => closed,
          "warnings" => warnings,
          "algorithm" => algorithm,
          "levels" => levels,
          "ends" => ends_label(caps),
          "caps" => caps,
          "ring_ends" => ring_ends,
          "genus" => genus,
          "cavity_volume_mm3" => cavity_volume,
          "volume_outer_mm3" => outer_volume,
          "stepped" => stepped
        }
      end
    end
  end
end