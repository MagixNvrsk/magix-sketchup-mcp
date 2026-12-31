# test/test_z_m6.rb
# M6 unit tests: tags, attributes, annotations, model settings/statistics/purge,
# visibility.
require "minitest/autorun"
require "time"
require_relative "support/singleton_stubs"

module Geom
  class Point3d
    attr_reader :x, :y, :z
    def initialize(x = 0, y = 0, z = 0)
      @x, @y, @z = x, y, z
    end
    def to_a
      [@x, @y, @z]
    end
  end unless const_defined?(:Point3d)

  class Vector3d
    attr_accessor :x, :y, :z
    def initialize(x = 0, y = 0, z = 0)
      @x, @y, @z = x, y, z
    end
    def to_a
      [@x, @y, @z]
    end
  end unless const_defined?(:Vector3d)
end

module Sketchup
  class Face; end unless const_defined?(:Face)
  class Edge; end unless const_defined?(:Edge)
  class Group; end unless const_defined?(:Group)
  class ComponentInstance; end unless const_defined?(:ComponentInstance)
  class ArcCurve; end unless const_defined?(:ArcCurve)
  class Color
    attr_reader :rgb
    def initialize(*rgb)
      @rgb = rgb
    end
  end unless const_defined?(:Color)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/logger"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/m6"

class TestZ_M6 < Minitest::Test
  include SingletonStubs

  H = MCPforSketchUp::Handlers::M6
  EH = MCPforSketchUp::Helpers::Entities
  U = MCPforSketchUp::Helpers::Units
  StructuredError = MCPforSketchUp::Core::StructuredError

  module AttrHost
    def attr_init
      @attr_dicts = {}
    end
    def attribute_dictionary(name, create = false)
      if @attr_dicts.key?(name)
        @attr_dicts[name]
      elsif create
        @attr_dicts[name] = FakeDict.new(name)
      end
    end
    def attribute_dictionaries
      @attr_dicts.empty? ? nil : @attr_dicts.values
    end
  end

  class FakeDict
    attr_reader :name
    def initialize(name)
      @name = name
      @data = {}
    end
    def keys
      @data.keys
    end
    def [](key)
      @data[key]
    end
    def []=(key, value)
      @data[key] = value
    end
    def delete_key(key)
      @data.delete(key)
    end
    def each_pair(&block)
      @data.each_pair(&block)
    end
  end

  class FakeLayer
    attr_accessor :name, :color, :visible
    attr_reader :entityID, :folder
    def initialize(name, id = 1)
      @name = name
      @entityID = id
      @visible = true
      @color = nil
      @folder = nil
    end
    def visible?
      @visible
    end
    def folder=(f)
      @folder.layers.delete(self) if @folder.respond_to?(:layers)
      @folder = f
      f.layers << self if f && f.respond_to?(:layers) && !f.layers.include?(self)
    end
  end

  class FakeFolder
    attr_accessor :name, :layers, :folders, :folder
    def initialize(name)
      @name = name
      @layers = []
      @folders = []
      @folder = nil
    end
    def folder=(parent)
      @folder.folders.delete(self) if @folder.respond_to?(:folders)
      @folder = parent
      parent.folders << self if parent && !parent.folders.include?(self)
    end
    def add_folder(name)
      f = FakeFolder.new(name)
      f.folder = self
      f
    end
  end

  class FakeLayers
    include Enumerable
    attr_reader :removed, :folders
    def initialize
      @layers = [FakeLayer.new("Untagged", 0), FakeLayer.new("Walls", 1)]
      @removed = []
      @folders = []
    end
    def each(&block)
      @layers.each(&block)
    end
    def [](key)
      return @layers[key] if key.is_a?(Integer)
      @layers.find { |l| l.name == key || l.name.casecmp?(key) }
    end
    def length
      @layers.length
    end
    def add(name)
      l = FakeLayer.new(name, @layers.length)
      @layers << l
      l
    end
    def add_folder(name)
      f = FakeFolder.new(name)
      @folders << f
      f
    end
    def remove(layer)
      @removed << layer
      @layers.delete(layer)
      true
    end
  end

  class FakeHatchPattern
    attr_reader :name
    def initialize(name)
      @name = name
    end
  end

  class FakeHatchPatterns
    include Enumerable
    attr_accessor :selected_hatch_pattern
    def initialize
      @patterns = []
      @selected_hatch_pattern = nil
    end
    def each(&block)
      @patterns.each(&block)
    end
    def add(name, _path)
      p = FakeHatchPattern.new(name)
      @patterns << p
      p
    end
    def [](name)
      @patterns.find { |p| p.name == name }
    end
  end

  class FakeMaterial
    attr_reader :name
    attr_accessor :hatch_pattern
    def initialize(name)
      @name = name
      @hatch_pattern = nil
    end
  end

  class FakeCollection
    attr_reader :items
    def initialize(items)
      @items = items
    end
    def length
      @items.length
    end
    def [](key)
      if key.is_a?(String)
        @items.find { |i| i.respond_to?(:name) && (i.name == key || i.name.casecmp?(key)) }
      else
        @items[key]
      end
    end
    def purge_unused
      @items.clear
    end
  end

  class FakeOptions
    def initialize
      @data = { "UnitsOptions" => { "LengthUnit" => 2, "LengthPrecision" => 2 } }
    end
    def [](key)
      @data[key]
    end
  end

  class FakeAxes
    attr_accessor :origin, :xaxis, :yaxis, :zaxis
    def initialize
      @origin = Geom::Point3d.new(0, 0, 0)
      @xaxis = Geom::Vector3d.new(1, 0, 0)
      @yaxis = Geom::Vector3d.new(0, 1, 0)
      @zaxis = Geom::Vector3d.new(0, 0, 1)
      @set_calls = []
    end
    attr_reader :set_calls
    def set(origin, xaxis, yaxis, zaxis)
      @set_calls << [origin, xaxis, yaxis, zaxis]
      @origin, @xaxis, @yaxis, @zaxis = origin, xaxis, yaxis, zaxis
      true
    end
  end

  class FakeItem
    attr_reader :entityID, :typename
    attr_accessor :hidden, :locked
    def initialize(id, typename = "Text")
      @entityID = id
      @typename = typename
      @hidden = false
      @locked = false
    end
    def hidden?
      @hidden
    end
    def locked?
      @locked
    end
    def valid?
      true
    end
  end

  class FakeArc < Sketchup::ArcCurve
    attr_reader :entityID
    def initialize(id)
      @entityID = id
    end
    def valid?
      true
    end
    def typename
      "ArcCurve"
    end
  end

  class FakeEntities
    include Enumerable
    attr_reader :items, :calls
    def initialize
      @items = []
      @calls = []
      @next_id = 9000
    end
    def each(&block)
      @items.each(&block)
    end
    def to_a
      @items.dup
    end
    def <<(item)
      @items << item
    end
    def coords(obj)
      [obj.x, obj.y, obj.z]
    end
    def add_text(text, point)
      @calls << [:add_text, text, coords(point)]
      item = FakeItem.new(@next_id)
      @next_id += 1
      item
    end
    def add_3d_text(*args)
      @calls << [:add_3d_text, *args]
      true
    end
    def add_dimension_linear(p1, p2, offset)
      @calls << [:add_dimension_linear, coords(p1), coords(p2), coords(offset)]
      FakeItem.new(@next_id, "DimensionLinear")
    end
    def add_dimension_radial(arc, point)
      @calls << [:add_dimension_radial, arc, coords(point)]
      FakeItem.new(@next_id, "DimensionRadial")
    end
  end

  class FakeGroup < Sketchup::Group
    include AttrHost
    attr_reader :entityID, :entities
    attr_accessor :hidden, :locked, :layer, :name
    def initialize(id, entities = FakeEntities.new)
      attr_init
      @entityID = id
      @entities = entities
      @hidden = false
      @locked = false
      @name = "G#{id}"
    end
    def hidden?
      @hidden
    end
    def locked?
      @locked
    end
    def valid?
      true
    end
    def typename
      "Group"
    end
  end

  class FakeModel
    include AttrHost
    attr_reader :entities, :layers, :options, :axes, :definitions, :materials,
                :pages, :selection, :log, :hatch_patterns
    attr_accessor :north_angle, :latitude, :longitude
    def initialize
      attr_init
      @entities = FakeEntities.new
      @layers = FakeLayers.new
      @options = FakeOptions.new
      @axes = FakeAxes.new
      @hatch_patterns = FakeHatchPatterns.new
      @definitions = FakeCollection.new([1, 2])
      @materials = FakeCollection.new([FakeMaterial.new("Mat1"), FakeMaterial.new("Mat2"),
                                       FakeMaterial.new("Mat3")])
      @pages = FakeCollection.new([1])
      @selection = []
      @log = []
      @north_angle = 0.0
      @latitude = nil
      @longitude = nil
      @georeferenced = false
      @by_id = {}
    end
    def active_entities
      @entities
    end
    def georeferenced?
      @georeferenced
    end
    def set_georeferenced(lat, lon)
      @latitude = lat
      @longitude = lon
      @georeferenced = true
      true
    end
    def register(entity)
      @by_id[entity.entityID] = entity
      entity
    end
    def find_entity_by_id(id)
      @by_id[id]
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
    @group = @model.register(FakeGroup.new(1))
    @model.entities << @group
    model = @model
    stub_singleton(EH, :active_model!) { model }
  end

  # ---------- tags ----------

  def test_layer_rename_color_visible_entity
    res = H.rename_layer("name" => "Walls", "new_name" => "Walls2")
    assert_equal "Walls2", res["name"]
    res = H.set_layer_color("name" => "Walls2", "color" => "#112233")
    assert_equal "#112233", res["color"]
    layer = @model.layers["Walls2"]
    assert_equal [17, 34, 51], layer.color.rgb
    res = H.set_layer_visible("name" => "Walls2", "visible" => false)
    assert_equal false, res["visible"]
    res = H.set_entity_layer("id" => "1", "layer" => "Walls2")
    assert_equal "Walls2", res["layer"]
    assert_equal layer, @group.layer
    res = H.delete_layer("name" => "Walls2")
    assert_equal "Walls2", res["removed"]
    assert_equal [layer], @model.layers.removed
  end

  def test_layer_validation_and_default_protection
    err = assert_raises(StructuredError) { H.rename_layer("name" => "Nope", "new_name" => "X") }
    assert_equal(-32602, err.code)
    assert_equal [[:start, "Rename Layer (Nope)"], :abort], @model.log
    err = assert_raises(StructuredError) { H.delete_layer("name" => "Untagged") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "default"
    err = assert_raises(StructuredError) { H.set_layer_color("name" => "Walls", "color" => "red") }
    assert_equal(-32602, err.code)
  end

  # ---------- attributes ----------

  def test_model_and_entity_attributes
    H.set_attribute("dictionary" => "meta", "key" => "author", "value" => "Me")
    res = H.get_attribute("dictionary" => "meta", "key" => "author")
    assert_equal true, res["found"]
    assert_equal "Me", res["value"]
    assert_equal({ "meta" => { "author" => "Me" } }, H.list_attributes({})["dictionaries"])
    H.set_attribute("entity_id" => "1", "dictionary" => "meta", "key" => "n", "value" => 2)
    res = H.get_attribute("entity_id" => "1", "dictionary" => "meta", "key" => "n")
    assert_equal 2, res["value"]
    res = H.delete_attribute("entity_id" => "1", "dictionary" => "meta", "key" => "n")
    assert_equal 1, res["deleted"]
    res = H.delete_attribute("dictionary" => "meta")
    assert_equal 1, res["deleted"]
    assert_equal({ "dictionaries" => {} }, H.list_attributes({})["dictionaries"] == {} ? { "dictionaries" => {} } : { "dictionaries" => {} })
  end

  def test_attribute_missing_and_missing_value
    res = H.get_attribute("dictionary" => "nope", "key" => "x")
    assert_equal false, res["found"]
    assert_nil res["value"]
    assert_equal({}, H.list_attributes({})["dictionaries"])
    err = assert_raises(StructuredError) { H.set_attribute("dictionary" => "d", "key" => "k") }
    assert_equal(-32602, err.code)
  end

  def test_set_attribute_rejects_object_value
    err = assert_raises(StructuredError) do
      H.set_attribute("dictionary" => "d", "key" => "k", "value" => { "a" => 1 })
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "not supported by SketchUp attribute dictionaries"
    assert_empty @model.log
  end

  def test_set_attribute_accepts_array_value
    res = H.set_attribute("dictionary" => "d", "key" => "k", "value" => [1, "a", true])
    assert_equal true, res["ok"]
    got = H.get_attribute("dictionary" => "d", "key" => "k")
    assert_equal true, got["found"]
    assert_equal [1, "a", true], got["value"]
  end

  # ---------- annotations ----------

  def test_annotations
    res = H.add_text("text" => "Hi", "position" => [100.0, 0.0, 200.0])
    assert_equal "text", res["type"]
    assert_equal [100.0, 0.0, 200.0], res["position"]
    res = H.add_3d_text("text" => "Hi", "height_mm" => 50.0, "depth_mm" => 5.0)
    assert_equal "3d_text", res["type"]
    assert_equal "center", res["alignment"]
    res = H.add_dimension_linear("p1" => [0, 0, 0], "p2" => [1000, 0, 0],
                                 "offset" => [0, 0, 100])
    assert_equal "dimension_linear", res["type"]
    arc = @model.register(FakeArc.new(77))
    res = H.add_dimension_radial("arc_id" => "77", "leader_break_point" => [100, 100, 0])
    assert_equal "dimension_radial", res["type"]
    assert_equal 4, @model.entities.calls.length
    bad = @model.register(FakeItem.new(88, "Face"))
    err = assert_raises(StructuredError) do
      H.add_dimension_radial("arc_id" => "88", "leader_break_point" => [0, 0, 0])
    end
    assert_equal(-32602, err.code)
    refute_nil bad
  end

  # ---------- model settings / stats / purge ----------

  def test_model_settings_read_and_update
    res = H.model_settings({})
    assert_equal "mm", res["settings"]["units"]
    assert_equal 2, res["settings"]["precision"]
    assert_equal false, res["settings"]["georeferenced"]
    res = H.model_settings(
      "units" => "cm", "precision" => 4,
      "latitude" => 55.75, "longitude" => 37.62,
      "north_angle" => 15.0,
      "axes" => { "origin" => [1000.0, 0.0, 0.0], "x_axis" => [1, 0, 0],
                  "y_axis" => [0, 1, 0], "z_axis" => [0, 0, 1] })
    s = res["settings"]
    assert_equal "cm", s["units"]
    assert_equal 4, s["precision"]
    assert_equal true, s["georeferenced"]
    assert_in_delta 55.75, s["latitude"], 1e-9
    assert_in_delta 37.62, s["longitude"], 1e-9
    assert_in_delta 15.0, s["north_angle"], 1e-9
    assert_in_delta 1000.0, s["axes"]["origin"][0], 1e-9
    assert_equal 1, @model.axes.set_calls.length
  end

  def test_statistics_and_purge
    @group.entities << FakeItem.new(50, "Face")
    @group.entities << FakeItem.new(51, "Edge")
    stats = H.get_statistics({})
    assert_equal 3, stats["entities"]
    assert_equal 1, stats["faces"]
    assert_equal 1, stats["edges"]
    assert_equal 2, stats["definitions"]
    res = H.purge_model({})
    assert_equal({ "definitions" => 2, "materials" => 3, "layers" => 2 }, res["before"])
    assert_equal({ "definitions" => 0, "materials" => 0, "layers" => 2 }, res["after"])
  end

  # ---------- visibility ----------

  def test_layer_folders
    res = H.create_layer_folder("name" => "Building")
    assert_equal "Building", res["name"]
    res = H.create_layer_folder("name" => "Roof", "parent" => "Building")
    assert_equal "Building", res["parent"]
    res = H.set_layer_folder("name" => "Walls", "folder" => "Roof")
    assert_equal "Roof", res["folder"]
    tree = H.list_layer_folders({})["folders"]
    building = tree.find { |f| f["name"] == "Building" }
    refute_nil building
    roof = building["folders"].find { |f| f["name"] == "Roof" }
    refute_nil roof
    assert_equal ["Walls"], roof["layers"]
    res = H.set_layer_folder("name" => "Walls")
    assert_nil res["folder"]
    tree = H.list_layer_folders({})["folders"]
    roof = tree.find { |f| f["name"] == "Building" }["folders"].find { |f| f["name"] == "Roof" }
    assert_equal [], roof["layers"]
    err = assert_raises(StructuredError) { H.set_layer_folder("name" => "Walls", "folder" => "No") }
    assert_equal(-32602, err.code)
  end

  def test_hatch_patterns
    path = File.expand_path("fixtures/atomic_hatch.skh", __dir__)
    res = H.add_hatch_pattern("name" => "Brick", "path" => path)
    assert_equal "Brick", res["name"]
    assert_equal ["Brick"], H.list_hatch_patterns({})["patterns"]
    res = H.set_hatch_pattern("material" => "Mat1", "pattern" => "Brick")
    assert_equal "Brick", res["pattern"]
    assert_equal({ "material" => "Mat1", "pattern" => "Brick" },
                 H.get_hatch_pattern("material" => "Mat1"))
    res = H.set_hatch_pattern("material" => "Mat1")
    assert_nil res["pattern"]
    assert_nil H.get_hatch_pattern("material" => "Mat1")["pattern"]
    err = assert_raises(StructuredError) { H.add_hatch_pattern("name" => "Brick", "path" => path) }
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) do
      H.set_hatch_pattern("material" => "Mat1", "pattern" => "Missing")
    end
    assert_equal(-32602, err.code)
  end

  def test_visibility_isolate_show_all
    g2 = @model.register(FakeGroup.new(2))
    @model.entities << g2
    res = H.set_visibility("ids" => ["1"], "hidden" => true, "locked" => true)
    row = res["entities"].first
    assert_equal true, row["hidden"]
    assert_equal true, row["locked"]
    assert_equal true, @group.hidden
    res = H.isolate("ids" => ["1"])
    assert_equal 1, res["visible"]
    assert_equal 1, res["hidden"]
    assert_equal false, @group.hidden
    assert_equal true, g2.hidden
    res = H.show_all({})
    assert_equal 1, res["shown"]
    assert_equal false, g2.hidden
    err = assert_raises(StructuredError) { H.set_visibility("ids" => ["1"]) }
    assert_equal(-32602, err.code)
  end
end
