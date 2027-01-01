# test/test_z_state.rb
# R8: pick_entity and state_snapshot (lightweight snapshot + before/after diff).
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
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/state"

class TestState < Minitest::Test
  include SingletonStubs

  S = MCPforSketchUp::Handlers::State
  E = MCPforSketchUp::Helpers::Entities
  SE = MCPforSketchUp::Core::StructuredError

  def setup
    S.instance_variable_set(:@last_snapshot, nil)
  end

  def make_layer(name, visible = true)
    layer = Object.new
    layer.define_singleton_method(:name) { name }
    layer.define_singleton_method(:visible?) { visible }
    layer
  end

  def make_group(name, id, layer = nil)
    g = Sketchup::Group.new
    g.define_singleton_method(:name) { name }
    g.define_singleton_method(:entityID) { id }
    g.define_singleton_method(:layer) { layer || make_layer("Layer0") }
    definition = Object.new
    definition.define_singleton_method(:instances) { [] }
    g.define_singleton_method(:definition) { definition }
    g.define_singleton_method(:valid?) { true }
    g
  end

  def with_model(model)
    stub_singleton(E, :active_model!) { model }
    yield
  end

  # ===== pick_entity ========================================================

  def pick_model(vpwidth: 800, vpheight: 600, helper: nil)
    view = Object.new
    view.define_singleton_method(:vpwidth) { vpwidth }
    view.define_singleton_method(:vpheight) { vpheight }
    calls = []
    h = helper
    view.define_singleton_method(:pick_helper) { |x, y| calls << [x, y]; h }
    model = Object.new
    model.define_singleton_method(:active_view) { view }
    [model, calls]
  end

  def test_pick_entity_returns_leaf_and_path
    layer = make_layer("Roof")
    leaf = make_group("Roof Panel", 77, layer)
    top = make_group("Pavilion", 50, layer)
    helper = Object.new
    helper.define_singleton_method(:count) { 2 }
    helper.define_singleton_method(:best_picked) { leaf }
    helper.define_singleton_method(:path_at) { |i| i.zero? ? [top, leaf] : [] }
    model, calls = pick_model(helper: helper)
    with_model(model) do
      res = S.pick_entity({ "x" => 400, "y" => 300 })
      assert_equal [[400.0, 300.0]], calls
      assert_equal true, res["picked"]
      assert_equal 2, res["count"]
      assert_equal [800.0, 600.0], res["viewport"]
      assert_equal({ "id" => 77, "name" => "Roof Panel", "type" => "group",
                     "tag" => "Roof", "shared" => false }, res["entity"])
      assert_equal [50, 77], res["path"].map { |p| p["id"] }
      assert_equal ["group", "group"], res["path"].map { |p| p["type"] }
    end
  end

  def test_pick_entity_nothing_picked
    helper = Object.new
    helper.define_singleton_method(:count) { 0 }
    helper.define_singleton_method(:best_picked) { nil }
    model, _calls = pick_model(helper: helper)
    with_model(model) do
      res = S.pick_entity({ "x" => 0, "y" => 0 })
      assert_equal false, res["picked"]
      assert_nil res["entity"]
      assert_equal [], res["path"]
    end
  end

  def test_pick_entity_rejects_out_of_viewport_and_bad_numbers
    helper = Object.new
    helper.define_singleton_method(:count) { 0 }
    model, _calls = pick_model(helper: helper)
    with_model(model) do
      err = assert_raises(SE) { S.pick_entity({ "x" => 900, "y" => 10 }) }
      assert_equal(-32602, err.code)
      assert_includes err.message, "viewport"
      err = assert_raises(SE) { S.pick_entity({ "x" => "10", "y" => 10 }) }
      assert_equal(-32602, err.code)
      err = assert_raises(SE) { S.pick_entity({ "x" => 10 }) }
      assert_equal(-32602, err.code)
    end
  end

  # ===== state_snapshot ======================================================

  def snapshot_model(entities, layers:, modified_box:, title: "M", path: "C:/tmp/m.skp")
    selection = []
    model = Object.new
    model.define_singleton_method(:entities) { entities }
    model.define_singleton_method(:layers) { layers }
    model.define_singleton_method(:modified?) { modified_box[0] }
    model.define_singleton_method(:title) { title }
    model.define_singleton_method(:path) { path }
    model.define_singleton_method(:selection) { selection }
    model.define_singleton_method(:active_path) { nil }
    model
  end

  def test_first_snapshot_has_no_changes
    entities = [make_group("A", 1), make_group("B", 2)]
    layers = [make_layer("Layer0"), make_layer("Hidden", false)]
    box = [false]
    model = snapshot_model(entities, layers: layers, modified_box: box)
    with_model(model) do
      res = S.state_snapshot({})
      assert_equal false, res["compared_to_previous"]
      assert_nil res["changes"]
      snap = res["snapshot"]
      assert_equal 2, snap["top_level_containers"]
      assert_equal 2, snap["entity_count"]
      assert_equal({ "total" => 2, "hidden" => ["Hidden"] }, snap["layers"])
      assert_equal false, snap["modified"]
      assert_equal 16, snap["fingerprint"].length
    end
  end

  def test_unchanged_second_snapshot_reports_changed_false
    entities = [make_group("A", 1), make_group("B", 2)]
    layers = [make_layer("Layer0")]
    model = snapshot_model(entities, layers: layers, modified_box: [false])
    with_model(model) do
      S.state_snapshot({})
      res = S.state_snapshot({})
      assert_equal true, res["compared_to_previous"]
      assert_equal false, res["changes"]["changed"]
      assert_equal 0, res["changes"]["added_count"]
      assert_equal 0, res["changes"]["removed_count"]
      assert_equal [], res["changes"]["added"]
      assert_equal 16, res["snapshot"]["fingerprint"].length
    end
  end

  def test_diff_reports_added_removed_renamed_and_modified
    a = make_group("A", 1)
    b = make_group("B", 2)
    entities = [a, b]
    layers = [make_layer("Layer0")]
    box = [false]
    model = snapshot_model(entities, layers: layers, modified_box: box)
    with_model(model) do
      S.state_snapshot({})
      entities.delete(b)
      a.define_singleton_method(:name) { "A2" }
      entities << make_group("C", 3)
      box[0] = true
      res = S.state_snapshot({})
      changes = res["changes"]
      assert_equal true, changes["changed"]
      assert_equal 1, changes["added_count"]
      assert_equal [{ "id" => 3, "name" => "C" }], changes["added"]
      assert_equal 1, changes["removed_count"]
      assert_equal [{ "id" => 2, "name" => "B" }], changes["removed"]
      assert_equal 1, changes["renamed_count"]
      assert_equal [{ "id" => 1, "before" => "A", "after" => "A2" }], changes["renamed"]
      assert_equal({ "before" => false, "after" => true }, changes["modified_changed"])
      assert_nil changes["hidden_layers_changed"]
    end
  end

  def test_different_model_path_does_not_compare
    entities = [make_group("A", 1)]
    layers = [make_layer("Layer0")]
    first = snapshot_model(entities, layers: layers, modified_box: [false], path: "C:/tmp/one.skp")
    second = snapshot_model(entities, layers: layers, modified_box: [false], path: "C:/tmp/two.skp")
    with_model(first) { S.state_snapshot({}) }
    with_model(second) do
      res = S.state_snapshot({})
      assert_equal false, res["compared_to_previous"]
      assert_nil res["changes"]
    end
  end

  def test_compare_false_skips_diff
    entities = [make_group("A", 1)]
    layers = [make_layer("Layer0")]
    model = snapshot_model(entities, layers: layers, modified_box: [false])
    with_model(model) do
      S.state_snapshot({})
      res = S.state_snapshot({ "compare" => false })
      assert_equal false, res["compared_to_previous"]
      assert_nil res["changes"]
    end
  end
end
