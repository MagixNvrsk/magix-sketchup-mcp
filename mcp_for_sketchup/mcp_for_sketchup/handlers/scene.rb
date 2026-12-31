# mcp_for_sketchup/mcp_for_sketchup/handlers/scene.rb
# M4: camera, scenes (pages), section planes and shadow info.
# Coordinates at the MCP boundary are millimetres; SketchUp stores inches.
require "time"

module MCPforSketchUp
  module Handlers
    module Scene
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      O = MCPforSketchUp::Helpers::Operation
      U = MCPforSketchUp::Helpers::Units

      SHADOW_FALLBACK_KEYS = %w[
        DisplayShadows DisplayOnGround DisplayOnAllFaces DisplayOnGroundPlane
        UseSunForAllShading Latitude Longitude TZOffset ShadowTime Light Dark
        City Country
      ].freeze

      # ===== camera ==========================================================

      def self.view!(model)
        view = model.active_view
        raise Core::StructuredError.new(-32000, "no active view") if view.nil?
        view
      end

      def self.pt_mm(point)
        [U.inch_to_mm(point.x.to_f), U.inch_to_mm(point.y.to_f), U.inch_to_mm(point.z.to_f)]
      end

      def self.vec3(vector)
        [vector.x.to_f, vector.y.to_f, vector.z.to_f]
      end

      def self.coords_to_inch_internal(coords, key)
        if coords.nil? || coords.length != 3 || coords.any? { |v| !v.is_a?(Numeric) }
          raise Core::StructuredError.new(-32602, "field #{key} must be a 3-element array of numbers")
        end
        coords.map { |v| U.mm_to_inch(v.to_f) }
      end

      def self.describe_camera(camera)
        persp = camera.perspective?
        {
          "eye" => pt_mm(camera.eye),
          "target" => pt_mm(camera.target),
          "up" => vec3(camera.up),
          "perspective" => persp,
          "fov" => persp ? camera.fov.to_f : nil,
          "height_mm" => persp ? nil : U.inch_to_mm(camera.height.to_f)
        }
      end

      def self.get_camera(_params)
        model = E.active_model!
        view = view!(model)
        { "camera" => describe_camera(view.camera) }
      end

      def self.set_camera(params)
        model = E.active_model!
        view = view!(model)
        current = view.camera
        keys = %w[eye target up perspective fov height_mm]
        if keys.none? { |k| params.key?(k) }
          raise Core::StructuredError.new(-32602,
            "set_camera needs at least one of: #{keys.join(', ')}")
        end

        eye = if params.key?("eye")
                coords_to_inch_internal(V.require_coords3(params, "eye"), "eye")
              else
                [current.eye.x.to_f, current.eye.y.to_f, current.eye.z.to_f]
              end
        target = if params.key?("target")
                   coords_to_inch_internal(V.require_coords3(params, "target"), "target")
                 else
                   [current.target.x.to_f, current.target.y.to_f, current.target.z.to_f]
                 end
        up = params.key?("up") ? V.require_coords3(params, "up").map { |v| v.to_f } : vec3(current.up)
        perspective = params.key?("perspective") ? V.optional_bool(params, "perspective", current.perspective?) : current.perspective?

        fov = if params.key?("fov")
                v = params["fov"]
                unless v.is_a?(Numeric) && v > 0 && v < 180
                  raise Core::StructuredError.new(-32602, "field fov must be a number in (0, 180)")
                end
                v.to_f
              elsif current.perspective?
                current.fov.to_f
              else
                35.0
              end

        height_mm = if params.key?("height_mm")
                      v = params["height_mm"]
                      unless v.is_a?(Numeric) && v > 0
                        raise Core::StructuredError.new(-32602, "field height_mm must be a number > 0")
                      end
                      v.to_f
                    end

        dx = target[0].to_f - eye[0].to_f
        dy = target[1].to_f - eye[1].to_f
        dz = target[2].to_f - eye[2].to_f
        dist_in = Math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist_in <= 1e-9
          raise Core::StructuredError.new(-32602, "camera eye and target must differ")
        end
        ulen = Math.sqrt(up[0] * up[0] + up[1] * up[1] + up[2] * up[2])
        if ulen <= 1e-9
          raise Core::StructuredError.new(-32602, "camera up must be a non-zero vector")
        end
        # Up parallel to the view direction makes the camera basis singular.
        cx = dy * up[2] - dz * up[1]
        cy = dz * up[0] - dx * up[2]
        cz = dx * up[1] - dy * up[0]
        if Math.sqrt(cx * cx + cy * cy + cz * cz) <= 1e-9
          raise Core::StructuredError.new(-32602, "camera up must not be parallel to the view direction")
        end

        eye_pt = Geom::Point3d.new(eye[0], eye[1], eye[2])
        target_pt = Geom::Point3d.new(target[0], target[1], target[2])
        up_vec = Geom::Vector3d.new(up[0], up[1], up[2])
        cam = Sketchup::Camera.new(eye_pt, target_pt, up_vec)
        cam.perspective = perspective
        if perspective
          cam.fov = fov
        else
          if height_mm.nil?
            if current.perspective?
              dist_mm = U.inch_to_mm(dist_in)
              height_mm = 2.0 * dist_mm * Math.tan(fov * Math::PI / 360.0)
            else
              height_mm = U.inch_to_mm(current.height.to_f)
              height_mm = 1000.0 if height_mm <= 0
            end
          end
          cam.height = U.mm_to_inch(height_mm)
        end
        view.camera = cam
        { "ok" => true, "camera" => describe_camera(view.camera) }
      end

      def self.parse_ids!(value)
        unless value.is_a?(Array) && !value.empty?
          raise Core::StructuredError.new(-32602, "field ids must be a non-empty array")
        end
        value.map do |v|
          begin
            Integer(v.to_s, 10)
          rescue ArgumentError, TypeError
            raise Core::StructuredError.new(-32602, "field ids must contain integer IDs, got #{v.inspect}")
          end
        end
      end

      def self.zoom_to(params)
        model = E.active_model!
        view = view!(model)
        mode = nil
        count = 0
        if params.key?("ids")
          ids = parse_ids!(params["ids"])
          entities = ids.map { |id| E.find_deep!(id) }
          count = entities.length
          mode = "entities"
          if view.respond_to?(:zoom)
            view.zoom(entities)
          else
            raise Core::StructuredError.new(-32000, "active view does not support zoom")
          end
        elsif model.respond_to?(:selection) && model.selection && !model.selection.empty?
          mode = "selection"
          count = model.selection.length
          if view.respond_to?(:zoom_selection)
            view.zoom_selection
          elsif view.respond_to?(:zoom)
            view.zoom(model.selection.to_a)
          else
            raise Core::StructuredError.new(-32000, "active view does not support zoom")
          end
        else
          mode = "extents"
          count = 0
          view.zoom_extents if view.respond_to?(:zoom_extents)
        end
        {
          "ok" => true,
          "mode" => mode,
          "count" => count,
          "camera" => describe_camera(view.camera)
        }
      end

      # ===== scenes (pages) ==================================================

      def self.pages_list(model)
        pages = model.pages
        result = []
        selected = pages.selected_page
        i = 0
        pages.each do |page|
          result << [i, page]
          i += 1
        end
        selected_name = selected ? selected.name : nil
        result.map do |index, page|
          describe_scene(page, index, page.name == selected_name)
        end
      end

      def self.describe_scene(page, index, selected)
        {
          "index" => index,
          "name" => page.name,
          "description" => (page.respond_to?(:description) ? page.description : nil),
          "selected" => selected
        }
      end

      def self.list_scenes(_params)
        model = E.active_model!
        scenes = pages_list(model)
        selected = scenes.find { |s| s["selected"] }
        { "scenes" => scenes, "selected" => selected ? selected["name"] : nil }
      end

      def self.find_scene!(model, params)
        pages = model.pages
        entries = []
        i = 0
        pages.each do |page|
          entries << [i, page]
          i += 1
        end
        has_index = params.key?("index")
        has_name = params.key?("name")
        if has_index && has_name
          raise Core::StructuredError.new(-32602, "pass either name or index, not both")
        end
        if !has_index && !has_name
          raise Core::StructuredError.new(-32602, "pass either name or index")
        end
        if has_index
          index = params["index"]
          unless index.is_a?(Integer)
            raise Core::StructuredError.new(-32602, "field index must be an integer")
          end
          if index < 0 || index >= entries.length
            raise Core::StructuredError.new(-32602,
              "scene index #{index} out of range 0..#{entries.length - 1}")
          end
          entries[index]
        else
          name = V.require_string(params, "name")
          match = entries.find { |_i, p| p.name == name } ||
                  entries.find { |_i, p| p.name.casecmp?(name) }
          if match.nil?
            available = entries.map { |_i, p| p.name }.join(", ")
            raise Core::StructuredError.new(-32602,
              "scene '#{name}' not found (available: #{available})")
          end
          match
        end
      end

      def self.create_scene(params)
        name = V.require_string(params, "name")
        description = params.key?("description") ? V.require_string(params, "description") : nil
        select = V.optional_bool(params, "select", true)
        model = E.active_model!
        pages = model.pages
        existing = nil
        pages.each do |p|
          existing = p if existing.nil? && (p.name == name || p.name.casecmp?(name))
        end
        unless existing.nil?
          raise Core::StructuredError.new(-32602, "scene '#{name}' already exists")
        end
        O.run(model, "Create Scene (#{name})") do
          page = pages.add(name)
          page.description = description unless description.nil?
          pages.selected_page = page if select
          entries = []
          i = 0
          pages.each do |p|
            entries << [i, p]
            i += 1
          end
          pair = entries.find { |_i, p| p == page || p.name == page.name }
          { "ok" => true, "scene" => describe_scene(page, pair ? pair[0] : -1, select) }
        end
      end

      def self.update_scene(params)
        model = E.active_model!
        has_index = params.key?("index")
        has_name = params.key?("name")
        if has_index && has_name
          raise Core::StructuredError.new(-32602, "pass either name or index, not both")
        end
        if !has_index && !has_name
          raise Core::StructuredError.new(-32602, "pass either name or index")
        end
        new_name = params.key?("new_name") ? V.require_string(params, "new_name") : nil
        description = params.key?("description") ? V.require_string(params, "description") : nil
        if new_name.nil? && description.nil? && !params.key?("recapture")
          raise Core::StructuredError.new(-32602,
            "update_scene needs new_name, description or recapture")
        end
        recapture = V.optional_bool(params, "recapture", true)
        O.run(model, "Update Scene") do
          index, page = find_scene!(model, params)
          page.name = new_name unless new_name.nil?
          page.description = description unless description.nil?
          page.update if recapture && page.respond_to?(:update)
          selected = model.pages.selected_page
          { "ok" => true, "scene" => describe_scene(page, index, selected == page) }
        end
      end

      def self.select_scene(params)
        model = E.active_model!
        index, page = find_scene!(model, params)
        model.pages.selected_page = page
        { "ok" => true, "scene" => describe_scene(page, index, true) }
      end

      # ===== section planes ==================================================

      def self.collect_section_planes(entities, out = [], seen = {})
        entities.each do |entity|
          if entity.is_a?(Sketchup::SectionPlane)
            out << entity
          elsif entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
            definition = entity.definition
            next if seen[definition.object_id]
            seen[definition.object_id] = true
            collect_section_planes(definition.entities, out, seen)
          end
        end
        out
      end

      def self.plane_array(section_plane)
        raw = section_plane.respond_to?(:get_plane) ? section_plane.get_plane : section_plane.plane
        arr = raw.to_a
        if arr.length != 4 || arr.any? { |v| !v.is_a?(Numeric) }
          raise Core::StructuredError.new(-32000, "section plane returned a malformed plane")
        end
        arr.map { |v| v.to_f }
      end

      def self.section_plane_geometry(section_plane)
        a, b, c, d = plane_array(section_plane)
        len = Math.sqrt(a * a + b * b + c * c)
        if len <= 1e-12
          raise Core::StructuredError.new(-32000, "section plane has a zero normal")
        end
        nx, ny, nz = a / len, b / len, c / len
        dd = d / len
        origin_in = [-dd * nx, -dd * ny, -dd * nz]
        {
          origin_mm: origin_in.map { |v| U.inch_to_mm(v) },
          normal: [nx, ny, nz]
        }
      end

      def self.plane_from_origin_normal(origin_mm, normal)
        unless normal.is_a?(Array) && normal.length == 3 && normal.all? { |v| v.is_a?(Numeric) }
          raise Core::StructuredError.new(-32602, "field normal must be a 3-element array of numbers")
        end
        nx, ny, nz = normal.map { |v| v.to_f }
        len = Math.sqrt(nx * nx + ny * ny + nz * nz)
        if len <= 1e-12
          raise Core::StructuredError.new(-32602, "field normal must be a non-zero vector")
        end
        nx, ny, nz = nx / len, ny / len, nz / len
        ox, oy, oz = origin_mm.map { |v| U.mm_to_inch(v.to_f) }
        d = -(nx * ox + ny * oy + nz * oz)
        [nx, ny, nz, d]
      end

      def self.describe_section_plane(section_plane)
        geom = section_plane_geometry(section_plane)
        active = section_plane.respond_to?(:active?) ? !!section_plane.active? : false
        name = section_plane.respond_to?(:name) ? section_plane.name : nil
        {
          "id" => section_plane.entityID,
          "name" => (name.to_s.empty? ? nil : name),
          "active" => active,
          "origin" => geom[:origin_mm],
          "normal" => geom[:normal]
        }
      end

      def self.list_section_planes(_params)
        model = E.active_model!
        planes = collect_section_planes(model.entities).map { |sp| describe_section_plane(sp) }
        active = planes.find { |sp| sp["active"] }
        { "section_planes" => planes, "active_id" => active ? active["id"] : nil }
      end

      def self.create_section_plane(params)
        origin_mm = V.require_coords3(params, "origin")
        normal = V.require_coords3(params, "normal")
        name = params.key?("name") ? V.require_string(params, "name") : nil
        activate = V.optional_bool(params, "activate", true)
        plane = plane_from_origin_normal(origin_mm, normal)
        model = E.active_model!
        unless model.entities.respond_to?(:add_section_plane)
          raise Core::StructuredError.new(-32000,
            "this SketchUp version cannot add section planes through the Ruby API")
        end
        O.run(model, "Create Section Plane") do
          section_plane = model.entities.add_section_plane(plane)
          if section_plane.nil?
            raise Core::StructuredError.new(-32000, "failed to create section plane")
          end
          section_plane.name = name unless name.nil?
          section_plane.activate if activate && section_plane.respond_to?(:activate)
          { "ok" => true, "section_plane" => describe_section_plane(section_plane) }
        end
      end

      def self.set_section_plane(params)
        id = V.require_id(params)
        keys = %w[origin normal name active]
        if keys.none? { |k| params.key?(k) }
          raise Core::StructuredError.new(-32602,
            "set_section_plane needs at least one of: #{keys.join(', ')}")
        end
        model = E.active_model!
        O.run(model, "Set Section Plane") do
          section_plane = E.find_deep!(id)
          unless section_plane.is_a?(Sketchup::SectionPlane)
            raise Core::StructuredError.new(-32602,
              "set_section_plane needs a section plane; entity #{id} is a #{section_plane.typename}")
          end
          current = section_plane_geometry(section_plane)
          origin_mm = params.key?("origin") ? V.require_coords3(params, "origin") : current[:origin_mm]
          normal = params.key?("normal") ? V.require_coords3(params, "normal") : current[:normal]
          if params.key?("origin") || params.key?("normal")
            section_plane.set_plane(plane_from_origin_normal(origin_mm, normal))
          end
          section_plane.name = V.require_string(params, "name") if params.key?("name")
          if params.key?("active")
            active = V.optional_bool(params, "active", false)
            if active
              section_plane.activate if section_plane.respond_to?(:activate)
            elsif model.entities.respond_to?(:active_section_plane) &&
                  model.entities.respond_to?(:active_section_plane=) &&
                  model.entities.active_section_plane == section_plane
              model.entities.active_section_plane = nil
            end
          end
          { "ok" => true, "section_plane" => describe_section_plane(section_plane) }
        end
      end

      # ===== shadow info =====================================================

      def self.json_safe(value)
        case value
        when Time
          value.utc.iso8601
        when Geom::Point3d, Geom::Vector3d
          [value.x.to_f, value.y.to_f, value.z.to_f]
        else
          value
        end
      end

      def self.shadow_keys(shadow_info)
        if shadow_info.respond_to?(:keys)
          shadow_info.keys
        else
          SHADOW_FALLBACK_KEYS
        end
      end

      def self.shadow_info(params)
        model = E.active_model!
        shadow = model.shadow_info
        unless params.key?("options")
          options = {}
          shadow_keys(shadow).each { |key| options[key] = json_safe(shadow[key]) }
          return { "options" => options }
        end
        options = params["options"]
        unless options.is_a?(Hash) && !options.empty?
          raise Core::StructuredError.new(-32602, "field options must be a non-empty object")
        end
        known = shadow_keys(shadow)
        unknown = options.keys.find { |k| !known.include?(k) }
        unless unknown.nil?
          raise Core::StructuredError.new(-32602, "unknown shadow_info key: #{unknown}")
        end
        applied = {}
        changed = []
        options.each do |key, value|
          begin
            value = Time.parse(value) if key == "ShadowTime" && value.is_a?(String)
            previous = shadow[key]
            shadow[key] = value
            changed << [key, previous]
            applied[key] = json_safe(shadow[key])
          rescue StandardError => e
            changed.reverse_each do |k, prev|
              begin
                shadow[k] = prev
              rescue StandardError
                nil
              end
            end
            raise Core::StructuredError.new(-32602,
              "shadow_info['#{key}'] cannot be set to #{value.inspect}: #{e.message}")
          end
        end
        { "ok" => true, "options" => applied }
      end
    end
  end
end
