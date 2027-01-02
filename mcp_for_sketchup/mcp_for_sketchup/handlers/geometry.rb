# mcp_for_sketchup/mcp_for_sketchup/handlers/geometry.rb
require_relative "../helpers/marker" unless defined?(MCPforSketchUp::Helpers::Marker)
module MCPforSketchUp
  module Handlers
    module Geometry
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      G = MCPforSketchUp::Helpers::Geometry
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      M = MCPforSketchUp::Helpers::Marker

      def self.create_component(params)
        type = V.require_enum(params, "type", %w[cube cylinder cone sphere])
        # mm → inches for SketchUp internal API
        pos_mm  = V.optional_coords3(params, "position") || [0, 0, 0]
        # require_coords3 (not require_dimensions3) so ignored axes may be 0
        # or negative; validate_min_dimensions! checks only consumed indices.
        dims_mm = V.require_coords3(params, "dimensions")
        validate_min_dimensions!(dims_mm, type)
        pos  = pos_mm.map  { |v| U.mm_to_inch(v) }
        dims = dims_mm.map { |v| U.mm_to_inch(v) }
        # M-07: 3..128. В схеме tools.py этого параметра нет — граница держится
        # только здесь, для прямых TCP-клиентов; сфера строит segments² граней.
        # Проверяется при любом type, хотя куб segments не читает.
        segments = V.optional_int_range(params, "segments", min: 3, max: 128, default: default_segments_for(type))
        # T-54: опциональное имя группы. Без него все созданные группы
        # безымянны — find_components(name=...) бессилен, а модель не может
        # назвать то, что строит, иначе как через eval_ruby.
        name = params.key?("name") ? V.require_string(params, "name") : nil
        marker = M.enabled?(params)

        model = E.active_model!
        # New objects go into the group open for editing, as SketchUp's own
        # tools put them; in a shared one they would appear in every copy, so
        # that is refused before anything starts (spec §6.1).
        F.require_open_path_unshared!(model)
        O.run(model, "Create Component (#{type.capitalize})") do
          group = case type
                  when "cube"     then build_cube(model.active_entities, pos, dims)
                  when "cylinder" then build_cylinder(model.active_entities, pos, dims, segments)
                  when "cone"     then build_cone(model.active_entities, pos, dims, segments)
                  when "sphere"   then build_sphere(model.active_entities, pos, dims, segments)
                  end
          group.name = name if name
          row = describe_entity(group)
          marker_id = M.add(group, model, enabled: marker)
          row["marker_edge"] = marker_id if marker_id
          row
        end
      end

      # Returns {id, name, type, bbox_mm} so Claude can re-locate after destructive ops.
      # A face or an edge (set_material paints them) has no #name: its type is
      # its typename in lower case ("face", "edge") and its name is nil.
      # bbox_mm is in WORLD coordinates: the entity's bounds mapped through the
      # walk up its parents (Frames.world_bbox_mm), for nested entities too.
      # bbox_mm == nil, если у entity пустые bounds (T-55: инвертированный
      # сентинел SketchUp ±1e30" не должен утекать как ±2.54e31 мм).
      def self.describe_entity(entity)
        bbox_mm = F.world_bbox_mm(entity)
        type, name =
          case entity
          when Sketchup::Group             then ["group", entity.name]
          when Sketchup::ComponentInstance then ["component", entity.name]
          else [entity.typename.downcase, nil]
          end
        {
          "id"   => entity.entityID,
          "name" => name,
          "type" => type,
          "bbox_mm" => bbox_mm
        }
      end

      def self.delete_component(params)
        id = V.require_id(params)
        model = E.active_model!
        O.run(model, "Delete Component") do
          entity = E.find!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          F.require_unshared!(entity, "entity #{id}")
          entity.erase!
          { "ok" => true }
        end
      end

      # NOTE: transform_component on a ComponentInstance modifies ONLY the
      # selected instance (its transformation matrix), not the underlying
      # ComponentDefinition. Other instances of the same definition are
      # unchanged. To modify the definition, use eval_ruby.
      #
      # `position` — АБСОЛЮТНАЯ цель (T-04, решение 2026-07-02): entity
      # переносится так, чтобы минимальный угол его bbox оказался ровно в
      # заданной точке (тот же якорь, что у create_component.position).
      # Block A (M-03): цель и bbox — МИРОВЫЕ, и для вложенных entity тоже.
      # rotation/scale остаются относительными: вокруг мировых осей X/Y/Z
      # через центр мирового bbox. Каждое мировое действие W применяется в
      # системе родителя как P⁻¹·W·P (Frames.conjugate), где P — матрица
      # родителей (walk); на верхнем уровне P — единичная.
      # Порядок применения: rotation → scale → position (ПОСЛЕДНЕЙ, и он
      # намеренно не совпадает с порядком аргументов) — дельта берётся от
      # пост-трансформационного мирового bbox-min, итоговый bbox-min равен
      # цели даже в комбинированных вызовах (ревью iter-1, CRIT-5).
      def self.transform_component(params)
        id = V.require_id(params)
        # position/scale in mm (rotation in degrees — not a size)
        position_mm = V.optional_coords3(params, "position")
        rotation    = V.optional_coords3(params, "rotation")
        scale       = V.optional_coords3(params, "scale")
        # T-17: |s| ≤ 1e-9 — сингулярная матрица, необратимая порча геометрии;
        # на SU2026 Transformation#inverse на ней кидает ArgumentError.
        # Fail-closed до старта operation.
        scale&.each_with_index do |s, i|
          next if s.abs > 1e-9
          raise MCPforSketchUp::Core::StructuredError.new(-32602,
            "field scale[#{i}] must be non-zero (|s| > 1e-9), got #{s}")
        end
        position    = position_mm&.map { |v| U.mm_to_inch(v) }

        model = E.active_model!
        O.run(model, "Transform Component") do
          entity = E.find!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          parent = F.require_unshared!(entity, "entity #{id}").matrix
          if rotation
            apply_rotation(entity, rotation, parent, F.center(entity_world_box(entity, parent, id)))
          end
          if scale
            center = F.center(entity_world_box(entity, parent, id))
            entity.transform!(F.transformation(F.conjugate(F.scaling(center, *scale), parent)))
          end
          if position
            world_min = entity_world_box(entity, parent, id)[0]
            delta = position_delta(world_min, position)
            entity.transform!(F.transformation(F.conjugate(F.translation(*delta), parent)))
          end
          describe_entity(entity)
        end
      end

      # ----- private builders ----------------------------------------------

      # The entity's world box (Frames.entity_box), or -32602 for an entity
      # with no geometry: there is no box to move, turn or scale about.
      def self.entity_world_box(entity, parent, id)
        box = F.entity_box(entity, parent)
        return box if box
        raise MCPforSketchUp::Core::StructuredError.new(-32602,
          "entity #{id} has no geometry, so it has no bounding box to move, rotate or scale")
      end

      # Pure math (юнит-тестится без SketchUp): вектор переноса, доставляющий
      # мировой bbox-min `world_min` в точку `target`. Оба — [x, y, z] в
      # дюймах.
      def self.position_delta(world_min, target)
        [target[0] - world_min[0],
         target[1] - world_min[1],
         target[2] - world_min[2]]
      end

      def self.default_segments_for(type)
        case type
        when "cylinder", "cone" then 24
        when "sphere"           then 16
        else nil
        end
      end

      # MR-2 (финальное ревью батча 1) + P-13/C-13 (ревью батча 2): floor
      # per-type. Box вырождается только у merge-tolerance SketchUp
      # (0.001" = 0.0254 мм) — floor 0.1 мм (4× запас) пропускает
      # легитимный шпон/лист 0.5–0.8 мм. Криволинейные (sphere/cylinder/
      # cone) вырождаются раньше из-за тесселяции — floor 1.0 мм; полюса
      # сфер дополнительно проверяет polar-chord формула в build_sphere.
      MIN_DIMENSION_MM_BOX    = 0.1
      MIN_DIMENSION_MM_CURVED = 1.0
      MIN_POLAR_CHORD_MM = 0.04  # ~1.6 × merge-tolerance (0.0254 мм) — P-13

      # Проверяются только индексы, которые билдер реально потребляет
      # (контракт tools.py): cube — [x,y,z]; cylinder/cone — [0]=diameter,
      # [2]=height ([1] игнорируется); sphere — только [0]=diameter.
      # Игнорируемые индексы floor'ом не режем: [10, 0.5, 10] для цилиндра
      # валиден по докстрингу.
      CONSUMED_DIM_INDICES = {
        "cube"     => [0, 1, 2],
        "cylinder" => [0, 2],
        "cone"     => [0, 2],
        "sphere"   => [0],
      }.freeze

      def self.validate_min_dimensions!(dims_mm, type)
        floor = type == "cube" ? MIN_DIMENSION_MM_BOX : MIN_DIMENSION_MM_CURVED
        CONSUMED_DIM_INDICES.fetch(type, [0, 1, 2]).each do |i|
          d = dims_mm[i]
          next if d >= floor
          raise MCPforSketchUp::Core::StructuredError.new(-32602,
            "dimensions[#{i}] must be >= #{floor} mm for type #{type}, got #{d} — " \
            "sub-millimeter geometry collapses into SketchUp's merge tolerance")
        end
        dims_mm
      end

      def self.build_cube(entities, pos, dims)
        G.make_box(entities, pos[0], pos[1], pos[2], dims[0], dims[1], dims[2])
      end

      def self.build_cylinder(entities, pos, dims, segments)
        raise MCPforSketchUp::Core::StructuredError.new(-32602, "segments must be >= 3 for cylinders") if segments < 3
        radius = dims[0] / 2.0
        height = dims[2]
        center = [pos[0] + radius, pos[1] + radius, pos[2]]
        group = entities.add_group
        face = group.entities.add_face(G.circle_points(center, radius, segments))
        sign = face.normal.z >= 0 ? 1 : -1
        face.pushpull(sign * height)
        group
      end

      def self.build_cone(entities, pos, dims, segments)
        raise MCPforSketchUp::Core::StructuredError.new(-32602, "segments must be >= 3 for cones") if segments < 3
        radius = dims[0] / 2.0
        height = dims[2]
        center = [pos[0] + radius, pos[1] + radius, pos[2]]
        apex   = [center[0], center[1], center[2] + height]
        group = entities.add_group
        circle = G.circle_points(center, radius, segments)
        base = group.entities.add_face(circle)
        # Основание должно смотреть наружу, то есть вниз, и это нужно сделать ДО
        # боковых граней: SketchUp ориентирует новую грань как соседей. Круг на
        # z = 0 он разворачивает вниз сам, выше — оставляет нормаль по порядку
        # вершин (вверх, внутрь конуса), и боковые грани повторяли бы её: конус
        # выходил вывернутым (live, SketchUp 2026.1: на z = 50 ни одна из 25
        # граней не смотрела наружу).
        base.reverse! if base.normal.z > 0
        (0...segments).each do |i|
          j = (i + 1) % segments
          group.entities.add_face(circle[i], circle[j], apex)
        end
        group
      end

      def self.build_sphere(entities, pos, dims, segments)
        # segments 1-2 молча дают вырожденную геометрию (нет ни одного
        # полноценного кольца) — отклоняем как invalid params.
        raise MCPforSketchUp::Core::StructuredError.new(-32602, "segments must be >= 3 for spheres") if segments < 3
        radius = dims[0] / 2.0
        # MR-2: самое короткое ребро UV-сферы — хорда первого полярного
        # кольца: 2·r·sin²(π/segments). Тоньше MIN_POLAR_CHORD_MM (~1.6×
        # merge-tolerance) — add_face молча склеит вершины, оболочка выйдет
        # дырявой (floor'ом это не ловится: d=10 мм при segments=96 вырожден).
        polar_chord_mm = 2.0 * U.inch_to_mm(radius) * Math.sin(Math::PI / segments)**2
        if polar_chord_mm < MIN_POLAR_CHORD_MM
          raise MCPforSketchUp::Core::StructuredError.new(-32602,
            "sphere too small for #{segments} segments: polar-ring chord " \
            "#{polar_chord_mm.round(4)} mm < #{MIN_POLAR_CHORD_MM} mm — " \
            "reduce segments or enlarge the sphere")
        end
        center = [pos[0] + radius, pos[1] + radius, pos[2] + radius]
        group = entities.add_group
        # UV-sphere: latitude × longitude grid
        points = []
        (0..segments).each do |lat_i|
          lat = Math::PI * lat_i / segments
          (0..segments).each do |lon_i|
            lon = 2 * Math::PI * lon_i / segments
            points << [
              center[0] + radius * Math.sin(lat) * Math.cos(lon),
              center[1] + radius * Math.sin(lat) * Math.sin(lon),
              center[2] + radius * Math.cos(lat)
            ]
          end
        end
        (0...segments).each do |lat_i|
          (0...segments).each do |lon_i|
            i1 = lat_i * (segments + 1) + lon_i
            i2 = i1 + 1
            i3 = i1 + segments + 1
            i4 = i3 + 1
            begin
              if lat_i == 0
                # Северная полярная полоса: p1 и p2 — обе копии полюса
                # (sin 0 = 0) ⇒ квад вырожден. Явный треугольник
                # полюс → две точки первого кольца. Deep-research T-02.
                group.entities.add_face(points[i1], points[i4], points[i3])
              elsif lat_i == segments - 1
                # Южная полоса: p3/p4 — копии южного полюса (sin π ≈ 1e-16).
                group.entities.add_face(points[i1], points[i2], points[i4])
              else
                group.entities.add_face(points[i1], points[i2], points[i4], points[i3])
              end
            rescue StandardError => e
              # Последний рубеж: не должен срабатывать для сфер — полюсные
              # вырождения обработаны выше явными треугольниками.
              MCPforSketchUp::Core::Logger.log("DEBUG",
                "build_sphere: skipped degenerate face at pole: #{e.class}: #{e.message}")
            end
          end
        end
        # Оболочка выходит вывернутой (live, SketchUp 2026.1: 0 из 256 граней
        # наружу): первая грань, северный полярный треугольник, берёт нормаль по
        # порядку вершин — внутрь, а остальные ориентируются как соседи. Грани
        # согласованы между собой, поэтому решение одно на всю оболочку: если
        # первая смотрит к центру сферы, а не от него, разворачиваем все.
        faces = group.entities.grep(Sketchup::Face)
        unless faces.empty?
          normal = faces.first.normal
          mid    = faces.first.bounds.center
          outward = normal.x * (mid.x - center[0]) + normal.y * (mid.y - center[1]) +
                    normal.z * (mid.z - center[2])
          faces.each(&:reverse!) if outward < 0
        end
        group
      end

      # Turns about the world X, then Y, then Z axis through `center`, the
      # centre of the world bbox taken once before the first turn; zero angles
      # are skipped. `parent` is the matrix of the entity's parents
      # (Frames.placement).
      def self.apply_rotation(entity, rot_degrees, parent, center)
        rot_degrees.each_with_index do |deg, i|
          next if deg == 0
          entity.transform!(F.transformation(F.conjugate(F.rotation(center, i, deg), parent)))
        end
      end

      # ----- M1: transform_entities / copy_entities --------------------------

      # World-space action from the transform_entities arguments: rotation in
      # degrees about the world X, then Y, then Z axes through `center`, then
      # scale (and/or mirror) about `center`, then a world translation in mm.
      # Standard matrix composition: W = T * S * R.
      def self.world_action(center, move_mm, rotation, scale, mirror)
        w = F::IDENTITY
        if rotation
          rx, ry, rz = rotation
          w = F.multiply(F.rotation(center, 0, rx), w)
          w = F.multiply(F.rotation(center, 1, ry), w)
          w = F.multiply(F.rotation(center, 2, rz), w)
        end
        factors = scale ? scale.dup : nil
        if mirror
          factors ||= [1.0, 1.0, 1.0]
          index = { "x" => 0, "y" => 1, "z" => 2 }[mirror]
          factors = factors.dup
          factors[index] = -factors[index]
        end
        w = F.multiply(F.scaling(center, *factors), w) if factors
        if move_mm
          delta = move_mm.map { |v| U.mm_to_inch(v) }
          w = F.multiply(F.translation(*delta), w)
        end
        w
      end

      # Resolved transform targets with duplicates and descendants removed:
      # exact repeats by entityID keep the first occurrence, and a face/edge
      # or nested group whose holding/container definition belongs to another
      # target group/component is dropped, because transforming the whole
      # container already moves it (applying both would move it twice).
      def self.dedup_transform_targets(entities)
        seen = {}
        unique = entities.reject do |entity|
          id = entity.entityID
          if seen[id]
            true
          else
            seen[id] = true
            false
          end
        end
        target_defs = unique.select do |entity|
          entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
        end.map(&:definition)
        return unique if target_defs.empty?

        unique.reject do |entity|
          holder = entity.respond_to?(:parent) ? entity.parent : nil
          inside = false
          64.times do
            break unless holder.is_a?(Sketchup::ComponentDefinition)
            if target_defs.any? { |definition| definition.equal?(holder) || definition == holder }
              inside = true
              break
            end
            instance = holder.instances.first
            break if instance.nil?
            holder = instance.parent
          end
          inside
        end
      end

      # Move / rotate / scale / mirror several entities at once, whole objects
      # or raw faces and edges. The action is one world-space transform about
      # the centre of their combined world bbox; mm and degrees at the boundary.
      def self.transform_entities(params)
        raw_ids = params["ids"]
        unless raw_ids.is_a?(Array) && !raw_ids.empty?
          raise Core::StructuredError.new(-32602, "field ids must be a non-empty array")
        end
        move = V.optional_coords3(params, "move")
        rotation = V.optional_coords3(params, "rotation")
        scale = V.optional_coords3(params, "scale")
        mirror = V.optional_enum(params, "mirror", %w[x y z])
        if move.nil? && rotation.nil? && scale.nil? && mirror.nil?
          raise Core::StructuredError.new(-32602,
            "transform_entities needs at least one of move, rotation, scale, mirror")
        end
        scale&.each_with_index do |s, i|
          next if s.abs > 1e-9
          raise Core::StructuredError.new(-32602,
            "field scale[#{i}] must be non-zero (|s| > 1e-9), got #{s}")
        end
        model = E.active_model!
        O.run(model, "Transform Entities") do
          targets = dedup_transform_targets(raw_ids.map { |raw| E.find_deep!(raw) })
          targets.each do |entity|
            unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) ||
                   entity.is_a?(Sketchup::Face) || entity.is_a?(Sketchup::Edge)
              raise Core::StructuredError.new(-32602,
                "transform_entities supports groups, components, faces and edges; " \
                "entity #{entity.entityID} is a #{entity.typename}. Transform a vertex " \
                "through the edge or face that owns it.")
            end
            F.require_unshared!(entity, "entity #{entity.entityID}")
          end
          boxes = targets.map { |e| F.entity_box(e, F.placement(e).matrix) }.compact
          if boxes.empty?
            raise Core::StructuredError.new(-32602,
              "the selected entities have no geometry to move, rotate or scale")
          end
          lo = (0..2).map { |i| boxes.map { |b| b[0][i] }.min }
          hi = (0..2).map { |i| boxes.map { |b| b[1][i] }.max }
          center = F.center([lo, hi])
          world = world_action(center, move, rotation, scale, mirror)

          sub_entities = {}
          targets.each do |entity|
            if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
              parent = F.placement(entity).matrix
              entity.transform!(F.transformation(F.conjugate(world, parent)))
            else
              holding = entity.parent
              entries = holding.respond_to?(:entities) ? holding.entities : holding
              sub_entities[entries] ||= []
              sub_entities[entries] << entity
            end
          end
          sub_entities.each do |entries, list|
            parent = F.placement(list.first).matrix
            entries.transform_entities(F.transformation(F.conjugate(world, parent)), list)
          end
          { "entities" => targets.map { |e| describe_entity(e) } }
        end
      end

      # Copies groups and component instances: a linear array with `offset`
      # (the step between copies, mm) or a circular array with `angle_deg`
      # (the angle between copies, degrees) about `axis` through `pivot`
      # (default: the combined world bbox centre). Each copy is its own undo-
      # step neighbour: the whole call is one undo step.
      def self.copy_entities(params)
        raw_ids = params["ids"]
        unless raw_ids.is_a?(Array) && !raw_ids.empty?
          raise Core::StructuredError.new(-32602, "field ids must be a non-empty array")
        end
        count = V.optional_int_range(params, "count", min: 1, max: 100, default: 1)
        offset = V.optional_coords3(params, "offset")
        angle = V.optional_number(params, "angle_deg", nil)
        axis = V.optional_enum(params, "axis", %w[x y z], "z")
        pivot = V.optional_coords3(params, "pivot")
        if offset && !angle.nil?
          raise Core::StructuredError.new(-32602,
            "pass either offset (linear array) or angle_deg (circular array), not both")
        end
        if !angle.nil? && angle.abs <= 1e-9
          raise Core::StructuredError.new(-32602,
            "field angle_deg must be non-zero, got #{angle}")
        end
        if count > 1 && offset.nil? && angle.nil?
          raise Core::StructuredError.new(-32602,
            "pass offset (linear array) or angle_deg (circular array); without a step copies overlap in place")
        end
        model = E.active_model!
        O.run(model, "Copy Entities") do
          sources = raw_ids.map { |raw| E.find_deep!(raw) }
          sources.each do |entity|
            unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
              raise Core::StructuredError.new(-32602,
                "copy_entities supports groups and component instances only; " \
                "entity #{entity.entityID} is a #{entity.typename}")
            end
            F.require_unshared!(entity, "entity #{entity.entityID}")
          end
          marker_enabled = M.enabled?(params)
          center = nil
          if angle
            if pivot
              center = pivot.map { |v| U.mm_to_inch(v) }
            else
              boxes = sources.map { |e| F.entity_box(e, F.placement(e).matrix) }.compact
              if boxes.empty?
                raise Core::StructuredError.new(-32602,
                  "source entities have no geometry to compute a pivot; pass pivot")
              end
              lo = (0..2).map { |i| boxes.map { |b| b[0][i] }.min }
              hi = (0..2).map { |i| boxes.map { |b| b[1][i] }.max }
              center = F.center([lo, hi])
            end
          end
          axis_index = { "x" => 0, "y" => 1, "z" => 2 }[axis]
          created = []
          sources.each do |source|
            parent_matrix = F.placement(source).matrix
            container = source.parent.entities
            count.times do |k|
              step = k + 1
              world =
                if angle
                  F.rotation(center, axis_index, angle * step)
                else
                  step_offset = offset || [0.0, 0.0, 0.0]
                  F.translation(*step_offset.map { |v| U.mm_to_inch(v) * step })
                end
              copy = container.add_instance(source.definition, source.transformation)
              if copy.is_a?(Sketchup::Group) && copy.respond_to?(:make_unique)
                copy.make_unique
              end
              copy.transform!(F.transformation(F.conjugate(world, parent_matrix)))
              copy.name = source.name unless source.name.to_s.empty?
              created << copy
            end
          end
          marker_ids = created.map { |c| M.add(c, model, enabled: marker_enabled) }.compact
          payload = { "created" => created.map { |c| describe_entity(c) }, "count" => created.length }
          unless marker_ids.empty?
            payload["marker_edges"] = marker_ids
            payload["marker_edge"] = marker_ids.first
          end
          payload
        end
      end

      # ----- M2: drawing and solid editing ------------------------------------

      AXIS_FRAMES = {
        "z" => [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        "x" => [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        "y" => [[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
      }.freeze

      def self.pt_mm(coords)
        Geom::Point3d.new(U.mm_to_inch(coords[0].to_f),
                          U.mm_to_inch(coords[1].to_f),
                          U.mm_to_inch(coords[2].to_f))
      end

      def self.vec3(v)
        Geom::Vector3d.new(v[0].to_f, v[1].to_f, v[2].to_f)
      end

      def self.add_scaled(base, u, fu, v, fv)
        [base[0] + u[0] * fu + v[0] * fv,
         base[1] + u[1] * fu + v[1] * fv,
         base[2] + u[2] * fu + v[2] * fv]
      end

      def self.require_points_array(params, key, min_len)
        v = params[key]
        raise Core::StructuredError.new(-32602, "missing required field: #{key}") if v.nil?
        ok = v.is_a?(Array) && v.length >= min_len &&
             v.all? { |c| c.is_a?(Array) && c.length == 3 && c.all? { |n| n.is_a?(Numeric) } }
        unless ok
          raise Core::StructuredError.new(-32602,
            "field #{key} must be an array of at least #{min_len} [x, y, z] number triples")
        end
        v
      end

      # Draw one shape as a new group in the current edit context. Geometry
      # is built in mm; line / polyline make edges, the rest a closed face
      # (arc: edges). The new group is named when `name` is given.
      def self.draw_entity(params)
        type = V.require_enum(params, "type",
                              %w[line polyline rectangle circle arc polygon])
        axis = V.optional_enum(params, "axis", %w[x y z], "z")
        name = V.optional_string(params, "name")
        marker = M.enabled?(params)
        model = E.active_model!
        O.run(model, "Draw Entity") do
          group = model.active_entities.add_group
          ents = group.entities
          normal, u, v = AXIS_FRAMES[axis]
          case type
          when "line"
            start = V.require_coords3(params, "start")
            finish = V.require_coords3(params, "end")
            edge = ents.add_line(pt_mm(start), pt_mm(finish))
            raise Core::StructuredError.new(-32603, "could not create line") if edge.nil?
          when "polyline"
            points = require_points_array(params, "points", 2)
            points.each_cons(2) do |a, b|
              edge = ents.add_line(pt_mm(a), pt_mm(b))
              raise Core::StructuredError.new(-32603, "could not create polyline") if edge.nil?
            end
          when "rectangle"
            origin = V.optional_coords3(params, "origin") || [0.0, 0.0, 0.0]
            width = V.require_positive(params, "width")
            height = V.require_positive(params, "height")
            pts = [origin,
                   add_scaled(origin, u, width, v, 0.0),
                   add_scaled(origin, u, width, v, height),
                   add_scaled(origin, u, 0.0, v, height)]
            face = ents.add_face(pts.map { |c| pt_mm(c) })
            raise Core::StructuredError.new(-32603, "could not create rectangle") if face.nil?
          when "circle"
            center = V.require_coords3(params, "center")
            radius = V.require_positive(params, "radius")
            segments = V.optional_int_range(params, "segments", min: 3, max: 128, default: 24)
            edges = ents.add_circle(pt_mm(center), vec3(normal), U.mm_to_inch(radius), segments)
            raise Core::StructuredError.new(-32603, "could not create circle") if edges.nil? || edges.empty?
            ents.add_face(edges)
          when "arc"
            center = V.require_coords3(params, "center")
            radius = V.require_positive(params, "radius")
            segments = V.optional_int_range(params, "segments", min: 3, max: 128, default: 12)
            a0 = V.optional_number(params, "start_angle_deg", 0.0)
            a1 = V.optional_number(params, "end_angle_deg", 90.0)
            edges = ents.add_arc(pt_mm(center), vec3(u), vec3(normal), U.mm_to_inch(radius),
                                 a0 * Math::PI / 180.0, a1 * Math::PI / 180.0, segments)
            raise Core::StructuredError.new(-32603, "could not create arc") if edges.nil? || edges.empty?
          when "polygon"
            center = V.require_coords3(params, "center")
            radius = V.require_positive(params, "radius")
            sides = V.optional_int_range(params, "sides", min: 3, max: 64, default: 6)
            pts = (0...sides).map do |i|
              ang = 2.0 * Math::PI * i / sides
              add_scaled(center, u, radius * Math.cos(ang), v, radius * Math.sin(ang))
            end
            face = ents.add_face(pts.map { |c| pt_mm(c) })
            raise Core::StructuredError.new(-32603, "could not create polygon") if face.nil?
          end
          group.name = name if name
          row = describe_entity(group)
          marker_id = M.add(group, model, enabled: marker)
          row["marker_edge"] = marker_id if marker_id
          row
        end
      end

      # Push/pull a face along its normal by `distance` mm (negative cuts in).
      def self.push_pull(params)
        id = V.require_id(params)
        distance = params["distance"]
        raise Core::StructuredError.new(-32602, "missing required field: distance") if distance.nil?
        unless distance.is_a?(Numeric)
          raise Core::StructuredError.new(-32602, "field distance must be a number")
        end
        if distance.abs <= 1e-9
          raise Core::StructuredError.new(-32602, "field distance must be non-zero, got #{distance}")
        end
        model = E.active_model!
        O.run(model, "Push/Pull") do
          face = E.find_deep!(id)
          unless face.is_a?(Sketchup::Face)
            raise Core::StructuredError.new(-32602,
              "push_pull needs a face; entity #{id} is a #{face.typename}")
          end
          F.require_unshared!(face, "entity #{id}")
          face.pushpull(U.mm_to_inch(distance))
          { "id" => id, "type" => "face", "valid" => face.valid?,
            "bbox_mm" => face.valid? ? F.world_bbox_mm(face) : nil }
        end
      end

      # Follow Me: extrude `face_id` along the path of `edge_ids`.
      def self.follow_me(params)
        face_id = V.require_id(params, "face_id")
        edge_ids = params["edge_ids"]
        unless edge_ids.is_a?(Array) && !edge_ids.empty?
          raise Core::StructuredError.new(-32602, "field edge_ids must be a non-empty array")
        end
        model = E.active_model!
        O.run(model, "Follow Me") do
          face = E.find_deep!(face_id)
          unless face.is_a?(Sketchup::Face)
            raise Core::StructuredError.new(-32602,
              "follow_me needs a face; entity #{face_id} is a #{face.typename}")
          end
          F.require_unshared!(face, "entity #{face_id}")
          edges = edge_ids.map do |raw|
            e = E.find_deep!(raw)
            unless e.is_a?(Sketchup::Edge)
              raise Core::StructuredError.new(-32602,
                "follow_me path needs edges; entity #{e.entityID} is a #{e.typename}")
            end
            F.require_unshared!(e, "entity #{e.entityID}")
            e
          end
          unless edges.all? { |e| e.parent.equal?(face.parent) }
            raise Core::StructuredError.new(-32602,
              "face and path edges must be in the same group/definition")
          end
          face.followme(edges)
          { "id" => face_id, "type" => "face", "valid" => face.valid?,
            "bbox_mm" => face.valid? ? F.world_bbox_mm(face) : nil }
        end
      end

      def self.container_of(entity)
        holding = entity.parent
        holding.respond_to?(:entities) ? holding.entities : holding
      end

      # Weld the given edges of one group/definition into Curves.
      def self.weld_edges(params)
        raw_ids = params["ids"]
        unless raw_ids.is_a?(Array) && raw_ids.length >= 2
          raise Core::StructuredError.new(-32602, "field ids must be an array of at least 2 edge IDs")
        end
        model = E.active_model!
        O.run(model, "Weld Edges") do
          edges = raw_ids.map do |raw|
            e = E.find_deep!(raw)
            unless e.is_a?(Sketchup::Edge)
              raise Core::StructuredError.new(-32602,
                "weld_edges needs edges; entity #{e.entityID} is a #{e.typename}")
            end
            F.require_unshared!(e, "entity #{e.entityID}")
            e
          end
          containers = edges.map { |e| container_of(e) }
          unless containers.all? { |c| c.equal?(containers.first) }
            raise Core::StructuredError.new(-32602,
              "weld_edges needs edges from the same group/definition")
          end
          curves = containers.first.weld(edges)
          { "ok" => true, "curves" => Array(curves).length }
        end
      end

      # Soften/smooth edges of a group/component whose adjacent faces bend by
      # at most `angle_deg` degrees.
      def self.soften_smooth(params)
        id = V.require_id(params)
        angle = V.optional_number(params, "angle_deg", 20.0)
        soft = V.optional_bool(params, "soft", true)
        smooth = V.optional_bool(params, "smooth", true)
        unless angle > 0 && angle <= 180
          raise Core::StructuredError.new(-32602,
            "field angle_deg must be in (0, 180], got #{angle}")
        end
        model = E.active_model!
        O.run(model, "Soften Smooth") do
          entity = E.find_deep!(id)
          E.require_group_or_component!(entity, "entity #{id}")
          F.require_unshared!(entity, "entity #{id}")
          collection = E.mutable_entity_collection(entity)
          threshold = angle * Math::PI / 180.0
          count = 0
          collection.grep(Sketchup::Edge).each do |edge|
            faces = edge.faces
            next unless faces.length == 2
            ang = faces[0].normal.angle_between(faces[1].normal)
            next if ang > threshold + 1e-9
            edge.soft = soft
            edge.smooth = smooth
            count += 1
          end
          { "ok" => true, "edges" => count }
        end
      end

      # Outer Shell of two groups: the union of their shells as a new group.
      def self.outer_shell(params)
        target_id = V.require_id(params, "target_id")
        tool_id = V.require_id(params, "tool_id")
        if target_id == tool_id
          raise Core::StructuredError.new(-32602, "target_id and tool_id must be different entities")
        end
        model = E.active_model!
        O.run(model, "Outer Shell") do
          target = E.find_deep!(target_id)
          tool = E.find_deep!(tool_id)
          [["target_id", target_id, target], ["tool_id", tool_id, tool]].each do |label, id, ent|
            unless ent.is_a?(Sketchup::Group)
              raise Core::StructuredError.new(-32602,
                "outer_shell needs groups; #{label} #{id} is a #{ent.typename}")
            end
            F.require_unshared!(ent, "entity #{id}")
          end
          result = target.outer_shell(tool)
          if result.nil?
            raise Core::StructuredError.new(-32603,
              "outer_shell returned nothing; both groups must be manifold solids")
          end
          describe_entity(result).merge(
            "originals_deleted" => true,
            "consumed_ids" => [target_id, tool_id]
          )
        end
      end

      # Delete any entities by id (groups, components, faces, edges).
      def self.delete_entities(params)
        raw_ids = params["ids"]
        unless raw_ids.is_a?(Array) && !raw_ids.empty?
          raise Core::StructuredError.new(-32602, "field ids must be a non-empty array")
        end
        ignore_missing = V.optional_bool(params, "ignore_missing", false)
        model = E.active_model!
        O.run(model, "Delete Entities") do
          entities = []
          missing = []
          raw_ids.each do |raw|
            begin
              entities << E.find_deep!(raw)
            rescue Core::StructuredError => e
              if ignore_missing && e.code == -32602 && e.message.match?(/\Aentity \d+ not found\z/)
                begin
                  missing << Integer(raw.to_s, 10)
                rescue ArgumentError, TypeError
                  missing << raw
                end
              else
                raise
              end
            end
          end
          entities.each do |e|
            F.require_unshared!(e, "entity #{e.entityID}")
            unless e.respond_to?(:erase!)
              raise Core::StructuredError.new(-32602,
                "entity #{e.entityID} (#{e.typename}) cannot be deleted")
            end
          end
          deleted = 0
          entities.each do |e|
            next unless e.valid?
            e.erase!
            deleted += 1
          end
          { "ok" => true, "deleted" => deleted, "missing" => missing }
        end
      end

      # ----- M2 finish: offset_edges / intersect_entities / create_guide -------

      def self.cross3(a, b)
        [a[1] * b[2] - a[2] * b[1],
         a[2] * b[0] - a[0] * b[2],
         a[0] * b[1] - a[1] * b[0]]
      end

      def self.dot3(a, b)
        a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
      end

      # Solid Tools → Intersect of two manifold solid groups.
      def self.intersect_entities(params)
        target_id = V.require_id(params, "target_id")
        tool_id = V.require_id(params, "tool_id")
        if target_id == tool_id
          raise Core::StructuredError.new(-32602, "target_id and tool_id must be different entities")
        end
        model = E.active_model!
        O.run(model, "Intersect Entities") do
          target = E.find_deep!(target_id)
          tool = E.find_deep!(tool_id)
          [["target_id", target_id, target], ["tool_id", tool_id, tool]].each do |label, id, ent|
            unless ent.is_a?(Sketchup::Group)
              raise Core::StructuredError.new(-32602,
                "intersect_entities needs groups; #{label} #{id} is a #{ent.typename}")
            end
            F.require_unshared!(ent, "entity #{id}")
          end
          result = target.intersect(tool)
          if result.nil?
            raise Core::StructuredError.new(-32603,
              "intersect returned nothing; both groups must be manifold solids and overlap")
          end
          describe_entity(result).merge(
            "originals_deleted" => true,
            "consumed_ids" => [target_id, tool_id]
          )
        end
      end

      # Orders the edges into one closed loop of vertex positions (inches) or
      # raises -32602 for anything else.
      def self.offset_loop_points(edges)
        adj = Hash.new { |h, k| h[k] = [] }
        edges.each do |e|
          a, b = e.vertices.map { |v| v.position.to_a }
          adj[a] << [b, e] unless adj[a].any? { |p, _| p == b }
          adj[b] << [a, e] unless adj[b].any? { |p, _| p == a }
        end
        unless adj.values.all? { |list| list.length == 2 }
          raise Core::StructuredError.new(-32602,
            "offset_edges needs one closed loop of edges (every vertex shared by exactly 2 edges)")
        end
        start = adj.keys.first
        pts = [start]
        prev_edge = nil
        cur = start
        loop do
          nxt = adj[cur].find { |_, e| !e.equal?(prev_edge) }
          break if nxt.nil?
          nxt_pt, edge = nxt
          prev_edge = edge
          break if nxt_pt == start
          pts << nxt_pt
          cur = nxt_pt
          if pts.length > edges.length
            raise Core::StructuredError.new(-32602, "offset_edges loop did not close")
          end
        end
        unless pts.length == edges.length
          raise Core::StructuredError.new(-32602, "offset_edges needs a single simple closed loop")
        end
        pts
      end

      # Offset a closed planar loop of straight edges by distance mm:
      # positive grows the loop outward, negative shrinks it. Spike limits:
      # a simple closed loop of straight edges in one group/definition.
      def self.offset_edges(params)
        raw_ids = params["ids"]
        unless raw_ids.is_a?(Array) && raw_ids.length >= 3
          raise Core::StructuredError.new(-32602, "field ids must be an array of at least 3 edge IDs")
        end
        distance = params["distance"]
        raise Core::StructuredError.new(-32602, "missing required field: distance") if distance.nil?
        unless distance.is_a?(Numeric)
          raise Core::StructuredError.new(-32602, "field distance must be a number")
        end
        if distance.abs <= 1e-9
          raise Core::StructuredError.new(-32602, "field distance must be non-zero, got #{distance}")
        end
        model = E.active_model!
        O.run(model, "Offset Edges") do
          edges = raw_ids.map do |raw|
            e = E.find_deep!(raw)
            unless e.is_a?(Sketchup::Edge)
              raise Core::StructuredError.new(-32602,
                "offset_edges needs edges; entity #{e.entityID} is a #{e.typename}")
            end
            F.require_unshared!(e, "entity #{e.entityID}")
            e
          end
          containers = edges.map { |e| container_of(e) }
          unless containers.all? { |c| c.equal?(containers.first) }
            raise Core::StructuredError.new(-32602,
              "offset_edges needs edges from the same group/definition")
          end
          container = containers.first
          pts = offset_loop_points(edges)
          n = pts.length
          nx = ny = nz = 0.0
          n.times do |i|
            a = pts[i]
            b = pts[(i + 1) % n]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
          end
          nlen = Math.sqrt(nx * nx + ny * ny + nz * nz)
          if nlen < 1e-12
            raise Core::StructuredError.new(-32602, "offset_edges needs a non-degenerate planar loop")
          end
          normal = [nx / nlen, ny / nlen, nz / nlen]
          dist = U.mm_to_inch(distance.to_f)
          units = []
          offs = []
          n.times do |i|
            a = pts[i]
            b = pts[(i + 1) % n]
            e = [b[0] - a[0], b[1] - a[1], b[2] - a[2]]
            el = Math.sqrt(dot3(e, e))
            raise Core::StructuredError.new(-32602, "offset_edges needs non-zero edges") if el < 1e-12
            u = [e[0] / el, e[1] / el, e[2] / el]
            units << u
            out = cross3(u, normal)
            offs << [a[0] + out[0] * dist, a[1] + out[1] * dist, a[2] + out[2] * dist]
          end
          new_pts = []
          n.times do |i|
            prev = (i - 1) % n
            p1 = offs[prev]
            d1 = units[prev]
            p2 = offs[i]
            d2 = units[i]
            c = cross3(d1, d2)
            cn = dot3(c, c)
            if cn < 1e-12
              out = cross3(d2, normal)
              new_pts << [pts[i][0] + out[0] * dist,
                          pts[i][1] + out[1] * dist,
                          pts[i][2] + out[2] * dist]
            else
              w = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]]
              t = dot3(cross3(w, d2), c) / cn
              new_pts << [p1[0] + d1[0] * t, p1[1] + d1[1] * t, p1[2] + d1[2] * t]
            end
          end
          ring = (new_pts + [new_pts.first]).map do |p|
            Geom::Point3d.new(p[0], p[1], p[2])
          end
          created = container.add_edges(ring)
          { "ok" => true,
            "edge_ids" => Array(created).map { |e| e.respond_to?(:entityID) ? e.entityID : nil }.compact }
        end
      end

      # Construction line (type=line: start/end) or construction point
      # (type=point: position) in the current edit context.
      def self.create_guide(params)
        type = V.require_enum(params, "type", %w[line point])
        model = E.active_model!
        O.run(model, "Create Guide") do
          ents = model.active_entities
          if type == "line"
            start = V.require_coords3(params, "start")
            finish = V.require_coords3(params, "end")
            guide = ents.add_cline(pt_mm(start), pt_mm(finish))
            if guide.nil?
              raise Core::StructuredError.new(-32603, "could not create construction line")
            end
            { "ok" => true, "id" => guide.entityID, "type" => "cline" }
          else
            position = V.require_coords3(params, "position")
            guide = ents.add_cpoint(pt_mm(position))
            if guide.nil?
              raise Core::StructuredError.new(-32603, "could not create construction point")
            end
            { "ok" => true, "id" => guide.entityID, "type" => "cpoint" }
          end
        end
      end

      # ===== Read-only measuring tools (no undo step) =========================

      # Straight-line distance between two world points given in mm.
      def self.measure_distance(params)
        p1 = V.require_coords3(params, "p1")
        p2 = V.require_coords3(params, "p2")
        dx = p2[0].to_f - p1[0].to_f
        dy = p2[1].to_f - p1[1].to_f
        dz = p2[2].to_f - p1[2].to_f
        Math.sqrt(dx * dx + dy * dy + dz * dz)
      end

      # Area of a face in world mm² (inner loops/holes subtract).
      def self.measure_area(params)
        id = V.require_id(params)
        face = E.find_deep!(id)
        unless face.is_a?(Sketchup::Face)
          raise Core::StructuredError.new(-32602,
            "measure_area needs a face; entity #{id} is a #{face.typename}")
        end
        matrix = F.placement(face).matrix
        area_in2 = 0.0
        face.loops.each do |loop_obj|
          ring = loop_obj.vertices.map do |v|
            p = v.position
            F.apply(matrix, [p.x.to_f, p.y.to_f, p.z.to_f])
          end
          area = polygon_area_in2(ring)
          area_in2 += loop_obj.outer? ? area : -area
        end
        area_in2.abs * U::MM * U::MM
      end

      # Angle in degrees (0..180): either p1/apex/p2 points or edge_id1/edge_id2.
      def self.measure_angle(params)
        point_keys = %w[p1 apex p2]
        edge_keys = %w[edge_id1 edge_id2]
        has_points = point_keys.any? { |k| params.key?(k) }
        has_edges = edge_keys.any? { |k| params.key?(k) }
        if has_points && has_edges
          raise Core::StructuredError.new(-32602,
            "measure_angle takes either p1/apex/p2 or edge_id1/edge_id2, not both")
        end
        if has_edges
          id1 = V.require_id(params, "edge_id1")
          id2 = V.require_id(params, "edge_id2")
          e1 = E.find_deep!(id1)
          e2 = E.find_deep!(id2)
          [[e1, id1], [e2, id2]].each do |entity, id|
            unless entity.is_a?(Sketchup::Edge)
              raise Core::StructuredError.new(-32602,
                "measure_angle needs edges; entity #{id} is a #{entity.typename}")
            end
          end
          angle_between_deg(world_edge_vector(e1), world_edge_vector(e2))
        else
          p1 = V.require_coords3(params, "p1")
          apex = V.require_coords3(params, "apex")
          p2 = V.require_coords3(params, "p2")
          v1 = [p1[0].to_f - apex[0].to_f, p1[1].to_f - apex[1].to_f, p1[2].to_f - apex[2].to_f]
          v2 = [p2[0].to_f - apex[0].to_f, p2[1].to_f - apex[1].to_f, p2[2].to_f - apex[2].to_f]
          angle_between_deg(v1, v2)
        end
      end

      def self.shell_metrics(entity)
        MCPforSketchUp::Helpers::Geometry.shell_metrics(entity)
      end

      def self.measure_volume(params)
        id = V.require_id(params)
        entity = E.find_deep!(id)
        E.require_group_or_component!(entity, "entity #{id}")
        stats = shell_metrics(entity)
        {
          "id" => entity.entityID,
          "type" => entity.is_a?(Sketchup::Group) ? "group" : "component",
          "volume_mm3" => stats[:volume_mm3],
          "closed" => stats[:closed],
          "faces" => stats[:faces],
          "edges" => stats[:edges]
        }
      end

      def self.polygon_area_in2(points)
        n = points.length
        return 0.0 if n < 3
        nx = ny = nz = 0.0
        n.times do |i|
          a = points[i]
          b = points[(i + 1) % n]
          nx += (a[1] - b[1]) * (a[2] + b[2])
          ny += (a[2] - b[2]) * (a[0] + b[0])
          nz += (a[0] - b[0]) * (a[1] + b[1])
        end
        0.5 * Math.sqrt(nx * nx + ny * ny + nz * nz)
      end

      def self.angle_between_deg(a, b)
        la = Math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
        lb = Math.sqrt(b[0] * b[0] + b[1] * b[1] + b[2] * b[2])
        if la < 1e-12 || lb < 1e-12
          raise Core::StructuredError.new(-32602, "measure_angle needs non-zero directions")
        end
        c = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (la * lb)
        c = [[c, -1.0].max, 1.0].min
        Math.acos(c) * 180.0 / Math::PI
      end

      def self.world_edge_vector(edge)
        matrix = F.placement(edge).matrix
        s = edge.start.position
        e = edge.end.position
        ps = F.apply(matrix, [s.x.to_f, s.y.to_f, s.z.to_f])
        pe = F.apply(matrix, [e.x.to_f, e.y.to_f, e.z.to_f])
        [pe[0] - ps[0], pe[1] - ps[1], pe[2] - ps[2]]
      end
    end
  end
end