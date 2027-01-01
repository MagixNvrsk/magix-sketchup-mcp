# test/test_z_activity.rb
# R8 tail: resident observers and activity_log (cursor-based activity since a call).
# Loaded late (test_z_*) so the Sketchup stubs of other files exist.
require "minitest/autorun"

require_relative "support/singleton_stubs"

module Sketchup; end unless defined?(Sketchup)
module Sketchup
  class Group; end unless const_defined?(:Group, false)
  class ComponentInstance; end unless const_defined?(:ComponentInstance, false)
  class ComponentDefinition; end unless const_defined?(:ComponentDefinition, false)
  class Face; end unless const_defined?(:Face, false)
  class Edge; end unless const_defined?(:Edge, false)
  class Vertex; end unless const_defined?(:Vertex, false)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/model"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/activity"

class TestActivity < Minitest::Test
  include SingletonStubs

  A = MCPforSketchUp::Handlers::Activity
  E = MCPforSketchUp::Helpers::Entities
  SE = MCPforSketchUp::Core::StructuredError

  def setup
    A.reset_events!
    A.reset_tracking!
  end

  def make_model(title: "M", modified: false)
    model = Object.new
    model.define_singleton_method(:title) { title }
    model.define_singleton_method(:modified?) { modified }
    model
  end

  def with_model(model)
    stub_singleton(E, :active_model!) { model }
    yield
  end

  def make_entity(name, id)
    entity = Sketchup::Group.new
    entity.define_singleton_method(:name) { name }
    entity.define_singleton_method(:entityID) { id }
    entity
  end

  def make_fake_model(title = "M")
    added = []
    model = make_model(title: title)
    model.define_singleton_method(:add_observer) { |o| added << o }
    entities = Object.new
    entities.define_singleton_method(:add_observer) { |o| added << o }
    selection = Object.new
    selection.define_singleton_method(:add_observer) { |o| added << o }
    model.define_singleton_method(:entities) { entities }
    model.define_singleton_method(:selection) { selection }
    [model, added]
  end

  # ===== recording and origins ===============================================

  def test_user_and_mcp_origins_are_separated
    A.record_event("entity_added", { "entity" => { "id" => 1 } })
    A.with_mcp_origin do
      A.record_event("transaction_commit", { "model" => "M" })
      A.with_mcp_origin { A.record_event("entity_added", { "entity" => { "id" => 2 } }) }
    end
    assert_equal "user", A.current_origin
    model = make_model
    with_model(model) do
      res = A.activity_log({})
      assert_equal false, res["tracked"]
      assert_equal 3, res["latest_seq"]
      assert_equal 3, res["returned"]
      assert_equal 3, res["buffered"]
      assert_equal 0, res["dropped"]
      assert_equal({ "entity_added" => 2, "transaction_commit" => 1 }, res["counts"])
      assert_equal({ "user" => 1, "mcp" => 2 }, res["origins"])
      assert_equal "user", res["events"][0]["origin"]
      assert_equal ["mcp", "mcp"], res["events"][1..2].map { |e| e["origin"] }
      assert_equal %w[entity_added transaction_commit entity_added], res["events"].map { |e| e["kind"] }
      assert_equal "M", res["model"]["title"]
      assert_equal false, res["model"]["modified"]
    end
  end

  def test_origin_filter_and_since_seq_paging
    A.record_event("entity_added", { "entity" => { "id" => 1 } })
    A.with_mcp_origin { A.record_event("entity_added", { "entity" => { "id" => 2 } }) }
    A.record_event("selection_cleared")
    A.record_event("transaction_commit")
    model = make_model
    with_model(model) do
      res = A.activity_log({ "origin" => "user", "limit" => 2 })
      assert_equal true, res["truncated"]
      assert_equal 3, res["total_matching"]
      assert_equal 2, res["returned"]
      assert_equal [1, 3], res["events"].map { |e| e["seq"] }
      assert_equal 3, res["next_since_seq"]
      assert_equal({ "entity_added" => 1, "selection_cleared" => 1, "transaction_commit" => 1 }, res["counts"])
      assert_equal({ "user" => 3, "mcp" => 1 }, res["origins"])
      rest = A.activity_log({ "origin" => "user", "since_seq" => res["next_since_seq"] })
      assert_equal false, rest["truncated"]
      assert_equal [4], rest["events"].map { |e| e["seq"] }
      assert_equal 4, rest["next_since_seq"]
      empty = A.activity_log({ "origin" => "user", "since_seq" => 4 })
      assert_equal [], empty["events"]
      assert_equal 4, empty["next_since_seq"]
    end
  end

  def test_ring_buffer_caps_events_and_keeps_counts
    (A::MAX_EVENTS + 5).times { |i| A.record_event("entity_added", { "entity" => { "id" => i } }) }
    model = make_model
    with_model(model) do
      res = A.activity_log({ "limit" => A::MAX_EVENTS })
      assert_equal A::MAX_EVENTS, res["buffered"]
      assert_equal 5, res["dropped"]
      assert_equal A::MAX_EVENTS + 5, res["latest_seq"]
      assert_equal 6, res["events"].first["seq"]
      assert_equal A::MAX_EVENTS + 5, res["events"].last["seq"]
      assert_equal A::MAX_EVENTS + 5, res["counts"]["entity_added"]
      assert_equal false, res["truncated"]
    end
  end

  def test_invalid_params_rejected
    model = make_model
    with_model(model) do
      err = assert_raises(SE) { A.activity_log({ "origin" => "bogus" }) }
      assert_equal(-32602, err.code)
      err = assert_raises(SE) { A.activity_log({ "since_seq" => -1 }) }
      assert_equal(-32602, err.code)
      err = assert_raises(SE) { A.activity_log({ "since_seq" => "x" }) }
      assert_equal(-32602, err.code)
      err = assert_raises(SE) { A.activity_log({ "limit" => 0 }) }
      assert_equal(-32602, err.code)
      err = assert_raises(SE) { A.activity_log({ "limit" => A::MAX_EVENTS + 1 }) }
      assert_equal(-32602, err.code)
    end
  end

  # ===== observers ===========================================================

  def test_attach_model_registers_three_observers_once
    model, added = make_fake_model
    assert_equal true, A.attach_model(model)
    assert_equal 3, added.length
    assert_equal true, A.tracked?
    assert_equal false, A.attach_model(model)
    assert_equal 3, added.length
    assert_equal true, A.detach_model(model)
    assert_equal false, A.detach_model(model)
    assert_equal false, A.tracked?
  end

  def test_model_entities_selection_observers_record_events
    model, added = make_fake_model("Pavilion")
    A.attach_model(model)
    model_obs = added.find { |o| o.is_a?(A::ModelObserver) }
    ents_obs = added.find { |o| o.is_a?(A::EntitiesObserver) }
    sel_obs = added.find { |o| o.is_a?(A::SelectionObserver) }
    entity = make_entity("Wall", 77)
    model_obs.onTransactionStart(model)
    model_obs.onTransactionCommit(model)
    model_obs.onTransactionAbort(model)
    model_obs.onTransactionUndo(model)
    model_obs.onTransactionRedo(model)
    model_obs.onActivePathChanged(model)
    model_obs.onExplode(model)
    model_obs.onPlaceComponent(model)
    ents_obs.onElementAdded(nil, entity)
    ents_obs.onElementModified(nil, entity)
    ents_obs.onElementRemoved(nil, 77)
    ents_obs.onEraseEntities(nil)
    sel_obs.onSelectionAdded(nil, entity)
    sel_obs.onSelectionRemoved(nil, entity)
    sel_obs.onSelectedRemoved(nil, entity)
    sel_obs.onSelectionBulkChange([1, 2])
    sel_obs.onSelectionCleared(nil)
    with_model(model) do
      res = A.activity_log({})
      assert_equal true, res["tracked"]
      kinds = res["events"].map { |e| e["kind"] }
      assert_equal %w[
        transaction_start transaction_commit transaction_abort transaction_undo
        transaction_redo active_path_changed exploded component_placed entity_added
        entity_modified entity_removed entities_erased selection_added
        selection_removed selection_removed selection_changed selection_cleared
      ], kinds
      commit = res["events"].find { |e| e["kind"] == "transaction_commit" }
      assert_equal "Pavilion", commit["model"]
      added_ev = res["events"].find { |e| e["kind"] == "entity_added" }
      assert_equal({ "id" => 77, "name" => "Wall", "type" => "group" }, added_ev["entity"])
      removed_ev = res["events"].find { |e| e["kind"] == "entity_removed" }
      assert_equal 77, removed_ev["entity_id"]
      assert_equal({ "count" => 2 }, res["events"].find { |e| e["kind"] == "selection_changed" }.slice("count"))
      assert_equal "user", res["events"].first["origin"]
    end
  end

  def test_app_observer_attaches_and_records_model_lifecycle
    app = A::AppObserver.new
    assert_equal true, app.expectsStartupModelNotifications
    model, added = make_fake_model("Opened")
    app.onOpenModel(model)
    assert_equal 3, added.length
    assert_equal true, A.tracked?
    model2, added2 = make_fake_model("New")
    app.onNewModel(model2)
    assert_equal 3, added2.length
    app.onCloseModel(model2)
    app.onActivateModel(model)
    with_model(model) do
      res = A.activity_log({})
      assert_equal %w[model_opened model_opened model_closed], res["events"].map { |e| e["kind"] }
      assert_equal "Opened", res["events"].first["model"]
    end
  end

  def test_guard_swallows_errors_and_broken_model_is_safe
    assert_nil A.guard { raise "boom" }
    broken = Object.new
    broken.define_singleton_method(:title) { raise "no title" }
    broken.define_singleton_method(:modified?) { raise "no modified" }
    obs = A::ModelObserver.new
    assert_nil obs.onTransactionCommit(broken)
    with_model(make_model) do
      res = A.activity_log({})
      assert_equal 1, res["returned"]
      assert_equal "transaction_commit", res["events"].first["kind"]
      assert_equal "", res["events"].first["model"]
    end
    broken_entity = Object.new
    broken_entity.define_singleton_method(:entityID) { raise "bad id" }
    assert_equal({ "id" => nil, "name" => "", "type" => "unknown" }, A.entity_brief(broken_entity))
  end
end
