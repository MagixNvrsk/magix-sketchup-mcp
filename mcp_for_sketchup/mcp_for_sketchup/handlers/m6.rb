# mcp_for_sketchup/mcp_for_sketchup/handlers/m6.rb
# M6: tags/layers, attributes, annotations, model settings/stats/purge, visibility.
require "time"

module MCPforSketchUp
  module Handlers
    module M6
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      O = MCPforSketchUp::Helpers::Operation
      U = MCPforSketchUp::Helpers::Units

      UNIT_CODES = {
        "inches" => 0, "in" => 0, "centimeters" => 1, "cm" => 1,
        "millimeters" => 2, "mm" => 2, "meters" => 3, "m" => 3,
        "feet" => 4, "foot" => 4, "ft" => 4
      }.freeze
      UNIT_NAMES = { 0 => "inches", 1 => "cm", 2 => "mm", 3 => "m", 4 => "feet" }.freeze

      def self.pt_mm(point)
        [U.inch_to_mm(point.x.to_f), U.inch_to_mm(point.y.to_f), U.inch_to_mm(point.z.to_f)]
      end

      def self.vec3(vector)
        [vector.x.to_f, vector.y.to_f, vector.z.to_f]
      end

      def self.pt_in(coords)
        Geom::Point3d.new(U.mm_to_inch(coords[0].to_f),
                          U.mm_to_inch(coords[1].to_f),
                          U.mm_to_inch(coords[2].to_f))
      end

      def self.vec_in(coords)
        Geom::Vector3d.new(coords[0].to_f, coords[1].to_f, coords[2].to_f)
      end

      def self.json_safe(value)
        case value
        when Time
          value.utc.iso8601
        when Geom::Point3d, Geom::Vector3d
          [value.x.to_f, value.y.to_f, value.z.to_f]
        when Array
          value.map { |v| json_safe(v) }
        when Hash
          value.each_with_object({}) { |(k, v), h| h[k] = json_safe(v) }
        else
          value
        end
      end

      def self.parse_ids!(value)
        unless value.is_a?(Array) && !value.empty?
          raise Core::StructuredError.new(-32602, "field ids must be a non-empty array")
        end
        value.map do |v|
          begin
            Integer(v.to_s, 10)
          rescue ArgumentError, TypeError
            raise Core::StructuredError.new(-32602,
              "field ids must contain integer IDs, got #{v.inspect}")
          end
        end
      end

      # ===== tags / layers ===================================================

      def self.find_layer!(model, name)
        found = nil
        model.layers.each do |layer|
          found = layer if found.nil? && (layer.name == name || layer.name.casecmp?(name))
        end
        if found.nil?
          raise Core::StructuredError.new(-32602, "layer not found: #{name}")
        end
        found
      end

      def self.rename_layer(params)
        name = V.require_string(params, "name")
        new_name = V.require_string(params, "new_name")
        model = E.active_model!
        O.run(model, "Rename Layer (#{name})") do
          layer = find_layer!(model, name)
          existing = nil
          model.layers.each do |l|
            existing = l if existing.nil? && l != layer && l.name.casecmp?(new_name)
          end
          unless existing.nil?
            raise Core::StructuredError.new(-32602, "layer '#{new_name}' already exists")
          end
          layer.name = new_name
          { "ok" => true, "name" => layer.name }
        end
      end

      def self.delete_layer(params)
        name = V.require_string(params, "name")
        model = E.active_model!
        O.run(model, "Delete Layer (#{name})") do
          layer = find_layer!(model, name)
          untagged = model.layers.respond_to?(:[]) ? model.layers[0] : nil
          if layer == untagged
            raise Core::StructuredError.new(-32602, "cannot delete the default Untagged layer")
          end
          if model.layers.respond_to?(:remove)
            model.layers.remove(layer)
          elsif layer.respond_to?(:remove)
            layer.remove
          else
            raise Core::StructuredError.new(-32000,
              "this SketchUp version cannot delete layers")
          end
          { "ok" => true, "removed" => name }
        end
      end

      def self.parse_hex_color!(value)
        unless value.is_a?(String) && value =~ /\A#\h{6}\z/
          raise Core::StructuredError.new(-32602, "field color must be '#rrggbb'")
        end
        [value[1, 2].to_i(16), value[3, 2].to_i(16), value[5, 2].to_i(16)]
      end

      def self.set_layer_color(params)
        name = V.require_string(params, "name")
        rgb = parse_hex_color!(params["color"])
        model = E.active_model!
        O.run(model, "Set Layer Color (#{name})") do
          layer = find_layer!(model, name)
          layer.color = Sketchup::Color.new(rgb[0], rgb[1], rgb[2])
          { "ok" => true, "name" => layer.name, "color" => params["color"].downcase }
        end
      end

      def self.set_layer_visible(params)
        name = V.require_string(params, "name")
        model = E.active_model!
        visible = V.optional_bool(params, "visible", true) if params.key?("visible")
        unless params.key?("visible")
          raise Core::StructuredError.new(-32602, "missing required field: visible")
        end
        O.run(model, "Set Layer Visibility (#{name})") do
          layer = find_layer!(model, name)
          layer.visible = visible
          { "ok" => true, "name" => layer.name,
            "visible" => (layer.respond_to?(:visible?) ? layer.visible? : visible) }
        end
      end

      def self.set_entity_layer(params)
        id = V.require_id(params)
        layer_name = V.require_string(params, "layer")
        model = E.active_model!
        O.run(model, "Set Entity Layer") do
          entity = E.find_deep!(id)
          layer = find_layer!(model, layer_name)
          entity.layer = layer
          { "ok" => true, "id" => entity.entityID, "layer" => layer.name }
        end
      end

      # ===== tag folders =====================================================

      def self.find_folder!(model, name)
        found = nil
        walk = lambda do |folders|
          folders.each do |folder|
            if found.nil? && folder.name == name
              found = folder
              next
            end
            walk.call(folder.folders) if found.nil? && folder.respond_to?(:folders)
          end
        end
        layers = model.layers
        walk.call(layers.folders) if layers.respond_to?(:folders)
        if found.nil?
          raise Core::StructuredError.new(-32602, "layer folder not found: #{name}")
        end
        found
      end

      def self.folder_tree(folder)
        {
          "name" => folder.name,
          "layers" => (folder.respond_to?(:layers) ? folder.layers.map(&:name) : []),
          "folders" => (folder.respond_to?(:folders) ? folder.folders.map { |f| folder_tree(f) } : [])
        }
      end

      def self.require_capability!(name)
        if defined?(MCPforSketchUp::Core::Capabilities)
          MCPforSketchUp::Core::Capabilities.require!(name)
        end
      end

      def self.list_layer_folders(_params)
        require_capability!("tag_folders")
        model = E.active_model!
        folders = []
        layers = model.layers
        if layers.respond_to?(:folders)
          folders = layers.folders.map { |f| folder_tree(f) }
        end
        { "folders" => folders }
      end

      def self.create_layer_folder(params)
        require_capability!("tag_folders")
        name = V.require_string(params, "name")
        parent_name = params.key?("parent") ? V.require_string(params, "parent") : nil
        model = E.active_model!
        O.run(model, "Create Layer Folder (#{name})") do
          unless model.layers.respond_to?(:add_folder)
            raise Core::StructuredError.new(-32000,
              "this SketchUp version cannot create layer folders")
          end
          folder = model.layers.add_folder(name)
          if parent_name
            parent = find_folder!(model, parent_name)
            if folder.respond_to?(:folder=)
              folder.folder = parent
            elsif parent.respond_to?(:add_folder)
              parent.add_folder(folder)
            else
              raise Core::StructuredError.new(-32000,
                "this SketchUp version cannot nest layer folders")
            end
          end
          { "ok" => true, "name" => folder.name, "parent" => parent_name }
        end
      end

      def self.set_layer_folder(params)
        require_capability!("tag_folders")
        layer_name = V.require_string(params, "name")
        folder_name = if params.key?("folder") && !params["folder"].nil?
                        V.require_string(params, "folder")
                      end
        model = E.active_model!
        O.run(model, "Set Layer Folder") do
          layer = find_layer!(model, layer_name)
          if folder_name
            folder = find_folder!(model, folder_name)
            if layer.respond_to?(:folder=)
              layer.folder = folder
            elsif folder.respond_to?(:add_layer)
              folder.add_layer(layer)
            else
              raise Core::StructuredError.new(-32000,
                "this SketchUp version cannot put a layer in a folder")
            end
            { "ok" => true, "layer" => layer.name, "folder" => folder.name }
          else
            if layer.respond_to?(:folder=)
              layer.folder = nil
            elsif layer.respond_to?(:folder) && layer.folder.respond_to?(:remove_layer)
              layer.folder.remove_layer(layer)
            elsif layer.respond_to?(:folder=)
              layer.folder = nil
            end
            { "ok" => true, "layer" => layer.name, "folder" => nil }
          end
        end
      end

      # ===== hatching ========================================================

      def self.hatch_patterns!(model)
        require_capability!("hatching")
        unless model.respond_to?(:hatch_patterns) && model.hatch_patterns
          raise Core::StructuredError.new(-32000,
            "hatch patterns require SketchUp 2027 or newer")
        end
        model.hatch_patterns
      end

      def self.list_hatch_patterns(_params)
        require_capability!("hatching")
        model = E.active_model!
        patterns = []
        selected = nil
        if model.respond_to?(:hatch_patterns) && model.hatch_patterns
          hp = model.hatch_patterns
          hp.each { |pattern| patterns << pattern.name }
          if hp.respond_to?(:selected_hatch_pattern) && hp.selected_hatch_pattern
            selected = hp.selected_hatch_pattern.name
          end
        end
        { "patterns" => patterns, "selected" => selected }
      end

      def self.add_hatch_pattern(params)
        require_capability!("hatching")
        name = V.require_string(params, "name")
        path = V.require_string(params, "path")
        unless File.extname(path).casecmp?(".skh") && File.file?(path)
          raise Core::StructuredError.new(-32602,
            "hatch pattern file not found or not .skh: #{path}")
        end
        model = E.active_model!
        O.run(model, "Add Hatch Pattern (#{name})") do
          hp = hatch_patterns!(model)
          existing = nil
          hp.each do |pattern|
            existing = pattern if existing.nil? && pattern.name == name
          end
          unless existing.nil?
            raise Core::StructuredError.new(-32602, "hatch pattern '#{name}' already exists")
          end
          pattern = hp.add(name, path)
          raise Core::StructuredError.new(-32603, "failed to add hatch pattern") if pattern.nil?
          { "ok" => true, "name" => pattern.name }
        end
      end

      def self.set_hatch_pattern(params)
        require_capability!("hatching")
        material_name = V.require_string(params, "material")
        pattern_name = if params.key?("pattern") && !params["pattern"].nil?
                         V.require_string(params, "pattern")
                       end
        model = E.active_model!
        O.run(model, "Set Hatch Pattern") do
          material = model.materials[material_name]
          if material.nil?
            raise Core::StructuredError.new(-32602, "material not found: #{material_name}")
          end
          unless material.respond_to?(:hatch_pattern=)
            raise Core::StructuredError.new(-32000,
              "material hatch_pattern is not supported by this SketchUp version")
          end
          if pattern_name.nil?
            material.hatch_pattern = nil
            { "ok" => true, "material" => material.name, "pattern" => nil }
          else
            hp = hatch_patterns!(model)
            pattern = nil
            hp.each do |p|
              pattern = p if pattern.nil? && p.name == pattern_name
            end
            if pattern.nil?
              raise Core::StructuredError.new(-32602,
                "hatch pattern not found: #{pattern_name}")
            end
            material.hatch_pattern = pattern
            { "ok" => true, "material" => material.name, "pattern" => pattern.name }
          end
        end
      end

      def self.get_hatch_pattern(params)
        require_capability!("hatching")
        material_name = V.require_string(params, "material")
        model = E.active_model!
        material = model.materials[material_name]
        if material.nil?
          raise Core::StructuredError.new(-32602, "material not found: #{material_name}")
        end
        pattern = material.respond_to?(:hatch_pattern) ? material.hatch_pattern : nil
        {
          "material" => material.name,
          "pattern" => pattern.nil? ? nil : pattern.name
        }
      end

      # ===== attributes ======================================================

      def self.resolve_attr_target(model, params)
        if params.key?("entity_id")
          id = V.require_id(params, "entity_id")
          E.find_deep!(id)
        else
          model
        end
      end

      def self.get_attribute(params)
        model = E.active_model!
        target = resolve_attr_target(model, params)
        dict_name = V.require_string(params, "dictionary")
        key = V.require_string(params, "key")
        dict = target.attribute_dictionary(dict_name, false)
        found = !dict.nil? && dict.keys.include?(key)
        {
          "dictionary" => dict_name,
          "key" => key,
          "found" => found,
          "value" => found ? json_safe(dict[key]) : nil
        }
      end

      def self.list_attributes(params)
        model = E.active_model!
        target = resolve_attr_target(model, params)
        only_dict = params.key?("dictionary") ? V.require_string(params, "dictionary") : nil
        dictionaries = {}
        all = target.attribute_dictionaries
        if all
          all.each do |dict|
            next if !only_dict.nil? && !dict.name.casecmp?(only_dict)
            values = {}
            dict.each_pair { |k, v| values[k] = json_safe(v) }
            dictionaries[dict.name] = values
          end
        end
        { "dictionaries" => dictionaries }
      end

      def self.validate_attr_value!(value)
        case value
        when String, Integer, Float, TrueClass, FalseClass, Time
          value
        when Array
          value.each { |item| validate_attr_value!(item) }
          value
        else
          raise Core::StructuredError.new(-32602,
            "attribute value must be a string, number, boolean, time or array; " \
            "#{value.class} is not supported by SketchUp attribute dictionaries " \
            "(store JSON objects as a string)")
        end
      end

      def self.set_attribute(params)
        dictionary = V.require_string(params, "dictionary")
        key = V.require_string(params, "key")
        unless params.key?("value")
          raise Core::StructuredError.new(-32602, "missing required field: value")
        end
        value = validate_attr_value!(params["value"])
        model = E.active_model!
        O.run(model, "Set Attribute (#{dictionary}.#{key})") do
          target = resolve_attr_target(model, params)
          dict = target.attribute_dictionary(dictionary, true)
          dict[key] = value
          { "ok" => true, "dictionary" => dictionary, "key" => key }
        end
      end

      def self.delete_attribute(params)
        dictionary = V.require_string(params, "dictionary")
        key = params.key?("key") ? V.require_string(params, "key") : nil
        model = E.active_model!
        O.run(model, "Delete Attribute (#{dictionary})") do
          target = resolve_attr_target(model, params)
          dict = target.attribute_dictionary(dictionary, false)
          deleted = 0
          if dict
            if key
              if dict.keys.include?(key)
                dict.delete_key(key)
                deleted = 1
              end
            else
              dict.keys.each do |k|
                dict.delete_key(k)
                deleted += 1
              end
            end
          end
          { "ok" => true, "dictionary" => dictionary, "key" => key, "deleted" => deleted }
        end
      end

      # ===== annotations =====================================================

      def self.add_text(params)
        text = V.require_string(params, "text")
        pos_mm = V.require_coords3(params, "position").map { |v| v.to_f }
        model = E.active_model!
        O.run(model, "Add Text") do
          entities = model.active_entities
          item = entities.add_text(text, pt_in(pos_mm))
          if item.nil?
            raise Core::StructuredError.new(-32000, "failed to add text")
          end
          { "ok" => true, "id" => item.entityID, "type" => "text",
            "text" => text, "position" => pos_mm }
        end
      end

      def self.add_3d_text(params)
        text = V.require_string(params, "text")
        height = params["height_mm"]
        unless height.is_a?(Numeric) && height > 0
          raise Core::StructuredError.new(-32602, "field height_mm must be a number > 0")
        end
        depth = params.key?("depth_mm") ? params["depth_mm"] : 0.0
        unless depth.is_a?(Numeric) && depth >= 0
          raise Core::StructuredError.new(-32602, "field depth_mm must be a number >= 0")
        end
        alignment = params.key?("alignment") ? params["alignment"] : "center"
        unless %w[left center right].include?(alignment)
          raise Core::StructuredError.new(-32602, "field alignment must be left, center or right")
        end
        font = params.key?("font") ? V.require_string(params, "font") : "Arial"
        bold = V.optional_bool(params, "bold", false)
        italic = V.optional_bool(params, "italic", false)
        align = case alignment
                when "left" then defined?(TextAlignLeft) ? TextAlignLeft : 0
                when "center" then defined?(TextAlignCenter) ? TextAlignCenter : 1
                else defined?(TextAlignRight) ? TextAlignRight : 2
                end
        model = E.active_model!
        O.run(model, "Add 3D Text") do
          entities = model.active_entities
          ok = entities.add_3d_text(text, align, font, bold, italic,
                                    U.mm_to_inch(height.to_f), 0.0, 0.0, true,
                                    U.mm_to_inch(depth.to_f))
          raise Core::StructuredError.new(-32000, "add_3d_text failed") if ok == false
          { "ok" => true, "type" => "3d_text", "text" => text,
            "height_mm" => height.to_f, "depth_mm" => depth.to_f,
            "alignment" => alignment, "font" => font, "bold" => bold, "italic" => italic }
        end
      end

      def self.add_dimension_linear(params)
        p1 = V.require_coords3(params, "p1").map { |v| v.to_f }
        p2 = V.require_coords3(params, "p2").map { |v| v.to_f }
        offset = V.require_coords3(params, "offset").map { |v| v.to_f }
        model = E.active_model!
        O.run(model, "Add Linear Dimension") do
          entities = model.active_entities
          dim = entities.add_dimension_linear(pt_in(p1), pt_in(p2), vec_in(offset))
          raise Core::StructuredError.new(-32000, "failed to add linear dimension") if dim.nil?
          { "ok" => true, "id" => dim.entityID, "type" => "dimension_linear" }
        end
      end

      def self.add_dimension_radial(params)
        arc_id = V.require_id(params, "arc_id")
        leader = V.require_coords3(params, "leader_break_point").map { |v| v.to_f }
        model = E.active_model!
        O.run(model, "Add Radial Dimension") do
          entities = model.active_entities
          arc = E.find_deep!(arc_id)
          unless arc.is_a?(Sketchup::ArcCurve)
            raise Core::StructuredError.new(-32602,
              "add_dimension_radial needs an ArcCurve; entity #{arc_id} is a #{arc.typename}")
          end
          dim = entities.add_dimension_radial(arc, pt_in(leader))
          raise Core::StructuredError.new(-32000, "failed to add radial dimension") if dim.nil?
          { "ok" => true, "id" => dim.entityID, "type" => "dimension_radial" }
        end
      end

      # ===== model settings, statistics, purge ===============================

      def self.read_axes(model)
        return nil unless model.respond_to?(:axes) && model.axes
        axes = model.axes
        {
          "origin" => pt_mm(axes.origin),
          "x_axis" => vec3(axes.xaxis),
          "y_axis" => vec3(axes.yaxis),
          "z_axis" => vec3(axes.zaxis)
        }
      rescue StandardError
        nil
      end

      def self.read_model_settings(model)
        opts = model.options["UnitsOptions"]
        raw_unit = opts["LengthUnit"]
        {
          "units" => UNIT_NAMES[raw_unit] || raw_unit,
          "precision" => opts["LengthPrecision"],
          "georeferenced" => model.respond_to?(:georeferenced?) ? !!model.georeferenced? : false,
          "latitude" => model.respond_to?(:latitude) ? model.latitude : nil,
          "longitude" => model.respond_to?(:longitude) ? model.longitude : nil,
          "north_angle" => model.respond_to?(:north_angle) ? model.north_angle : nil,
          "axes" => read_axes(model)
        }
      end

      def self.model_settings(params)
        model = E.active_model!
        mutating = %w[units precision latitude longitude north_angle axes].any? { |k| params.key?(k) }
        unless mutating
          return { "settings" => read_model_settings(model) }
        end

        unit_code = nil
        if params.key?("units")
          key = V.require_string(params, "units").downcase
          unit_code = UNIT_CODES[key]
          if unit_code.nil?
            raise Core::StructuredError.new(-32602,
              "field units must be one of: #{UNIT_CODES.keys.join(', ')}")
          end
        end
        precision = nil
        if params.key?("precision")
          precision = params["precision"]
          unless precision.is_a?(Integer) && precision.between?(0, 6)
            raise Core::StructuredError.new(-32602, "field precision must be an integer 0..6")
          end
        end
        geo = nil
        if params.key?("latitude") || params.key?("longitude")
          lat = params["latitude"]
          lon = params["longitude"]
          unless lat.is_a?(Numeric) && lon.is_a?(Numeric)
            raise Core::StructuredError.new(-32602,
              "latitude and longitude must both be numbers when georeferencing")
          end
          unless lat.between?(-90, 90) && lon.between?(-180, 180)
            raise Core::StructuredError.new(-32602, "latitude must be -90..90 and longitude -180..180")
          end
          geo = [lat.to_f, lon.to_f]
        end
        north = nil
        if params.key?("north_angle")
          north = params["north_angle"]
          raise Core::StructuredError.new(-32602, "field north_angle must be a number") unless north.is_a?(Numeric)
          north = north.to_f
        end
        axes_spec = nil
        if params.key?("axes")
          axes = params["axes"]
          unless axes.is_a?(Hash)
            raise Core::StructuredError.new(-32602, "field axes must be an object")
          end
          %w[origin x_axis y_axis z_axis].each do |k|
            v = axes[k]
            unless v.is_a?(Array) && v.length == 3 && v.all? { |n| n.is_a?(Numeric) }
              raise Core::StructuredError.new(-32602, "field axes.#{k} must be a 3-element number array")
            end
          end
          axes_spec = axes
        end

        O.run(model, "Model Settings") do
          opts = model.options["UnitsOptions"]
          opts["LengthUnit"] = unit_code unless unit_code.nil?
          opts["LengthPrecision"] = precision unless precision.nil?
          if geo
            unless model.respond_to?(:set_georeferenced)
              raise Core::StructuredError.new(-32000, "this SketchUp version cannot georeference a model")
            end
            model.set_georeferenced(geo[0], geo[1])
          end
          model.north_angle = north unless north.nil?
          if axes_spec
            unless model.respond_to?(:axes) && model.axes.respond_to?(:set)
              raise Core::StructuredError.new(-32000, "this SketchUp version cannot set model axes")
            end
            model.axes.set(pt_in(axes_spec["origin"]),
                           vec_in(axes_spec["x_axis"]),
                           vec_in(axes_spec["y_axis"]),
                           vec_in(axes_spec["z_axis"]))
          end
          { "ok" => true, "settings" => read_model_settings(model) }
        end
      end

      def self.get_statistics(_params)
        model = E.active_model!
        counts = Hash.new(0)
        seen = {}
        walk = lambda do |entities|
          entities.each do |entity|
            type = (entity.respond_to?(:typename) ? entity.typename : entity.class.name)
            counts["entities"] += 1
            counts[type] += 1
            if entity.is_a?(Sketchup::Group)
              walk.call(entity.entities)
            elsif entity.is_a?(Sketchup::ComponentInstance)
              definition = entity.definition
              next if seen[definition.object_id]
              seen[definition.object_id] = true
              walk.call(definition.entities)
            end
          end
        end
        walk.call(model.entities)
        {
          "entities" => counts["entities"],
          "faces" => counts["Face"],
          "edges" => counts["Edge"],
          "groups" => counts["Group"],
          "components" => counts["ComponentInstance"],
          "definitions" => model.definitions.length,
          "materials" => model.materials.length,
          "layers" => model.layers.length,
          "pages" => model.pages.length,
          "by_type" => counts
        }
      end

      def self.purge_model(_params)
        model = E.active_model!
        O.run(model, "Purge Model") do
          before = {
            "definitions" => model.definitions.length,
            "materials" => model.materials.length,
            "layers" => model.layers.length
          }
          model.definitions.purge_unused if model.definitions.respond_to?(:purge_unused)
          model.materials.purge_unused if model.materials.respond_to?(:purge_unused)
          model.layers.purge_unused if model.layers.respond_to?(:purge_unused)
          after = {
            "definitions" => model.definitions.length,
            "materials" => model.materials.length,
            "layers" => model.layers.length
          }
          { "ok" => true, "before" => before, "after" => after }
        end
      end

      # ===== visibility ======================================================

      def self.set_visibility(params)
        ids = parse_ids!(params["ids"])
        hidden = params.key?("hidden") ? V.optional_bool(params, "hidden", false) : nil
        locked = params.key?("locked") ? V.optional_bool(params, "locked", false) : nil
        if hidden.nil? && locked.nil?
          raise Core::StructuredError.new(-32602, "pass hidden and/or locked")
        end
        model = E.active_model!
        O.run(model, "Set Visibility") do
          rows = ids.map do |id|
            entity = E.find_deep!(id)
            unless hidden.nil?
              unless entity.respond_to?(:hidden=)
                raise Core::StructuredError.new(-32602, "entity #{id} does not support hidden")
              end
              entity.hidden = hidden
            end
            unless locked.nil?
              unless entity.respond_to?(:locked=)
                raise Core::StructuredError.new(-32602, "entity #{id} does not support locked")
              end
              entity.locked = locked
            end
            {
              "id" => entity.entityID,
              "hidden" => (entity.respond_to?(:hidden?) ? entity.hidden? : nil),
              "locked" => (entity.respond_to?(:locked?) ? entity.locked? : nil)
            }
          end
          { "ok" => true, "entities" => rows }
        end
      end

      def self.contains_entity?(root, target_id)
        return true if root.entityID == target_id
        if root.is_a?(Sketchup::Group)
          root.entities.any? { |child| contains_entity?(child, target_id) }
        elsif root.is_a?(Sketchup::ComponentInstance)
          root.definition.entities.any? { |child| contains_entity?(child, target_id) }
        else
          false
        end
      end

      def self.isolate(params)
        model = E.active_model!
        if params.key?("ids")
          keep_ids = parse_ids!(params["ids"])
        else
          selected = model.selection.to_a
          if selected.empty?
            raise Core::StructuredError.new(-32602, "pass ids or select entities first")
          end
          keep_ids = selected.map(&:entityID)
        end
        O.run(model, "Isolate") do
          top = model.entities.to_a
          keep_top = top.select { |e| keep_ids.any? { |id| contains_entity?(e, id) } }
          if keep_top.empty?
            raise Core::StructuredError.new(-32602, "none of the given ids are in the active model")
          end
          hidden = 0
          top.each do |entity|
            next unless entity.respond_to?(:hidden=)
            should_hide = !keep_top.include?(entity)
            entity.hidden = should_hide
            hidden += 1 if should_hide
          end
          keep_top.each { |e| e.hidden = false if e.respond_to?(:hidden=) }
          { "ok" => true, "visible" => keep_top.length, "hidden" => hidden }
        end
      end

      def self.show_all(_params)
        model = E.active_model!
        O.run(model, "Show All") do
          shown = 0
          model.entities.each do |entity|
            next unless entity.respond_to?(:hidden?) && entity.respond_to?(:hidden=)
            if entity.hidden?
              entity.hidden = false
              shown += 1
            end
          end
          { "ok" => true, "shown" => shown }
        end
      end
    end
  end
end
