# mcp_for_sketchup/mcp_for_sketchup/handlers/materials.rb
module MCPforSketchUp
  module Handlers
    module Materials
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      U = MCPforSketchUp::Helpers::Units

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
          # Unused component/group definitions can keep materials alive; purge
          # them too (Colin_Watch1 remained after a template figure was erased).
          model.definitions.purge_unused if model.respond_to?(:definitions) &&
                                           model.definitions.respond_to?(:purge_unused)
          before = model.materials.length
          model.materials.purge_unused
          { "ok" => true, "removed" => before - model.materials.length,
            "remaining" => model.materials.length }
        end
      end

      # ===== M3b: textures ====================================================

      def self.texture_info(material)
        texture = material && material.texture
        return nil unless texture
        {
          "filename" => texture.filename,
          "width_mm" => texture.width.to_f * U::MM,
          "height_mm" => texture.height.to_f * U::MM,
          "image_width" => texture.image_width,
          "image_height" => texture.image_height
        }
      end

      def self.face_texture_info(face)
        material = face.material
        texture = material && material.texture
        positioned = texture ? (face.texture_positioned?(material) rescue false) : false
        projected = texture ? (face.texture_projected?(material) rescue false) : false
        {
          "id" => face.entityID,
          "type" => "face",
          "material" => material ? material.name : nil,
          "texture" => texture ? texture_info(material) : nil,
          "positioned" => !!positioned,
          "projected" => !!projected
        }
      end

      def self.get_face_texture(params)
        id = V.require_id(params)
        face = E.find_deep!(id)
        unless face.is_a?(Sketchup::Face)
          raise Core::StructuredError.new(-32602,
            "get_face_texture needs a face; entity #{id} is a #{face.typename}")
        end
        face_texture_info(face)
      end

      def self.set_texture(params)
        id = V.require_id(params)
        path = V.require_string(params, "texture")
        name = V.optional_string(params, "material")
        width_mm = V.optional_positive(params, "width_mm")
        height_mm = V.optional_positive(params, "height_mm")
        unless File.file?(path)
          raise Core::StructuredError.new(-32602, "texture file not found: #{path}")
        end
        mat_name = name && !name.strip.empty? ? name.strip : File.basename(path, File.extname(path))
        if mat_name.empty?
          raise Core::StructuredError.new(-32602, "texture material name is empty")
        end
        model = E.active_model!
        O.run(model, "Set Texture (#{mat_name.capitalize})") do
          entity = E.find_deep!(id)
          require_paintable!(entity, id)
          F.require_unshared!(entity, "entity #{id}")
          material = model.materials[mat_name] || model.materials.add(mat_name)
          begin
            material.texture = path
            texture = material.texture
            raise "texture did not load" if texture.nil?
            if width_mm || height_mm
              iw = texture.image_width.to_f
              ih = texture.image_height.to_f
              if width_mm && height_mm
                w_mm, h_mm = width_mm, height_mm
              elsif width_mm
                w_mm = width_mm
                h_mm = width_mm * (ih / iw)
              else
                h_mm = height_mm
                w_mm = height_mm * (iw / ih)
              end
              texture.size = [U.mm_to_inch(w_mm), U.mm_to_inch(h_mm)]
            end
          rescue StandardError => e
            raise Core::StructuredError.new(-32602,
              "cannot load texture from #{path}: #{e.message}")
          end
          apply_to_entity(entity, material)
          {
            "entity" => MCPforSketchUp::Handlers::Geometry.describe_entity(entity),
            "material" => describe_material(material),
            "texture" => texture_info(material)
          }
        end
      end

      def self.face_local_basis(face)
        outer = face.outer_loop
        pts = outer ? outer.vertices.map { |v| p = v.position; [p.x.to_f, p.y.to_f, p.z.to_f] } : []
        if pts.length < 3
          raise Core::StructuredError.new(-32602, "face #{face.entityID} has no vertices")
        end
        origin = pts[0]
        u = nil
        (1...pts.length).each do |i|
          dx = pts[i][0] - origin[0]
          dy = pts[i][1] - origin[1]
          dz = pts[i][2] - origin[2]
          len = Math.sqrt(dx * dx + dy * dy + dz * dz)
          next if len <= 1e-12
          u = [dx / len, dy / len, dz / len]
          break
        end
        if u.nil?
          raise Core::StructuredError.new(-32602, "face #{face.entityID} has no usable edge")
        end
        n = face.normal
        nx, ny, nz = n.x.to_f, n.y.to_f, n.z.to_f
        v = [ny * u[2] - nz * u[1], nz * u[0] - nx * u[2], nx * u[1] - ny * u[0]]
        vlen = Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if vlen <= 1e-12
          raise Core::StructuredError.new(-32602, "face #{face.entityID} has a degenerate normal")
        end
        [origin, u, v.map { |x| x / vlen }]
      end

      def self.position_texture(params)
        id = V.require_id(params)
        mat_name = V.optional_string(params, "material")
        origin_mm = V.optional_coords3(params, "origin")
        rotation_deg = V.optional_number(params, "rotation_deg", 0.0)
        front = V.optional_bool(params, "front", true)
        model = E.active_model!
        O.run(model, "Position Texture") do
        face = E.find_deep!(id)
        unless face.is_a?(Sketchup::Face)
          raise Core::StructuredError.new(-32602,
            "position_texture needs a face; entity #{id} is a #{face.typename}")
        end
        F.require_unshared!(face, "entity #{id}")
        material = mat_name ? model.materials[mat_name] : face.material
        if material.nil?
          raise Core::StructuredError.new(-32602,
            mat_name ? "material '#{mat_name}' not found" : "face #{id} has no material; set a texture first")
        end
        texture = material.texture
        if texture.nil?
          raise Core::StructuredError.new(-32602, "material '#{material.name}' has no texture")
        end
        origin_local, u, v = face_local_basis(face)
        if origin_mm
          placement = F.placement(face).matrix
          origin_in = origin_mm.map { |c| U.mm_to_inch(c) }
          origin_local = F.apply(F.inverse(placement), origin_in)
        end
        rad = rotation_deg.to_f * Math::PI / 180.0
        c = Math.cos(rad)
        s = Math.sin(rad)
        u2 = (0..2).map { |i| u[i] * c + v[i] * s }
        v2 = (0..2).map { |i| -u[i] * s + v[i] * c }
        tile_w = texture.width.to_f
        tile_h = texture.height.to_f
        tile_w = 1.0 if tile_w <= 0
        tile_h = 1.0 if tile_h <= 0
        p0 = origin_local
        pu = (0..2).map { |i| p0[i] + u2[i] * tile_w }
        pv = (0..2).map { |i| p0[i] + v2[i] * tile_h }
        mapping = [
          Geom::Point3d.new(p0[0], p0[1], p0[2]), Geom::Point3d.new(0, 0, 0),
          Geom::Point3d.new(pu[0], pu[1], pu[2]), Geom::Point3d.new(1, 0, 0),
          Geom::Point3d.new(pv[0], pv[1], pv[2]), Geom::Point3d.new(0, 1, 0)
        ]
          ok = face.position_material(material, mapping, front)
          if ok == false
            raise Core::StructuredError.new(-32602,
              "position_material failed for face #{id} and material '#{material.name}'")
          end
          face_texture_info(face)
        end
      end
    end
  end
end
