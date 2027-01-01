# mcp_for_sketchup/mcp_for_sketchup/handlers/plan.rb
#
# Read-only plan projection export (typed MCP tool export_plan_projection).
#
# The walk starts at model.entities (never at the active editing context) and
# follows hidden flags, tag visibility and tag-folder visibility. Every
# coordinate is world space in mm after the full chain of parent and nested
# transformations (rotation, scale, mirroring). The plan is the orthographic
# top view: normal -Z, world X right, world Y up, Z dropped. Face loops are
# normalised in projected XY: outer loops counter-clockwise (positive signed
# area), holes clockwise (negative signed area); the world loops keep the same
# vertex order. Vertical (projection-degenerate) faces/edges are counted and
# omitted; nothing is clipped: z_range_mm only selects elements whose world Z
# interval intersects the range. No hidden-line removal is attempted: the JSON
# is geometry with effective visibility, not a rendered drawing.
require "json"
require "digest"
require "fileutils"
require "tmpdir"

module MCPforSketchUp
  module Handlers
    module Plan
      V  = MCPforSketchUp::Helpers::Validation
      E  = MCPforSketchUp::Helpers::Entities
      U  = MCPforSketchUp::Helpers::Units
      F  = MCPforSketchUp::Helpers::Frames
      SE = MCPforSketchUp::Core::StructuredError

      SCHEMA = "sketchup-plan-projection/1"
      FORMATS = %w[json png both].freeze
      DETAILS = %w[containers geometry].freeze
      MIN_IMAGE_DIM = 16
      MAX_IMAGE_DIM = 16384
      DEFAULT_WIDTH = 1600
      DEFAULT_HEIGHT = 1200
      MAX_ENTITIES_LIMIT = 1_000_000
      MAX_DEPTH = 64
      AREA_EPS_MM2 = 1e-6
      LENGTH_EPS_MM = 1e-6

      PROJECTION = {
        "view" => "top",
        "normal" => [0.0, 0.0, -1.0],
        "right" => [1.0, 0.0, 0.0],
        "up" => [0.0, 1.0, 0.0],
        "units" => "mm",
        "handedness" => "right-handed",
        "origin" => "model world origin",
        "z_axis" => "dropped (orthographic top view looks along -Z; Y is not mirrored)",
        "loop_rule" => "outer loops counter-clockwise (positive signed area) in projected XY (X right, Y up); hole loops clockwise (negative signed area); world loops keep the same vertex order"
      }.freeze

      NEUTRAL_TAG = {
        name: nil,
        folder_path: [],
        path: nil,
        own_visible: true,
        effective_visible: true,
        folders_hidden: false
      }.freeze

      # ===== validation =====================================================

      def self.parse_z_range(params)
        return nil unless params.key?("z_range_mm")
        v = params["z_range_mm"]
        ok = v.is_a?(Array) && v.length == 2 &&
             v.all? { |x| x.is_a?(Numeric) && x.to_f.finite? }
        unless ok
          raise SE.new(-32602,
            "field z_range_mm must be an array [min, max] of two finite numbers (mm), " \
            "got #{v.inspect}")
        end
        zmin = v[0].to_f
        zmax = v[1].to_f
        if zmin > zmax
          raise SE.new(-32602, "field z_range_mm must satisfy min <= max, got #{v.inspect}")
        end
        [zmin, zmax]
      end

      def self.parse_tag_filter(params)
        return nil unless params.key?("tag_filter")
        v = params["tag_filter"]
        unless v.is_a?(Array) && !v.empty? &&
               v.all? { |s| s.is_a?(String) && !s.empty? }
          raise SE.new(-32602,
            "field tag_filter must be a non-empty array of tag or tag folder names, " \
            "got #{v.inspect}")
        end
        v.uniq
      end

      def self.parse_max_entities(params)
        return nil unless params.key?("max_entities")
        v = params["max_entities"]
        unless v.is_a?(Integer) && v.between?(1, MAX_ENTITIES_LIMIT)
          raise SE.new(-32602,
            "field max_entities must be an integer in 1..#{MAX_ENTITIES_LIMIT}, got #{v.inspect}")
        end
        v
      end

      # ===== tags and tag folders ===========================================

      def self.folder_id(folder)
        return folder.entityID if folder.respond_to?(:entityID)
        return folder.persistent_id if folder.respond_to?(:persistent_id)
        nil
      rescue StandardError
        nil
      end

      def self.build_tag_info(layer, folder_by_id)
        name = layer.respond_to?(:name) ? layer.name.to_s : ""
        own = layer.respond_to?(:visible?) ? !!layer.visible? : true
        chain = []
        cur = layer.respond_to?(:folder) ? layer.folder : nil
        guard = 0
        while cur && guard < MAX_DEPTH
          entry = folder_by_id[cur.object_id]
          if entry.nil?
            cname = cur.respond_to?(:name) ? cur.name.to_s : ""
            cown = cur.respond_to?(:visible?) ? !!cur.visible? : true
            entry = { name: cname, path: [cname], path_text: cname,
                      own_visible: cown, effective_visible: cown, id: folder_id(cur) }
          end
          chain.unshift(entry)
          cur = cur.respond_to?(:folder) ? cur.folder : nil
          guard += 1
        end
        folder_path = chain.map { |f| f[:name] }
        folders_hidden = chain.any? { |f| !f[:own_visible] || !f[:effective_visible] }
        {
          name: name,
          folder_path: folder_path,
          path: (folder_path + [name]).join("/"),
          own_visible: own,
          effective_visible: own && !folders_hidden,
          folders_hidden: folders_hidden,
          id: (begin
                 layer.respond_to?(:entityID) ? layer.entityID : nil
               rescue StandardError
                 nil
               end)
        }
      end

      # Builds the tag tree: every tag folder (nested) and every tag with its
      # own flag and effective flag (own flag AND every ancestor folder).
      def self.tag_index(model)
        layers_obj = model.respond_to?(:layers) ? model.layers : nil
        layer_list = layers_obj && layers_obj.respond_to?(:to_a) ? layers_obj.to_a : []
        top_folders = layers_obj && layers_obj.respond_to?(:folders) ? layers_obj.folders : []
        folders = []
        folder_by_id = {}
        walk_folder = lambda do |folder, parent_path, ancestors_ok, depth|
          next if depth > MAX_DEPTH
          fname = folder.respond_to?(:name) ? folder.name.to_s : ""
          path = parent_path + [fname]
          own = folder.respond_to?(:visible?) ? !!folder.visible? : true
          eff = ancestors_ok && own
          entry = {
            name: fname, path: path, path_text: path.join("/"),
            own_visible: own, effective_visible: eff, id: folder_id(folder)
          }
          folders << entry
          folder_by_id[folder.object_id] = entry
          if folder.respond_to?(:folders)
            folder.folders.each { |child| walk_folder.call(child, path, eff, depth + 1) }
          end
        end
        top_folders.each { |f| walk_folder.call(f, [], true, 0) }

        tags = []
        by_name = {}
        layer_list.each do |layer|
          info = build_tag_info(layer, folder_by_id)
          tags << info
          by_name[info[:name]] = info
        end
        { folders: folders, tags: tags, by_name: by_name }
      end

      def self.tag_info_for_layer(layer, index)
        return NEUTRAL_TAG if layer.nil?
        name = layer.respond_to?(:name) ? layer.name.to_s : ""
        info = index[:by_name][name]
        return info if info
        build_tag_info(layer, {})
      end

      def self.tags_payload(index)
        {
          "folders" => index[:folders].sort_by { |f| f[:path_text] }.map do |f|
            {
              "name" => f[:name],
              "path" => f[:path_text],
              "own_visible" => f[:own_visible],
              "effective_visible" => f[:effective_visible]
            }
          end,
          "tags" => index[:tags].sort_by { |t| t[:path] }.map do |t|
            {
              "name" => t[:name],
              "path" => t[:path],
              "own_visible" => t[:own_visible],
              "effective_visible" => t[:effective_visible]
            }
          end
        }
      end

      def self.resolve_tag_filter(filter_names, index)
        return nil if filter_names.nil?
        wanted = {}
        filter_names.each { |n| wanted[n] = true }
        known = {}
        index[:tags].each { |t| known[t[:name]] = true }
        index[:folders].each { |f| known[f[:name]] = true }
        unknown = filter_names.reject { |n| known[n] }
        unless unknown.empty?
          raise SE.new(-32602,
            "tag_filter names unknown tag or tag folder: #{unknown.join(', ')}")
        end
        selected = {}
        index[:tags].each do |t|
          hit = wanted[t[:name]] == true ||
                t[:folder_path].any? { |fname| wanted[fname] == true }
          selected[t[:name]] = true if hit
        end
        selected
      end

      # ===== small helpers ==================================================

      def self.entity_id(e)
        return e.entityID if e.respond_to?(:entityID)
        return e.persistent_id if e.respond_to?(:persistent_id)
        nil
      rescue StandardError
        nil
      end

      def self.persistent_id(e)
        return e.persistent_id if e.respond_to?(:persistent_id)
        nil
      rescue StandardError
        nil
      end

      def self.hidden?(e)
        e.respond_to?(:hidden?) ? !!e.hidden? : false
      end

      def self.locked?(e)
        e.respond_to?(:locked?) ? !!e.locked? : false
      end

      def self.material_name(mat)
        return nil if mat.nil?
        return mat.name.to_s if mat.respond_to?(:name)
        mat.to_s
      end

      def self.display_name(e)
        name =
          begin
            E.display_name(e).to_s
          rescue StandardError
            (e.respond_to?(:name) ? e.name.to_s : "")
          end
        name.empty? ? "(unnamed)" : name
      end

      def self.num(v, digits)
        r = v.to_f.round(digits)
        r = 0.0 if r == 0.0
        r
      end

      # 16 floats column-major (Geom::Transformation#to_a order) with the
      # translation column (elements 12..14) converted from SketchUp inches
      # to millimetres so the whole JSON stays in mm.
      def self.matrix_mm(m)
        out = m.dup
        out[12] = out[12].to_f * U::MM
        out[13] = out[13].to_f * U::MM
        out[14] = out[14].to_f * U::MM
        out.map { |v| num(v, 6) }
      end

      def self.sorted_entities(collection)
        return [] if collection.nil?
        list = collection.respond_to?(:to_a) ? collection.to_a : []
        list.sort_by do |e|
          id = entity_id(e)
          [id.nil? ? 0 : id.to_i, e.object_id]
        end
      end

      def self.container?(e)
        (defined?(Sketchup::Group) && e.is_a?(Sketchup::Group)) ||
          (defined?(Sketchup::ComponentInstance) && e.is_a?(Sketchup::ComponentInstance))
      end

      def self.component?(e)
        defined?(Sketchup::ComponentInstance) && e.is_a?(Sketchup::ComponentInstance)
      end

      def self.face?(e)
        defined?(Sketchup::Face) && e.is_a?(Sketchup::Face)
      end

      def self.edge?(e)
        defined?(Sketchup::Edge) && e.is_a?(Sketchup::Edge)
      end

      # ===== geometry helpers ===============================================

      def self.world_mm(point_inches, matrix)
        w = F.apply(matrix, point_inches)
        [w[0] * U::MM, w[1] * U::MM, w[2] * U::MM]
      end

      def self.box_from_points(points)
        return nil if points.empty?
        min = [Float::INFINITY, Float::INFINITY, Float::INFINITY]
        max = [-Float::INFINITY, -Float::INFINITY, -Float::INFINITY]
        points.each do |p|
          3.times do |i|
            min[i] = p[i] if p[i] < min[i]
            max[i] = p[i] if p[i] > max[i]
          end
        end
        [min, max]
      end

      def self.union_boxes(boxes)
        list = boxes.compact
        return nil if list.empty?
        [
          (0..2).map { |i| list.map { |b| b[0][i] }.min },
          (0..2).map { |i| list.map { |b| b[1][i] }.max }
        ]
      end

      def self.union_box(a, b)
        union_boxes([a, b])
      end

      def self.signed_area(pts2)
        n = pts2.length
        return 0.0 if n < 3
        sum = 0.0
        n.times do |i|
          x1, y1 = pts2[i]
          x2, y2 = pts2[(i + 1) % n]
          sum += x1 * y2 - x2 * y1
        end
        sum / 2.0
      end

      def self.vertex_pos(v)
        p = v.position
        [p.x.to_f, p.y.to_f, p.z.to_f]
      end

      def self.loop_positions(loop_obj)
        verts = loop_obj.respond_to?(:vertices) ? loop_obj.vertices : []
        verts.map { |v| vertex_pos(v) }
      end

      def self.face_loops_local(face)
        if face.respond_to?(:outer_loop)
          outer_loop = face.outer_loop
          outer_local = loop_positions(outer_loop)
        else
          outer_loop = nil
          verts = face.respond_to?(:vertices) ? face.vertices : []
          outer_local = verts.map { |v| vertex_pos(v) }
        end
        holes_local = []
        if face.respond_to?(:loops)
          face.loops.each do |lp|
            is_outer = lp.respond_to?(:outer?) ? lp.outer? : (lp == outer_loop)
            next if is_outer
            holes_local << loop_positions(lp)
          end
        end
        [outer_local, holes_local]
      end

      def self.world_normal(face, matrix)
        return [nil, "unknown"] unless face.respond_to?(:normal)
        n = face.normal
        return [nil, "unknown"] if n.nil?
        lx = n.respond_to?(:x) ? n.x.to_f : 0.0
        ly = n.respond_to?(:y) ? n.y.to_f : 0.0
        lz = n.respond_to?(:z) ? n.z.to_f : 1.0
        wx = matrix[0] * lx + matrix[4] * ly + matrix[8] * lz
        wy = matrix[1] * lx + matrix[5] * ly + matrix[9] * lz
        wz = matrix[2] * lx + matrix[6] * ly + matrix[10] * lz
        len = Math.sqrt(wx * wx + wy * wy + wz * wz)
        return [nil, "unknown"] if len <= 1e-12
        wx /= len
        wy /= len
        wz /= len
        facing = if wz > 1e-6
                   "up"
                 elsif wz < -1e-6
                   "down"
                 else
                   "vertical"
                 end
        [[num(wx, 6), num(wy, 6), num(wz, 6)], facing]
      end

      GEOMETRY_COUNTER_KEYS = %w[
        faces_skipped_hidden edges_skipped_hidden
        faces_skipped_tag_filter edges_skipped_tag_filter
        faces_skipped_z_range edges_skipped_z_range
        degenerate_faces degenerate_edges degenerate_holes
      ].freeze

      def self.blank_geometry_counters
        GEOMETRY_COUNTER_KEYS.each_with_object({}) { |k, h| h[k] = 0 }
      end

      def self.blank_stats(detail)
        stats = {
          "geometry_extracted" => detail == "geometry",
          "containers" => 0,
          "faces" => 0,
          "edges" => 0,
          "containers_skipped_hidden" => 0,
          "containers_skipped_tag_filter" => 0,
          "containers_skipped_z_range" => 0,
          "containers_omitted" => 0,
          "ignored_entities" => 0,
          "depth_limit_reached" => 0
        }
        GEOMETRY_COUNTER_KEYS.each { |k| stats[k] = 0 }
        stats
      end

      def self.source_info(model)
        plugin_version = if defined?(MCPforSketchUp::Core::Compat::SERVER_VERSION)
                           MCPforSketchUp::Core::Compat::SERVER_VERSION
                         end
        su_version = if defined?(Sketchup) && Sketchup.respond_to?(:version)
                       Sketchup.version.to_s
                     end
        {
          "model_path" => (model.respond_to?(:path) ? model.path.to_s : ""),
          "model_title" => (model.respond_to?(:title) ? model.title.to_s : ""),
          "sketchup_version" => su_version,
          "plugin_version" => plugin_version,
          "model_modified" => (model.respond_to?(:modified?) ? !!model.modified? : nil),
          "walk_root" => "model.entities (open editing context ignored)"
        }
      end

      # ===== collector ======================================================

      class Collector
        attr_reader :stats, :warnings

        def initialize(model, index, detail:, z_range:, tag_filter:, selected:,
                       include_hidden:, max_entities:)
          @model = model
          @index = index
          @detail = detail
          @geometry_mode = detail == "geometry"
          @z_range = z_range
          @tag_filter = tag_filter
          @selected = selected
          @include_hidden = include_hidden
          @max_entities = max_entities
          @stats = Plan.blank_stats(detail)
          @warnings = []
          @record_counters = {}
          @loose_counters = Plan.blank_geometry_counters
        end

        def run
          @roots = []
          @loose_faces = []
          @loose_edges = []
          @loose_bbox = nil
          @loose_has_geom = false
          Plan.sorted_entities(model_entities).each do |e|
            if Plan.container?(e)
              node = build_node(e, F::IDENTITY, [], [], 1, true, 0)
              @roots << node if node
            elsif Plan.face?(e)
              handle_loose_face(e)
            elsif Plan.edge?(e)
              handle_loose_edge(e)
            else
              @stats["ignored_entities"] += 1
            end
          end
          flat = []
          @roots.each do |node|
            nodes, _box = build_output(node, false)
            flat.concat(nodes)
          end
          if @loose_has_geom
            loose = loose_node
            rec = make_record(loose, @loose_bbox, @loose_faces, @loose_edges)
            @record_counters[rec.object_id] = @loose_counters
            flat << rec
          end
          truncated = false
          total = flat.length
          if @max_entities && total > @max_entities
            flat = flat[0, @max_entities]
            omitted = total - @max_entities
            @stats["containers_omitted"] = omitted
            truncated = true
            @warnings << "max_entities=#{@max_entities} reached: #{omitted} of #{total} matched " \
                         "containers omitted; the JSON is truncated and incomplete " \
                         "(raise max_entities or narrow with tag_filter)"
          end
          @stats["containers"] = flat.length
          if @geometry_mode
            @stats["faces"] = flat.sum { |r| r["faces"] ? r["faces"].length : 0 }
            @stats["edges"] = flat.sum { |r| r["edges"] ? r["edges"].length : 0 }
          end
          # Geometry statistics cover only containers that are actually in the
          # output (after visibility, tag_filter, z_range and max_entities):
          # a node's own counters travel with its record; omitted or
          # tag-filtered subtrees do not inflate them.
          flat.each do |rec|
            cnt = @record_counters[rec.object_id]
            next unless cnt
            cnt.each { |k, v| @stats[k] += v }
          end
          [flat, truncated]
        end

        def document(flat, truncated)
          {
            "schema" => SCHEMA,
            "units" => "mm",
            "source" => Plan.source_info(@model),
            "projection" => PROJECTION,
            "filters" => {
              "detail" => @detail,
              "z_range_mm" => @z_range,
              "tag_filter" => @tag_filter,
              "include_hidden" => @include_hidden,
              "max_entities" => @max_entities,
              "z_range_semantics" => "inclusive world-Z interval intersection per element " \
                                     "(element_zmax >= min && element_zmin <= max); elements " \
                                     "are listed whole and never clipped; with detail=containers " \
                                     "a container is kept when its included geometry intersects the range",
              "visibility" => "effective visibility: entity.hidden? && tag own visible? && " \
                              "every ancestor tag folder visible? && every ancestor container; " \
                              "hidden entities are excluded unless include_hidden=true",
              "tag_filter_semantics" => "a container is selected when its own tag name or any " \
                                        "ancestor tag folder name is listed; a selected container " \
                                        "carries its whole effectively visible subtree; " \
                                        "non-matching ancestors remain in path/path_ids only"
            },
            "tags" => Plan.tags_payload(@index),
            "containers" => flat,
            "stats" => @stats,
            "truncated" => truncated,
            "warnings" => @warnings
          }
        end

        private

        def model_entities
          @model.respond_to?(:entities) ? @model.entities : []
        end

        def tag_info_of(e)
          layer = e.respond_to?(:layer) ? e.layer : nil
          Plan.tag_info_for_layer(layer, @index)
        end

        def geometry_reasons(e, parent_eff)
          reasons = []
          reasons << "entity" if Plan.hidden?(e)
          info = tag_info_of(e)
          reasons << "tag" unless info[:own_visible]
          reasons << "tag_folder" if info[:folders_hidden]
          reasons << "ancestor" unless parent_eff
          reasons
        end

        def loose_tag_allowed?(e, kind, counters)
          return true if @selected.nil?
          info = tag_info_of(e)
          return true if info[:name] && @selected[info[:name]] == true
          counters["#{kind}_skipped_tag_filter"] += 1
          false
        end

        def handle_loose_face(e)
          return unless loose_tag_allowed?(e, "faces", @loose_counters)
          rec, box = extract_face(e, F::IDENTITY, true, @loose_counters)
          @loose_faces << rec if rec
          if box
            @loose_has_geom = true
            @loose_bbox = Plan.union_box(@loose_bbox, box)
          end
        end

        def handle_loose_edge(e)
          return unless loose_tag_allowed?(e, "edges", @loose_counters)
          rec, box = extract_edge(e, F::IDENTITY, true, @loose_counters)
          @loose_edges << rec if rec
          if box
            @loose_has_geom = true
            @loose_bbox = Plan.union_box(@loose_bbox, box)
          end
        end

        def loose_node
          {
            type: "loose", entity: nil, name: "(loose root geometry)",
            entity_id: nil, persistent_id: nil, tag: nil, tag_path: nil,
            matrix: F::IDENTITY, locked: false, hidden: false, visible: true,
            hidden_reasons: [], depth: 0,
            path_names: ["(loose root geometry)"], path_ids: [],
            own_tag_selected: true, shared: false, bbox: @loose_bbox
          }
        end

        def shared_definition?(e)
          return false unless e.respond_to?(:definition)
          d = e.definition
          return false unless d && d.respond_to?(:instances)
          inst = d.instances
          inst.respond_to?(:length) && inst.length > 1
        rescue StandardError
          false
        end

        def build_node(e, parent_matrix, parent_names, parent_ids, depth, parent_eff, parent_depth)
          if parent_depth >= MAX_DEPTH
            @stats["depth_limit_reached"] += 1
            return nil
          end
          own_hidden = Plan.hidden?(e)
          info = tag_info_of(e)
          reasons = []
          reasons << "entity" if own_hidden
          reasons << "tag" unless info[:own_visible]
          reasons << "tag_folder" if info[:folders_hidden]
          reasons << "ancestor" unless parent_eff
          visible = reasons.empty?
          unless @include_hidden || visible
                  @stats["containers_skipped_hidden"] += 1
                  return nil
                end
                # (a hidden container's subtree is never walked; its counters do not exist)
          matrix = F.multiply(parent_matrix, F.matrix_of(e.transformation))
          name = Plan.display_name(e)
          id = Plan.entity_id(e)
          names = parent_names + [name]
          ids = id.nil? ? parent_ids + [nil] : parent_ids + [id]
          node = {
            type: Plan.component?(e) ? "component" : "group",
            entity: e, name: name, entity_id: id, persistent_id: Plan.persistent_id(e),
            tag: info[:name], tag_path: info[:path], tag_info: info,
            matrix: matrix, locked: Plan.locked?(e), hidden: own_hidden,
            visible: visible, hidden_reasons: reasons, depth: depth,
            path_names: names, path_ids: ids,
            own_tag_selected: (@selected.nil? || @selected[info[:name]] == true),
            shared: shared_definition?(e),
            children: [], faces: [], edges: [], bbox: nil,
            counters: Plan.blank_geometry_counters
          }
          cnt = node[:counters]
          collection = E.entity_collection(e)
          Plan.sorted_entities(collection).each do |child|
            if Plan.container?(child)
              sub = build_node(child, matrix, names, ids, depth + 1, visible, depth)
              node[:children] << sub if sub
            elsif Plan.face?(child)
              rec, box = extract_face(child, matrix, visible, cnt)
              node[:faces] << rec if rec
              node[:bbox] = Plan.union_box(node[:bbox], box) if box
            elsif Plan.edge?(child)
              rec, box = extract_edge(child, matrix, visible, cnt)
              node[:edges] << rec if rec
              node[:bbox] = Plan.union_box(node[:bbox], box) if box
            else
              @stats["ignored_entities"] += 1
            end
          end
          node
        end

        def extract_face(e, matrix, parent_eff, counters)
          reasons = geometry_reasons(e, parent_eff)
          visible = reasons.empty?
          unless visible || @include_hidden
            counters["faces_skipped_hidden"] += 1
            return [nil, nil]
          end
          outer_local, holes_local = Plan.face_loops_local(e)
          return [nil, nil] if outer_local.length < 3
          outer_raw = outer_local.map { |p| Plan.world_mm(p, matrix) }
          holes_raw = holes_local.map { |lp| lp.map { |p| Plan.world_mm(p, matrix) } }
          all_pts = outer_raw + holes_raw.flatten(1)
          zmin = all_pts.map { |p| p[2] }.min
          zmax = all_pts.map { |p| p[2] }.max
          if @z_range && !(zmax >= @z_range[0] && zmin <= @z_range[1])
            counters["faces_skipped_z_range"] += 1
            return [nil, nil]
          end
          box = Plan.box_from_points(all_pts)
          return [nil, box] unless @geometry_mode

          outer_proj = outer_raw.map { |p| [p[0], p[1]] }
          area = Plan.signed_area(outer_proj)
          if area.abs < AREA_EPS_MM2
            counters["degenerate_faces"] += 1
            # the face is omitted from `faces` (collapsed in projection) but its
            # vertices still contribute to the container's world bbox, exactly as
            # in detail=containers where no polygons are extracted
            return [nil, box]
          end
          if area < 0.0
            outer_raw = outer_raw.reverse
            outer_proj = outer_proj.reverse
          end
          holes_world = []
          holes_proj = []
          holes_raw.each do |hr|
            hp = hr.map { |p| [p[0], p[1]] }
            harea = Plan.signed_area(hp)
            if harea.abs < AREA_EPS_MM2
              counters["degenerate_holes"] += 1
              next
            end
            if harea > 0.0
              hr = hr.reverse
              hp = hp.reverse
            end
            holes_world << hr
            holes_proj << hp
          end
          normal, facing = Plan.world_normal(e, matrix)
          info = tag_info_of(e)
          rec = {
            "entityID" => Plan.entity_id(e),
            "persistent_id" => Plan.persistent_id(e),
            "tag" => info[:name],
            "material" => Plan.material_name(e.respond_to?(:material) ? e.material : nil),
            "back_material" => Plan.material_name(e.respond_to?(:back_material) ? e.back_material : nil),
            "normal" => normal,
            "facing" => facing,
            "hidden" => Plan.hidden?(e),
            "visible" => visible,
            "hidden_reasons" => reasons,
            "outer_world" => outer_raw.map { |p| p.map { |v| Plan.num(v, 3) } },
            "holes_world" => holes_world.map { |hr| hr.map { |p| p.map { |v| Plan.num(v, 3) } } },
            "outer" => outer_proj.map { |p| [Plan.num(p[0], 3), Plan.num(p[1], 3)] },
            "holes" => holes_proj.map { |hp| hp.map { |p| [Plan.num(p[0], 3), Plan.num(p[1], 3)] } }
          }
          [rec, box]
        end

        def extract_edge(e, matrix, parent_eff, counters)
          reasons = geometry_reasons(e, parent_eff)
          visible = reasons.empty?
          unless visible || @include_hidden
            counters["edges_skipped_hidden"] += 1
            return [nil, nil]
          end
          verts = e.respond_to?(:vertices) ? e.vertices : []
          return [nil, nil] if verts.length < 2
          locals = verts.first(2).map { |v| Plan.vertex_pos(v) }
          world = locals.map { |p| Plan.world_mm(p, matrix) }
          zmin = world.map { |p| p[2] }.min
          zmax = world.map { |p| p[2] }.max
          if @z_range && !(zmax >= @z_range[0] && zmin <= @z_range[1])
            counters["edges_skipped_z_range"] += 1
            return [nil, nil]
          end
          box = Plan.box_from_points(world)
          return [nil, box] unless @geometry_mode

          proj = world.map { |p| [p[0], p[1]] }
          dx = proj[1][0] - proj[0][0]
          dy = proj[1][1] - proj[0][1]
          if Math.sqrt(dx * dx + dy * dy) < LENGTH_EPS_MM
            counters["degenerate_edges"] += 1
            return [nil, box]
          end
          info = tag_info_of(e)
          rec = {
            "entityID" => Plan.entity_id(e),
            "persistent_id" => Plan.persistent_id(e),
            "tag" => info[:name],
            "material" => Plan.material_name(e.respond_to?(:material) ? e.material : nil),
            "soft" => (e.respond_to?(:soft?) ? !!e.soft? : false),
            "smooth" => (e.respond_to?(:smooth?) ? !!e.smooth? : false),
            "hidden" => Plan.hidden?(e),
            "visible" => visible,
            "hidden_reasons" => reasons,
            "world" => world.map { |p| p.map { |v| Plan.num(v, 3) } },
            "projected" => proj.map { |p| [Plan.num(p[0], 3), Plan.num(p[1], 3)] }
          }
          [rec, box]
        end

        def build_output(node, inherited)
          matched = @selected.nil? || inherited || node[:own_tag_selected]
          child_results = node[:children].map { |c| build_output(c, matched) }
          if matched
            boxes = [node[:bbox]] + child_results.map { |_nodes, box| box }
            bbox = Plan.union_boxes(boxes)
            if @z_range && bbox.nil?
              @stats["containers_skipped_z_range"] += 1
              return [[], nil]
            end
            rec = make_record(node, bbox, node[:faces], node[:edges])
            @record_counters[rec.object_id] = node[:counters]
            flat = [rec] + child_results.flat_map { |nodes, _box| nodes }
            [flat, bbox]
          else
            @stats["containers_skipped_tag_filter"] += 1
            flat = child_results.flat_map { |nodes, _box| nodes }
            boxes = child_results.map { |_nodes, box| box }
            [flat, Plan.union_boxes(boxes)]
          end
        end

        def make_record(node, bbox, faces, edges)
          rec = {
            "path" => node[:path_names].join(" / "),
            "path_ids" => node[:path_ids],
            "depth" => node[:depth],
            "type" => node[:type],
            "name" => node[:name],
            "entityID" => node[:entity_id],
            "persistent_id" => node[:persistent_id],
            "tag" => node[:tag],
            "tag_path" => node[:tag_path],
            "world_matrix" => Plan.matrix_mm(node[:matrix]),
            "world_bbox_mm" => bbox ? {
              "min" => bbox[0].map { |v| Plan.num(v, 3) },
              "max" => bbox[1].map { |v| Plan.num(v, 3) }
            } : nil,
            "projected_bbox_mm" => bbox ? {
              "min" => [Plan.num(bbox[0][0], 3), Plan.num(bbox[0][1], 3)],
              "max" => [Plan.num(bbox[1][0], 3), Plan.num(bbox[1][1], 3)]
            } : nil,
            "locked" => node[:locked],
            "hidden" => node[:hidden],
            "visible" => node[:visible],
            "hidden_reasons" => node[:hidden_reasons],
            "shared" => node[:shared]
          }
          if @geometry_mode
            rec["faces"] = faces
            rec["edges"] = edges
          end
          rec
        end
      end

      # ===== PNG rendering ==================================================

      def self.face_all_points_world(face, matrix)
        outer_local, holes_local = face_loops_local(face)
        pts = outer_local.map { |p| world_mm(p, matrix) }
        holes_local.each { |lp| lp.each { |p| pts << world_mm(p, matrix) } }
        pts
      end

      # Bounds and counts of every effectively visible object, used to frame
      # the PNG on the real visible geometry (never on model.bounds).
      def self.visible_scene_bounds(model, index)
        state = { box: nil, containers: 0, faces: 0, edges: 0 }
        entities = model.respond_to?(:entities) ? model.entities : []
        walk = nil
        walk = lambda do |collection, matrix, parent_eff, depth|
          next if depth > MAX_DEPTH
          sorted_entities(collection).each do |e|
            if container?(e)
              info = tag_info_for_layer((e.respond_to?(:layer) ? e.layer : nil), index)
              eff = parent_eff && !hidden?(e) && info[:effective_visible]
              next unless eff
              state[:containers] += 1
              m = F.multiply(matrix, F.matrix_of(e.transformation))
              walk.call(E.entity_collection(e), m, true, depth + 1)
            elsif face?(e)
              info = tag_info_for_layer((e.respond_to?(:layer) ? e.layer : nil), index)
              eff = parent_eff && !hidden?(e) && info[:effective_visible]
              next unless eff
              points = face_all_points_world(e, matrix)
              next if points.empty?
              state[:faces] += 1
              state[:box] = union_box(state[:box], box_from_points(points))
            elsif edge?(e)
              info = tag_info_for_layer((e.respond_to?(:layer) ? e.layer : nil), index)
              eff = parent_eff && !hidden?(e) && info[:effective_visible]
              next unless eff
              verts = e.respond_to?(:vertices) ? e.vertices : []
              next if verts.length < 2
              points = verts.first(2).map { |v| world_mm(vertex_pos(v), matrix) }
              state[:edges] += 1
              state[:box] = union_box(state[:box], box_from_points(points))
            end
          end
        end
        walk.call(entities, F::IDENTITY, true, 0)
        state
      end

      def self.active_section_planes?(model)
        return false unless defined?(Sketchup::SectionPlane)
        entities = model.respond_to?(:entities) ? model.entities : nil
        return false if entities.nil?
        list = entities.respond_to?(:grep) ? entities.grep(Sketchup::SectionPlane) : []
        list.any? { |p| p.respond_to?(:active?) ? !!p.active? : false }
      rescue StandardError
        false
      end

      def self.current_render_mode(model)
        return nil unless model.respond_to?(:rendering_options)
        ro = model.rendering_options
        return nil unless ro.respond_to?(:[])
        ro["RenderMode"]
      rescue StandardError
        nil
      end

      def self.copy_camera(cam)
        snap = Sketchup::Camera.new(cam.eye, cam.target, cam.up)
        snap.perspective = cam.perspective?
        if cam.perspective?
          snap.fov = cam.fov
        else
          snap.height = cam.height
        end
        snap
      end

      # Restore the view camera after the temporary top-view projection.
      # SketchUp also stores a height on a perspective camera (used when the
      # user later switches to Parallel Projection). A freshly assigned
      # perspective camera reports height 1.0 and ignores height=, so the live
      # camera has to be toggled through parallel projection to put the user's
      # original height back.
      def self.restore_camera(view, snap_camera, was_perspective, saved_height)
        view.camera = snap_camera
        return unless was_perspective
        live = view.camera
        return if live.height == saved_height
        live.perspective = false
        live.height = saved_height
        live.perspective = true
        # Toggling recalculates the eye to keep the parallel view framed, so put
        # the original eye/target/up back once the stored height is in place.
        live.set(snap_camera.eye, snap_camera.target, snap_camera.up)
      end

      def self.validate_png!(path, width, height)
        unless File.file?(path)
          raise SE.new(-32603, "export_plan_projection png: file was not created: #{path}")
        end
        data = File.binread(path, 33)
        sig = "\x89PNG\r\n\x1A\n".b
        unless data && data.bytesize >= 24 && data[0, 8] == sig && data[12, 4] == "IHDR".b
          raise SE.new(-32603, "export_plan_projection png: written file is not a PNG")
        end
        w = data[16, 4].unpack1("N")
        h = data[20, 4].unpack1("N")
        unless w == width && h == height
          raise SE.new(-32603,
            "export_plan_projection png: image is #{w}x#{h}, expected #{width}x#{height}")
        end
      end

      def self.render_png(model, bounds_mm, png_path, width, height, counts, warnings)
        view = model.respond_to?(:active_view) ? model.active_view : nil
        raise SE.new(-32603, "no active view") if view.nil?
        cam = view.camera
        if cam.respond_to?(:is_2d?) && cam.is_2d?
          raise SE.new(-32602,
            "export_plan_projection png is not supported while the viewport uses a " \
            "2D / match-photo camera; use format=json or switch to a 3D camera")
        end
        snap_camera = copy_camera(cam)
        was_perspective = cam.perspective?
        saved_height = cam.height
        active_sections = active_section_planes?(model)
        if active_sections
          warnings << "active section plane(s) present: the PNG may show a section-clipped view; " \
                      "deactivate section planes for an uncut plan projection"
        end
        min = bounds_mm[0]
        max = bounds_mm[1]
        w_mm = max[0] - min[0]
        h_mm = max[1] - min[1]
        margin_mm = [0.04 * [w_mm, h_mm].max, 10.0].max
        aspect = width.to_f / height.to_f
        needed_w = w_mm + 2.0 * margin_mm
        needed_h = h_mm + 2.0 * margin_mm
        view_h_mm = [needed_h, needed_w / aspect].max
        view_h_mm = 100.0 if view_h_mm <= 0.0
        view_w_mm = view_h_mm * aspect
        cx = (min[0] + max[0]) / 2.0
        cy = (min[1] + max[1]) / 2.0
        cz = (min[2] + max[2]) / 2.0
        top_z = max[2]
        dist_mm = [[w_mm, h_mm, max[2] - min[2]].max * 2.0, 1000.0].max
        eye_mm = [cx, cy, top_z + dist_mm]
        target_mm = [cx, cy, cz]
        camera = Sketchup::Camera.new(
          Geom::Point3d.new(eye_mm[0] / U::MM, eye_mm[1] / U::MM, eye_mm[2] / U::MM),
          Geom::Point3d.new(target_mm[0] / U::MM, target_mm[1] / U::MM, target_mm[2] / U::MM),
          Geom::Vector3d.new(0.0, 1.0, 0.0)
        )
        camera.perspective = false
        camera.height = view_h_mm / U::MM
        ok = false
        begin
          view.camera = camera
          ok = view.write_image(
            filename: png_path,
            width: width,
            height: height,
            antialias: true,
            transparent: false
          )
          unless ok
            raise SE.new(-32603,
              "export_plan_projection png: write_image failed (no file written)")
          end
        ensure
          restore_camera(view, snap_camera, was_perspective, saved_height)
          if !ok && File.exist?(png_path)
            begin
              File.delete(png_path)
            rescue StandardError
              nil
            end
          end
        end
        begin
          validate_png!(png_path, width, height)
        rescue StandardError
          begin
            File.delete(png_path) if File.exist?(png_path)
          rescue StandardError
            nil
          end
          raise
        end
        bytes = File.size(png_path)
        sha = Digest::SHA256.hexdigest(File.binread(png_path))
        {
          "format" => "png",
          "path" => png_path,
          "bytes" => bytes,
          "sha256" => sha,
          "width" => width,
          "height" => height,
          "projection" => "orthographic_top",
          "camera" => {
            "eye_mm" => eye_mm.map { |v| num(v, 3) },
            "target_mm" => target_mm.map { |v| num(v, 3) },
            "up" => [0.0, 1.0, 0.0],
            "height_mm" => num(view_h_mm, 3),
            "perspective" => false
          },
          "frame" => {
            "visible_bbox_mm" => {
              "min" => [num(min[0], 3), num(min[1], 3)],
              "max" => [num(max[0], 3), num(max[1], 3)]
            },
            "margin_mm" => num(margin_mm, 3),
            "view_width_mm" => num(view_w_mm, 3),
            "view_height_mm" => num(view_h_mm, 3),
            "pixels_per_mm" => num(height.to_f / view_h_mm, 6)
          },
          "style" => "current_viewport",
          "render_mode" => current_render_mode(model),
          "section_cuts_active" => active_sections,
          "visible_counts" => counts
        }
      end

      # ===== output files ===================================================

      def self.export_dir
        File.join(ENV["TEMP"] || ENV["TMP"] || Dir.tmpdir, "sketchup_exports")
      end

      def self.plan_path(stamp, ext)
        dir = export_dir
        FileUtils.mkdir_p(dir)
        File.join(dir, "sketchup_plan_#{stamp}.#{ext}")
      end

      def self.preview_containers(flat, limit = 20)
        flat.first(limit).map do |r|
          {
            "path" => r["path"],
            "path_ids" => r["path_ids"],
            "type" => r["type"],
            "entityID" => r["entityID"],
            "tag" => r["tag"],
            "visible" => r["visible"],
            "locked" => r["locked"],
            "world_bbox_mm" => r["world_bbox_mm"],
            "projected_bbox_mm" => r["projected_bbox_mm"]
          }
        end
      end

      # ===== MCP entry point ================================================

      def self.export_plan_projection(params)
        format = V.optional_enum(params, "format", FORMATS, "json")
        detail = V.optional_enum(params, "detail", DETAILS, "geometry")
        include_hidden = V.optional_bool(params, "include_hidden", false)
        z_range = parse_z_range(params)
        tag_filter = parse_tag_filter(params)
        max_entities = parse_max_entities(params)
        width = V.optional_int_range(params, "width", min: MIN_IMAGE_DIM,
                                     max: MAX_IMAGE_DIM, default: DEFAULT_WIDTH)
        height = V.optional_int_range(params, "height", min: MIN_IMAGE_DIM,
                                      max: MAX_IMAGE_DIM, default: DEFAULT_HEIGHT)
        model = E.active_model!
        index = tag_index(model)
        selected = resolve_tag_filter(tag_filter, index)

        warnings = []
        files = []
        json_summary = nil
        png_counts = nil
        truncated_any = false
        stamp = Time.now.strftime("%Y%m%d_%H%M%S_%6N")

        if format == "json" || format == "both"
          col = Collector.new(model, index, detail: detail, z_range: z_range,
                              tag_filter: tag_filter, selected: selected,
                              include_hidden: include_hidden,
                              max_entities: max_entities)
          flat, truncated = col.run
          doc = col.document(flat, truncated)
          json_path = plan_path(stamp, "json")
          File.open(json_path, "wb") { |f| f.write(JSON.generate(doc)) }
          bytes = File.size(json_path)
          sha = Digest::SHA256.hexdigest(File.binread(json_path))
          files << {
            "format" => "json",
            "path" => json_path,
            "bytes" => bytes,
            "sha256" => sha,
            "schema" => SCHEMA,
            "truncated" => truncated,
            "stats" => doc["stats"]
          }
          warnings.concat(col.warnings)
          truncated_any ||= truncated
          json_summary = {
            "stats" => doc["stats"],
            "containers_preview" => preview_containers(flat),
            "containers_preview_truncated" => flat.length > 20
          }
        end

        if format == "png" || format == "both"
          png_warnings = []
          if tag_filter
            png_warnings << "tag_filter narrows the JSON only; the PNG shows every effectively " \
                            "visible object because tags and visibility are never changed"
          end
          if z_range
            png_warnings << "z_range_mm narrows the JSON only; the PNG is not clipped in Z " \
                            "(this export is not a section cut)"
          end
          if include_hidden
            png_warnings << "include_hidden affects the JSON only; hidden entities and tags " \
                            "are not drawn in the PNG"
          end
          bounds_info = visible_scene_bounds(model, index)
          if bounds_info[:box].nil?
            raise SE.new(-32602,
              "nothing is visible to export as a PNG plan: all entities are hidden or the " \
              "model has no geometry")
          end
          png_counts = {
            "containers" => bounds_info[:containers],
            "faces" => bounds_info[:faces],
            "edges" => bounds_info[:edges]
          }
          png_path = plan_path(stamp, "png")
          meta = render_png(model, bounds_info[:box], png_path, width, height,
                            png_counts, png_warnings)
          meta["warnings"] = png_warnings
          files << meta
          warnings.concat(png_warnings)
        end

        overview = {
          "ok" => true,
          "format" => format,
          "schema" => SCHEMA,
          "units" => "mm",
          "projection" => PROJECTION,
          "files" => files,
          "truncated" => truncated_any,
          "warnings" => warnings.uniq
        }
        if json_summary
          overview["filters"] = {
            "detail" => detail,
            "z_range_mm" => z_range,
            "tag_filter" => tag_filter,
            "include_hidden" => include_hidden,
            "max_entities" => max_entities
          }
          overview["stats"] = json_summary["stats"]
          overview["containers_preview"] = json_summary["containers_preview"]
          overview["containers_preview_truncated"] = json_summary["containers_preview_truncated"]
        else
          overview["stats"] = png_counts
        end
        overview
      end
    end
  end
end
