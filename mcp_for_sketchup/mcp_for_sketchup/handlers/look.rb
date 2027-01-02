# mcp_for_sketchup/mcp_for_sketchup/handlers/look.rb
#
# R1 (docs/blender-mcp-adoption-roadmap.md): one visual tool that answers
# "what does this look like?" in a single call — the current viewport, a set
# of auto-framed angles around the target, or an orthographic top plan.
#
# Read-only for the model: never saves, never changes tags/selection/scenes.
# Everything this handler mutates (camera, RenderMode) is snapshotted before
# the first change and restored in an outer `ensure`, including a perspective
# camera's stored height (SketchUp resets it to 1.0 on a fresh camera — the
# same quirk handled in handlers/plan.rb::restore_camera).
require "base64"
require "tempfile"

module MCPforSketchUp
  module Handlers
    module Look
      V  = MCPforSketchUp::Helpers::Validation
      E  = MCPforSketchUp::Core::StructuredError
      EH = MCPforSketchUp::Helpers::Entities
      F  = MCPforSketchUp::Helpers::Frames

      MODES = %w[viewport angles plan scene_views].freeze
      SHADINGS = %w[default rendered shaded hidden_line wireframe xray].freeze
      # SketchUp RenderMode enum: 0 wireframe, 1 hidden_line, 2 shaded,
      # 3 textured_shaded, 4 monochrome, 5 sketchy, 6 x-ray.
      SHADING_RO = {
        "rendered"    => { "RenderMode" => 3 },
        "shaded"      => { "RenderMode" => 2 },
        "hidden_line" => { "RenderMode" => 1 },
        "wireframe"   => { "RenderMode" => 0 },
        "xray"        => { "RenderMode" => 6 },
      }.freeze

      # Direction from the target towards the eye + camera up vector. Same
      # convention as View::PRESET_DIR; "three_quarter" is the look name for
      # the iso direction.
      VIEW_DIRS = {
        "front"         => [[0.0, -1.0, 0.0], [0.0, 0.0, 1.0]],
        "back"          => [[0.0,  1.0, 0.0], [0.0, 0.0, 1.0]],
        "left"          => [[-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]],
        "right"         => [[1.0,  0.0, 0.0], [0.0, 0.0, 1.0]],
        "top"           => [[0.0, 0.0,  1.0], [0.0, 1.0, 0.0]],
        "bottom"        => [[0.0, 0.0, -1.0], [0.0, 1.0, 0.0]],
        "three_quarter" => [[1.0, -1.0, 1.0], [0.0, 0.0, 1.0]],
        "iso"           => [[1.0, -1.0, 1.0], [0.0, 0.0, 1.0]],
      }.freeze
      ANGLE_NAMES = %w[front back left right top bottom three_quarter iso].freeze
      DEFAULT_VIEWS = %w[front right top three_quarter].freeze
      MAX_VIEWS = 6
      MIN_MAX_SIZE = 200
      MAX_MAX_SIZE = 2000
      DEFAULT_MAX_SIZE = 768
      MAX_RAW_BYTES = 32 * 1024 * 1024
      MM = MCPforSketchUp::Helpers::Units::MM

      def self.look(params)
        mode     = V.optional_enum(params, "mode", MODES, "viewport")
        shading  = V.optional_enum(params, "shading", SHADINGS, "default")
        max_size = V.optional_int_range(params, "max_size",
                                        min: MIN_MAX_SIZE, max: MAX_MAX_SIZE,
                                        default: DEFAULT_MAX_SIZE)
        views      = parse_views(params, mode)
        target_ids = parse_target_ids(params, mode)
        distance   = parse_distance(params, mode)

        model = EH.active_model!
        view  = model.active_view
        raise E.new(-32000, "no active view") if view.nil?

        vw = view.vpwidth.to_f
        vh = view.vpheight.to_f
        if vw <= 0 || vh <= 0
          raise E.new(-32603, "viewport has zero dimensions (vw=#{vw}, vh=#{vh})")
        end
        scale = max_size.to_f / [vw, vh].max
        out_w = (vw * scale).round
        out_h = (vh * scale).round

        cam = view.camera
        if mode != "viewport" && cam.respond_to?(:is_2d?) && cam.is_2d?
          raise E.new(-32602,
            "look mode=#{mode} needs a 3D camera; a 2D / match-photo camera is " \
            "not supported (use mode=viewport or switch to a 3D camera)")
        end

        snap_camera = mode != "viewport" ? copy_camera(cam) : nil
        was_perspective = cam.perspective?
        cur_fov = was_perspective ? cam.fov : nil
        saved_height = cam.height
        snap_ro = nil
        images = []
        bounds_mm = nil

        begin
          if shading != "default"
            snap_ro = {}
            SHADING_RO[shading].each_key { |k| snap_ro[k] = model.rendering_options[k] }
            SHADING_RO[shading].each { |k, v| model.rendering_options[k] = v }
          end

          case mode
          when "viewport"
            images << capture(view, out_w, out_h, "viewport")
          when "angles"
            bounds_mm = world_bounds_mm(model, target_ids)
            list = views || DEFAULT_VIEWS.each_with_index.map { |name, i| resolve_view(name, i) }
            list.each do |name, dir, up|
              view.camera = angle_camera(dir, up, bounds_mm, was_perspective, cur_fov, distance)
              images << capture(view, out_w, out_h, name)
            end
          when "plan"
            bounds_mm = world_bounds_mm(model, target_ids)
            view.camera = plan_camera(bounds_mm, out_w, out_h)
            images << capture(view, out_w, out_h, "plan")
          when "scene_views"
            bounds_mm = world_bounds_mm(model, target_ids)
            list = %w[iso front right].each_with_index.map { |name, i| resolve_view(name, i) }
            list.each do |name, dir, up|
              view.camera = angle_camera(dir, up, bounds_mm, was_perspective, cur_fov, distance)
              images << capture(view, out_w, out_h, name)
            end
            view.camera = plan_camera(bounds_mm, out_w, out_h)
            images << capture(view, out_w, out_h, "plan")
          end
        ensure
          restore_camera(view, snap_camera, was_perspective, saved_height) if snap_camera
          snap_ro&.each { |k, v| model.rendering_options[k] = v }
        end

        total = images.sum { |i| i["bytes"] }
        if total > MAX_RAW_BYTES
          raise E.new(-32000,
            "look images too large: #{total} bytes -- reduce max_size or fewer views")
        end

        {
          "mode" => mode,
          "shading_used" => shading,
          "bounds_mm" => bounds_mm,
          "views" => images,
        }
      end

      # ===== parameter parsing ==================================================

      def self.parse_views(params, mode)
        raw = params["views"]
        return nil if raw.nil?
        unless mode == "angles"
          raise E.new(-32602, "field views is only valid with mode=angles")
        end

        unless raw.is_a?(Array) && !raw.empty?
          raise E.new(-32602, "field views must be a non-empty array")
        end
        if raw.length > MAX_VIEWS
          raise E.new(-32602, "field views accepts at most #{MAX_VIEWS} views, got #{raw.length}")
        end
        raw.each_with_index.map { |spec, i| resolve_view(spec, i) }
      end

      def self.resolve_view(spec, index)
        if spec.is_a?(String)
          unless ANGLE_NAMES.include?(spec)
            raise E.new(-32602,
              "field views[#{index}] must be a view name (#{ANGLE_NAMES.join(', ')}) " \
              "or an [x, y, z] direction, got #{spec.inspect}")
          end
          dir, up = VIEW_DIRS[spec]
          [spec, dir, up]
        elsif spec.is_a?(Array) && spec.length == 3 && spec.all? { |v| v.is_a?(Numeric) } &&
              spec.any? { |v| v.to_f != 0.0 }
          x, y, z = spec.map(&:to_f)
          up = (x.abs < 1e-9 && y.abs < 1e-9) ? [0.0, 1.0, 0.0] : [0.0, 0.0, 1.0]
          ["dir[#{x}, #{y}, #{z}]", [x, y, z], up]
        else
          raise E.new(-32602,
            "field views[#{index}] must be a view name (#{ANGLE_NAMES.join(', ')}) " \
            "or an [x, y, z] direction, got #{spec.inspect}")
        end
      end

      def self.parse_target_ids(params, mode)
        raw = params["target_ids"]
        return nil if raw.nil?
        unless mode == "angles" || mode == "plan" || mode == "scene_views"
          raise E.new(-32602, "field target_ids is only valid with mode=angles, mode=plan or mode=scene_views")
        end
        unless raw.is_a?(Array) && !raw.empty?
          raise E.new(-32602, "field target_ids must be a non-empty array of entity IDs")
        end
        raw.map do |v|
          begin
            Integer(v.to_s, 10)
          rescue ArgumentError, TypeError
            raise E.new(-32602, "field target_ids must contain integer IDs, got #{v.inspect}")
          end
        end
      end

      def self.parse_distance(params, mode)
        return nil unless params.key?("distance") && !params["distance"].nil?
        unless mode == "angles" || mode == "scene_views"
          raise E.new(-32602, "field distance is only valid with mode=angles or mode=scene_views")
        end
        v = params["distance"]
        raise E.new(-32602, "field distance must be a number, got #{v.inspect}") unless v.is_a?(Numeric)
        raise E.new(-32602, "field distance must be > 0, got #{v}") unless v > 0
        v.to_f
      end

      # ===== bounds and cameras =================================================

      # World bounding box in mm as {"min" => [x,y,z], "max" => [x,y,z]}.
      # target_ids: union of world_bbox_mm of each entity (nil boxes skipped).
      # Otherwise: Geometry.visible_bounds(model), converted from inches.
      def self.world_bounds_mm(model, target_ids)
        if target_ids
          lo = nil
          hi = nil
          target_ids.each do |id|
            b = F.world_bbox_mm(EH.find_deep!(id))
            next if b.nil?
            lo = lo.nil? ? b["min"].dup : (0..2).map { |i| [lo[i], b["min"][i]].min }
            hi = hi.nil? ? b["max"].dup : (0..2).map { |i| [hi[i], b["max"][i]].max }
          end
          if lo.nil?
            raise E.new(-32602, "target_ids have no geometry with a bounding box")
          end
          { "min" => lo, "max" => hi }
        else
          bb = MCPforSketchUp::Helpers::Geometry.visible_bounds(model)
          if bb.nil?
            raise E.new(-32602, "nothing to frame: the model has no visible geometry")
          end
          # Empty bbox has inverted min/max (see Helpers::Geometry.empty_bbox?).
          if bb.min.x > bb.max.x || bb.min.y > bb.max.y || bb.min.z > bb.max.z
            raise E.new(-32602, "nothing to frame: the model has no visible geometry")
          end
          { "min" => [bb.min.x.to_f * MM, bb.min.y.to_f * MM, bb.min.z.to_f * MM],
            "max" => [bb.max.x.to_f * MM, bb.max.y.to_f * MM, bb.max.z.to_f * MM] }
        end
      end

      def self.bounds_metrics(bounds_mm)
        min = bounds_mm["min"]
        max = bounds_mm["max"]
        center = (0..2).map { |i| (min[i] + max[i]) / 2.0 }
        diag = Math.sqrt((0..2).sum { |i| (max[i] - min[i])**2 })
        diag = 1000.0 if diag <= 0.0
        [center, diag]
      end

      def self.angle_camera(dir, up, bounds_mm, was_perspective, cur_fov, distance_mm)
        center_mm, diag_mm = bounds_metrics(bounds_mm)
        dist_mm = distance_mm || diag_mm * 1.5
        center = Geom::Point3d.new(center_mm[0] / MM, center_mm[1] / MM, center_mm[2] / MM)
        offset = Geom::Vector3d.new(dir[0], dir[1], dir[2])
        offset.length = dist_mm / MM
        eye = center + offset
        cam = Sketchup::Camera.new(eye, center, Geom::Vector3d.new(up[0], up[1], up[2]))
        cam.perspective = was_perspective
        if was_perspective
          cam.fov = cur_fov
        else
          cam.height = diag_mm * 0.6 / MM
        end
        cam
      end

      # Orthographic top view framed on the bounds with a 4% margin (min
      # 10 mm), the same framing rule as plan.rb's PNG export.
      def self.plan_camera(bounds_mm, out_w, out_h)
        min = bounds_mm["min"]
        max = bounds_mm["max"]
        w_mm = max[0] - min[0]
        h_mm = max[1] - min[1]
        margin_mm = [0.04 * [w_mm, h_mm].max, 10.0].max
        aspect = out_w.to_f / out_h
        needed_w = w_mm + 2.0 * margin_mm
        needed_h = h_mm + 2.0 * margin_mm
        view_h_mm = [needed_h, needed_w / aspect].max
        view_h_mm = 100.0 if view_h_mm <= 0.0
        cx = (min[0] + max[0]) / 2.0
        cy = (min[1] + max[1]) / 2.0
        cz = (min[2] + max[2]) / 2.0
        top_z = max[2]
        dist_mm = [[w_mm, h_mm, max[2] - min[2]].max * 2.0, 1000.0].max
        eye = Geom::Point3d.new(cx / MM, cy / MM, (top_z + dist_mm) / MM)
        target = Geom::Point3d.new(cx / MM, cy / MM, cz / MM)
        cam = Sketchup::Camera.new(eye, target, Geom::Vector3d.new(0.0, 1.0, 0.0))
        cam.perspective = false
        cam.height = view_h_mm / MM
        cam
      end

      def self.capture(view, out_w, out_h, label)
        data = nil
        Tempfile.create(["sumcp_look_", ".png"]) do |tmp|
          tmp.close
          ok = view.write_image(
            filename: tmp.path,
            width: out_w,
            height: out_h,
            antialias: true,
            compression: 1.0,
            transparent: false,
          )
          raise E.new(-32000, "look write_image failed for view '#{label}'") unless ok
          data = File.binread(tmp.path)
        end
        size = data.bytesize
        if size > MAX_RAW_BYTES
          raise E.new(-32000,
            "look image '#{label}' too large: #{size} bytes -- reduce max_size")
        end
        {
          "view" => label,
          "width" => out_w,
          "height" => out_h,
          "bytes" => size,
          "png_base64" => Base64.strict_encode64(data),
        }
      end

      # ===== camera snapshot / restore =========================================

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

      # Restores the camera after a temporary view change. A freshly assigned
      # perspective camera reports height 1.0 and ignores height=, so the live
      # camera is toggled through parallel projection to put the user's stored
      # height back, then eye/target/up are re-applied (the toggle recalculates
      # the eye). Same quirk as handlers/plan.rb::restore_camera.
      def self.restore_camera(view, snap_camera, was_perspective, saved_height)
        view.camera = snap_camera
        return unless was_perspective
        live = view.camera
        return if live.height == saved_height
        live.perspective = false
        live.height = saved_height
        live.perspective = true
        live.set(snap_camera.eye, snap_camera.target, snap_camera.up) if live.respond_to?(:set)
      end
    end
  end
end
