# mcp_for_sketchup/mcp_for_sketchup/handlers/state.rb
#
# R8 (docs/blender-mcp-adoption-roadmap.md): read-only viewport picking and a
# lightweight model state snapshot with a before/after diff between calls.
#
# pick_entity(x, y) asks View#pick_helper at viewport pixel coordinates (from
# the top-left corner) and reports the leaf entity plus its pick path.
# state_snapshot(compare) fingerprints the model's top-level containers,
# layers, selection and edit path without changing the model; the next call
# reports what changed since the previous snapshot (full observers are a
# separate ticket).
require "digest"
require "json"

module MCPforSketchUp
  module Handlers
    module State
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities
      F = MCPforSketchUp::Helpers::Frames

      MIN_SNAPSHOT_CHANGE_DETAIL = 50

      # ===== pick_entity ======================================================

      def self.require_number(params, key)
        value = params[key]
        unless value.is_a?(Numeric) && value.to_f.finite?
          raise Core::StructuredError.new(-32602,
            "field #{key} is required and must be a finite number, got #{value.inspect}")
        end
        value.to_f
      end

      def self.pick_entity(params)
        x = require_number(params, "x")
        y = require_number(params, "y")
        model = E.active_model!
        view = model.active_view
        raise Core::StructuredError.new(-32000, "no active view") if view.nil?
        vw = view.vpwidth.to_f
        vh = view.vpheight.to_f
        unless x >= 0.0 && x <= vw && y >= 0.0 && y <= vh
          raise Core::StructuredError.new(-32602,
            "field x/y must be inside the viewport 0..#{vw.round} x 0..#{vh.round} " \
            "(pixels from the top-left corner), got (#{x}, #{y})")
        end
        helper = view.pick_helper(x, y)
        count = helper.respond_to?(:count) ? helper.count.to_i : 0
        leaf = best_leaf(helper, count)
        path = []
        if leaf && count.positive? && helper.respond_to?(:path_at)
          begin
            path = Array(helper.path_at(0)).select { |e| e.respond_to?(:entityID) }
                                           .map { |e| entity_brief(e) }
          rescue StandardError
            path = []
          end
        end
        {
          "x" => x,
          "y" => y,
          "viewport" => [vw, vh],
          "count" => count,
          "picked" => !leaf.nil?,
          "entity" => leaf ? entity_brief(leaf) : nil,
          "path" => path
        }
      end

      def self.best_leaf(helper, count)
        leaf = nil
        if helper.respond_to?(:best_picked)
          begin
            leaf = helper.best_picked
          rescue StandardError
            leaf = nil
          end
        end
        if leaf.nil? && count.positive? && helper.respond_to?(:leaf_at)
          begin
            leaf = helper.leaf_at(0)
          rescue StandardError
            leaf = nil
          end
        end
        leaf.is_a?(Array) ? leaf.first : leaf
      end

      def self.entity_brief(entity)
        unless entity.respond_to?(:entityID)
          return { "id" => nil, "name" => "", "type" => "unknown" }
        end
        type = Model.entity_type_of(entity)
        type ||= entity.class.name.to_s.split("::").last.to_s.downcase
        brief = {
          "id" => entity.entityID,
          "name" => entity.respond_to?(:name) ? entity.name.to_s : "",
          "type" => type
        }
        if entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          if entity.respond_to?(:layer) && entity.layer
            brief["tag"] = entity.layer.name
          end
          brief["shared"] = F.shared?(entity.definition)
        end
        brief
      end

      # ===== state_snapshot ==================================================

      @last_snapshot = nil

      def self.state_snapshot(params)
        compare = V.optional_bool(params, "compare", true)
        model = E.active_model!
        current = capture(model)
        previous = @last_snapshot
        same_model = !previous.nil? &&
                     previous["path"] == current["path"] &&
                     previous["title"] == current["title"]
        changes = nil
        compared = false
        if compare && same_model
          changes = diff(previous, current)
          compared = true
        end
        @last_snapshot = current
        {
          "snapshot" => public_snapshot(current),
          "compared_to_previous" => compared,
          "changes" => changes
        }
      end

      def self.capture(model)
        top = {}
        model.entities.each do |entity|
          next unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
          top[entity.entityID] = entity.name.to_s
        end
        hidden_layers = model.layers.reject(&:visible?).map(&:name).sort
        selection_ids = model.selection.to_a.map { |e|
          e.respond_to?(:entityID) ? e.entityID : nil
        }.compact.sort
        active_path = (model.active_path || []).map { |e| e.entityID }
        fingerprint = Digest::SHA256.hexdigest(JSON.generate([
          model.modified?, top.sort, hidden_layers, selection_ids, active_path
        ]))[0, 16]
        {
          "title" => model.title.to_s,
          "path" => model.path.to_s,
          "modified" => model.modified?,
          "entity_count" => model.entities.length,
          "top_level" => top,
          "layer_count" => model.layers.length,
          "hidden_layers" => hidden_layers,
          "selection_ids" => selection_ids,
          "active_path" => active_path,
          "fingerprint" => fingerprint
        }
      end

      def self.public_snapshot(snap)
        {
          "fingerprint" => snap["fingerprint"],
          "title" => snap["title"],
          "path" => snap["path"],
          "modified" => snap["modified"],
          "entity_count" => snap["entity_count"],
          "top_level_containers" => snap["top_level"].length,
          "layers" => { "total" => snap["layer_count"], "hidden" => snap["hidden_layers"] },
          "selection_count" => snap["selection_ids"].length,
          "active_path" => snap["active_path"]
        }
      end

      def self.diff(previous, current)
        before = previous["top_level"]
        after = current["top_level"]
        added = (after.keys - before.keys).sort
        removed = (before.keys - after.keys).sort
        renamed = after.keys.select { |id| before.key?(id) && before[id] != after[id] }.sort
        changes = {
          "changed" => previous["fingerprint"] != current["fingerprint"],
          "added_count" => added.length,
          "added" => added.first(MIN_SNAPSHOT_CHANGE_DETAIL).map { |id| { "id" => id, "name" => after[id] } },
          "removed_count" => removed.length,
          "removed" => removed.first(MIN_SNAPSHOT_CHANGE_DETAIL).map { |id| { "id" => id, "name" => before[id] } },
          "renamed_count" => renamed.length,
          "renamed" => renamed.first(MIN_SNAPSHOT_CHANGE_DETAIL).map { |id|
            { "id" => id, "before" => before[id], "after" => after[id] }
          }
        }
        if previous["modified"] != current["modified"]
          changes["modified_changed"] = { "before" => previous["modified"], "after" => current["modified"] }
        end
        if previous["selection_ids"] != current["selection_ids"]
          changes["selection_changed"] = { "before" => previous["selection_ids"], "after" => current["selection_ids"] }
        end
        if previous["active_path"] != current["active_path"]
          changes["active_path_changed"] = { "before" => previous["active_path"], "after" => current["active_path"] }
        end
        if previous["hidden_layers"] != current["hidden_layers"]
          changes["hidden_layers_changed"] = { "before" => previous["hidden_layers"], "after" => current["hidden_layers"] }
        end
        changes
      end
    end
  end
end
