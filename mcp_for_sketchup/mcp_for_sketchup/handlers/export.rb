# mcp_for_sketchup/mcp_for_sketchup/handlers/export.rb
require "base64"
require "fileutils"
require "tmpdir"

module MCPforSketchUp
  module Handlers
    module Export
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities

      FORMATS = %w[skp obj dae stl png jpg jpeg dwg dxf pdf].freeze
      # Formats read_export_file may return: export formats plus exported JSON
      # (plan projection). export() still accepts only FORMATS.
      READ_FORMATS = (FORMATS + %w[json]).freeze
      SCOPES = %w[all selection].freeze
      SELECTION_FORMATS = %w[obj dae stl dwg dxf pdf].freeze
      READ_MAX_DEFAULT = 5 * 1024 * 1024
      READ_MAX_LIMIT = 20 * 1024 * 1024

      def self.export(params)
        format = V.require_enum(params, "format", FORMATS).downcase
        format = "jpeg" if format == "jpg"
        scope = params.key?("scope") ? V.require_enum(params, "scope", SCOPES) : "all"
        if scope == "selection" && !SELECTION_FORMATS.include?(format)
          raise Core::StructuredError.new(-32602,
            "scope=selection is not supported for format #{format}; " \
            "use all, or one of: #{SELECTION_FORMATS.join(', ')}")
        end
        model = E.active_model!

        # M-05: a .skp export of a never-saved model is refused, before
        # build_export_path so no temp directory or file appears. The only way
        # to write that file is Model#save, which re-points the open document
        # to the export path under %TEMP%: the user's next Ctrl+S then writes
        # there, and a temp cleanup can delete the only copy. (Model#save_copy
        # would leave the document alone, but it RAISES "Model must be saved
        # before copying" on an untitled model.) T-27 let the save through and
        # returned a `warning` for the agent to relay; nothing guaranteed the
        # user heard it. The other formats never touch the document, so an
        # untitled model exports them as before.
        if format == "skp" && model.path.to_s.empty?
          raise Core::StructuredError.new(-32602,
            "cannot export .skp: the model has never been saved, and saving it to a " \
            "temp file would re-point the open document there. Ask the user to save " \
            "the model in SketchUp first (File → Save), or export another format.")
        end

        export_path = build_export_path(format)
        # Sketchup::Model#save_copy / #export and View#write_image return
        # Boolean — false on failure (disk full, permission denied,
        # format-specific error). Without this guard the handler used to claim
        # success while no file had been written, leading callers to act on a
        # phantom path.
        ok = case format
             when "skp"            then save_skp(model, export_path)
             when "obj"            then export_obj(model, export_path, scope)
             when "dae"            then export_dae(model, export_path, scope)
             when "stl"            then export_stl(model, export_path, scope)
             when "dwg", "dxf"     then export_dwg_dxf(model, export_path, scope)
             when "pdf"            then export_pdf(model, export_path, scope)
             when "png", "jpeg"    then export_image(model, export_path, format, params)
             end
        unless ok
          raise Core::StructuredError.new(-32603,
            "export(#{format}) failed (no file written; check disk/permissions)")
        end
        { "path" => export_path, "format" => format }
      end

      # .skp export: a detached copy via save_copy, so the live model's path and
      # dirty flag stay untouched (save would re-point the open document to the
      # export path and clear its dirty flag = silent data loss). save_copy
      # RAISES "Model must be saved before copying" on an untitled model;
      # #export refuses that case up front, so it never gets here. Returns
      # Boolean, so the `unless ok` guard in #export still applies.
      def self.save_skp(model, export_path)
        model.save_copy(export_path)
      end

      def self.build_export_path(format)
        temp_dir = File.join(ENV["TEMP"] || ENV["TMP"] || Dir.tmpdir, "sketchup_exports")
        FileUtils.mkdir_p(temp_dir)
        # Microsecond precision: two exports inside the same second now produce
        # distinct filenames (the bare %S form silently overwrote on rapid calls).
        timestamp = Time.now.strftime("%Y%m%d_%H%M%S_%6N")
        File.join(temp_dir, "sketchup_export_#{timestamp}.#{format}")
      end

      def self.selection_options(scope, options = {})
        return options unless scope == "selection"
        options.merge(selectionset_only: true)
      end

      def self.export_obj(model, path, scope = "all")
        model.export(path, selection_options(scope, {
          triangulated_faces:  true,
          doublesided_faces:   true,   # T-15: официальное имя ключа (double_sided_faces молча игнорировался)
          edges:               false,
          texture_maps:        true
        }))
      end

      def self.export_dae(model, path, scope = "all")
        model.export(path, selection_options(scope, { triangulated_faces: true }))
      end

      def self.export_stl(model, path, scope = "all")
        model.export(path, selection_options(scope, { units: "model" }))
      end

      def self.export_dwg_dxf(model, path, scope = "all")
        model.export(path, selection_options(scope, { show_summary: false }))
      end

      def self.export_pdf(model, path, scope = "all")
        model.export(path, selection_options(scope, {}))
      end

      # Upper bound chosen to keep View#write_image from blowing the SketchUp
      # process on hostile/typo'd input (e.g. width=999999). 16384 px aligns
      # with the practical limit of consumer GPU framebuffers.
      MAX_IMAGE_DIMENSION = 16384

      def self.export_image(model, path, format, params)
        width  = validate_image_dim(params, "width",  1920)
        height = validate_image_dim(params, "height", 1080)
        view = model.active_view
        view.write_image(
          filename:    path,
          width:       width,
          height:      height,
          antialias:   true,
          transparent: format == "png"
        )
      end

      def self.validate_image_dim(params, key, default)
        return default unless params.key?(key)
        v = params[key]
        unless v.is_a?(Integer)
          raise Core::StructuredError.new(-32602,
            "field #{key} must be an integer (px), got #{v.inspect}")
        end
        unless v > 0 && v <= MAX_IMAGE_DIMENSION
          raise Core::StructuredError.new(-32602,
            "field #{key} must be in (0, #{MAX_IMAGE_DIMENSION}], got #{v}")
        end
        v
      end

      # Read an exported file back from the SketchUp host (for split-host
      # setups). Only files with an export extension are readable, and only up
      # to max_bytes (default 5 MiB, cap 20 MiB) so a huge asset cannot blow
      # up the JSON-RPC frame or the client's memory.
      def self.read_export_file(params)
        path = V.require_string(params, "path")
        max_bytes = params.key?("max_bytes") ? params["max_bytes"] : READ_MAX_DEFAULT
        unless max_bytes.is_a?(Integer) && max_bytes.between?(1, READ_MAX_LIMIT)
          raise Core::StructuredError.new(-32602,
            "field max_bytes must be an integer in 1..#{READ_MAX_LIMIT}")
        end
        unless File.file?(path)
          raise Core::StructuredError.new(-32602, "export file not found: #{path}")
        end
        format = File.extname(path).downcase.sub(".", "")
        unless READ_FORMATS.include?(format)
          raise Core::StructuredError.new(-32602,
            "unsupported export file format: #{format.empty? ? '(none)' : format} " \
            "(allowed: #{READ_FORMATS.join(', ')})")
        end
        size = File.size(path)
        if size > max_bytes
          raise Core::StructuredError.new(-32602,
            "export file is too large: #{size} bytes (max_bytes=#{max_bytes})")
        end
        {
          "path" => path,
          "format" => format,
          "size" => size,
          "encoding" => "base64",
          "base64" => Base64.strict_encode64(File.binread(path))
        }
      end
    end
  end
end
