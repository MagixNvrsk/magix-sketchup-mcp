# test/test_copy_entities_step.rb
# copy_entities must require a step (offset or angle_deg) for count > 1 so
# copies do not silently overlap; count == 1 without a step stays allowed.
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

class TestCopyEntitiesStep < Minitest::Test
  include SingletonStubs

  GEO = MCPforSketchUp::Handlers::Geometry
  EH  = MCPforSketchUp::Helpers::Entities
  F   = MCPforSketchUp::Helpers::Frames
  SE  = MCPforSketchUp::Core::StructuredError

  Applied = Struct.new(:matrix)

  class FakeGroup < Sketchup::Group
    attr_reader :entityID, :definition, :transformation, :transforms
    attr_accessor :name, :parent, :bounds

    def initialize(id, definition, parent, bounds, transformation = FrameFakes::Transform.new(FrameFakes::IDENTITY.dup))
      @entityID = id
      @definition = definition
      @parent = parent
      @bounds = bounds
      @transformation = transformation
      @transforms = []
      @name = ""
    end

    def valid?
      true
    end

    def typename
      "Group"
    end

    def make_unique
      self
    end

    def transform!(transformation)
      @transforms << transformation
      self
    end
  end

  class FakeContainer
    attr_reader :items

    def initialize(model)
      @model = model
      @items = []
    end

    def add_instance(definition, transformation)
      copy = FakeGroup.new(
        200 + @items.length + 1, definition, @model,
        FrameFakes.bounds([0, 0, 0], [10, 10, 10]),
        FrameFakes::Transform.new(transformation.to_a)
      )
      @items << copy
      copy
    end
  end

  class FakeModel
    attr_reader :log, :entities

    def initialize
      @log = []
      @entities = FakeContainer.new(self)
    end

    def start_operation(name, _disable_ui = true)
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
  end

  def setup
    @model = FakeModel.new
    model = @model
    stub_singleton(EH, :active_model!) { model }
    stub_singleton(F, :transformation) { |m| Applied.new(m) }

    @definition = FrameFakes::Definition.new("Group#1", group: true)
    @source = FakeGroup.new(
      1, @definition, @model, FrameFakes.bounds([0, 0, 0], [10, 10, 10])
    )
    @source.name = "cube"
    @definition.instances << @source
    @by_id = { 1 => @source }
    by_id = @by_id
    stub_singleton(EH, :find_deep!) { |raw| by_id.fetch(Integer(raw)) }
  end

  def test_multi_copy_without_a_step_is_refused_before_touching_the_model
    err = assert_raises(SE) do
      GEO.copy_entities({ "ids" => ["1"], "count" => 2 })
    end
    assert_equal(-32602, err.code)
    assert_includes err.message,
                    "pass offset (linear array) or angle_deg (circular array); " \
                    "without a step copies overlap in place"
    assert_empty @model.log
  end

  def test_single_copy_without_a_step_is_allowed
    result = GEO.copy_entities({ "ids" => ["1"], "count" => 1 })
    assert_equal 1, result["count"]
    assert_equal 1, result["created"].length
    assert_equal [[:start, "Copy Entities"], :commit], @model.log
  end

  def test_multi_copy_with_offset_is_allowed
    result = GEO.copy_entities({ "ids" => ["1"], "count" => 2, "offset" => [100.0, 0.0, 0.0] })
    assert_equal 2, result["count"]
    xs = @model.entities.items.map { |c| c.transforms.first.matrix[12] }
    assert_in_delta 100.0 / 25.4, xs[0], 1e-9
    assert_in_delta 200.0 / 25.4, xs[1], 1e-9
  end
end
