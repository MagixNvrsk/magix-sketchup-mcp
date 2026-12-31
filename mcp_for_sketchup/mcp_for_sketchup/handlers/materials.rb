# mcp_for_sketchup/mcp_for_sketchup/handlers/materials.rb
module MCPforSketchUp
  module Handlers
    module Materials
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames

      NAMED_COLORS = {
        "red"     => [255, 0, 0],
        "green"   => [0, 255, 0],
        "blue"    => [0, 0, 255],
        "yellow"  => [255, 255, 0],
        "cyan"    => [0, 255, 255],
        "turquoise" => [0, 255, 255],
        "magenta" => [255, 0, 255],
        "purple"  => [255, 0, 255],
        "white"   => [255, 255, 255],
        "black"   => [0, 0, 0],
        "brown"   => [139, 69, 19],
        "wood"    => [184, 134, 72],
        "orange"  => [255, 165, 0],
        "gray"    => [128, 128, 128],
        "grey"    => [128, 128, 128]
      }.freeze
      HEX_COLOR_RE = /\A#\h{6}\z/.freeze

      def self.set_material(params)
        id   = V.require_id(params)
        name = V.require_string(params, "material")

        model = E.active_model!
        O.run(model, "Set Material (#{name.capitalize})") do
          entity = E.find!(id)
          require_paintable!(entity, id)
          # A face or edge inside a shared definition would change in every
          # copy; a top-level group or instance is made unique below (T-16).
          F.require_unshared!(entity, "entity #{id}")
          material = ensure_material(model, name)
          apply_to_entity(entity, material)
          # The description is the block's value, so it is built BEFORE the
          # commit: a failure here must roll the paint back, not leave it in
          # the model behind an error the client will answer with a retry or
          # an undo.
          MCPforSketchUp::Handlers::Geometry.describe_entity(entity)
        end
      end

      # What set_material can paint. The Sketchup constants are resolved at
      # call time, so loading this file does not need them.
      def self.paintable?(entity)
        entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) ||
          entity.is_a?(Sketchup::Face) || entity.is_a?(Sketchup::Edge)
      end

      # Refuse what takes no paint (a ComponentDefinition, say) instead of
      # committing nothing and reporting a success.
      def self.require_paintable!(entity, id)
        return entity if paintable?(entity)
        raise Core::StructuredError.new(-32602,
          "set_material needs a group, component instance, face or edge; " \
          "entity #{id} is a #{entity.typename}")
      end

      # How a material spec resolves, in this order:
      #   1. a material of the model with this name, used as is. SketchUp's
      #      Materials#[] matches names without regard to case, so an
      #      existing "Red" is used for "red";
      #   2. a named color or "#rrggbb" in any case, found or created under
      #      its lower-case name, so "Red" and "red" are one material;
      #   3. anything else raises -32602 before a material is created.
      def self.ensure_material(model, name)
        existing = model.materials[name]
        return existing if existing

        canonical = canonical_material_name(name)
        unless canonical
          raise Core::StructuredError.new(-32602,
            "invalid color: #{name.inspect} " \
            "(expected an existing material name, a named color or '#rrggbb')")
        end
        existing = model.materials[canonical]
        return existing if existing

        material = model.materials.add(canonical)
        material.color = pick_color(canonical)
        material
      end

      # The name a color spec is stored under: its lower-case form when it is
      # a named color or a 6-digit hex, else nil.
      def self.canonical_material_name(name)
        name.downcase if color_rgb(name)
      end

      # Resolve a color spec to a Sketchup::Color. Accepts:
      #   - named colors (case-insensitive, see NAMED_COLORS)
      #   - 6-digit hex with leading #, e.g. "#a05030"
      # Anything else raises -32602 so the caller learns instead of getting a
      # silent brown-wood fallback (which used to mask typos like "#XYZ" or
      # 3-/8-char hex).
      def self.pick_color(name)
        rgb = color_rgb(name)
        return Sketchup::Color.new(*rgb) if rgb
        raise Core::StructuredError.new(-32602,
          "invalid color: #{name.inspect} (expected named color or '#rrggbb')")
      end

      # What canonical_material_name and pick_color both recognise as a color
      # spec: [r, g, b] of a named color or of "#rrggbb", in any case; nil
      # for anything else.
      def self.color_rgb(name)
        lowered = name.downcase
        named = NAMED_COLORS[lowered]
        return named if named
        return nil unless HEX_COLOR_RE.match?(lowered)
        [lowered[1..2], lowered[3..4], lowered[5..6]].map { |hex| hex.to_i(16) }
      end

      # Material is applied only to the DIRECT-CHILD faces of the
      # Group/ComponentInstance. Faces inside nested sub-groups remain
      # untouched. This is fine for primitives created by Geometry.create_*
      # and for the top-level result of boolean ops (all faces are direct
      # children), but callers applying a material to a hand-built complex
      # assembly should walk the children themselves.
      # T-16: mutable_* — покраска одного инстанса не должна красить остальные копии.
      def self.apply_to_entity(entity, material)
        if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          E.mutable_entity_collection(entity)
            .grep(Sketchup::Face)
            .each { |face| face.material = material }
        elsif entity.respond_to?(:material=)
          entity.material = material
        end
      end

      # ===== M3a: material library ============================================

      def self.describe_material(m)
        color = m.color
        {
          "name" => m.name,
          "color" => color ? color.to_s : nil,
          "rgb" => color ? color.to_a[0, 3] : nil,
          "alpha" => m.alpha,
          "texture" => (m.texture ? m.texture.filename : nil),
          "metallic" => (m.respond_to?(:metallic_factor) ? m.metallic_factor : nil),
          "roughness" => (m.respond_to?(:roughness_factor) ? m.roughness_factor : nil)
        }
      end

      def self.list_materials(_params)
        model = E.active_model!
        { "materials" => model.materials.map { |m| describe_material(m) } }
      end

      HEX_RE = /\A#\h{6}\z/.freeze

      def self.hex_color!(value, key)
        unless value.is_a?(String) && HEX_RE.match?(value)
          raise Core::StructuredError.new(-32602,
            "field #{key} must be a '#rrggbb' hex color string, got #{value.inspect}")
        end
        r = value[1..2].to_i(16)
        g = value[3..4].to_i(16)
        b = value[5..6].to_i(16)
        Sketchup::Color.new(r, g, b)
      end

      def self.optional_unit!(params, key)
        return nil unless params.key?(key)
        v = params[key]
        raise Core::StructuredError.new(-32602, "field #{key} must be a number") unless v.is_a?(Numeric)
        unless v >= 0.0 && v <= 1.0
          raise Core::StructuredError.new(-32602, "field #{key} must be in 0..1, got #{v}")
        end
        v.to_f
      end

      def self.apply_material_props!(material, params)
        material.color = hex_color!(params["color"], "color") if params.key?("color")
        material.alpha = optional_unit!(params, "alpha") if params.key?("alpha")
        if params.key?("metallic")
          unless material.respond_to?(:metallic_factor=)
            raise Core::StructuredError.new(-32603, "this material has no metallic_factor")
          end
          material.metallic_factor = optional_unit!(params, "metallic")
        end
        if params.key?("roughness")
          unless material.respond_to?(:roughness_factor=)
            raise Core::StructuredError.new(-32603, "this material has no roughness_factor")
          end
          material.roughness_factor = optional_unit!(params, "roughness")
        end
      end

      def self.create_material(params)
        name = V.require_string(params, "name")
        hex_color!(params["color"], "color") if params.key?("color")
        %w[alpha metallic roughness].each { |k| optional_unit!(params, k) if params.key?(k) }
        model = E.active_model!
        O.run(model, "Create Material") do
          if model.materials[name]
            raise Core::StructuredError.new(-32602,
              "material '#{name}' already exists; use edit_material")
          end
          material = model.materials.add(name)
          apply_material_props!(material, params)
          describe_material(material)
        end
      end

      def self.edit_material(params)
        name = V.require_string(params, "name")
        hex_color!(params["color"], "color") if params.key?("color")
        %w[alpha metallic roughness].each { |k| optional_unit!(params, k) if params.key?(k) }
        model = E.active_model!
        O.run(model, "Edit Material") do
          material = model.materials[name]
          raise Core::StructuredError.new(-32602, "material '#{name}' not found") if material.nil?
          apply_material_props!(material, params)
          describe_material(material)
        end
      end

      def self.unpaint(params)
        id = V.require_id(params)
        model = E.active_model!
        O.run(model, "Unpaint") do
          entity = E.find_deep!(id)
          require_paintable!(entity, id)
          F.require_unshared!(entity, "entity #{id}")
          if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
            E.mutable_entity_collection(entity).grep(Sketchup::Face).each { |f| f.material = nil }
            entity.material = nil
          else
            entity.material = nil
          end
          MCPforSketchUp::Handlers::Geometry.describe_entity(entity)
        end
      end

      def self.purge_materials(_params)
        model = E.active_model!
        O.run(model, "Purge Materials") do
          before = model.materials.length
          model.materials.purge_unused
          { "ok" => true, "removed" => before - model.materials.length,
            "remaining" => model.materials.length }
        end
      end
    end
  end
end
