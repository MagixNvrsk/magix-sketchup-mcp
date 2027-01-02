# mcp_for_sketchup/mcp_for_sketchup/handlers/dispatch.rb
require "json"

module MCPforSketchUp
  module Handlers
    module Dispatch
      # Returns response Hash (or nil for notifications). Server-loop writes only
      # if non-nil. Notifications (JSON-RPC 2.0 §4.1) carry no `id` and must NOT
      # receive a response.
      def self.handle(request)
        request_id = nil
        is_notification = false
        tool = nil
        params = {}
        begin
          validate_envelope!(request)

          request_id = request["id"]
          is_notification = !request.key?("id")
          method = request["method"]

          response_body =
            case method
            when "tools/call"
              call_params = request["params"]
              unless call_params.is_a?(Hash)
                raise Core::StructuredError.new(-32602, "tools/call requires params object")
              end
              tool = call_params["name"]
              unless tool.is_a?(String) && !tool.empty?
                raise Core::StructuredError.new(-32602, "tools/call requires non-empty 'name' string")
              end
              params = call_params["arguments"] || {}
              unless params.is_a?(Hash)
                raise Core::StructuredError.new(-32602, "tools/call 'arguments' must be an object")
              end
              call_handler(tool, params)
            else
              raise Core::StructuredError.new(-32601, "method not found: #{method}")
            end

          return nil if is_notification
          build_success_response(response_body, request_id)
        rescue Core::StructuredError => e
          Core::Logger.log_error(tool || "?", e)
          return nil if is_notification
          Core::Errors.build_error_response(e.code, e.message,
            Core::Errors.exception_to_data(e, tool || "?", params), request_id)
        rescue StandardError => e
          Core::Logger.log_error(tool || "?", e)
          return nil if is_notification
          Core::Errors.build_error_response(-32603, e.message,
            Core::Errors.exception_to_data(e, tool || "?", params), request_id)
        rescue ScriptError, SystemStackError => e
          # Belt-and-braces: SyntaxError/LoadError/SystemStackError — не
          # StandardError; без этого arm'а исключение любого БУДУЩЕГО хендлера
          # молча роняло бы ответ (клиент ждал бы полный таймаут). eval.rb
          # оборачивает свой eval сам; этот arm страхует остальные пути.
          # Остаточная экспозиция (осознанная): timer-/framing-пути server.rb
          # ловят только StandardError — не-хендлерные ScriptError туда не
          # доходят через Dispatch и остаются вне этого фикса.
          Core::Logger.log_error(tool || "?", e)
          return nil if is_notification
          Core::Errors.build_error_response(-32603, "#{e.class}: #{e.message}",
            Core::Errors.exception_to_data(e, tool || "?", params), request_id)
        end
      end

      def self.validate_envelope!(request)
        unless request.is_a?(Hash)
          raise Core::StructuredError.new(-32600, "request must be a JSON object")
        end
        unless request["jsonrpc"] == "2.0"
          raise Core::StructuredError.new(-32600, "jsonrpc must be '2.0'")
        end
        unless request["method"].is_a?(String) && !request["method"].empty?
          raise Core::StructuredError.new(-32600, "method must be a non-empty string")
        end
      end

      def self.build_success_response(result, request_id)
        {
          "jsonrpc" => "2.0",
          "result"  => wrap_content(result),
          "id"      => request_id
        }
      end

      # Wrap raw handler result into MCP-shape {content: [{type: "text", text: ...}]}.
      # `isError: false` is REQUIRED by MCP `tools/call` spec — some clients use
      # it to distinguish success from error in their UI.
      # Python `_call` extracts content[0].text and returns it as plain string.
      # Handlers returning Hash → JSON-encoded text; eval_ruby returns String → as-is.
      def self.wrap_content(result)
        text = result.is_a?(String) ? result : JSON.generate(result)
        {
          "content" => [{ "type" => "text", "text" => text }],
          "isError" => false
        }
      end

      # Wire names that never mutate the model. connection.py::_RETRY_SAFE_TOOLS
      # must stay a subset of this list (tests/test_contract.py reads both).
      READ_ONLY_TOOLS = %w[
        get_model_info list_components get_component_info find_components
        summarize_scene
        list_layers list_entities list_materials get_selection
        get_face_texture get_rendering_options list_styles
        get_viewport_screenshot look get_version
        measure_distance measure_area measure_angle measure_volume
        get_camera list_scenes list_section_planes
        export_plan_projection
        read_export_file
        get_attribute list_attributes get_statistics
        list_layer_folders list_hatch_patterns get_hatch_pattern
        ruby_api_lookup describe_sketchup_type pick_entity state_snapshot
        activity_log
      ].freeze

      # M-29 (spec §7.4): the arguments each wire name's handler reads. Any
      # other argument is refused with -32602 before the handler runs, so a
      # misspelt option fails loudly instead of being ignored.
      # tests/test_contract.py checks this table against the parameters of the
      # MCP tools in tools.py, and pins the arguments only a direct client can
      # send (segments, edge_indices, width, height).
      ALLOWED_ARGS = {
        "create_component"        => %w[type position dimensions name segments marker],
        "delete_component"        => %w[id],
        "transform_component"     => %w[id position rotation scale],
        "set_material"            => %w[id material],
        "export"                  => %w[format width height scope],
        "export_scene"            => %w[format width height scope],
        "export_plan_projection"  => %w[format detail z_range_mm tag_filter include_hidden
                                         max_entities width height],
        "boolean_operation"       => %w[target_id tool_id operation delete_originals],
        "chamfer_edges"           => %w[entity_id distance edge_indices],
        "fillet_edges"            => %w[entity_id radius segments edge_indices],
        "create_mortise_tenon"    => %w[mortise_id tenon_id width height depth offset_x offset_y offset_z],
        "loft_profiles"           => %w[profiles segments morphing superellipse_power_start
                                         superellipse_power_end twist_deg twist_distribution caps marker],
            "shell_entities"          => %w[entity_id thickness_mm wall_mm caps ends bottom_mm algorithm levels open_z marker],
            "sweep_profile"           => %w[path profile closed_path corner corner_radius_mm segments profile_segments scale name marker],
            "lathe_profile"           => %w[profile axis arc_deg segments prof_segments close_to_axis twist_deg twist_distribution name marker],
            "build_scene"             => %w[spec spec_path mode root_name root_id marker],
        "eval_ruby"               => %w[code safe_mode],
        "get_model_info"          => %w[],
        "ruby_api_lookup"         => %w[query limit],
        "describe_sketchup_type"  => %w[type],
        "pick_entity"             => %w[x y],
        "state_snapshot"          => %w[compare],
        "activity_log"            => %w[origin since_seq limit],
        "list_components"         => %w[recursive max_depth limit offset response_format],
        "get_component_info"      => %w[id],
        "find_components"         => %w[name layer type max_depth limit offset response_format],
        "summarize_scene"         => %w[fields query filters root limit offset],
        "list_layers"             => %w[],
        "create_layer"            => %w[name],
        "undo"                    => %w[],
        "get_selection"           => %w[],
        "get_viewport_screenshot" => %w[max_size view_preset zoom_extents style restore_view],
        "look"                    => %w[mode views target_ids distance shading max_size],
        "get_version"             => %w[],
        "list_entities"           => %w[entity_id types limit offset response_format],
        "set_selection"           => %w[ids mode],
        "open_context"            => %w[id],
        "close_context"           => %w[],
        "transform_entities"      => %w[ids move rotation scale mirror],
        "copy_entities"           => %w[ids count offset angle_deg axis pivot marker],
        "mirror_entities"         => %w[entity_ids plane mode marker],
        "rename_entity"           => %w[id name description],
        "make_unique"             => %w[id],
        "explode"                 => %w[id],
        "redo"                    => %w[],
        "batch"                   => %w[calls],
        "draw_entity"             => %w[type start end points origin width height center radius sides segments start_angle_deg end_angle_deg axis name marker],
        "push_pull"               => %w[id distance],
        "follow_me"               => %w[face_id edge_ids],
        "weld_edges"              => %w[ids],
        "soften_smooth"           => %w[id angle_deg soft smooth],
        "outer_shell"             => %w[target_id tool_id],
        "delete_entities"         => %w[ids ignore_missing],
        "offset_edges"            => %w[ids distance],
        "intersect_entities"      => %w[target_id tool_id],
        "create_guide"            => %w[type start end position],
        "list_materials"          => %w[],
        "create_material"         => %w[name color alpha metallic roughness],
        "edit_material"           => %w[name color alpha metallic roughness],
        "unpaint"                 => %w[id],
        "purge_materials"         => %w[],
        "measure_distance"        => %w[p1 p2],
        "measure_area"            => %w[id],
        "measure_angle"           => %w[p1 apex p2 edge_id1 edge_id2],
        "measure_volume"          => %w[id],
        "set_texture"             => %w[id texture material width_mm height_mm],
        "position_texture"        => %w[id material origin rotation_deg front],
        "get_face_texture"        => %w[id],
        "get_rendering_options"   => %w[keys],
        "set_rendering_options"   => %w[options],
        "list_styles"             => %w[],
        "set_style"               => %w[name index],
        "get_camera"              => %w[],
        "set_camera"              => %w[eye target up perspective fov height_mm],
        "zoom_to"                 => %w[ids],
        "list_scenes"             => %w[],
        "create_scene"            => %w[name description select],
        "update_scene"            => %w[index name new_name description recapture],
        "select_scene"            => %w[index name],
        "create_section_plane"    => %w[origin normal name activate],
        "set_section_plane"       => %w[id origin normal name active],
        "list_section_planes"     => %w[],
        "shadow_info"             => %w[options],
        "read_export_file"        => %w[path max_bytes],
        "save_model"              => %w[],
        "save_as"                 => %w[path],
        "open_model"              => %w[path force],
        "import_scene"            => %w[path options],
        "rename_layer"            => %w[name new_name],
        "delete_layer"            => %w[name],
        "set_layer_color"         => %w[name color],
        "set_layer_visible"       => %w[name visible],
        "set_entity_layer"        => %w[id layer],
        "get_attribute"           => %w[entity_id dictionary key],
        "set_attribute"           => %w[entity_id dictionary key value],
        "list_attributes"         => %w[entity_id dictionary],
        "delete_attribute"        => %w[entity_id dictionary key],
        "add_text"                => %w[text position],
        "add_3d_text"             => %w[text height_mm depth_mm alignment font bold italic],
        "add_dimension_linear"    => %w[p1 p2 offset],
        "add_dimension_radial"    => %w[arc_id leader_break_point],
        "model_settings"          => %w[units precision latitude longitude north_angle axes],
        "get_statistics"          => %w[],
        "purge_model"             => %w[],
        "set_visibility"          => %w[ids hidden locked],
        "isolate"                 => %w[ids],
        "show_all"                => %w[],
        "list_layer_folders"      => %w[],
        "create_layer_folder"     => %w[name parent],
        "set_layer_folder"        => %w[name folder],
        "list_hatch_patterns"     => %w[],
        "add_hatch_pattern"       => %w[name path],
        "set_hatch_pattern"       => %w[material pattern],
        "get_hatch_pattern"       => %w[material],
      }.freeze

      # Names the first unknown argument in the order the client sent them. A
      # tool without an entry is left to call_handler's -32601.
      def self.check_arguments!(tool, params)
        allowed = ALLOWED_ARGS[tool]
        return if allowed.nil?
        unknown = params.keys.find { |name| !allowed.include?(name) }
        return if unknown.nil?
        hint = allowed.empty? ? "(no arguments allowed)" : "(allowed: #{allowed.join(', ')})"
        raise Core::StructuredError.new(-32602,
          "unknown argument '#{unknown}' for #{tool} #{hint}")
      end

      def self.call_handler(tool, params)
        check_arguments!(tool, params)
        if defined?(Handlers::Activity) && Handlers::Activity.respond_to?(:with_mcp_origin)
          Handlers::Activity.with_mcp_origin { dispatch_tool(tool, params) }
        else
          dispatch_tool(tool, params)
        end
      end

      def self.dispatch_tool(tool, params)
        case tool
        when "create_component"      then Handlers::Geometry.create_component(params)
        when "delete_component"      then Handlers::Geometry.delete_component(params)
        when "transform_component"   then Handlers::Geometry.transform_component(params)
        when "set_material"          then Handlers::Materials.set_material(params)
        when "export", "export_scene" then Handlers::Export.export(params)
        when "export_plan_projection" then Handlers::Plan.export_plan_projection(params)
        when "boolean_operation"     then Handlers::Operations.boolean_operation(params)
        when "chamfer_edges"         then Handlers::Operations.chamfer_edges(params)
        when "fillet_edges"          then Handlers::Operations.fillet_edges(params)
        when "create_mortise_tenon"    then Handlers::Joints.create_mortise_tenon(params)
        when "loft_profiles"           then Handlers::Loft.loft_profiles(params)
        when "shell_entities"          then Handlers::Shell.shell_entities(params)
            when "sweep_profile"           then Handlers::Sweep.sweep_profile(params)
            when "lathe_profile"           then Handlers::Lathe.lathe_profile(params)
            when "build_scene"             then Handlers::Build_scene.build_scene(params)
        when "eval_ruby"             then Handlers::Eval.eval_ruby(params)
        when "get_model_info"        then Handlers::Model.get_model_info(params)
        when "ruby_api_lookup"       then Handlers::Introspection.ruby_api_lookup(params)
        when "describe_sketchup_type" then Handlers::Introspection.describe_sketchup_type(params)
        when "pick_entity"           then Handlers::State.pick_entity(params)
        when "state_snapshot"        then Handlers::State.state_snapshot(params)
        when "activity_log"          then Handlers::Activity.activity_log(params)
        when "list_components"       then Handlers::Model.list_components(params)
        when "get_component_info"    then Handlers::Model.get_component_info(params)
        when "find_components"       then Handlers::Model.find_components(params)
        when "summarize_scene"       then Handlers::Model.summarize_scene(params)
        when "list_layers"           then Handlers::Model.list_layers(params)
        when "create_layer"          then Handlers::Model.create_layer(params)
        when "undo"                  then Handlers::Model.undo(params)
        when "get_selection"         then Handlers::Model.get_selection(params)
        when "get_viewport_screenshot" then Handlers::View.viewport_screenshot(params)
        when "look"                    then Handlers::Look.look(params)
        when "get_version"             then Handlers::System.get_version(params)
        when "list_entities"           then Handlers::Model.list_entities(params)
        when "set_selection"           then Handlers::Model.set_selection(params)
        when "open_context"            then Handlers::Model.open_context(params)
        when "close_context"           then Handlers::Model.close_context(params)
        when "rename_entity"           then Handlers::Model.rename_entity(params)
        when "make_unique"             then Handlers::Model.make_unique(params)
        when "explode"                 then Handlers::Model.explode(params)
        when "redo"                    then Handlers::Model.redo(params)
        when "batch"                   then Handlers::Model.batch(params)
        when "transform_entities"      then Handlers::Geometry.transform_entities(params)
        when "copy_entities"           then Handlers::Geometry.copy_entities(params)
        when "mirror_entities"         then Handlers::Mirror.mirror_entities(params)
        when "draw_entity"             then Handlers::Geometry.draw_entity(params)
        when "push_pull"               then Handlers::Geometry.push_pull(params)
        when "follow_me"               then Handlers::Geometry.follow_me(params)
        when "weld_edges"              then Handlers::Geometry.weld_edges(params)
        when "soften_smooth"           then Handlers::Geometry.soften_smooth(params)
        when "outer_shell"             then Handlers::Geometry.outer_shell(params)
        when "delete_entities"         then Handlers::Geometry.delete_entities(params)
        when "offset_edges"            then Handlers::Geometry.offset_edges(params)
        when "intersect_entities"      then Handlers::Geometry.intersect_entities(params)
        when "create_guide"            then Handlers::Geometry.create_guide(params)
        when "list_materials"          then Handlers::Materials.list_materials(params)
        when "create_material"         then Handlers::Materials.create_material(params)
        when "edit_material"           then Handlers::Materials.edit_material(params)
        when "unpaint"                 then Handlers::Materials.unpaint(params)
        when "purge_materials"         then Handlers::Materials.purge_materials(params)
        when "measure_distance"        then Handlers::Geometry.measure_distance(params)
        when "measure_area"            then Handlers::Geometry.measure_area(params)
        when "measure_angle"           then Handlers::Geometry.measure_angle(params)
        when "measure_volume"          then Handlers::Geometry.measure_volume(params)
        when "set_texture"             then Handlers::Materials.set_texture(params)
        when "position_texture"        then Handlers::Materials.position_texture(params)
        when "get_face_texture"        then Handlers::Materials.get_face_texture(params)
        when "get_rendering_options"   then Handlers::View.get_rendering_options(params)
        when "set_rendering_options"   then Handlers::View.set_rendering_options(params)
        when "list_styles"             then Handlers::View.list_styles(params)
        when "set_style"               then Handlers::View.set_style(params)
        when "get_camera"              then Handlers::Scene.get_camera(params)
        when "set_camera"              then Handlers::Scene.set_camera(params)
        when "zoom_to"                 then Handlers::Scene.zoom_to(params)
        when "list_scenes"             then Handlers::Scene.list_scenes(params)
        when "create_scene"            then Handlers::Scene.create_scene(params)
        when "update_scene"            then Handlers::Scene.update_scene(params)
        when "select_scene"            then Handlers::Scene.select_scene(params)
        when "create_section_plane"    then Handlers::Scene.create_section_plane(params)
        when "set_section_plane"       then Handlers::Scene.set_section_plane(params)
        when "list_section_planes"     then Handlers::Scene.list_section_planes(params)
        when "shadow_info"             then Handlers::Scene.shadow_info(params)
        when "read_export_file"        then Handlers::Export.read_export_file(params)
        when "save_model"              then Handlers::Files.save_model(params)
        when "save_as"                 then Handlers::Files.save_as(params)
        when "open_model"              then Handlers::Files.open_model(params)
        when "import_scene"            then Handlers::Files.import_scene(params)
        when "rename_layer"            then Handlers::M6.rename_layer(params)
        when "delete_layer"            then Handlers::M6.delete_layer(params)
        when "set_layer_color"         then Handlers::M6.set_layer_color(params)
        when "set_layer_visible"       then Handlers::M6.set_layer_visible(params)
        when "set_entity_layer"        then Handlers::M6.set_entity_layer(params)
        when "get_attribute"           then Handlers::M6.get_attribute(params)
        when "set_attribute"           then Handlers::M6.set_attribute(params)
        when "list_attributes"         then Handlers::M6.list_attributes(params)
        when "delete_attribute"        then Handlers::M6.delete_attribute(params)
        when "add_text"                then Handlers::M6.add_text(params)
        when "add_3d_text"             then Handlers::M6.add_3d_text(params)
        when "add_dimension_linear"    then Handlers::M6.add_dimension_linear(params)
        when "add_dimension_radial"    then Handlers::M6.add_dimension_radial(params)
        when "model_settings"          then Handlers::M6.model_settings(params)
        when "get_statistics"          then Handlers::M6.get_statistics(params)
        when "purge_model"             then Handlers::M6.purge_model(params)
        when "set_visibility"          then Handlers::M6.set_visibility(params)
        when "isolate"                 then Handlers::M6.isolate(params)
        when "show_all"                then Handlers::M6.show_all(params)
        when "list_layer_folders"      then Handlers::M6.list_layer_folders(params)
        when "create_layer_folder"     then Handlers::M6.create_layer_folder(params)
        when "set_layer_folder"        then Handlers::M6.set_layer_folder(params)
        when "list_hatch_patterns"     then Handlers::M6.list_hatch_patterns(params)
        when "add_hatch_pattern"       then Handlers::M6.add_hatch_pattern(params)
        when "set_hatch_pattern"       then Handlers::M6.set_hatch_pattern(params)
        when "get_hatch_pattern"       then Handlers::M6.get_hatch_pattern(params)
        else
          raise Core::StructuredError.new(-32601, "unknown tool: #{tool}")
        end
      end
    end
  end
end
