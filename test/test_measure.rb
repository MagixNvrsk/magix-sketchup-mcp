# test/test_measure.rb
# Read-only measuring tools: distance (world mm), face area (world mm²) and
# angle (degrees). No O.run: read-only handlers add no undo step.
require "minitest/autorun"

require_relative "support/singleton_stubs"

module Sketchup
  class Face; end unless defined?(Face)
  class Edge; end unless defined?(Edge)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/measure"

class TestMeasure < Minitest::Test
  include SingletonStubs

  M  = MCPforSketchUp::Handlers::Measure
  EH = MCPforSketchUp::Helpers::Entities
  F  = MCPforSketchUp::Helpers::Frames
  SE = MCPforSketchUp::Core::StructuredError

  Pt = Struct.new(:x, :y, :z)
  Vertex = Struct.new(:position)

  class FakeFace < Sketchup::Face
    attr_reader :entityID, :loops

    def initialize(id, loops, normal = nil)
      @entityID = id
      @loops = loops
      @normal = normal
    end

    def normal
      @normal || Struct.new(:x, :y, :z).new(0.0, 0.0, 1.0)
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

  IDENTITY_PLACEMENT = MCPforSketchUp::Helpers::Frames::Placement.new(
    MCPforSketchUp::Helpers::Frames::IDENTITY, 0, nil
  )

  def setup
    @model = Object.new
    stub_singleton(EH, :active_model!) { @model }
  end

  # --- distance ------------------------------------------------------------

  def test_measure_distance_in_mm
    res = M.measure_distance({ "point_a" => [0, 0, 0], "point_b" => [300, 400, 0] })
    assert_in_delta 500.0, res["distance_mm"], 1e-9
    assert_equal [300.0, 400.0, 0.0], res["delta_mm"]
  end

  def test_measure_distance_requires_both_points
    err = assert_raises(SE) { M.measure_distance({ "point_a" => [0, 0, 0] }) }
    assert_equal(-32602, err.code)
  end

  # --- area ----------------------------------------------------------------

  def test_face_area_square_in_world_mm2
    face = FakeFace.new(10, [loop_of([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]])])
    stub_singleton(EH, :find_deep!) { |_id| face }
    stub_singleton(F, :placement) { |_e| IDENTITY_PLACEMENT }
    res = M.face_area({ "id" => "10" })
    assert_equal 10, res["id"]
    assert_equal "face", res["type"]
    # 10 in × 10 in = 100 in² = 100 × 25.4² mm² = 64516 mm²
    assert_in_delta 64_516.0, res["area_mm2"], 1e-6
    assert_in_delta 0.064516, res["area_m2"], 1e-9
  end

  def test_face_area_subtracts_holes
    outer = loop_of([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], outer: true)
    hole = loop_of([[4, 4, 0], [6, 4, 0], [6, 6, 0], [4, 6, 0]], outer: false)
    face = FakeFace.new(11, [outer, hole])
    stub_singleton(EH, :find_deep!) { |_id| face }
    stub_singleton(F, :placement) { |_e| IDENTITY_PLACEMENT }
    res = M.face_area({ "id" => "11" })
    assert_in_delta (100.0 - 4.0) * 25.4 * 25.4, res["area_mm2"], 1e-6
  end

  def test_face_area_refuses_non_face
    edge = FakeEdge.new(12, [0, 0, 0], [1, 0, 0])
    stub_singleton(EH, :find_deep!) { |_id| edge }
    err = assert_raises(SE) { M.face_area({ "id" => "12" }) }
    assert_equal(-32602, err.code)
  end

  # --- angle ---------------------------------------------------------------

  def test_measure_angle_three_points_right_angle
    res = M.measure_angle({
      "vertex" => [0, 0, 0], "point_a" => [100, 0, 0], "point_b" => [0, 100, 0]
    })
    assert_in_delta 90.0, res["angle_deg"], 1e-9
    assert_equal "points", res["mode"]
  end

  def test_measure_angle_three_points_45_deg
    res = M.measure_angle({
      "vertex" => [0, 0, 0], "point_a" => [100, 0, 0], "point_b" => [100, 100, 0]
    })
    assert_in_delta 45.0, res["angle_deg"], 1e-9
  end

  def test_measure_angle_edges_lines_are_acute
    e1 = FakeEdge.new(20, [0, 0, 0], [1, 0, 0])
    e2 = FakeEdge.new(21, [0, 0, 0], [-1, 0, 0])
    stub_singleton(EH, :find_deep!) { |id| id == 20 ? e1 : e2 }
    stub_singleton(F, :placement) { |_e| IDENTITY_PLACEMENT }
    res = M.measure_angle({ "id_a" => "20", "id_b" => "21" })
    assert_in_delta 0.0, res["angle_deg"], 1e-9
    assert_equal "edges", res["mode"]
  end

  def test_measure_angle_faces_between_normals
    n1 = Struct.new(:x, :y, :z).new(1.0, 0.0, 0.0)
    n2 = Struct.new(:x, :y, :z).new(0.0, 1.0, 0.0)
    f1 = FakeFace.new(30, [], n1)
    f2 = FakeFace.new(31, [], n2)
    stub_singleton(EH, :find_deep!) { |id| id == 30 ? f1 : f2 }
    stub_singleton(F, :placement) { |_e| IDENTITY_PLACEMENT }
    res = M.measure_angle({ "id_a" => "30", "id_b" => "31" })
    assert_in_delta 90.0, res["angle_deg"], 1e-9
    assert_equal "faces", res["mode"]
  end

  def test_measure_angle_refuses_mixed_kinds_and_modes
    e = FakeEdge.new(40, [0, 0, 0], [1, 0, 0])
    f = FakeFace.new(41, [], Struct.new(:x, :y, :z).new(0.0, 0.0, 1.0))
    stub_singleton(EH, :find_deep!) { |id| id == 40 ? e : f }
    stub_singleton(F, :placement) { |_x| IDENTITY_PLACEMENT }
    err = assert_raises(SE) { M.measure_angle({ "id_a" => "40", "id_b" => "41" }) }
    assert_equal(-32602, err.code)

    err2 = assert_raises(SE) do
      M.measure_angle({ "vertex" => [0, 0, 0], "point_a" => [1, 0, 0],
                        "point_b" => [0, 1, 0], "id_a" => "40", "id_b" => "40" })
    end
    assert_equal(-32602, err2.code)
  end

  def test_angle_between_zero_vector_refused
    err = assert_raises(SE) { M.angle_between([0, 0, 0], [1, 0, 0]) }
    assert_equal(-32602, err.code)
  end
end
