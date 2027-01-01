# mcp_for_sketchup/mcp_for_sketchup/handlers/activity.rb
#
# R8 tail (docs/blender-mcp-adoption-roadmap.md): resident observers and
# activity_log — "what changed since the last call".
#
# Observers attached to the active model (ModelObserver, EntitiesObserver,
# SelectionObserver) and an AppObserver that re-attaches them when a model is
# opened or created write lightweight events into an in-memory ring buffer.
# Dispatch wraps MCP handler calls in with_mcp_origin, so events caused by the
# assistant carry origin "mcp" and keyboard/mouse edits in SketchUp carry
# origin "user". activity_log is read-only for the model and cursor-based
# (since_seq): the caller pages new events without clearing state, so a retry
# is safe. Every observer callback is guarded — an exception never reaches UI.
require "time"

module MCPforSketchUp
  module Handlers
    module Activity
      V = MCPforSketchUp::Helpers::Validation
      E = MCPforSketchUp::Helpers::Entities

      MAX_EVENTS = 200
      DEFAULT_LIMIT = 50
      ORIGINS = %w[all user mcp].freeze
      MAX_TEXT = 120

      @events = []
      @counts = Hash.new(0)
      @origin_counts = Hash.new(0)
      @seq = 0
      @dropped = 0
      @last_at = nil
      @mcp_depth = 0
      @attached_models = {}
      @app_observer_attached = false
      @installed = false

      # ===== state and bookkeeping ============================================

      def self.reset_events!
        @events = []
        @counts = Hash.new(0)
        @origin_counts = Hash.new(0)
        @seq = 0
        @dropped = 0
        @last_at = nil
        @mcp_depth = 0
      end

      def self.reset_tracking!
        @attached_models = {}
        @app_observer_attached = false
        @installed = false
      end

      def self.tracked?
        @app_observer_attached || !@attached_models.empty?
      end

      def self.current_origin
        @mcp_depth.positive? ? "mcp" : "user"
      end

      # Marks every event recorded inside the block as caused by an MCP call.
      def self.with_mcp_origin
        @mcp_depth += 1
        begin
          yield
        ensure
          @mcp_depth -= 1
        end
      end

      def self.guard
        yield
        nil
      rescue StandardError
        nil
      end

      # ===== recording ========================================================

      def self.record_event(kind, details = {})
        origin = current_origin
        @seq += 1
        @counts[[origin, kind]] += 1
        @origin_counts[origin] += 1
        @last_at = Time.now.utc.iso8601
        event = { "seq" => @seq, "kind" => kind, "origin" => origin, "at" => @last_at }
        if details.is_a?(Hash)
          details.each { |key, value| event[key.to_s] = value }
        end
        @events << event
        while @events.length > MAX_EVENTS
          @events.shift
          @dropped += 1
        end
        event
      rescue StandardError
        nil
      end

      def self.entity_brief(entity)
        unless entity && entity.respond_to?(:entityID)
          return { "id" => nil, "name" => "", "type" => "unknown" }
        end
        name = entity.respond_to?(:name) ? entity.name.to_s[0, MAX_TEXT] : ""
        type = nil
        if defined?(MCPforSketchUp::Handlers::Model) &&
           MCPforSketchUp::Handlers::Model.respond_to?(:entity_type_of)
          begin
            type = MCPforSketchUp::Handlers::Model.entity_type_of(entity)
          rescue StandardError
            type = nil
          end
        end
        type ||= entity.class.name.to_s.split("::").last.to_s.downcase
        { "id" => entity.entityID, "name" => name, "type" => type }
      rescue StandardError
        { "id" => nil, "name" => "", "type" => "unknown" }
      end

      def self.model_brief(model)
        {
          "model" => (model.respond_to?(:title) ? model.title.to_s[0, MAX_TEXT] : ""),
          "modified" => (model.respond_to?(:modified?) ? model.modified? == true : false)
        }
      rescue StandardError
        { "model" => "", "modified" => false }
      end

      # ===== observer attachment ==============================================

      def self.attach_model(model)
        return false if model.nil?
        key = model.object_id
        return false if @attached_models.key?(key)
        attached = false
        if model.respond_to?(:add_observer)
          begin
            model.add_observer(ModelObserver.new)
            attached = true
          rescue StandardError
            attached = false
          end
        end
        if model.respond_to?(:entities) && model.entities.respond_to?(:add_observer)
          begin
            model.entities.add_observer(EntitiesObserver.new)
            attached = true
          rescue StandardError
            attached = false
          end
        end
        if model.respond_to?(:selection) && model.selection.respond_to?(:add_observer)
          begin
            model.selection.add_observer(SelectionObserver.new)
            attached = true
          rescue StandardError
            attached = false
          end
        end
        @attached_models[key] = model if attached
        attached
      rescue StandardError
        false
      end

      def self.detach_model(model)
        return false if model.nil?
        @attached_models.delete(model.object_id) ? true : false
      rescue StandardError
        false
      end

      def self.install!
        return true if @installed
        installed = false
        if defined?(Sketchup) && Sketchup.respond_to?(:add_observer)
          begin
            Sketchup.add_observer(AppObserver.new)
            @app_observer_attached = true
            installed = true
          rescue StandardError
            @app_observer_attached = false
          end
        end
        if defined?(Sketchup) && Sketchup.respond_to?(:active_model)
          begin
            attach_model(Sketchup.active_model)
          rescue StandardError
            nil
          end
        end
        @installed = installed
      rescue StandardError
        false
      end

      # ===== MCP handler ======================================================

      def self.counts_for(origin)
        result = {}
        @counts.each do |(ev_origin, kind), count|
          next if origin != "all" && ev_origin != origin
          result[kind] = result.fetch(kind, 0) + count
        end
        result.keys.sort.each_with_object({}) { |kind, out| out[kind] = result[kind] }
      end

      def self.activity_log(params)
        origin = V.optional_enum(params, "origin", ORIGINS, "all")
        since_seq = V.optional_int_nonneg(params, "since_seq", 0)
        limit = V.optional_int_range(params, "limit", min: 1, max: MAX_EVENTS, default: DEFAULT_LIMIT)
        model = E.active_model!
        matching = @events.select do |event|
          event["seq"] > since_seq && (origin == "all" || event["origin"] == origin)
        end
        chosen = matching.first(limit)
        next_since = chosen.empty? ? since_seq : chosen.last["seq"]
        {
          "tracked" => tracked?,
          "origin" => origin,
          "since_seq" => since_seq,
          "latest_seq" => @seq,
          "next_since_seq" => next_since,
          "buffered" => @events.length,
          "buffer_limit" => MAX_EVENTS,
          "dropped" => @dropped,
          "total_matching" => matching.length,
          "returned" => chosen.length,
          "truncated" => matching.length > chosen.length,
          "counts" => counts_for(origin),
          "origins" => {
            "user" => @origin_counts["user"].to_i,
            "mcp" => @origin_counts["mcp"].to_i
          },
          "last_event_at" => @last_at,
          "model" => {
            "title" => model.title.to_s,
            "modified" => model.modified? == true
          },
          "events" => chosen
        }
      end

      # ===== observers ========================================================

      MODEL_OBSERVER_BASE = defined?(Sketchup::ModelObserver) ? Sketchup::ModelObserver : Object
      ENTITIES_OBSERVER_BASE = defined?(Sketchup::EntitiesObserver) ? Sketchup::EntitiesObserver : Object
      SELECTION_OBSERVER_BASE = defined?(Sketchup::SelectionObserver) ? Sketchup::SelectionObserver : Object
      APP_OBSERVER_BASE = defined?(Sketchup::AppObserver) ? Sketchup::AppObserver : Object

      class ModelObserver < MODEL_OBSERVER_BASE
        def onTransactionStart(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "transaction_start", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onTransactionCommit(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "transaction_commit", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onTransactionAbort(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "transaction_abort", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onTransactionUndo(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "transaction_undo", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onTransactionRedo(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "transaction_redo", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onActivePathChanged(model)
          MCPforSketchUp::Handlers::Activity.guard do
            path = model.respond_to?(:active_path) ? Array(model.active_path) : []
            MCPforSketchUp::Handlers::Activity.record_event(
              "active_path_changed", { "path_length" => path.compact.length })
          end
        end

        def onExplode(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "exploded", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onPlaceComponent(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "component_placed", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onPostSaveModel(model)
          MCPforSketchUp::Handlers::Activity.guard do
            path = model.respond_to?(:path) ? model.path.to_s[0, MCPforSketchUp::Handlers::Activity::MAX_TEXT] : ""
            MCPforSketchUp::Handlers::Activity.record_event(
              "model_saved", { "path" => path })
          end
        end
      end

      class EntitiesObserver < ENTITIES_OBSERVER_BASE
        def onElementAdded(_entities, entity)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "entity_added", { "entity" => MCPforSketchUp::Handlers::Activity.entity_brief(entity) })
          end
        end

        def onElementRemoved(_entities, entity_id)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "entity_removed", { "entity_id" => entity_id })
          end
        end

        def onElementModified(_entities, entity)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "entity_modified", { "entity" => MCPforSketchUp::Handlers::Activity.entity_brief(entity) })
          end
        end

        def onEraseEntities(_entities)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event("entities_erased", {})
          end
        end
      end

      class SelectionObserver < SELECTION_OBSERVER_BASE
        def onSelectionAdded(_selection, entity)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "selection_added", { "entity" => MCPforSketchUp::Handlers::Activity.entity_brief(entity) })
          end
        end

        def onSelectionRemoved(_selection, entity)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event(
              "selection_removed", { "entity" => MCPforSketchUp::Handlers::Activity.entity_brief(entity) })
          end
        end
        # SketchUp fires the misspelled name because of an API bug.
        alias onSelectedRemoved onSelectionRemoved

        def onSelectionBulkChange(selection)
          MCPforSketchUp::Handlers::Activity.guard do
            count = selection.respond_to?(:length) ? selection.length.to_i : 0
            MCPforSketchUp::Handlers::Activity.record_event(
              "selection_changed", { "count" => count })
          end
        end

        def onSelectionCleared(_selection)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.record_event("selection_cleared", {})
          end
        end
      end

      class AppObserver < APP_OBSERVER_BASE
        def expectsStartupModelNotifications
          true
        end

        def onNewModel(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.attach_model(model)
            MCPforSketchUp::Handlers::Activity.record_event(
              "model_opened", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onOpenModel(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.attach_model(model)
            MCPforSketchUp::Handlers::Activity.record_event(
              "model_opened", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end

        def onActivateModel(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.attach_model(model)
          end
        end

        def onCloseModel(model)
          MCPforSketchUp::Handlers::Activity.guard do
            MCPforSketchUp::Handlers::Activity.detach_model(model)
            MCPforSketchUp::Handlers::Activity.record_event(
              "model_closed", MCPforSketchUp::Handlers::Activity.model_brief(model))
          end
        end
      end
    end
  end
end
