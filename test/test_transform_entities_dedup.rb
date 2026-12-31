# test/test_transform_entities_dedup.rb
# transform_entities must not move a nested entity twice when both its
# container group and the nested face are passed in one call.
require "minitest/autorun"

require_relative "support/singleton_stubs"
require_relative "support/frame_fakes"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/geometry"

class TestTransformEntitiesDedup < Minitest::Test
  include SingletonStubs

  GEO = MCPforSketchUp::Handlers::Geometry
  EH  = MCPforSketchUp::Helpers::Entities
  F   = MCPforSketchUp::Helpers::Frames

  Applied = Struct.new(:matrix)

  class FakeModel
    attr_reader :log

    def initialize
      @log = []
    end

    def start_operation(name, *_rest)
      @log << [:start, name]
      true
    end

    def commit_operation
      @log << :commit
      true
    end

    def abort_operation
      @log << :abort
      true
    end

    def active_path
      nil
    end
  end

  # Entities collection that records a separate transform_entities call and
  # moves the given raw entities if such a call is made (the old double-move).
  class EntitiesCollection
    attr_reader :transform_calls

    def initialize
      @transform_calls = []
    end

    def transform_entities(transformation, list)
      @transform_calls << [transformation, list]
      list.each { |entity| entity.apply_matrix(transformation.to_a) if entity.respond_to?(:apply_matrix) }
    end
  end

  class FakeGroup < Sketchup::Group
    attr_reader :entityID, :definition, :transformation, :transforms
    attr_accessor :name, :parent, :bounds

    def initialize(id, definition, parent, bounds)
      @entityID = id
      @definition = definition
      @parent = parent
      @bounds = bounds
      @transformation = FrameFakes::Transform.new(FrameFakes::IDENTITY.dup)
      @transforms = []
    end

    def valid?
      true
    end

    def typename
      "Group"
    end

    def transform!(transformation)
      @transforms << transformation
      m = transformation.respond_to?(:matrix) ? transformation.matrix : transformation.to_a
      dx, dy, dz = m[12], m[13], m[14]
      @bounds = FrameFakes.bounds(
        [@bounds.min.x + dx, @bounds.min.y + dy, @bounds.min.z + dz],
        [@bounds.max.x + dx, @bounds.max.y + dy, @bounds.max.z + dz]
      )
      old = @transformation.to_a.dup
      old[12] += dx
      old[13] += dy
      old[14] += dz
      @transformation = FrameFakes::Transform.new(old)
      self
    end
  end

  class FakeFace < Sketchup::Face
    attr_reader :entityID, :vertices
    attr_accessor :parent

    def initialize(id, parent, points)
      @entityID = id
      @parent = parent
      @vertices = points.map { |p| FrameFakes::Vertex.new(FrameFakes::Point.new(*p)) }
    end

    def valid?
      true
    end

    def typename
      "Face"
    end

    def bounds
      xs, ys, zs = (0..2).map { |a| @vertices.map { |v| v.position.to_a[a] } }
      FrameFakes.bounds([xs.min, ys.min, zs.min], [xs.max, ys.max, zs.max])
    end

    def apply_matrix(m)
      dx, dy, dz = m[12], m[13], m[14]
      @vertices.each do |v|
        p = v.position
        v.position = FrameFakes::Point.new(p.x + dx, p.y + dy, p.z + dz)
      end
    end
  end

  def setup
    @model = FakeModel.new
    model = @model
    stub_singleton(EH, :active_model!) { model }
    stub_singleton(F, :transformation) { |m| Applied.new(m) }

    @definition = FrameFakes::Definition.new("Group#1", group: true)
    @entries = EntitiesCollection.new
    @definition.entities = @entries
    @group = FakeGroup.new(
      100, @definition, @model, FrameFakes.bounds([0, 0, 0], [10, 10, 10])
    )
    @definition.instances << @group
    @face = FakeFace.new(
      101, @definition, [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]]
    )
    by_id = { 100 => @group, 101 => @face }
    stub_singleton(EH, :find_deep!) { |raw| by_id.fetch(Integer(raw)) }
  end

  def test_group_and_face_inside_move_exactly_once
    result = GEO.transform_entities(
      "ids" => ["100", "101"], "move" => [10.0, 0.0, 0.0]
    )

    assert_equal 1, @group.transforms.length, "the group must be transformed once"
    assert_empty @entries.transform_calls,
                 "the face inside the group must not be transformed a second time"
    assert_equal [100], result["entities"].map { |row| row["id"] }
    assert_in_delta 10.0, result["entities"].first["bbox_mm"]["min"][0], 1e-6

    face_box = F.world_bbox_mm(@face)
    assert_in_delta 10.0, face_box["min"][0], 1e-6,
                    "the nested face's world bbox must shift by one 10 mm step"
  end
end
