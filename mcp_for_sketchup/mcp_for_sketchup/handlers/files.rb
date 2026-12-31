# mcp_for_sketchup/mcp_for_sketchup/handlers/files.rb
# M5: import, save/save-as and safe model open.
module MCPforSketchUp
  module Handlers
    module Files
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      O = MCPforSketchUp::Helpers::Operation

      IMPORT_FORMATS = %w[skp dae dwg dxf stl obj png jpg jpeg].freeze

      def self.import_scene(params)
        path = V.require_string(params, "path")
        format = File.extname(path).downcase.sub(".", "")
        unless IMPORT_FORMATS.include?(format)
          raise Core::StructuredError.new(-32602,
            "unsupported import format: #{format.empty? ? '(none)' : format} " \
            "(allowed: #{IMPORT_FORMATS.join(', ')})")
        end
        unless File.file?(path)
          raise Core::StructuredError.new(-32602, "import file not found: #{path}")
        end
        options = params.key?("options") ? params["options"] : {}
        unless options.is_a?(Hash)
          raise Core::StructuredError.new(-32602, "field options must be an object")
        end
        opts = {}
        options.each { |k, v| opts[k.to_sym] = v }
        model = E.active_model!
        # Model#import manages its own undo operation. Wrapping it in
        # Operation.run would make the outer commit_operation fail with
        # "Undo operation already open" (BUG-M7-4).
        ok = model.import(path, opts)
        unless ok
          raise Core::StructuredError.new(-32603,
            "import_scene failed (file not imported; check format/options)")
        end
        { "ok" => true, "path" => path, "format" => format }
      end

      def self.save_model(_params)
        model = E.active_model!
        path = model.path.to_s
        if path.empty?
          raise Core::StructuredError.new(-32602,
            "model has no path; use save_as with an explicit path")
        end
        ok = model.save
        unless ok
          raise Core::StructuredError.new(-32603,
            "save_model failed for #{path} (check disk/permissions)")
        end
        { "ok" => true, "path" => path }
      end

      def self.save_as(params)
        path = V.require_string(params, "path")
        unless File.extname(path).casecmp?(".skp")
          raise Core::StructuredError.new(-32602, "save_as path must end with .skp")
        end
        if File.exist?(path)
          raise Core::StructuredError.new(-32602,
            "file already exists: #{path} (save_as never overwrites)")
        end
        dir = File.dirname(path)
        unless File.directory?(dir)
          raise Core::StructuredError.new(-32602, "directory does not exist: #{dir}")
        end
        model = E.active_model!
        ok = model.save(path)
        unless ok
          raise Core::StructuredError.new(-32603,
            "save_as failed for #{path} (check disk/permissions)")
        end
        { "ok" => true, "path" => path }
      end

      def self.open_model(params)
        path = V.require_string(params, "path")
        force = V.optional_bool(params, "force", false)
        unless File.extname(path).casecmp?(".skp")
          raise Core::StructuredError.new(-32602, "open_model path must end with .skp")
        end
        unless File.file?(path)
          raise Core::StructuredError.new(-32602, "model file not found: #{path}")
        end
        model = E.active_model!
        if model.respond_to?(:modified?) && model.modified? && !force
          raise Core::StructuredError.new(-32602,
            "active model has unsaved changes; save it first or pass force: true")
        end
        ok = Sketchup.open_file(path)
        unless ok
          raise Core::StructuredError.new(-32603,
            "open_model failed for #{path} (check path/permissions)")
        end
        {
          "ok" => true,
          "path" => path,
          "note" => "Entity IDs changed after opening; re-read the model before using old IDs"
        }
      end
    end
  end
end
