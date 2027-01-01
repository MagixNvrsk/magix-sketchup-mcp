# test/test_model_list_entities.rb
# list_entities: pagination and lazy heavy fields (bbox_mm / length_mm /
# placement are computed only for the returned page).
require "minitest/autorun"
require "set"

require_relative "support/singleton_stubs"
require_relative "support/frame_fakes"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/model"

module Sketchup
  class Vertex; end unless defined?(Vertex)
end

# Counting leaf/group doubles: every bounds/length call is visible to the test.
class ListEntitiesCountingFace < Sketchup::Face
  attr_accessor :entityID, :parent, :bounds_calls

  def initialize(id, parent:, bounds:)
    @entityID = id
    @parent = parent
    @bounds = bounds
    @bounds_calls = 0
  end

  def bounds
    @bounds_calls += 1
    @bounds
  end

  def valid?
    true
  end
end

class ListEntitiesCountingEdge < Sketchup::Edge
  attr_accessor :entityID, :parent, :bounds_calls, :length_calls

  def initialize(id, parent:, bounds:, length:)
    @entityID = id
    @parent = parent
    @bounds = bounds
    @length = length
    @bounds_calls = 0
    @length_calls = 0
  end

  def bounds
    @bounds_calls += 1
    @bounds
  end

  def length
    @length_calls += 1
    @length
  end

  def valid?
    true
  end
end

class ListEntitiesCountingVertex < Sketchup::Vertex
  attr_reader :entityID, :parent

  def initialize(id, parent:)
    @entityID = id
    @parent = parent
  end
end

class ListEntitiesCountingGroup < FrameFakes::PlacedGroup
  attr_accessor :bounds_calls

  def initialize(id, definition:, parent:, name:)
    setup_placed(id, definition: definition, parent: parent,
                 matrix: FrameFakes::IDENTITY, name: name)
    @bounds = FrameFakes.bounds([0, 0, 0], [1, 1, 1])
    @bounds_calls = 0
  end

  def bounds
    @bounds_calls += 1
    @bounds
  end
end

class TestModelListEntities < Minitest::Test
  include SingletonStubs

  M = MCPforSketchUp::Handlers::Model
  EH = MCPforSketchUp::Helpers::Entities

  Layer = Struct.new(:name)
  LAYER = Layer.new("Layer0")

  class FakeModel
    attr_reader :entities

    def initialize
      @entities = []
      @by_id = {}
    end

    def register(entity)
      @by_id[entity.entityID] = entity
      @entities << entity
      entity
    end

    def find_entity_by_id(id)
      @by_id[id]
    end

    def active_entities
      @entities
    end

    def active_path
      nil
    end
  end

  def setup
    @model = FakeModel.new
    model = @model
    stub_singleton(EH, :active_model!) { model }
  end

  def unit_bounds
    FrameFakes.bounds([0, 0, 0], [1, 1, 1])
  end

  def face(id)
    @model.register(ListEntitiesCountingFace.new(id, parent: @model, bounds: unit_bounds))
  end

  def edge(id, length: 2.0)
    @model.register(ListEntitiesCountingEdge.new(
      id, parent: @model, bounds: unit_bounds, length: length))
  end

  def vertex(id)
    @model.register(ListEntitiesCountingVertex.new(id, parent: @model))
  end

  def group(id, name)
    definition = FrameFakes::Definition.new("Group##{id}", group: true)
    g = ListEntitiesCountingGroup.new(id, definition: definition, parent: @model, name: name)
    g.layer = LAYER
    definition.instances << g
    @model.register(g)
  end

  def test_paginates_and_keeps_order_metadata_and_detailed_rows
    group(1, "G1")
    face(2)
    edge(3, length: 2.5)
    vertex(4)
    group(5, "G2")
    face(6)
    edge(7, length: 1.0)

    page1 = M.list_entities({ "limit" => 3, "offset" => 0 })
    assert_equal [1, 2, 3], page1["entities"].map { |r| r["id"] }
    assert_equal 7, page1["total"]
    assert_equal 0, page1["offset"]
    assert_equal true, page1["truncated"]
    assert_equal %w[bbox_mm depth id layer name shared type],
                 page1["entities"][0].keys.sort
    assert_equal({ "id" => 2, "type" => "face",
                   "bbox_mm" => { "min" => [0.0, 0.0, 0.0], "max" => [25.4, 25.4, 25.4] } },
                 page1["entities"][1])
    assert_equal "edge", page1["entities"][2]["type"]
    assert_in_delta 63.5, page1["entities"][2]["length_mm"], 1e-9

    last = M.list_entities({ "limit" => 3, "offset" => 6 })
    assert_equal [7], last["entities"].map { |r| r["id"] }
    assert_equal 7, last["total"]
    assert_equal false, last["truncated"]

    beyond = M.list_entities({ "limit" => 3, "offset" => 100 })
    assert_equal [], beyond["entities"]
    assert_equal 7, beyond["total"]
    assert_equal false, beyond["truncated"]
  end

  def test_heavy_fields_are_computed_only_for_the_page
    faces = Array.new(20) { |i| face(100 + i) }
    edges = Array.new(20) { |i| edge(200 + i) }
    groups = Array.new(5) { |i| group(300 + i, "G#{i}") }

    page = M.list_entities({ "limit" => 5, "offset" => 18 })
    assert_equal [118, 119, 200, 201, 202], page["entities"].map { |r| r["id"] }
    assert_equal 45, page["total"]
    assert_equal true, page["truncated"]

    faces.each_with_index do |f, i|
      assert_equal(i >= 18 ? 1 : 0, f.bounds_calls,
                   "face #{f.entityID}: bbox must be computed only for page rows")
    end
    edges.each_with_index do |e, i|
      assert_equal(i < 3 ? 1 : 0, e.bounds_calls)
      assert_equal(i < 3 ? 1 : 0, e.length_calls)
    end
    groups.each do |g|
      assert_equal 0, g.bounds_calls,
                   "group #{g.entityID}: placement/bbox must not be computed outside the page"
    end

    # A page made only of edges computes bbox + length once per edge in it.
    edges.each do |e|
      e.bounds_calls = 0
      e.length_calls = 0
    end
    edge_page = M.list_entities({ "limit" => 4, "offset" => 4, "types" => ["edge"] })
    assert_equal 20, edge_page["total"]
    assert_equal [204, 205, 206, 207], edge_page["entities"].map { |r| r["id"] }
    assert_equal [0, 0, 0, 0, 1, 1, 1, 1], edges.first(8).map(&:bounds_calls)
    assert_equal [0, 0, 0, 0, 1, 1, 1, 1], edges.first(8).map(&:length_calls)
    assert_equal Array.new(12, 0), edges.drop(8).map(&:bounds_calls)
  end

  def test_group_page_computes_placement_bbox_only_there
    groups = Array.new(4) { |i| group(10 + i, "G#{i}") }
    page = M.list_entities({ "limit" => 2, "offset" => 1 })
    assert_equal [11, 12], page["entities"].map { |r| r["id"] }
    assert_equal [0, 1, 1, 0], groups.map(&:bounds_calls)
    assert_equal true, page["entities"].first.key?("bbox_mm")
    assert_equal "G1", page["entities"].first["name"]
  end

  def test_concise_strips_fields_after_page_slice_and_types_filter
    group(1, "G")
    face(2)
    edge(3)
    vertex(4)
    page = M.list_entities({ "limit" => 4, "response_format" => "concise" })
    rows = page["entities"]
    assert_equal %w[bbox_mm id name type], rows[0].keys.sort
    assert_equal %w[bbox_mm id type], rows[1].keys.sort
    assert_equal %w[bbox_mm id type], rows[2].keys.sort
    assert_equal %w[id type], rows[3].keys.sort
    assert_equal 4, page["total"]

    edges = M.list_entities({ "types" => ["edge"] })
    assert_equal [3], edges["entities"].map { |r| r["id"] }
    assert_equal 1, edges["total"]
    assert_equal true, edges["entities"].first.key?("length_mm")

    err = assert_raises(MCPforSketchUp::Core::StructuredError) do
      M.list_entities({ "types" => ["unknown"] })
    end
    assert_equal(-32602, err.code)
  end
end
