# test/test_summarize_scene.rb
#
# Unit tests for MCPforSketchUp::Handlers::Model.summarize_scene (R4: compact
# selectable-field scene summary). Stubs the SketchUp surface the handler
# touches; the stubs reopen the same classes as test_collect_components /
# test_model_pagination so the files coexist under run_all.
require "minitest/autorun"

require_relative "support/singleton_stubs"

module Sketchup
  class Group
    attr_accessor :entities, :name, :entityID, :transformation, :bounds, :layer, :parent,
                  :hidden_flag, :material
    attr_writer :definition
    def initialize
      @transformation = Geom::Transformation.new
      @entities = []
    end
    def definition; @definition ||= Sketchup::ComponentDefinition.new; end
    def valid?; true; end
    def hidden?; !!@hidden_flag; end
  end

  class ComponentDefinition
    attr_accessor :entities, :entityID, :name, :bounds, :instances
    def initialize
      @entities = []
      @instances = []
    end
  end

  class ComponentInstance
    attr_accessor :definition, :name, :entityID, :transformation, :bounds, :layer, :parent,
                  :hidden_flag, :material
    def initialize
      @transformation = Geom::Transformation.new
    end
    def valid?; true; end
    def hidden?; !!@hidden_flag; end
  end

  class Face
    attr_accessor :material, :back_material unless method_defined?(:material)
  end

  class Edge
    attr_accessor :material unless method_defined?(:material)
  end
end

module Geom
  class Point3d
    attr_reader :x, :y, :z
    def initialize(x = 0, y = 0, z = 0); @x, @y, @z = x, y, z; end
  end unless const_defined?(:Point3d, false)

  class BoundingBox
    attr_reader :min, :max
    def initialize(min, max); @min, @max = min, max; end
  end unless const_defined?(:BoundingBox, false)

  class Transformation
    def initialize; end
    def *(other); other; end
    def to_a; [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]; end
  end unless const_defined?(:Transformation, false)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/model"

class TestSummarizeScene < Minitest::Test
  include SingletonStubs

  M = MCPforSketchUp::Handlers::Model
  E = MCPforSketchUp::Helpers::Entities
  SE = MCPforSketchUp::Core::StructuredError

  def setup
    @layer = make_layer("Layer0")
    @entities = []
    @index = {}
    model = Object.new
    entities = @entities
    index = @index
    model.define_singleton_method(:entities) { entities }
    model.define_singleton_method(:title) { "TestModel" }
    model.define_singleton_method(:find_entity_by_id) { |id| index[id] }
    model.define_singleton_method(:definitions) { [] }
    @model = model
  end

  def make_layer(name, visible = true)
    layer = Object.new
    layer.define_singleton_method(:name) { name }
    layer.define_singleton_method(:visible?) { visible }
    layer
  end

  def make_box(x0, y0, z0, x1, y1, z1)
    Geom::BoundingBox.new(Geom::Point3d.new(x0, y0, z0), Geom::Point3d.new(x1, y1, z1))
  end

  def make_group(name:, id:, layer: nil, bounds: nil)
    g = Sketchup::Group.new
    g.name = name
    g.entityID = id
    g.layer = layer || @layer
    g.bounds = bounds || make_box(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    g.definition.entities = g.entities
    @index[id] = g
    g
  end

  def make_instance(name:, id:, definition_name:)
    definition = Sketchup::ComponentDefinition.new
    definition.name = definition_name
    definition.entities = []
    inst = Sketchup::ComponentInstance.new
    inst.name = name
    inst.entityID = id
    inst.definition = definition
    inst.layer = @layer
    inst.bounds = make_box(0.0, 0.0, 0.0, 2.0, 2.0, 2.0)
    definition.instances = [inst]
    @index[id] = inst
    inst
  end

  def with_model
    model = @model
    stub_singleton(E, :active_model!) { model }
    yield
  end

  def test_default_fields_are_minimal_and_rows_carry_id
    @entities.concat([make_group(name: "Table", id: 1),
                      make_group(name: "Chair A", id: 2),
                      make_group(name: "Chair B", id: 3)])
    with_model do
      res = M.summarize_scene({})
      assert_equal %w[id name type tag hidden bbox], res["fields"]
      assert_equal({ "id" => nil, "name" => "TestModel", "type" => "model" }, res["root"])
      assert_equal 3, res["total"]
      assert_equal 3, res["returned"]
      assert_equal 0, res["offset"]
      assert_equal false, res["truncated"]
      row = res["rows"][0]
      assert_equal 1, row["id"]
      assert_equal "Table", row["name"]
      assert_equal "group", row["type"]
      assert_equal "Layer0", row["tag"]
      assert_equal false, row["hidden"]
      assert_in_delta 25.4, row["bbox"]["max"][0], 1e-9
    end
  end

  def test_limit_offset_and_truncated_flag
    @entities.concat((1..5).map { |i| make_group(name: "G#{i}", id: i) })
    with_model do
      page = M.summarize_scene({ "limit" => 2 })
      assert_equal %w[G1 G2], page["rows"].map { |r| r["name"] }
      assert_equal 5, page["total"]
      assert_equal 2, page["returned"]
      assert_equal true, page["truncated"]

      tail = M.summarize_scene({ "limit" => 2, "offset" => 3 })
      assert_equal %w[G4 G5], tail["rows"].map { |r| r["name"] }
      assert_equal false, tail["truncated"]

      beyond = M.summarize_scene({ "limit" => 2, "offset" => 50 })
      assert_equal [], beyond["rows"]
      assert_equal false, beyond["truncated"]
    end
  end

  def test_query_matches_name_and_definition_case_insensitively
    @entities << make_group(name: "Roof Frame", id: 1)
    @entities << make_instance(name: "Seat 1", id: 2, definition_name: "Dining Chair")
    with_model do
      res = M.summarize_scene({ "query" => "roof" })
      assert_equal [1], res["rows"].map { |r| r["id"] }

      res = M.summarize_scene({ "query" => "DINING" })
      assert_equal [2], res["rows"].map { |r| r["id"] }

      res = M.summarize_scene({ "query" => "chair" })
      assert_equal [2], res["rows"].map { |r| r["id"] }

      res = M.summarize_scene({ "query" => "zzz" })
      assert_equal 0, res["total"]
      assert_equal [], res["rows"]
    end
  end

  def test_root_frames_the_direct_children_of_a_container
    root = make_group(name: "Pavilion", id: 50)
    child_a = make_group(name: "Wall A", id: 51)
    child_b = make_group(name: "Wall B", id: 52)
    root.entities.concat([child_a, child_b])
    @entities << root
    with_model do
      res = M.summarize_scene({ "root" => 50 })
      assert_equal({ "id" => 50, "name" => "Pavilion", "type" => "group" }, res["root"])
      assert_equal %w[Wall\ A Wall\ B], res["rows"].map { |r| r["name"] }
      assert_equal [51, 52], res["rows"].map { |r| r["id"] }
      assert_equal 2, res["total"]
    end
  end

  def test_unknown_and_empty_fields_are_refused
    err = assert_raises(SE) { M.summarize_scene({ "fields" => ["bogus"] }) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "bogus"
    err = assert_raises(SE) { M.summarize_scene({ "fields" => [] }) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "non-empty array"
  end

  def test_rich_fields_children_materials_topology_location_size
    oak = Object.new
    oak.define_singleton_method(:name) { "Oak" }
    face = Sketchup::Face.new
    face.material = oak
    edge = Sketchup::Edge.new
    child = make_group(name: "Door", id: 61)
    inner_face = Sketchup::Face.new
    child.entities << inner_face
    cabinet = make_group(name: "Cabinet", id: 60)
    cabinet.entities.concat([face, edge, child])
    @entities << cabinet

    with_model do
      res = M.summarize_scene({
        "fields" => %w[name children children_count materials topology location size
                       shared depth definition]
      })
      assert_equal ["id"] + %w[name children children_count materials topology location size
                                shared depth definition], res["fields"]
      row = res["rows"][0]
      assert_equal 3, row["children_count"]
      assert_equal [{ "id" => 61, "name" => "Door", "type" => "group" }], row["children"]
      assert_equal ["Oak"], row["materials"]
      assert_equal({ "faces" => 2, "edges" => 1 }, row["topology"])
      assert_equal [0.0, 0.0, 0.0], row["location"]
      assert_in_delta 25.4, row["size"][0], 1e-9
      assert_equal false, row["shared"]
      assert_equal 0, row["depth"]
      assert_nil row["definition"]
    end
  end

  def test_component_definition_field_and_shared_flag
    inst = make_instance(name: "Seat 1", id: 7, definition_name: "Dining Chair")
    inst.definition.instances = [inst, inst] # placed more than once -> shared
    @entities << inst
    with_model do
      res = M.summarize_scene({ "fields" => %w[definition shared] })
      row = res["rows"][0]
      assert_equal "component", res["rows"][0]["type"] if res["rows"][0].key?("type")
      assert_equal "Dining Chair", row["definition"]
      assert_equal true, row["shared"]
    end
  end

  def test_hidden_is_true_for_hidden_entity_or_hidden_tag
    hidden_tag = make_layer("Hidden", false)
    visible = make_group(name: "Shown", id: 1)
    own_hidden = make_group(name: "OwnHidden", id: 2)
    own_hidden.hidden_flag = true
    tag_hidden = make_group(name: "TagHidden", id: 3, layer: hidden_tag)
    @entities.concat([visible, own_hidden, tag_hidden])
    with_model do
      res = M.summarize_scene({ "fields" => %w[hidden] })
      assert_equal [false, true, true], res["rows"].map { |r| r["hidden"] }
    end
  end
end
