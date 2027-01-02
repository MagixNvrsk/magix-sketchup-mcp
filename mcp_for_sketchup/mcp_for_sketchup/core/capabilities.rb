# mcp_for_sketchup/mcp_for_sketchup/core/capabilities.rb
#
# Version-dependent SketchUp capabilities. Features that need a newer SketchUp
# are gated here so handlers return an honest -32602 with a hint instead of a
# bare Ruby NoMethodError. Unknown SketchUp versions are treated conservatively:
# only features verified on a known test stand are reported as available.
module MCPforSketchUp
  module Core
    module Capabilities
      FEATURES = {
        "hatching" => {
          min_year: 2027,
          label: "hatch patterns",
          hint: "use plain color/texture fills instead of hatch patterns, " \
                "or open this model on SketchUp 2027 or newer",
        },
        "tag_folders" => {
          min_year: 2027,
          label: "tag folders",
          hint: "keep tags flat without folders, or open this model on " \
                "SketchUp 2027 or newer",
        },
      }.freeze

      # Stands on which the features above are covered by live/unit checks.
      # A version outside this map is unknown: no newer feature is claimed.
      TESTED = {
        2026 => [],
        2027 => %w[hatching tag_folders],
      }.freeze

      def self.version_string(version = nil)
        raw = version.nil? ? Sketchup.version : version
        raw.to_s.strip
      rescue StandardError
        ""
      end

      # Sketchup.version returns "27.0.123" style numbers; older builds may
      # return a four-digit year. Normalise both to a calendar year.
      def self.year(version = nil)
        match = /\A(\d+)/.match(version_string(version))
        return nil if match.nil?
        major = match[1].to_i
        major >= 100 ? major : 2000 + major
      end

      def self.capabilities_for(version = nil)
        known = TESTED[year(version)]
        known.nil? ? [] : known.dup
      end

      def self.capabilities
        capabilities_for
      end

      def self.available?(name, version = nil)
        capabilities_for(version).include?(name.to_s)
      end

      def self.require!(name, version = nil)
        key = name.to_s
        return true if available?(key, version)
        feature = FEATURES[key] || {}
        min_year = feature[:min_year]
        detected = year(version)
        detected_text = detected.nil? ? "unknown" : detected.to_s
        if min_year.nil?
          message = "capability '#{key}' is not available in this SketchUp version " \
                    "(detected: #{detected_text})"
          hint = "check get_model_info.capabilities and choose a supported alternative"
        else
          message = "capability '#{key}' requires SketchUp #{min_year}+ " \
                    "(detected: #{detected_text})"
          hint = feature[:hint] || "open this model on SketchUp #{min_year} or newer"
        end
        raise MCPforSketchUp::Core::StructuredError.new(-32602, message, {
          "hint" => hint,
          "capability" => key,
          "required_year" => min_year,
          "detected_year" => detected,
        })
      end

      # Payload included in get_model_info / get_version / dev_call --doctor.
      def self.info(version = nil)
        raw = version.nil? ? version_string : version_string(version)
        {
          "sketchup_version" => raw.empty? ? nil : raw,
          "sketchup_year" => year(raw.empty? ? nil : raw),
          "capabilities" => capabilities_for(raw.empty? ? nil : raw),
        }
      end
    end
  end
end
