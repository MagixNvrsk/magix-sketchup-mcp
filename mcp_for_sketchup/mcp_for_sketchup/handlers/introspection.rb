# mcp_for_sketchup/mcp_for_sketchup/handlers/introspection.rb
#
# R7 (docs/blender-mcp-adoption-roadmap.md): read-only reflection index of the
# SketchUp Ruby API that runs inside the plugin — no network, no eval_ruby.
# ruby_api_lookup("pushpull") searches class, method and constant names across
# the key SketchUp classes; describe_sketchup_type("Sketchup::Face") returns
# methods (arity, parameters), constants and superclass. Unknown names return
# suggestions instead of an error.
module MCPforSketchUp
  module Handlers
    module Introspection
      V = MCPforSketchUp::Helpers::Validation

      API_CLASS_NAMES = %w[
        Sketchup
        Sketchup::Model Sketchup::Entities Sketchup::Group Sketchup::ComponentInstance
        Sketchup::ComponentDefinition Sketchup::Face Sketchup::Edge Sketchup::Vertex
        Sketchup::Loop Sketchup::Curve Sketchup::ArcCurve Sketchup::Camera Sketchup::View
        Sketchup::Layer Sketchup::LayerFolder Sketchup::Material Sketchup::Texture
        Sketchup::Page Sketchup::SectionPlane Sketchup::DimensionLinear
        Sketchup::DimensionRadial Sketchup::Text Sketchup::AttributeDictionary
        Sketchup::RenderingOptions Sketchup::ShadowInfo Sketchup::Styles Sketchup::Style
        Sketchup::Selection Sketchup::PickHelper Sketchup::InstancePath
        Sketchup::Behavior Sketchup::OptionsProvider
        Geom::Point3d Geom::Vector3d Geom::Transformation Geom::BoundingBox
      ].freeze
      DEFAULT_LIMIT = 20
      LIMIT_MAX = 100

      def self.ruby_api_lookup(params)
        query = V.require_string(params, "query")
        limit = V.optional_int_range(params, "limit", min: 1, max: LIMIT_MAX, default: DEFAULT_LIMIT)
        needle = query.strip.downcase
        if needle.empty?
          raise Core::StructuredError.new(-32602, "field query must not be blank")
        end
        entries = api_index
        hits = entries.select do |entry|
          search_key(entry).downcase.include?(needle) ||
            entry["name"].downcase.include?(needle)
        end
        if hits.empty?
          return {
            "query" => query,
            "indexed_classes" => API_CLASS_NAMES.length,
            "total" => 0,
            "returned" => 0,
            "truncated" => false,
            "results" => [],
            "suggestions" => suggestions(needle, entries.map { |e| search_key(e) })
          }
        end
        ordered = hits.sort_by { |e| [e["kind"] == "class" ? 0 : 1, e["class"].to_s, e["name"]] }
        {
          "query" => query,
          "indexed_classes" => API_CLASS_NAMES.length,
          "total" => ordered.length,
          "returned" => [ordered.length, limit].min,
          "truncated" => ordered.length > limit,
          "results" => ordered.first(limit)
        }
      end

      def self.describe_sketchup_type(params)
        type = V.require_string(params, "type")
        klass, canonical = resolve_type(type)
        if klass.nil?
          return {
            "type" => type,
            "found" => false,
            "suggestions" => suggestions(type.strip.downcase, API_CLASS_NAMES)
          }
        end
        {
          "type" => canonical,
          "found" => true,
          "kind" => klass.is_a?(Class) ? "class" : "module",
          "superclass" => klass.is_a?(Class) && klass.superclass ? klass.superclass.name : nil,
          "ancestors" => klass.ancestors.map { |a| a.respond_to?(:name) ? a.name : nil }.compact.first(8),
          "methods" => methods_of(klass),
          "constants" => klass.constants(false).map(&:to_s).sort
        }
      end

      # ===== index =============================================================

      def self.api_index
        @api_index ||= begin
          entries = []
          API_CLASS_NAMES.each do |name|
            klass = resolve_const(name)
            next unless klass
            entries << { "kind" => "class", "name" => name }
            methods_of(klass).each do |m|
              entries << {
                "kind" => "method", "class" => name, "name" => m["name"],
                "arity" => m["arity"], "parameters" => m["parameters"], "own" => m["own"]
              }
            end
            klass.constants(false).each do |const_name|
              entries << { "kind" => "constant", "class" => name, "name" => const_name.to_s }
            end
          end
          entries
        end
      end

      def self.search_key(entry)
        case entry["kind"]
        when "method" then "#{entry['class']}##{entry['name']}"
        when "constant" then "#{entry['class']}::#{entry['name']}"
        else entry["name"].to_s
        end
      end

      def self.resolve_const(name)
        Object.const_get(name)
      rescue NameError, ArgumentError
        nil
      end

      def self.resolve_type(type)
        raw = type.to_s.strip.sub(/\A::/, "")
        return [nil, nil] if raw.empty?
        API_CLASS_NAMES.each do |name|
          next unless name.downcase == raw.downcase
          klass = resolve_const(name)
          return [klass, name] if klass
        end
        low = raw.split("::").last.to_s.downcase
        matches = API_CLASS_NAMES.select { |n| n.split("::").last.downcase == low }
        if matches.length == 1
          klass = resolve_const(matches[0])
          return [klass, matches[0]] if klass
        end
        [nil, nil]
      end

      def self.methods_of(klass)
        list = []
        if klass.is_a?(Class)
          base = (Object.instance_methods + Kernel.instance_methods + BasicObject.instance_methods).map(&:to_s)
          own = klass.instance_methods(false).map(&:to_s)
          (klass.instance_methods.map(&:to_s) - base).uniq.sort.each do |name|
            info = method_info(klass, name)
            next unless info
            info["own"] = own.include?(name)
            list << info
          end
        end
        klass.singleton_methods(false).map(&:to_s).sort.each do |name|
          info = singleton_info(klass, name)
          next unless info
          info["own"] = true
          list << info
        end
        list
      end

      def self.method_info(klass, name)
        um = klass.instance_method(name)
        {
          "name" => name,
          "arity" => um.arity,
          "parameters" => um.respond_to?(:parameters) ? format_parameters(um.parameters) : []
        }
      rescue NameError
        nil
      end

      def self.singleton_info(klass, name)
        m = klass.method(name)
        {
          "name" => name,
          "arity" => m.arity,
          "parameters" => m.respond_to?(:parameters) ? format_parameters(m.parameters) : []
        }
      rescue NameError
        nil
      end

      def self.format_parameters(list)
        Array(list).map { |p| [p[0].to_s, p[1].nil? ? nil : p[1].to_s] }
      end

      # Nearest API names for an unknown query/type: substring hits first,
      # then character-overlap scoring. Always capped at 5 hints.
      def self.suggestions(query, candidates)
        q = query.to_s.downcase
        return [] if q.empty?
        scored = []
        candidates.uniq.each do |cand|
          cl = cand.downcase
          score =
            if cl == q
              0
            elsif cl.include?(q)
              1
            elsif cl.length >= 3 && q.include?(cl)
              2
            else
              q_chars = q.chars.uniq
              overlap = q_chars.count { |ch| cl.include?(ch) }
              # Higher character overlap wins; length only breaks ties.
              overlap.positive? ? 100 * (q_chars.length - overlap) + cl.length : nil
            end
          scored << [score, cand.length, cand] if score
        end
        scored.sort.first(5).map { |_, _, cand| cand }
      end
    end
  end
end
