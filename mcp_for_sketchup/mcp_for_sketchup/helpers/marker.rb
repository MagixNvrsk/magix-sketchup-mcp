# mcp_for_sketchup/mcp_for_sketchup/helpers/marker.rb
#
# Helpers for marker geometry in container groups. SketchUp drops empty groups
# created inside start_operation/commit_operation when the transaction commits.
# Putting a 1 mm marker edge on a dedicated tag keeps the container alive until
# the caller fills it; the response reports marker_edge so the caller can erase
# it afterwards. Marker edges are ignored by shell_metrics/edge counts.
module MCPforSketchUp
  module Helpers
    module Marker
      LAYER_NAME = "MCPforSketchUp_Marker".freeze
      DICT = "MCPforSketchUp_Marker".freeze
      LENGTH_MM = 1.0
      INSET_MM = 0.1

      def self.enabled?(params)
        return true unless params.is_a?(Hash) && params.key?("marker")
        value = params["marker"]
        unless value == true || value == false
          raise MCPforSketchUp::Core::StructuredError.new(-32602,
            "field marker must be a boolean, got #{value.inspect}")
        end
        value
      end

      def self.marker_edge?(edge)
        return false if edge.nil?
        if edge.respond_to?(:get_attribute)
          return true if edge.get_attribute(DICT, "marker") == true
        end
        if edge.respond_to?(:layer)
          layer = begin
            edge.layer
          rescue StandardError
            nil
          end
          return true if layer && layer.respond_to?(:name) && layer.name == LAYER_NAME
        end
        false
      end

      def self.marker_layer(model)
        return nil unless model && model.respond_to?(:layers)
        layer = model.layers[LAYER_NAME]
        layer ||= model.layers.add(LAYER_NAME)
        begin
          layer.color = Sketchup::Color.new(220, 0, 180) if layer.respond_to?(:color=)
        rescue StandardError
          nil
        end
        layer
      end

      # Count direct edges of an entity collection without marker edges.
      def self.edge_count(entities)
        entities.grep(Sketchup::Edge).count { |edge| !marker_edge?(edge) }
      end

      def self.bbox_for(group)
        box = if group.respond_to?(:definition) && group.definition.respond_to?(:bounds)
                group.definition.bounds
              elsif group.respond_to?(:bounds)
                group.bounds
              end
        return nil if box.nil?
        min = box.min
        max = box.max
        return nil if min.x > max.x || min.y > max.y || min.z > max.z
        [[min.x.to_f, min.y.to_f, min.z.to_f], [max.x.to_f, max.y.to_f, max.z.to_f]]
      rescue StandardError
        nil
      end

      # Add a 1 mm marker edge near the local bbox corner of group. Returns the
      # entityID of the edge, or nil when marker=false / the API is unavailable
      # (minimal unit-test fakes).
      def self.add(group, model = nil, enabled: true)
        return nil unless enabled
        return nil unless group && group.respond_to?(:entities)
        entities = group.entities
        return nil unless entities && entities.respond_to?(:add_line)
        existing = entities.grep(Sketchup::Edge).find { |edge| marker_edge?(edge) }
        return existing.entityID if existing && existing.respond_to?(:entityID)

        mm = MCPforSketchUp::Helpers::Units.mm_to_inch(1.0)
        box = bbox_for(group)
        if box.nil?
          start = Geom::Point3d.new(0.0, 0.0, 0.0)
          finish = Geom::Point3d.new(mm, 0.0, 0.0)
        else
          lo, hi = box
          spans = (0..2).map { |i| hi[i] - lo[i] }
          inset_mm = INSET_MM
          spans.each { |s| inset_mm = [inset_mm, s * 25.4 * 0.1].min if s > 0 }
          inset = MCPforSketchUp::Helpers::Units.mm_to_inch(inset_mm)
          axis = (0..2).max_by { |i| spans[i] }
          length = mm
          if spans[axis] > 0.0 && spans[axis] < length * 2.0
            length = spans[axis] * 0.5
          end
          p1 = [lo[0] + inset, lo[1] + inset, lo[2] + inset]
          p2 = p1.dup
          p2[axis] += length
          start = Geom::Point3d.new(*p1)
          finish = Geom::Point3d.new(*p2)
        end

        edge = begin
          entities.add_line(start, finish)
        rescue StandardError => e
          MCPforSketchUp::Core::Logger.log("DEBUG", "Marker.add: #{e.class}: #{e.message}") \
            if defined?(MCPforSketchUp::Core::Logger)
          nil
        end
        return nil if edge.nil?
        begin
          edge.set_attribute(DICT, "marker", true) if edge.respond_to?(:set_attribute)
        rescue StandardError
          nil
        end
        begin
          layer = marker_layer(model || Sketchup.active_model)
          edge.layer = layer if layer && edge.respond_to?(:layer=)
        rescue StandardError
          nil
        end
        begin
          edge.hidden = false if edge.respond_to?(:hidden=) && edge.respond_to?(:hidden?) && edge.hidden?
        rescue StandardError
          nil
        end
        edge.respond_to?(:entityID) ? edge.entityID : nil
      end
    end
  end
end
