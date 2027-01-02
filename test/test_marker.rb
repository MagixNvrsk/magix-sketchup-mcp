# test/test_marker.rb
require "minitest/autorun"

module Sketchup
  class Edge; end unless defined?(Edge)
end

module Geom
  class Point3d
    attr_reader :x, :y, :z
    def initialize(x = 0, y = 0, z = 0)
      @x, @y, @z = x, y, z
    end
  end unless const_defined?(:Point3d)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/marker"

class TestMarker < Minitest::Test
  M = MCPforSketchUp::Helpers::Marker
  E = MCPforSketchUp::Core::StructuredError

  class FakePoint
    attr_reader :x, :y, :z
    def initialize(x, y, z); @x, @y, @z = x, y, z; end
  end

  class FakeBounds
    attr_reader :min, :max
    def initialize(lo, hi)
      @min = FakePoint.new(*lo)
      @max = FakePoint.new(*hi)
    end
  end

  class FakeLayer
    attr_reader :name
    def initialize(name); @name = name; end
    def color=(_); end
  end

  class FakeLayers
    attr_reader :added
    def initialize; @store = {}; @added = []; end
    def [](name); @store[name]; end
    def add(name)
      layer = FakeLayer.new(name)
      @store[name] = layer
      @added << layer
      layer
    end
  end

  class FakeModel
    attr_reader :layers
    def initialize; @layers = FakeLayers.new; end
  end

  class FakeEdge < Sketchup::Edge
    attr_reader :entityID, :attrs
    attr_accessor :layer
    def initialize(id)
      @entityID = id
      @attrs = {}
      @hidden = false
    end
    def set_attribute(dict, key, value); (@attrs[dict] ||= {})[key] = value; end
    def get_attribute(dict, key); (@attrs[dict] ||= {})[key]; end
    def hidden?; @hidden; end
    def hidden=(v); @hidden = v; end
  end

  class FakeEntities
    attr_reader :edges, :added_lines
    def initialize
      @edges = []
      @added_lines = []
    end
    def add_line(p1, p2)
      @added_lines << [p1, p2]
      edge = FakeEdge.new(900 + @added_lines.length)
      @edges << edge
      edge
    end
    def grep(cls)
      @edges.select { |e| e.is_a?(cls) }
    end
  end

  class FakeGroup
    attr_reader :entities, :definition
    def initialize(empty: false)
      @entities = FakeEntities.new
      bounds = if empty
                 FakeBounds.new([1.0, 1.0, 1.0], [0.0, 0.0, 0.0])
               else
                 FakeBounds.new([0.0, 0.0, 0.0], [40.0, 20.0, 10.0]) # inches
               end
      definition = Struct.new(:bounds).new(bounds)
      @definition = definition
    end
  end

  def test_enabled_default_and_validation
    assert_equal true, M.enabled?({})
    assert_equal true, M.enabled?({ "marker" => true })
    assert_equal false, M.enabled?({ "marker" => false })
    err = assert_raises(E) { M.enabled?({ "marker" => "yes" }) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "marker must be a boolean"
  end

  def test_marker_edge_marks_edge_and_uses_marker_layer
    group = FakeGroup.new
    model = FakeModel.new
    id = M.add(group, model)
    refute_nil id
    assert_equal 1, group.entities.added_lines.length
    edge = group.entities.edges.first
    assert_equal true, edge.attrs[M::DICT]["marker"]
    assert_equal M::LAYER_NAME, edge.layer.name
    assert_equal 0, M.edge_count(group.entities)
    assert M.marker_edge?(edge)
  end

  def test_disabled_marker_adds_no_geometry
    group = FakeGroup.new
    assert_nil M.add(group, FakeModel.new, enabled: false)
    assert_empty group.entities.added_lines
    assert_equal 0, M.edge_count(group.entities)
  end

  def test_empty_group_gets_origin_marker
    group = FakeGroup.new(empty: true)
    id = M.add(group, FakeModel.new)
    refute_nil id
    start, finish = group.entities.added_lines.first
    assert_in_delta 0.0, start.x, 1e-9
    assert_in_delta MCPforSketchUp::Helpers::Units.mm_to_inch(1.0), finish.x, 1e-9
  end

  def test_non_marker_edge_is_counted
    group = FakeGroup.new
    plain = FakeEdge.new(5)
    group.entities.edges << plain
    assert_equal 1, M.edge_count(group.entities)
    refute M.marker_edge?(plain)
  end
end
