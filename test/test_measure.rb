# test/test_measure.rb
# Read-only measuring tools: distance (world mm), face area (world mm²) and
# angle (degrees, 0..180). No O.run: read-only handlers add no undo step.
require "minitest/autorun"

require_relative "support/singleton_stubs"

module Sketchup
  class Face; end unless defined?(Face)
  class Edge; end unless defined?(Edge)
  class ComponentDefinition; end unless defined?(ComponentDefinition)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/geometry"

class TestMeasure < Minitest::Test
  include SingletonStubs

  M  = MCPforSketchUp::Handlers::Geometry
  EH = MCPforSketchUp::Helpers::Entities
  SE = MCPforSketchUp::Core::StructuredError

  Pt = Struct.new(:x, :y, :z)
  Vertex = Struct.new(:position)

  class FakeFace < Sketchup::Face
    attr_reader :entityID, :loops

    def initialize(id, loops)
      @entityID = id
      @loops = loops
    end

    def parent
      nil
    end

    def typename
      "Face"
    end
  end

  class FakeEdge < Sketchup::Edge
    attr_reader :entityID, :start, :end

    def initialize(id, a, b)
      @entityID = id
      @start = Vertex.new(Pt.new(*a))
      @end = Vertex.new(Pt.new(*b))
    end

    def parent
      nil
    end

    def typename
      "Edge"
    end
  end

  FakeLoop = Struct.new(:vertices, :outer) do
    def outer?
      outer
    end
  end

  def loop_of(points_inches, outer: true)
    FakeLoop.new(points_inches.map { |p| Vertex.new(Pt.new(*p)) }, outer)
  end

  def setup
    @by_id = {}
    by_id = @by_id
    stub_singleton(EH, :find_deep!) { |id| by_id.fetch(Integer(id)) }
  end

  def register(entity)
    @by_id[entity.entityID] = entity
    entity
  end

  # --- distance ------------------------------------------------------------

  def test_measure_distance_returns_number_in_mm
    res = M.measure_distance({ "p1" => [0, 0, 0], "p2" => [300, 400, 0] })
    assert_kind_of Numeric, res
    assert_in_delta 500.0, res, 1e-9
  end

  def test_measure_distance_requires_both_points
    err = assert_raises(SE) { M.measure_distance({ "p1" => [0, 0, 0] }) }
    assert_equal(-32602, err.code)
  end

  # --- area ----------------------------------------------------------------

  def test_measure_area_square_in_world_mm2
    face = register(FakeFace.new(10, [loop_of([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]])]))
    res = M.measure_area({ "id" => "10" })
    assert_kind_of Numeric, res
    # 10 in × 10 in = 100 in² = 100 × 25.4² mm² = 64516 mm²
    assert_in_delta 64_516.0, res, 1e-6
  end

  def test_measure_area_subtracts_holes
    outer = loop_of([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], outer: true)
    hole = loop_of([[4, 4, 0], [6, 4, 0], [6, 6, 0], [4, 6, 0]], outer: false)
    register(FakeFace.new(11, [outer, hole]))
    res = M.measure_area({ "id" => "11" })
    assert_in_delta (100.0 - 4.0) * 25.4 * 25.4, res, 1e-6
  end

  def test_measure_area_refuses_non_face
    register(FakeEdge.new(12, [0, 0, 0], [1, 0, 0]))
    err = assert_raises(SE) { M.measure_area({ "id" => "12" }) }
    assert_equal(-32602, err.code)
  end

  # --- angle ---------------------------------------------------------------

  def test_measure_angle_apex_right_angle
    res = M.measure_angle({
      "p1" => [100, 0, 0], "apex" => [0, 0, 0], "p2" => [0, 100, 0]
    })
    assert_kind_of Numeric, res
    assert_in_delta 90.0, res, 1e-9
  end

  def test_measure_angle_apex_45_deg
    res = M.measure_angle({
      "p1" => [100, 0, 0], "apex" => [0, 0, 0], "p2" => [100, 100, 0]
    })
    assert_in_delta 45.0, res, 1e-9
  end

  def test_measure_angle_between_edge_directions_right_angle
    register(FakeEdge.new(20, [0, 0, 0], [1, 0, 0]))
    register(FakeEdge.new(21, [0, 0, 0], [0, 1, 0]))
    res = M.measure_angle({ "edge_id1" => "20", "edge_id2" => "21" })
    assert_in_delta 90.0, res, 1e-9
  end

  def test_measure_angle_between_opposite_edges_is_180
    register(FakeEdge.new(22, [0, 0, 0], [1, 0, 0]))
    register(FakeEdge.new(23, [0, 0, 0], [-1, 0, 0]))
    res = M.measure_angle({ "edge_id1" => "22", "edge_id2" => "23" })
    assert_in_delta 180.0, res, 1e-9
  end

  def test_measure_angle_refuses_mixed_modes_and_non_edges
    register(FakeEdge.new(30, [0, 0, 0], [1, 0, 0]))
    register(FakeFace.new(31, []))

    err = assert_raises(SE) do
      M.measure_angle({ "p1" => [1, 0, 0], "apex" => [0, 0, 0], "p2" => [0, 1, 0],
                        "edge_id1" => "30", "edge_id2" => "30" })
    end
    assert_equal(-32602, err.code)

    err2 = assert_raises(SE) { M.measure_angle({ "edge_id1" => "30", "edge_id2" => "31" }) }
    assert_equal(-32602, err2.code)
  end

  def test_angle_between_zero_vector_refused
    err = assert_raises(SE) { M.angle_between_deg([0, 0, 0], [1, 0, 0]) }
    assert_equal(-32602, err.code)
  end
end
