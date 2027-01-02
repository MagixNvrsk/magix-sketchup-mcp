# mcp_for_sketchup/mcp_for_sketchup/handlers/model.rb
require "set"

module MCPforSketchUp
  module Handlers
    module Model
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames

      DEFAULT_MAX_DEPTH = 3
      DEFAULT_LIMIT = 50
      LIMIT_MAX     = 500   # верхняя граница limit — зеркало Python Field(le=500)

      # ===== get_model_info ==================================================

      def self.get_model_info(_params)
        m = E.active_model!
        bb = m.bounds
        info = {
          "path"        => m.path,
          "title"       => m.title,
          "units"       => "mm",
          "bounding_box_mm" => bbox_mm_or_nil(bb),
          "entity_count" => m.entities.length,
          "layers"       => m.layers.map(&:name),
          # The groups and components open for editing, outermost first:
          # create_component builds in the last one, and refuses while any of
          # them is shared (Frames.require_open_path_unshared!).
          "editing"      => F.editing(m)
        }
        if defined?(MCPforSketchUp::Core::Capabilities)
          info.merge!(MCPforSketchUp::Core::Capabilities.info)
        end
        info
      end

      # ===== list_components =================================================
      #
      # Recursive traversal is bounded by `max_depth` (default 3) and a
      # path-local seen-definitions set to prevent infinite recursion on
      # self-referencing ComponentInstance trees, while still enumerating
      # children of every distinct instance of a shared definition (e.g.
      # four chairs around a table). Bounds are returned in WORLD coordinates
      # (chain of parent transformations applied) so Claude doesn't have to
      # know about local-space nesting. Every row carries `shared`: true for
      # the contents of a definition placed more than once, which the
      # mutating tools refuse to edit; a component row also carries its
      # `definition` name.

      def self.list_components(params)
        recursive = V.optional_bool(params, "recursive", false)
        max_depth = V.optional_int_range(params, "max_depth", min: 1, max: 10, default: DEFAULT_MAX_DEPTH)
        limit, offset, response_format = pagination_params(params)
        m = E.active_model!
        seen = Set.new
        components = collect_components(m.entities, F::IDENTITY,
                                        recursive: recursive,
                                        depth: 0,
                                        max_depth: max_depth,
                                        seen: seen)
        paginate(components, limit, offset, response_format)
      end

      # parent_matrix is the accumulated world matrix (Helpers::Frames);
      # describe_component maps the bounds through it to world space.
      # `shared` is true below a definition with more than one instance;
      # `shared_of` remembers that per definition for the whole traversal, so
      # a component placed N times costs one look at its instances, not N
      # (each look copies all of them).
      #
      # `seen` tracks ComponentDefinition IDs that are currently active on the
      # recursion *path* — definitions are added before descending and removed
      # after. This blocks true cycles (a definition that contains itself)
      # without skipping siblings that merely share a definition.
      def self.collect_components(entities, parent_matrix, recursive:, depth:, max_depth:, seen:, shared: false,
                                  shared_of: {})
        out = []
        return out if depth > max_depth
        entities.each do |entity|
          next unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          out << describe_component(entity, parent_matrix, depth: depth, shared: shared)
          next unless recursive
          def_id = nil
          if entity.is_a?(Sketchup::ComponentInstance)
            def_id = entity.definition.entityID
            next if seen.include?(def_id)  # path-local cycle guard
            seen.add(def_id)
          end
          begin
            sub = E.entity_collection(entity)
            child_matrix = F.multiply(parent_matrix, F.matrix_of(entity.transformation))
            definition = entity.definition
            shared_of[definition] = F.shared?(definition) unless shared_of.key?(definition)
            out.concat(collect_components(sub, child_matrix,
                                          recursive: true,
                                          depth: depth + 1,
                                          max_depth: max_depth,
                                          seen: seen,
                                          shared: shared || shared_of[definition],
                                          shared_of: shared_of))
          ensure
            seen.delete(def_id) if def_id
          end
        end
        out
      end

      # One row: {id, name, type, layer, depth, shared, bbox_mm}, plus
      # `definition` (the definition's name, which the Outliner shows for an
      # unnamed instance) for a component instance; a group's definition is
      # auto-named "Group#N" and is left out. bbox_mm is the entity's world
      # box (Frames.entity_box through parent_matrix) in mm, and is null for
      # an entity without geometry (T-55).
      def self.describe_component(entity, parent_matrix = F::IDENTITY, depth: 0, shared: false)
        row = {
          "id"     => entity.entityID,
          "name"   => entity.name,
          "type"   => entity.is_a?(Sketchup::Group) ? "group" : "component",
          "layer"  => entity.layer.name,
          "depth"  => depth,
          "shared" => shared
        }
        row["definition"] = entity.definition.name if entity.is_a?(Sketchup::ComponentInstance)
        row["bbox_mm"] = F.entity_bbox_mm(entity, parent_matrix)
        row
      end

      # The row of one entity, wherever it is: the walk up its parents gives
      # the world matrix, the depth and whether it is shared (for a shared
      # entity, the first placement's box).
      def self.describe_placed(entity)
        placement = F.placement(entity)
        describe_component(entity, placement.matrix, depth: placement.depth, shared: !placement.shared.nil?)
      end

      # T-55: пустые bounds наружу утекали как ±2.54e31 мм и выглядели
      # валидными координатами. Отдаём null.
      def self.bbox_mm_or_nil(bb)
        return nil if MCPforSketchUp::Helpers::Geometry.empty_bbox?(bb)
        {
          "min" => [U.inch_to_mm(bb.min.x), U.inch_to_mm(bb.min.y), U.inch_to_mm(bb.min.z)],
          "max" => [U.inch_to_mm(bb.max.x), U.inch_to_mm(bb.max.y), U.inch_to_mm(bb.max.z)]
        }
      end

      # T-07: единые параметры и форма пагинации для list/find. Без лимитов
      # рекурсивный обход тяжёлой модели выгружал мегабайты JSON прямо в
      # контекст модели (отказ только на 64 MiB фрейм-капе).
      # P-03 (решение ревью): обход остаётся ПОЛНЫМ (collect + slice) —
      # точный total иначе не получить, а обход всей модели был нормой
      # этого хендлера и до пагинации; цель тикета — размер ОТВЕТА, и она
      # достигнута. Материализация хешей вне страницы — не bottleneck для
      # реальных SketchUp-моделей; traversal-аккумулятор отклонён как
      # сложность без болевой точки.
      def self.pagination_params(params)
        [
          V.optional_int_range(params, "limit", min: 1, max: LIMIT_MAX, default: DEFAULT_LIMIT),
          V.optional_int_nonneg(params, "offset", 0),
          V.optional_enum(params, "response_format", %w[concise detailed], "detailed"),
        ]
      end

      def self.paginate(components, limit, offset, response_format)
        page = components.slice(offset, limit) || []
        if response_format == "concise"
          page = page.map { |c| c.slice("id", "name", "type", "layer", "depth", "shared", "definition") }
        end
        {
          "components" => page,
          "total"      => components.length,
          "offset"     => offset,
          "truncated"  => offset + page.length < components.length,
        }
      end

      # ===== get_component_info ==============================================
      #
      # M-19 (part): walks up from the entity (Frames.placement) instead of
      # searching from the model root, so the box is world and the depth is
      # right however deep the entity sits, and in every edit state (spec §3).
      # An entity inside a definition placed more than once reports its first
      # placement with "shared" => true; list_components lists every placement.

      def self.get_component_info(params)
        id = V.require_id(params)
        entity = E.find!(id)
        E.require_group_or_component!(entity)
        row = describe_placed(entity)
        stats = MCPforSketchUp::Helpers::Geometry.shell_metrics(entity)
        row.merge("closed" => stats[:closed], "volume_mm3" => stats[:volume_mm3])
      end

      # ===== find_components =================================================

      def self.find_components(params)
        name_substring = V.optional_string(params, "name")
        layer_name     = V.optional_string(params, "layer")
        type_filter    = V.optional_enum(params, "type", %w[group component])
        max_depth      = V.optional_int_range(params, "max_depth", min: 1, max: 10, default: DEFAULT_MAX_DEPTH)
        limit, offset, response_format = pagination_params(params)
        m = E.active_model!
        seen = Set.new
        all = collect_components(m.entities, F::IDENTITY,
                                 recursive: true,
                                 depth: 0,
                                 max_depth: max_depth,
                                 seen: seen)
        # T-18: case-insensitive — «table» находит «Table Leg». M-17: у
        # экземпляра компонента совпадает и имя определения — так Outliner
        # называет компоненты из 3D Warehouse и импорта; определения групп
        # («Group#N») в строках нет, они не совпадают.
        needle = name_substring&.downcase
        results = all.select do |c|
          (needle.nil? || c["name"].to_s.downcase.include?(needle) ||
            c["definition"].to_s.downcase.include?(needle)) &&
            (layer_name.nil? || c["layer"] == layer_name) &&
            (type_filter.nil? || c["type"] == type_filter)
        end
        paginate(results, limit, offset, response_format)
      end

      # ===== summarize_scene ==================================================
      #
      # R4 (docs/blender-mcp-adoption-roadmap.md): compact one-row-per-object
      # summary of the model root or of one container's direct contents, with a
      # selectable field set, a substring query and a row limit so a 1493-group
      # model does not flood the context. Cheap fields are computed while
      # filtering; the expensive ones (bbox, children, materials, topology) only
      # for the rows of the returned page. Every row carries its id, so
      # drill-down uses get_component_info / list_entities / summarize_scene
      # with root=id.

      SUMMARY_DEFAULT_FIELDS = %w[name type tag hidden bbox].freeze
      SUMMARY_FIELDS = %w[id name type tag hidden bbox location size children
                          children_count materials topology shared depth definition].freeze
      SUMMARY_CHILDREN_MAX = 100
      SUMMARY_MATERIALS_MAX = 50

      def self.summarize_scene(params)
        fields = summary_fields(params)
        raw_query = params["query"]
        query = raw_query.is_a?(Hash) ? nil : V.optional_string(params, "query")
        filters = summary_filters(raw_query.is_a?(Hash) ? raw_query : params["filters"])
        root_id = params.key?("root") && !params["root"].nil? ? V.require_id(params, "root") : nil
        limit = V.optional_int_range(params, "limit", min: 1, max: LIMIT_MAX, default: DEFAULT_LIMIT)
        offset = V.optional_int_nonneg(params, "offset", 0)

        m = E.active_model!
        if root_id
          root = E.find_deep!(root_id)
          E.require_group_or_component!(root, "root")
          parent_matrix = F.placement(root).matrix
          entities = E.entity_collection(root)
          root_info = {
            "id"   => root.entityID,
            "name" => E.display_name(root),
            "type" => root.is_a?(Sketchup::Group) ? "group" : "component"
          }
        else
          parent_matrix = F::IDENTITY
          entities = m.entities
          root_info = { "id" => nil, "name" => m.title.to_s, "type" => "model" }
        end

        containers = []
        entities.each do |entity|
          next unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          containers << entity
        end
        needle = query&.downcase
        if needle && !needle.empty?
          containers = containers.select do |entity|
            entity.name.to_s.downcase.include?(needle) ||
              (entity.is_a?(Sketchup::ComponentInstance) &&
                entity.definition.name.to_s.downcase.include?(needle))
          end
        end
        unless filters.empty?
          containers = containers.select do |entity|
            summary_matches_filters?(entity, parent_matrix, filters)
          end
        end

        page = containers.slice(offset, limit) || []
        rows = page.map { |entity| summary_row(entity, parent_matrix, fields) }
        {
          "root"          => root_info,
          "fields"        => (["id"] + fields).uniq,
          "rows"          => rows,
          "total"         => containers.length,
          "matched_total" => containers.length,
          "offset"        => offset,
          "returned"      => rows.length,
          "truncated"     => offset + rows.length < containers.length
        }
      end

      SUMMARY_FILTER_KEYS = %w[layer layer_glob material visible bbox].freeze

      def self.summary_filters(raw)
        return {} if raw.nil?
        unless raw.is_a?(Hash)
          raise Core::StructuredError.new(-32602, "filters must be an object")
        end
        unknown = raw.keys - SUMMARY_FILTER_KEYS
        unless unknown.empty?
          raise Core::StructuredError.new(-32602,
            "filters contains unknown field #{unknown.first.inspect}; " \
            "allowed: #{SUMMARY_FILTER_KEYS.join(', ')}")
        end
        spec = {}
        if raw.key?("layer")
          value = raw["layer"]
          list = value.is_a?(Array) ? value : [value]
          unless !list.empty? && list.all? { |v| v.is_a?(String) && !v.empty? }
            raise Core::StructuredError.new(-32602,
              "filters.layer must be a layer name or a non-empty array of names")
          end
          spec[:layers] = list
        end
        if raw.key?("layer_glob")
          value = raw["layer_glob"]
          unless value.is_a?(String) && !value.empty?
            raise Core::StructuredError.new(-32602, "filters.layer_glob must be a non-empty string")
          end
          spec[:layer_glob] = value
        end
        if raw.key?("material")
          value = raw["material"]
          unless value.nil? || value.is_a?(String)
            raise Core::StructuredError.new(-32602,
              "filters.material must be a material name or null")
          end
          spec[:material_present] = true
          spec[:material] = value
        end
        if raw.key?("visible")
          value = raw["visible"]
          unless value == true || value == false
            raise Core::StructuredError.new(-32602, "filters.visible must be true or false")
          end
          spec[:visible] = value
        end
        if raw.key?("bbox")
          bbox = raw["bbox"]
          unless bbox.is_a?(Hash) &&
                 bbox.keys.sort == %w[max min] &&
                 %w[min max].all? do |key|
                   arr = bbox[key]
                   arr.is_a?(Array) && arr.length == 3 &&
                     arr.all? { |v| v.is_a?(Numeric) && v.finite? }
                 end
            raise Core::StructuredError.new(-32602,
              "filters.bbox must be {min:[x,y,z], max:[x,y,z]} with finite numbers")
          end
          lo = bbox["min"].map(&:to_f)
          hi = bbox["max"].map(&:to_f)
          unless (0..2).all? { |i| lo[i] <= hi[i] }
            raise Core::StructuredError.new(-32602, "filters.bbox requires min <= max on every axis")
          end
          spec[:bbox] = { min: lo, max: hi }
        end
        spec
      end

      def self.summary_matches_filters?(entity, parent_matrix, filters)
        layer_name = entity.layer.name.to_s
        if filters[:layers] && !filters[:layers].include?(layer_name)
          return false
        end
        if filters[:layer_glob] &&
           !File.fnmatch(filters[:layer_glob], layer_name, File::FNM_CASEFOLD)
          return false
        end
        if filters.key?(:visible)
          visible = !(entity.hidden? || !entity.layer.visible?)
          return false unless visible == filters[:visible]
        end
        if filters[:material_present]
          names = summary_materials(entity)
          if filters[:material].nil?
            return false unless names.empty?
          else
            return false unless names.include?(filters[:material])
          end
        end
        if filters[:bbox]
          box = F.entity_bbox_mm(entity, parent_matrix)
          return false if box.nil?
          return false unless (0..2).all? do |i|
            box["min"][i] <= filters[:bbox][:max][i] &&
              box["max"][i] >= filters[:bbox][:min][i]
          end
        end
        true
      end

      def self.summary_fields(params)
        raw = params["fields"]
        return SUMMARY_DEFAULT_FIELDS.dup if raw.nil?
        unless raw.is_a?(Array) && !raw.empty?
          raise Core::StructuredError.new(-32602, "field fields must be a non-empty array")
        end
        raw.each do |field|
          unless field.is_a?(String) && SUMMARY_FIELDS.include?(field)
            raise Core::StructuredError.new(-32602,
              "field fields contains unknown field #{field.inspect}; " \
              "allowed: #{SUMMARY_FIELDS.join(', ')}")
          end
        end
        raw.uniq
      end

      def self.summary_row(entity, parent_matrix, fields)
        row = { "id" => entity.entityID }
        fields.each do |field|
          next if field == "id"
          row[field] = summary_field(entity, field, parent_matrix)
        end
        row
      end

      def self.summary_field(entity, field, parent_matrix)
        case field
        when "name"   then entity.name
        when "type"   then entity.is_a?(Sketchup::Group) ? "group" : "component"
        when "tag"    then entity.layer.name
        when "hidden" then entity.hidden? || !entity.layer.visible?
        when "shared" then F.shared?(entity.definition)
        when "depth"  then F.placement(entity).depth
        when "definition"
          entity.is_a?(Sketchup::ComponentInstance) ? entity.definition.name : nil
        when "bbox"
          F.entity_bbox_mm(entity, parent_matrix)
        when "location"
          box = F.entity_bbox_mm(entity, parent_matrix)
          box && box["min"]
        when "size"
          box = F.entity_bbox_mm(entity, parent_matrix)
          box && (0..2).map { |i| box["max"][i] - box["min"][i] }
        when "children_count"
          E.entity_collection(entity).length
        when "children"
          summary_children(entity)
        when "materials"
          summary_materials(entity)
        when "topology"
          summary_topology(entity)
        else
          nil
        end
      end

      # Direct child containers as [{id, name, type}], capped.
      def self.summary_children(entity)
        out = []
        E.entity_collection(entity).each do |child|
          next unless child.is_a?(Sketchup::Group) || child.is_a?(Sketchup::ComponentInstance)
          out << {
            "id"   => child.entityID,
            "name" => child.name,
            "type" => child.is_a?(Sketchup::Group) ? "group" : "component"
          }
          break if out.length >= SUMMARY_CHILDREN_MAX
        end
        out
      end

      # Distinct material names used anywhere in the container's subtree
      # (definition walk, cycle-guarded); sorted, capped.
      def self.summary_materials(entity)
        names = {}
        visited = {}
        stack = [entity]
        until stack.empty?
          current = stack.pop
          if current.respond_to?(:material)
            mat = current.material
            names[mat.name] = true if mat && !mat.name.to_s.empty?
          end
          if current.is_a?(Sketchup::Face) && current.respond_to?(:back_material)
            back = current.back_material
            names[back.name] = true if back && !back.name.to_s.empty?
          end
          next unless current.is_a?(Sketchup::Group) || current.is_a?(Sketchup::ComponentInstance)
          definition = current.definition
          key = definition.object_id
          next if visited[key]
          visited[key] = true
          stack.concat(E.entity_collection(current).to_a)
        end
        names.keys.sort.first(SUMMARY_MATERIALS_MAX)
      end

      # Face and edge counts across the container's subtree (cycle-guarded).
      def self.summary_topology(entity)
        faces = 0
        edges = 0
        visited = {}
        stack = [entity]
        until stack.empty?
          current = stack.pop
          if current.is_a?(Sketchup::Face)
            faces += 1
          elsif current.is_a?(Sketchup::Edge)
            edges += 1
          end
          next unless current.is_a?(Sketchup::Group) || current.is_a?(Sketchup::ComponentInstance)
          definition = current.definition
          key = definition.object_id
          next if visited[key]
          visited[key] = true
          stack.concat(E.entity_collection(current).to_a)
        end
        { "faces" => faces, "edges" => edges }
      end

      # ===== list_layers =====================================================

      def self.list_layers(_params)
        layers = E.active_model!.layers.map do |l|
          {
            "name"    => l.name,
            "visible" => l.visible?,
            "color"   => l.color.to_s,
            "id"      => l.entityID
          }
        end
        { "layers" => layers }
      end

      # ===== create_layer ====================================================

      def self.create_layer(params)
        name = V.require_string(params, "name")
        m = E.active_model!
        O.run(m, "Create Layer (#{name})") do
          layer = m.layers.add(name)
          { "id" => layer.entityID, "name" => layer.name, "visible" => layer.visible? }
        end
      end

      # ===== undo ============================================================
      #
      # SketchUp's Ruby API has no Model#undo. Programmatic undo dispatches the
      # editUndo action via Sketchup.send_action — this triggers the same code
      # path as Edit → Undo in the menu, popping one entry off the undo stack
      # built by the handlers' operations (Helpers::Operation.run).

      def self.undo(_params)
        E.active_model!  # ensure a model is active; raises if not
        Sketchup.send_action("editUndo:")
        { "ok" => true }
      end

      # ===== get_selection (migrated from monolith) ==========================
      #
      # Returns full {id, name, type, bbox_mm} so Claude can re-locate entities
      # by bounding-box if their IDs become stale after destructive ops. A
      # group or component gets the same row as get_component_info (world box,
      # depth, shared); the selection lives in the open edit context, so the
      # walk up its parents is what makes its box world.

      def self.get_selection(_params)
        selection = E.active_model!.selection
        entities = selection.map do |entity|
          if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
            row = describe_placed(entity)
            if entity.is_a?(Sketchup::Group)
              stats = MCPforSketchUp::Helpers::Geometry.shell_metrics(entity)
              row["closed"] = stats[:closed]
              row["volume_mm3"] = stats[:volume_mm3]
            end
            row
          else
            { "id" => entity.entityID, "type" => entity.typename.downcase }
          end
        end
        { "entities" => entities }
      end

      # ===== redo ============================================================
      #
      # SketchUp's Ruby API has no Model#redo either: like undo, programmatic
      # redo dispatches the editRedo action so it follows the same path as
      # Edit → Redo in the menu.

      def self.redo(_params)
        E.active_model!
        Sketchup.send_action("editRedo:")
        { "ok" => true }
      end

      # ===== list_entities ===================================================
      #
      # Read-only view of one container's contents: the current edit context
      # (no entity_id) or the entities of a group / component instance
      # (entity_id). Rows carry a WORLD bbox_mm, so the agent can pick face or
      # edge ids for set_selection and transform_entities. Vertices are listed
      # as {id, type} only.

      ENTITY_TYPES = %w[face edge vertex group component].freeze

      def self.entity_type_of(entity)
        case entity
        when Sketchup::Group then "group"
        when Sketchup::ComponentInstance then "component"
        when Sketchup::Face then "face"
        when Sketchup::Edge then "edge"
        when Sketchup::Vertex then "vertex"
        else nil
        end
      end

      def self.list_entities(params)
        types = params["types"]
        unless types.nil? || (types.is_a?(Array) && !types.empty? &&
                              types.all? { |t| t.is_a?(String) && ENTITY_TYPES.include?(t) })
          raise Core::StructuredError.new(-32602,
            "field types must be a non-empty array of #{ENTITY_TYPES.join('/')}")
        end
        limit, offset, response_format = pagination_params(params)
        model = E.active_model!
        container_entities =
          if params.key?("entity_id")
            cid = V.require_id(params, "entity_id")
            container = E.find_deep!(cid)
            E.require_group_or_component!(container, "entity #{cid}")
            E.entity_collection(container)
          else
            model.active_entities
          end
        # Filtering needs only the entity class and id, so collect lightweight
        # [entity, type] pairs first. Expensive fields (world bbox, edge length,
        # placement walk) are computed only for the rows of the returned page;
        # total/offset/truncated/order and concise stripping stay unchanged.
        matched = []
        container_entities.each do |entity|
          type = entity_type_of(entity)
          next if type.nil?
          next if types && !types.include?(type)
          matched << [entity, type]
        end
        page_items = matched.slice(offset, limit) || []
        page = page_items.map { |entity, type| list_entity_row(entity, type) }
        if response_format == "concise"
          page = page.map { |r| r.slice("id", "type", "name", "bbox_mm") }
        end
        {
          "entities"  => page,
          "total"     => matched.length,
          "offset"    => offset,
          "truncated" => offset + page.length < matched.length
        }
      end

      # Full row for one entity on the returned page. Never called for entities
      # outside the page: bbox/length/placement are the expensive part of
      # list_entities on a container with thousands of edges and faces.
      def self.list_entity_row(entity, type)
        if type == "group" || type == "component"
          describe_placed(entity)
        elsif type == "edge"
          {
            "id" => entity.entityID,
            "type" => type,
            "bbox_mm" => F.world_bbox_mm(entity),
            "length_mm" => U.inch_to_mm(entity.length)
          }
        elsif type == "face"
          { "id" => entity.entityID, "type" => type,
            "bbox_mm" => F.world_bbox_mm(entity) }
        else
          { "id" => entity.entityID, "type" => type }
        end
      end

      # ===== set_selection ===================================================
      #
      # Replaces/updates the UI selection with the given entity ids (faces,
      # edges, groups, components — anything find_deep! resolves). Not a model
      # edit: runs without an operation so it does not add an undo step.

      def self.set_selection(params)
        mode = V.optional_enum(params, "mode", %w[replace add remove toggle], "replace")
        raw_ids = params["ids"]
        unless raw_ids.nil? || raw_ids.is_a?(Array)
          raise Core::StructuredError.new(-32602, "field ids must be an array of entity IDs")
        end
        model = E.active_model!
        selection = model.selection
        targets = Array(raw_ids).map { |raw| E.find_deep!(raw) }
        selection.clear if mode == "replace"
        targets.each do |entity|
          case mode
          when "replace", "add" then selection.add(entity)
          when "remove" then selection.remove(entity)
          when "toggle" then selection.toggle(entity)
          end
        end
        { "count" => selection.length, "ids" => selection.map(&:entityID) }
      end

      # ===== open_context / close_context ====================================
      #
      # Editing context is UI state: Model#active_path= takes the chain of
      # instances from the model root to the open group/component, nil closes
      # every level. Path building follows the copy already open for editing,
      # otherwise the first placed copy (Frames.followed's rule).

      def self.context_path(entity)
        model = E.active_model!
        path = [entity]
        container = entity.parent
        guard = 0
        while container.is_a?(Sketchup::ComponentDefinition)
          guard += 1
          if guard > 64
            raise Core::StructuredError.new(-32603,
              "the entity is nested too deep to open for editing")
          end
          instances = container.instances.select(&:valid?)
          parent_instance = (model.active_path || []).find { |i| i.definition == container } ||
                            instances.find do |i|
                              holding = i.parent
                              !holding.is_a?(Sketchup::ComponentDefinition) ||
                                holding.count_used_instances.positive?
                            end
          parent_instance ||= instances.first
          break if parent_instance.nil?
          path.unshift(parent_instance)
          container = parent_instance.parent
        end
        path
      end

      def self.open_context(params)
        id = V.require_id(params)
        model = E.active_model!
        entity = E.find_deep!(id)
        E.require_group_or_component!(entity, "entity #{id}")
        path = context_path(entity)
        model.active_path = path
        { "editing" => F.editing(model), "opened_id" => entity.entityID }
      end

      def self.close_context(_params)
        model = E.active_model!
        path = model.active_path || []
        parent_path = path[0...-1] || []
        model.active_path = parent_path.empty? ? nil : parent_path
        { "editing" => F.editing(model) }
      end

      # ===== rename_entity ====================================================
      #
      # Renames a group/component instance (name) and sets its description.
      # For a component instance the description belongs to the definition, so
      # a definition placed more than once is refused — make_unique first.

      def self.rename_entity(params)
        id = V.require_id(params)
        name = params.key?("name") ? V.require_string(params, "name") : nil
        description = nil
        if params.key?("description")
          description = params["description"]
          unless description.is_a?(String)
            raise Core::StructuredError.new(-32602, "field description must be a string")
          end
        end
        if name.nil? && description.nil?
          raise Core::StructuredError.new(-32602,
            "rename_entity needs name and/or description")
        end
        model = E.active_model!
        O.run(model, "Rename Entity") do
          entity = E.find_deep!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          entity.name = name unless name.nil?
          unless description.nil?
            if entity.is_a?(Sketchup::ComponentInstance)
              copies = entity.definition.instances.length
              if copies > 1
                raise Core::StructuredError.new(-32602,
                  "entity #{id} shares its component definition with #{copies - 1} other " \
                  "copy/copies; the description belongs to the definition. Make this copy " \
                  "unique first (make_unique), then retry")
              end
              entity.definition.description = description
            elsif entity.respond_to?(:description=)
              entity.description = description
            else
              raise Core::StructuredError.new(-32602,
                "entity #{id} (#{entity.typename}) has no description to set")
            end
          end
          row = describe_placed(entity)
          row["description"] =
            if entity.is_a?(Sketchup::ComponentInstance)
              entity.definition.description
            elsif entity.respond_to?(:description)
              entity.description
            end
          row
        end
      end

      # ===== make_unique ======================================================

      def self.make_unique(params)
        id = V.require_id(params)
        model = E.active_model!
        O.run(model, "Make Unique") do
          entity = E.find_deep!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          unless entity.respond_to?(:make_unique)
            raise Core::StructuredError.new(-32602,
              "entity #{id} (#{entity.typename}) does not support make_unique")
          end
          entity.make_unique
          describe_placed(entity)
        end
      end

      # ===== explode ==========================================================

      def self.explode(params)
        id = V.require_id(params)
        model = E.active_model!
        # SketchUp may merge coplanar faces and drop edges only when the
        # operation commits, so ids collected from entity.explode inside the
        # transaction go stale. Capture the parent and its ids before, commit
        # via O.run, then diff after the commit.
        meta = O.run(model, "Explode") do
          entity = E.find_deep!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          F.require_unshared!(entity, "entity #{id}")
          type = entity.is_a?(Sketchup::Group) ? "group" : "component"
          name = entity.name
          parent_entities = entity.parent.entities
          before_ids = parent_entities.map(&:entityID)
          entity.explode
          { "ok" => true, "id" => id, "type" => type, "name" => name,
            "parent_entities" => parent_entities, "before_ids" => before_ids }
        end
        parent_entities = meta.delete("parent_entities")
        before_ids = meta.delete("before_ids")
        new_ids = parent_entities.to_a.select do |child|
          child.valid? && !before_ids.include?(child.entityID)
        end.map(&:entityID)
        meta.merge("new_entity_ids" => new_ids)
      end

      # ===== batch ============================================================
      #
      # Runs an ordered list of tool calls in ONE undo step: the outer
      # Operation.run holds the transaction and every mutating handler inside
      # joins it (Operation.run's reentrancy flag). An error in any call
      # aborts the whole batch. undo/redo/batch itself are refused inside, and
      # so are eval_ruby (it runs outside Operation.run: its code could call
      # model.abort_operation or undo and break the transaction) and
      # open_context/close_context (they change active_path, which an undo
      # does not roll back, so the batch's steps would depend on editing state).

      BATCH_FORBIDDEN = %w[batch undo redo eval_ruby open_context close_context].freeze

      def self.batch(params)
        calls = params["calls"]
        unless calls.is_a?(Array) && !calls.empty?
          raise Core::StructuredError.new(-32602,
            "field calls must be a non-empty array of {tool, arguments}")
        end
        entries = calls.each_with_index.map do |entry, index|
          unless entry.is_a?(Hash) && entry["tool"].is_a?(String) && !entry["tool"].empty?
            raise Core::StructuredError.new(-32602,
              "calls[#{index}] must be an object with a non-empty string field tool")
          end
          if BATCH_FORBIDDEN.include?(entry["tool"])
            raise Core::StructuredError.new(-32602,
              "calls[#{index}]: #{entry['tool']} cannot be run inside batch")
          end
          arguments = entry["arguments"].nil? ? {} : entry["arguments"]
          unless arguments.is_a?(Hash)
            raise Core::StructuredError.new(-32602,
              "calls[#{index}].arguments must be an object")
          end
          if entry["tool"] == "mirror_entities" && arguments["mode"] == "move"
            raise Core::StructuredError.new(-32602,
              "calls[#{index}]: mirror_entities with mode=move cannot be run inside batch")
          end
          as_name = entry["as"]
          unless as_name.nil? || (as_name.is_a?(String) && !as_name.empty?)
            raise Core::StructuredError.new(-32602,
              "calls[#{index}].as must be a non-empty string")
          end
          { "tool" => entry["tool"], "arguments" => arguments, "as" => as_name }
        end
        model = E.active_model!
        O.run(model, "Batch") do
          env = {}
          results = entries.map do |entry|
            arguments = resolve_batch_refs(entry["arguments"], env)
            value = MCPforSketchUp::Handlers::Dispatch.call_handler(entry["tool"], arguments)
            env[entry["as"]] = value if entry["as"]
            { "tool" => entry["tool"], "ok" => true, "result" => value }
          end
          { "ok" => true, "count" => results.length, "results" => results }
        end
      end

      def self.batch_lookup(path, env)
        name, *rest = path.split(".")
        unless env.key?(name)
          raise Core::StructuredError.new(-32602, "unknown batch reference: #{path}")
        end
        value = env[name]
        rest.each do |part|
          unless value.is_a?(Hash) && value.key?(part)
            raise Core::StructuredError.new(-32602, "unknown batch reference: #{path}")
          end
          value = value[part]
        end
        value
      end

      def self.resolve_batch_refs(value, env)
        case value
        when Hash
          if value.keys == ["$ref"] && value["$ref"].is_a?(String)
            batch_lookup(value["$ref"], env)
          else
            value.each_with_object({}) { |(k, v), out| out[k] = resolve_batch_refs(v, env) }
          end
        when Array
          value.map { |v| resolve_batch_refs(v, env) }
        when String
          value.gsub(/\$\{([^}]+)\}/) do
            found = batch_lookup(Regexp.last_match(1), env)
            unless found.nil? || found.is_a?(String) || found.is_a?(Numeric)
              raise Core::StructuredError.new(-32602,
                "batch reference ${#{Regexp.last_match(1)}} must resolve to a scalar")
            end
            found.to_s
          end
        else
          value
        end
      end
    end
  end
end
