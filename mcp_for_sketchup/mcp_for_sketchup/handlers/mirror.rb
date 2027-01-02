# mcp_for_sketchup/mcp_for_sketchup/handlers/mirror.rb
require_relative "../helpers/marker" unless defined?(MCPforSketchUp::Helpers::Marker)
module MCPforSketchUp
  module Handlers
    # mirror_entities: reflect groups/component instances across an arbitrary
    # world plane, as copies or moving the originals. One undo step.
    module Mirror
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      U = MCPforSketchUp::Helpers::Units
      O = MCPforSketchUp::Helpers::Operation
      F = MCPforSketchUp::Helpers::Frames
      G = MCPforSketchUp::Helpers::Geometry
      M = MCPforSketchUp::Helpers::Marker
      SE = MCPforSketchUp::Core::StructuredError
      EPS = 1.0e-9

      def self.mirror_entities(params)
        raw_ids = params["entity_ids"]
        unless raw_ids.is_a?(Array) && raw_ids.length.between?(1, 500)
          raise SE.new(-32602, "field entity_ids must be an array of 1..500 entity IDs")
        end
        ids = raw_ids.map { |raw| V.require_id({ "id" => raw }, "id") }
        if ids.uniq.length != ids.length
          raise SE.new(-32602, "field entity_ids must not contain duplicates")
        end
        mode = V.optional_enum(params, "mode", %w[copy move], "copy")
        marker = M.enabled?(params)
        plane_in = parse_plane(params["plane"])
        model = E.active_model!
        O.run(model, "Mirror Entities") do
          targets = ids.map { |raw| E.find_deep!(raw) }
          targets.each do |entity|
            unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
              raise SE.new(-32602,
                "mirror_entities supports groups and component instances only; " \
                "entity #{entity.entityID} is a #{entity.typename}")
            end
            if entity.is_a?(Sketchup::ComponentInstance) &&
               entity.definition.instances.length > 1
              raise SE.new(-32602,
                "mirror_entities refuses shared component #{entity.entityID}: its definition " \
                "has #{entity.definition.instances.length} instances; make it unique first")
            end
            F.require_unshared!(entity, "entity #{entity.entityID}")
          end
          plane = plane_in
          world = reflection_transformation(plane[:point_in], plane[:normal])
          created = []
          warnings = []
          targets.each do |source|
            parent_matrix = F.placement(source).matrix
            container = source.parent.entities
            copy = container.add_instance(source.definition, source.transformation)
            copy.make_unique if copy.respond_to?(:make_unique)
            copy.name = source.name unless source.name.to_s.empty?
            copy.transform!(F.transformation(F.conjugate(world, parent_matrix)))
            reverse_copy_faces(copy)
            created << copy
          end
          deleted = []
          if mode == "move"
            targets.each do |source|
              deleted << source.entityID
              source.erase!
            end
          end
          boxes = created.map { |c| F.world_bbox_mm(c) }.compact
          bbox = nil
          unless boxes.empty?
            bbox = {
              "min" => (0..2).map { |i| boxes.map { |b| b["min"][i] }.min },
              "max" => (0..2).map { |i| boxes.map { |b| b["max"][i] }.max }
            }
          end
          closed_count = created.count do |c|
            stats = G.shell_metrics(c)
            warnings << "created entity #{c.entityID} is not a closed solid" unless stats[:closed]
            stats[:closed]
          end
          marker_ids = created.map { |c| M.add(c, model, enabled: marker) }.compact
          payload = {
            "created" => created.map(&:entityID),
            "deleted" => deleted,
            "plane" => { "point" => plane[:point_mm], "normal" => plane[:normal] },
            "mirrored_bbox_mm" => bbox,
            "closed_count" => closed_count,
            "warnings" => warnings
          }
          unless marker_ids.empty?
            payload["marker_edges"] = marker_ids
            payload["marker_edge"] = marker_ids.first
          end
          payload
        end
      end

      def self.parse_plane(raw)
        unless raw.is_a?(Hash)
          raise SE.new(-32602, "field plane must be an object")
        end
        forms = 0
        forms += 1 if raw.key?("axis") || raw.key?("value")
        forms += 1 if raw.key?("point") || raw.key?("normal")
        forms += 1 if raw.key?("through_ids")
        unless forms == 1
          raise SE.new(-32602,
            "field plane must specify exactly one of {axis,value}, {point,normal} or {through_ids}")
        end
        if raw.key?("axis") || raw.key?("value")
          axis = raw["axis"]
          unless %w[x y z].include?(axis)
            raise SE.new(-32602, "field plane.axis must be 'x', 'y' or 'z'")
          end
          value = raw["value"]
          unless value.is_a?(Numeric) && value.finite?
            raise SE.new(-32602, "field plane.value must be a finite number in mm")
          end
          idx = { "x" => 0, "y" => 1, "z" => 2 }[axis]
          point_mm = [0.0, 0.0, 0.0]
          point_mm[idx] = value.to_f
          normal = [0.0, 0.0, 0.0]
          normal[idx] = 1.0
          return plane_data(point_mm, normal)
        end
        if raw.key?("through_ids")
          ids = raw["through_ids"]
          unless ids.is_a?(Array) && ids.length == 3
            raise SE.new(-32602, "field plane.through_ids must be an array of 3 entity IDs")
          end
          points = ids.map do |raw_id|
            id = V.require_id({ "id" => raw_id }, "id")
            ent = E.find_deep!(id)
            unless ent.is_a?(Sketchup::Group) || ent.is_a?(Sketchup::ComponentInstance)
              raise SE.new(-32602, "plane.through_ids entries must be groups or component instances")
            end
            box = F.entity_box(ent, F.placement(ent).matrix)
            raise SE.new(-32602, "plane.through_ids entity #{id} has no geometry") if box.nil?
            F.center(box)
          end
          p1, p2, p3 = points
          u = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]]
          v = [p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]]
          normal = F.cross(u, v)
          len = Math.sqrt(F.dot(normal, normal))
          raise SE.new(-32602, "plane.through_ids points are collinear") if len <= EPS
          normal = normal.map { |x| x / len }
          point_mm = p1.map { |x| U.inch_to_mm(x) }
          return plane_data(point_mm, normal)
        end
        pt = raw["point"]
        nrm = raw["normal"]
        unless pt.is_a?(Array) && pt.length == 3 && pt.all? { |v| v.is_a?(Numeric) && v.finite? }
          raise SE.new(-32602, "field plane.point must be [x,y,z] finite mm coordinates")
        end
        unless nrm.is_a?(Array) && nrm.length == 3 && nrm.all? { |v| v.is_a?(Numeric) && v.finite? }
          raise SE.new(-32602, "field plane.normal must be [dx,dy,dz] finite numbers")
        end
        len = Math.sqrt(nrm.sum { |x| x * x })
        raise SE.new(-32602, "field plane.normal must be non-zero") if len <= EPS
        plane_data(pt.map(&:to_f), nrm.map { |x| x / len })
      end

      def self.plane_data(point_mm, normal)
        point_in = point_mm.map { |x| U.mm_to_inch(x) }
        { point_mm: point_mm.map(&:to_f), normal: normal, point_in: point_in }
      end

      def self.reflection_transformation(point_in, normal)
        nx, ny, nz = normal
        d = nx * point_in[0] + ny * point_in[1] + nz * point_in[2]
        a = 1.0 - 2.0 * nx * nx
        b = -2.0 * nx * ny
        c = -2.0 * nx * nz
        e = 1.0 - 2.0 * ny * ny
        f = -2.0 * ny * nz
        i = 1.0 - 2.0 * nz * nz
        tx = 2.0 * d * nx
        ty = 2.0 * d * ny
        tz = 2.0 * d * nz
        [a, b, c, 0.0, b, e, f, 0.0, c, f, i, 0.0, tx, ty, tz, 1.0]
      end

      def self.reverse_copy_faces(entity, depth = 0)
        return if depth > 32
        ents = E.entity_collection(entity)
        ents.grep(Sketchup::Face).each(&:reverse!)
        ents.grep(Sketchup::Group).each { |g| reverse_copy_faces(g, depth + 1) }
      end
    end
  end
end