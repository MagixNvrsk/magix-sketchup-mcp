# mcp_for_sketchup/mcp_for_sketchup/handlers/build_scene.rb
require "json" unless defined?(JSON)
require "digest" unless defined?(Digest)

module MCPforSketchUp
  module Handlers
    # build_scene: compile a declarative scene-spec-v1 JSON into SketchUp groups.
    module Build_scene
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      G = MCPforSketchUp::Helpers::Geometry
      SE = MCPforSketchUp::Core::StructuredError

      ARCHETYPES = %w[box rect_box cylinder ellipsoid panel board_deck stone_blocks
                      glazing tree bush rock pot_plant slab].freeze
      CONTAINERS = %w[group array].freeze
      MAX_DEPTH = 8
      MAX_EXPANDED = 5000
      MAX_ARRAY_COUNT = 256
      ATTR = "MCPforSketchUp_Scene".freeze
      MODES = %w[append replace].freeze

      def self.build_scene(params)
        model = E.active_model!
        mode = V.optional_enum(params, "mode", MODES, "append")
        root_name = params.key?("root_name") && !params["root_name"].nil? ? V.require_string(params, "root_name") : nil
        t_parse = monotonic_now
        spec = load_spec(params)
        parse_ms = (monotonic_now - t_parse) * 1000.0
        t_validate = monotonic_now
        errors, warnings, expanded = validate_spec(spec)
        unless errors.empty?
          raise SE.new(-32602, "invalid scene spec: #{errors.first(8).join('; ')}")
        end
        validate_ms = (monotonic_now - t_validate) * 1000.0
        O.run(model, "Build Scene") do
          t_build = monotonic_now
          result = build_impl(model, spec, mode, root_name, warnings, expanded, parse_ms)
          build_ms = (monotonic_now - t_build) * 1000.0
          result["validate_ms"] = validate_ms.round(3)
          result["build_ms"] = build_ms.round(3)
          root = E.find_deep!(result["root_id"])
          if root.respond_to?(:set_attribute)
            digest = Digest::SHA256.hexdigest(JSON.generate(spec))
            root.set_attribute(ATTR, "spec_version", 1)
            root.set_attribute(ATTR, "spec_hash", digest)
            root.set_attribute(ATTR, "root_name", result["root_name"])
            root.set_attribute(ATTR, "scene_name", spec.dig("scene", "name").to_s)
            root.set_attribute(ATTR, "node_count", result.dig("stats", "nodes"))
            root.set_attribute(ATTR, "build_ms", build_ms.round(3))
          end
          result
        end
      end

      def self.monotonic_now
        Process.clock_gettime(Process::CLOCK_MONOTONIC)
      end

      def self.load_spec(params)
        has_spec = params.key?("spec") && !params["spec"].nil?
        has_path = params.key?("spec_path") && !params["spec_path"].nil?
        unless has_spec ^ has_path
          raise SE.new(-32602, "build_scene needs exactly one of spec (inline object) or spec_path")
        end
        return params["spec"] if has_spec
        path = V.require_string(params, "spec_path")
        expanded = File.expand_path(path)
        roots = [Dir.pwd, ENV["SKETCHUP_MCP_SCENE_ROOT"]].compact.map { |p| File.expand_path(p) }
        unless roots.any? { |root| expanded == root || expanded.start_with?(root + File::SEPARATOR) }
          raise SE.new(-32602, "spec_path must stay inside the allowed workspace root (#{roots.join(', ')})")
        end
        raise SE.new(-32602, "spec_path not found: #{path}") unless File.file?(expanded)
        begin
          JSON.parse(File.read(expanded, encoding: "UTF-8"))
        rescue JSON::ParserError => e
          raise SE.new(-32602, "spec_path is not valid JSON: #{e.message}")
        end
      end

      # ===== pure spec validation ===========================================

      def self.validate_spec(spec)
        errors = []
        warnings = []
        unless spec.is_a?(Hash)
          return [["spec must be a JSON object"], warnings, 0]
        end
        errors << "spec_version must be 1" unless spec["spec_version"] == 1
        scene = spec["scene"]
        unless scene.is_a?(Hash)
          errors << "scene must be an object"
          scene = {}
        else
          errors << "scene.name must be a non-empty string" unless scene["name"].is_a?(String) && !scene["name"].strip.empty?
          errors << "scene.units must be 'mm'" unless scene.fetch("units", "mm") == "mm"
          if scene.key?("seed") && !scene["seed"].is_a?(Integer)
            errors << "scene.seed must be an integer"
          end
        end
        materials = spec.fetch("materials", [])
        unless materials.is_a?(Array)
          errors << "materials must be an array"
          materials = []
        end
        mat_names = {}
        materials.each_with_index do |mat, i|
          unless mat.is_a?(Hash)
            errors << "materials[#{i}] must be an object"
            next
          end
          name = mat["name"]
          if !name.is_a?(String) || name.strip.empty?
            errors << "materials[#{i}].name must be a non-empty string"
          elsif mat_names.key?(name)
            errors << "duplicate material name: #{name}"
          else
            mat_names[name] = true
          end
          color = mat["color"]
          unless color.is_a?(Array) && [3, 4].include?(color.length) &&
                 color.all? { |c| c.is_a?(Numeric) && c.finite? && c >= 0 && c <= 255 }
            errors << "materials[#{i}].color must be [r,g,b] or [r,g,b,a] in 0..255"
          end
          if mat.key?("alpha") && !(mat["alpha"].is_a?(Numeric) && mat["alpha"].finite?)
            errors << "materials[#{i}].alpha must be finite"
          end
        end
        nodes = spec["nodes"]
        unless nodes.is_a?(Array) && !nodes.empty?
          errors << "nodes must be a non-empty array"
          return [errors, warnings, 0]
        end
        ids = {}
        nodes.each_with_index do |node, i|
          unless node.is_a?(Hash)
            errors << "nodes[#{i}] must be an object"
            next
          end
          nid = node["id"]
          if !nid.is_a?(String) || nid.strip.empty?
            errors << "nodes[#{i}].id must be a non-empty string"
            next
          end
          if ids.key?(nid)
            errors << "duplicate node id: #{nid}"
            next
          end
          ids[nid] = node
        end
        all_ids = nodes.select { |n| n.is_a?(Hash) && n["id"].is_a?(String) }.map { |n| n["id"] }
        ids.each do |nid, node|
          ntype = node["type"]
          unless ntype.is_a?(String) && (ARCHETYPES.include?(ntype) || CONTAINERS.include?(ntype))
            errors << "node #{nid} has unknown archetype/type: #{ntype.inspect}"
          end
          params = node.fetch("params", {})
          errors << "#{nid}.params must be an object" unless params.is_a?(Hash)
          params = {} unless params.is_a?(Hash)
          if node.key?("position") && !vec3_finite?(node["position"])
            errors << "#{nid}.position must be [x,y,z] finite numbers"
          end
          if node.key?("rotation") && !vec3_finite?(node["rotation"])
            errors << "#{nid}.rotation must be [rx,ry,rz] finite numbers"
          end
          if node.key?("scale")
            sc = node["scale"]
            vals = sc.is_a?(Numeric) ? [sc] : sc
            unless vals.is_a?(Array) && [1, 3].include?(vals.length) &&
                   vals.all? { |v| v.is_a?(Numeric) && v.finite? && v > 0 }
              errors << "#{nid}.scale must be a number or [sx,sy,sz] > 0"
            end
          end
          if node["parent"] && (!node["parent"].is_a?(String) || !all_ids.include?(node["parent"]))
            errors << "#{nid}.parent references unknown node: #{node['parent'].inspect}"
          end
          if ntype == "array"
            count = params.fetch("count", 1)
            if !count.is_a?(Integer) || count < 1
              errors << "#{nid}.params.count must be an integer >= 1"
            elsif count > MAX_ARRAY_COUNT
              errors << "#{nid}.params.count #{count} exceeds #{MAX_ARRAY_COUNT}"
            end
            arch = params["archetype"]
            errors << "#{nid}.params.archetype must be a known archetype" unless ARCHETYPES.include?(arch)
          end
        end
        roots = ids.keys.select { |nid| ids[nid]["parent"].nil? }
        errors << "exactly one root node is required, got #{roots.length}" unless roots.length == 1
        ids.each_key do |nid|
          seen = {}
          cur = nid
          depth = 0
          while cur
            if seen[cur]
              errors << "cycle in parent chain at #{nid}"
              break
            end
            seen[cur] = true
            cur = ids[cur]["parent"]
            depth += 1
            if depth > MAX_DEPTH
              errors << "node #{nid} exceeds max depth #{MAX_DEPTH}"
              break
            end
          end
        end
        ids.each do |nid, node|
          if node["parent"].nil?
            unless node["tag"].is_a?(String) && !node["tag"].strip.empty?
              errors << "root node #{nid} requires a non-empty tag"
            end
          else
            tag = node["tag"]
            unless [nil, "", "Layer0", "Untagged", "Тег"].include?(tag)
              errors << "child node #{nid} must stay on Layer0 (tag on parent only)"
            end
          end
        end
        expanded = ids.length + ids.values.count { |n| n["type"] == "array" } * 0
        ids.each_value do |node|
          next unless node["type"] == "array"
          expanded += node.fetch("params", {}).fetch("count", 1).to_i
        end
        errors << "expanded node count #{expanded} exceeds limit #{MAX_EXPANDED}" if expanded > MAX_EXPANDED
        [errors, warnings, expanded]
      end

      def self.vec3_finite?(value)
        value.is_a?(Array) && value.length == 3 &&
          value.all? { |v| v.is_a?(Numeric) && v.finite? }
      end

      # ===== build ===========================================================

      def self.build_impl(model, spec, mode, root_name, warnings, expanded, parse_ms)
        scene_name = spec["scene"]["name"].to_s
        applied_root = root_name || scene_name
        counts = Hash.new(0)
        materials_by_name = {}
        materials_used = []
        validate_and_prepare_materials(model, spec.fetch("materials", []), materials_by_name, materials_used)
        nodes = spec["nodes"]
        ids = {}
        nodes.each { |n| ids[n["id"]] = n }
        root_node = ids.values.find { |n| n["parent"].nil? }
        if mode == "replace"
          parent_entities = model.active_entities
          parent_entities.to_a.each do |ent|
            next unless ent.is_a?(Sketchup::Group)
            next unless ent.respond_to?(:get_attribute) && ent.get_attribute(ATTR, "root_name") == applied_root
            ent.erase! if ent.valid?
          end
        end
        children = Hash.new { |h, k| h[k] = [] }
        nodes.each { |n| children[n["parent"]] << n if n["parent"] }
        root = build_node(model.active_entities, root_node, nil, applied_root, children, materials_by_name,
                          counts, warnings, model)
        root.name = applied_root
        array_extra = nodes.select { |n| n["type"] == "array" }.sum { |n| n.fetch("params", {}).fetch("count", 1).to_i }
        node_count = nodes.length + array_extra
        groups = count_groups(root)
        faces = count_faces(root)
        edges = count_edges(root)
        {
          "root_id" => root.entityID, "root_name" => applied_root,
          "counts_by_type" => counts, "groups" => groups, "components" => 0,
          "faces" => faces, "edges" => edges, "materials" => materials_used,
          "parse_ms" => parse_ms.round(3), "validate_ms" => 0.0, "build_ms" => 0.0,
          "warnings" => warnings,
          "stats" => { "spec_version" => 1, "nodes" => node_count, "expanded_nodes" => expanded }
        }
      end

      def self.validate_and_prepare_materials(model, specs, by_name, used)
        specs.each do |mat|
          name = mat["name"]
          color = mat["color"]
          alpha = mat["alpha"] || (color[3] ? color[3] / 255.0 : 1.0)
          rgb = color.first(3).map { |c| c.round.to_i }
          existing = model.materials[name]
          if existing
            c = existing.color
            actual_rgb = [c.red, c.green, c.blue]
            actual_alpha = existing.respond_to?(:alpha) ? existing.alpha.to_f : 1.0
            if actual_rgb != rgb || (actual_alpha - alpha.to_f).abs > 0.02
              raise SE.new(-32602,
                "material #{name.inspect} already exists with a different color/alpha")
            end
            by_name[name] = existing
          else
            m = model.materials.add(name)
            m.color = Sketchup::Color.new(*rgb)
            m.alpha = alpha.to_f if m.respond_to?(:alpha=)
            by_name[name] = m
          end
          used << name
        end
      end

      def self.build_node(parent_entities, node, parent_id, applied_root, children, materials, counts, warnings, model)
        ntype = node["type"]
        params = node.fetch("params", {})
        group = parent_entities.add_group
        group.name = node["id"]
        apply_transform(group, node)
        apply_tag(model, group, node["tag"])
        mat_name = params["material"] || node["material"]
        group.material = materials[mat_name] if mat_name && materials[mat_name]
        counts[ntype] += 1
        if ARCHETYPES.include?(ntype)
          build_archetype(group.entities, ntype, params)
        elsif ntype == "array"
          arch = params["archetype"]
          count = params.fetch("count", 1).to_i
          axis = params.fetch("axis", "x").to_s
          spacing = params.fetch("spacing", 1000.0).to_f
          sub_params = params.fetch("sub_params", params.fetch("params", {}))
          sub_params = {} unless sub_params.is_a?(Hash)
          count.times do |i|
            child = group.entities.add_group
            child.name = "#{node['id']}/#{i}"
            offset = axis == "y" ? [0.0, spacing * i, 0.0] : (axis == "z" ? [0.0, 0.0, spacing * i] : [spacing * i, 0.0, 0.0])
            child.transform!(Geom::Transformation.translation(Geom::Vector3d.new(
              U.mm_to_inch(offset[0]), U.mm_to_inch(offset[1]), U.mm_to_inch(offset[2]))))
            build_archetype(child.entities, arch, sub_params)
            counts[arch] += 1
          end
        end
        children[node["id"]].each do |child_node|
          build_node(group.entities, child_node, node["id"], applied_root, children, materials, counts, warnings, model)
        end
        group
      end

      def self.apply_transform(group, node)
        pos = node.fetch("position", [0.0, 0.0, 0.0]).map(&:to_f)
        rot = node.fetch("rotation", [0.0, 0.0, 0.0]).map(&:to_f)
        sc = node.fetch("scale", 1.0)
        scales = sc.is_a?(Array) ? sc.map(&:to_f) : [sc.to_f, sc.to_f, sc.to_f]
        t = Geom::Transformation.translation(Geom::Vector3d.new(
          U.mm_to_inch(pos[0]), U.mm_to_inch(pos[1]), U.mm_to_inch(pos[2])))
        rx = Geom::Transformation.rotation(ORIGIN, X_AXIS, rot[0] * Math::PI / 180.0)
        ry = Geom::Transformation.rotation(ORIGIN, Y_AXIS, rot[1] * Math::PI / 180.0)
        rz = Geom::Transformation.rotation(ORIGIN, Z_AXIS, rot[2] * Math::PI / 180.0)
        s = Geom::Transformation.scaling(scales[0], scales[1], scales[2])
        group.transformation = t * rz * ry * rx * s
      end

      def self.apply_tag(model, group, tag)
        return if tag.nil? || tag.empty? || ["Layer0", "Untagged", "Тег"].include?(tag)
        layer = model.layers[tag]
        layer ||= model.layers.add(tag)
        group.layer = layer if layer
      end

      def self.build_archetype(ents, type, params)
        case type
        when "box", "rect_box", "slab"
          w = pnum(params, "width_mm", 1000.0)
          d = pnum(params, "depth_mm", 1000.0)
          h = pnum(params, "height_mm", type == "slab" ? (pnum(params, "thickness_mm", 100.0)) : 1000.0)
          if params["dimensions"].is_a?(Array) && params["dimensions"].length == 3
            w, d, h = params["dimensions"].map(&:to_f)
          end
          add_box(ents, w, d, h)
        when "panel"
          add_box(ents, pnum(params, "width_mm", 1000.0), pnum(params, "thickness_mm", 20.0),
                  pnum(params, "height_mm", 1000.0))
        when "cylinder"
          add_cylinder(ents, pnum(params, "radius_mm", pnum(params, "radius", 500.0)),
                       pnum(params, "height_mm", 1000.0), (params["segments"] || 24).to_i)
        when "ellipsoid"
          rx = pnum(params, "radius_x_mm", pnum(params, "radius_mm", 500.0))
          ry = pnum(params, "radius_y_mm", rx)
          rz = pnum(params, "radius_z_mm", rx)
          add_ellipsoid(ents, rx, ry, rz, (params["segments"] || 16).to_i)
        when "board_deck"
          width = pnum(params, "width_mm", 2000.0)
          depth = pnum(params, "depth_mm", 2000.0)
          bw = pnum(params, "board_width_mm", 140.0)
          gap = pnum(params, "gap_mm", 5.0)
          th = pnum(params, "thickness_mm", 25.0)
          count = [(width / (bw + gap)).floor, 1].max
          count.times { |i| add_box_at(ents, i * (bw + gap), 0.0, 0.0, bw, depth, th) }
        when "stone_blocks"
          rows = [(params["rows"] || 1).to_i, 1].max
          cols = [(params["cols"] || 1).to_i, 1].max
          bw = pnum(params, "block_w_mm", 400.0)
          bd = pnum(params, "block_d_mm", 300.0)
          bh = pnum(params, "block_h_mm", 150.0)
          gap = pnum(params, "gap_mm", 10.0)
          rows.times do |r|
            cols.times { |c| add_box_at(ents, c * (bw + gap), 0.0, r * (bh + gap), bw, bd, bh) }
          end
        when "glazing"
          add_box(ents, pnum(params, "width_mm", 1000.0), pnum(params, "thickness_mm", 8.0),
                  pnum(params, "height_mm", 2000.0))
        when "tree"
          height = pnum(params, "height_mm", 3000.0)
          radius = pnum(params, "radius_mm", 800.0)
          add_cylinder_at(ents, 0.0, 0.0, 0.0, [radius * 0.1, 50.0].max, height * 0.4, 12)
          add_ellipsoid_at(ents, 0.0, 0.0, height * 0.75, radius, radius, height * 0.3, 12)
        when "bush"
          r = pnum(params, "radius_mm", 500.0)
          h = pnum(params, "height_mm", 2 * r)
          add_ellipsoid_at(ents, 0.0, 0.0, h / 2.0, r, r, h / 2.0, 12)
        when "rock"
          s = pnum(params, "size_mm", 600.0)
          add_ellipsoid_at(ents, 0.0, 0.0, s * 0.3, s / 2.0, s / 2.0, s * 0.35, 12)
        when "pot_plant"
          h = pnum(params, "height_mm", 800.0)
          r = pnum(params, "radius_mm", 300.0)
          add_cylinder_at(ents, 0.0, 0.0, 0.0, r * 0.6, h * 0.35, 12)
          add_ellipsoid_at(ents, 0.0, 0.0, h * 0.7, r, r, h * 0.35, 12)
        else
          raise SE.new(-32602, "unknown archetype: #{type}")
        end
      end

      def self.pnum(params, key, default)
        value = params.fetch(key, default)
        unless value.is_a?(Numeric) && value.finite? && value > 0
          raise SE.new(-32602, "parameter #{key} must be a finite number > 0")
        end
        value.to_f
      end

      def self.pt_in(x, y, z)
        Geom::Point3d.new(U.mm_to_inch(x), U.mm_to_inch(y), U.mm_to_inch(z))
      end

      def self.add_box(ents, w, d, h)
        add_box_at(ents, 0.0, 0.0, 0.0, w, d, h)
      end

      def self.add_box_at(ents, x, y, z, w, d, h)
        face = ents.add_face([pt_in(x, y, z), pt_in(x + w, y, z),
                              pt_in(x + w, y + d, z), pt_in(x, y + d, z)])
        raise SE.new(-32603, "build_scene box face failed") if face.nil?
        sign = face.normal.z >= 0 ? 1.0 : -1.0
        face.pushpull(sign * U.mm_to_inch(h))
      end

      def self.add_cylinder(ents, r, h, segments)
        add_cylinder_at(ents, 0.0, 0.0, 0.0, r, h, segments)
      end

      def self.add_cylinder_at(ents, cx, cy, z, r, h, segments)
        n = [[segments.to_i, 6].max, 256].min
        pts = Array.new(n) do |i|
          a = 2.0 * Math::PI * i / n.to_f
          pt_in(cx + r * Math.cos(a), cy + r * Math.sin(a), z)
        end
        face = ents.add_face(pts)
        raise SE.new(-32603, "build_scene cylinder face failed") if face.nil?
        sign = face.normal.z >= 0 ? 1.0 : -1.0
        face.pushpull(sign * U.mm_to_inch(h))
      end

      def self.add_ellipsoid(ents, rx, ry, rz, segments)
        add_ellipsoid_at(ents, 0.0, 0.0, rz, rx, ry, rz, segments)
      end

      def self.add_ellipsoid_at(ents, cx, cy, cz, rx, ry, rz, segments)
        n = [[segments.to_i, 8].max, 128].min
        lat_steps = 6
        mesh = Geom::PolygonMesh.new
        top = mesh.add_point(pt_in(cx, cy, cz + rz))
        bottom = mesh.add_point(pt_in(cx, cy, cz - rz))
        rings = []
        (1...lat_steps).each do |lat|
          phi = -Math::PI / 2.0 + Math::PI * lat / lat_steps.to_f
          ring = Array.new(n) do |lon|
            theta = 2.0 * Math::PI * lon / n.to_f
            mesh.add_point(pt_in(cx + rx * Math.cos(phi) * Math.cos(theta),
                                 cy + ry * Math.cos(phi) * Math.sin(theta),
                                 cz + rz * Math.sin(phi)))
          end
          rings << ring
        end
        n.times do |k|
          nk = (k + 1) % n
          mesh.add_polygon(top, rings.first[k], rings.first[nk])
          mesh.add_polygon(bottom, rings.last[nk], rings.last[k])
        end
        (0...(rings.length - 1)).each do |i|
          a = rings[i]
          b = rings[i + 1]
          n.times do |k|
            nk = (k + 1) % n
            mesh.add_polygon(a[k], b[k], b[nk], a[nk])
          end
        end
        ents.fill_from_mesh(mesh, true, 0)
      end

      def self.count_groups(group)
        1 + group.entities.grep(Sketchup::Group).sum { |child| count_groups(child) }
      end

      def self.count_faces(group)
        group.entities.grep(Sketchup::Face).length +
          group.entities.grep(Sketchup::Group).sum { |child| count_faces(child) }
      end

      def self.count_edges(group)
        group.entities.grep(Sketchup::Edge).length +
          group.entities.grep(Sketchup::Group).sum { |child| count_edges(child) }
      end
    end
  end
end
