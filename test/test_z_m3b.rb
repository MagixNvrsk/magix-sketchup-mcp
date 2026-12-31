# test/test_z_m3b.rb
# M3b unit tests: textures (set_texture, position_texture, get_face_texture)
# and rendering_options / styles (get/set_rendering_options, list/set_style).
#
# Named test_z_* so that under run_all.rb it loads after test_view.rb: view.rb
# builds PRESET_DIR from Geom::Vector3d at load time. Standalone runs define
# the small Geom stubs below (guarded, so the full test_view stubs win under
# run_all).
require "minitest/autorun"

require_relative "support/singleton_stubs"

module Geom
  class Vector3d
    attr_accessor :x, :y, :z
    def initialize(x = 0, y = 0, z = 0)
      @x, @y, @z = x, y, z
    end
  end unless defined?(Vector3d)

  class Point3d
    attr_reader :x, :y, :z
    def initialize(x = 0, y = 0, z = 0)
      @x, @y, @z = x, y, z
    end
    def to_a
      [@x, @y, @z]
    end
  end unless defined?(Point3d)
end

module Sketchup
  class Face; end unless defined?(Face)
  class Edge; end unless defined?(Edge)
  class Group; end unless defined?(Group)
  class ComponentInstance; end unless defined?(ComponentInstance)
  class ComponentDefinition; end unless defined?(ComponentDefinition)
  class Color
    attr_reader :rgb
    def initialize(*rgb)
      @rgb = rgb
    end
  end unless const_defined?(:Color)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/materials"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/view"

class TestZ_M3B < Minitest::Test
  include SingletonStubs

  M = MCPforSketchUp::Handlers::Materials
  Vw = MCPforSketchUp::Handlers::View
  EH = MCPforSketchUp::Helpers::Entities
  U = MCPforSketchUp::Helpers::Units
  StructuredError = MCPforSketchUp::Core::StructuredError

  FakePt = Struct.new(:x, :y, :z)
  FakeBounds = Struct.new(:min, :max)
  BOUNDS = FakeBounds.new(FakePt.new(0.0, 0.0, 0.0), FakePt.new(1.0, 2.0, 4.0))
  BBOX_MM = { "min" => [0.0, 0.0, 0.0], "max" => [25.4, 50.8, 101.6] }.freeze
  FakeVec = Struct.new(:x, :y, :z)
  FakeVertex = Struct.new(:position)

  class FakeTexture
    attr_accessor :filename, :width, :height, :image_width, :image_height
    attr_reader :size_writes

    def initialize(filename, width = 2.0, height = 2.0, iw = 64, ih = 64)
      @filename = filename
      @width = width
      @height = height
      @image_width = iw
      @image_height = ih
      @size_writes = []
    end

    def size=(arr)
      @size_writes << arr
      @width, @height = arr
    end

    def size
      [@width, @height]
    end
  end

  class FakeMaterial
    attr_reader :name, :texture_writes
    attr_accessor :color, :alpha, :texture

    def initialize(name)
      @name = name
      @color = nil
      @alpha = 1.0
      @texture = nil
      @texture_writes = []
    end

    def texture=(path)
      @texture_writes << path
      @texture = FakeTexture.new(path)
    end

    def metallic_factor
      nil
    end

    def roughness_factor
      nil
    end
  end

  class FakeMaterials
    def initialize(log)
      @log = log
      @by_name = {}
    end

    def seed(name)
      @by_name[name] = FakeMaterial.new(name)
    end

    def [](name)
      @by_name.values.find { |m| m.name.casecmp?(name) }
    end

    def add(name)
      @log << [:add, name]
      seed(name)
    end
  end

  class FakeRenderingOptions
    READONLY = %w[DrawEdges DrawFaces].freeze
    attr_reader :writes

    def initialize(initial)
      @data = initial.dup
      @writes = []
    end

    def keys
      @data.keys
    end

    def [](key)
      @data[key]
    end

    def []=(key, value)
      raise ArgumentError, "read-only option" if READONLY.include?(key)
      @writes << [key, value]
      @data[key] = value
    end
  end

  class FakeStyle
    attr_reader :name, :description

    def initialize(name, description = "")
      @name = name
      @description = description
    end
  end

  class FakeStyles
    attr_reader :selected_style

    def initialize(names)
      @styles = names.map { |n| FakeStyle.new(n, "desc #{n}") }
      @selected_style = @styles.first
    end

    def each(&block)
      @styles.each(&block)
    end

    def selected_style=(style)
      @selected_style = style
    end
  end

  class RecordingModel
    attr_reader :log, :materials, :rendering_options, :styles

    def initialize
      @log = []
      @materials = FakeMaterials.new(@log)
      @by_id = {}
      @rendering_options = FakeRenderingOptions.new(
        "RenderMode" => 2, "Texture" => true, "DrawEdges" => true)
      @styles = FakeStyles.new(["Simple Style", "Architectural"])
    end

    def register(entity)
      @by_id[entity.entityID] = entity
      entity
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

    def find_entity_by_id(id)
      @by_id[id]
    end

    def active_path
      nil
    end
  end

  class FakeFace < Sketchup::Face
    attr_reader :entityID, :position_calls
    attr_accessor :material

    def initialize(model, id, material = nil)
      @model = model
      @entityID = id
      @material = material
      @position_calls = []
      @positioned = false
      @projected = false
    end

    def valid?
      true
    end

    def bounds
      BOUNDS
    end

    def parent
      @model
    end

    def typename
      "Face"
    end

    def normal
      FakeVec.new(0.0, 0.0, 1.0)
    end

    def outer_loop
      Struct.new(:vertices).new([
        FakeVertex.new(FakePt.new(0.0, 0.0, 0.0)),
        FakeVertex.new(FakePt.new(1.0, 0.0, 0.0)),
        FakeVertex.new(FakePt.new(1.0, 1.0, 0.0)),
        FakeVertex.new(FakePt.new(0.0, 1.0, 0.0))
      ])
    end

    def position_material(material, mapping, front)
      @position_calls << [material, mapping, front]
      @positioned = true
      true
    end

    # SketchUp 2027: both take the material, not zero arguments.
    def texture_positioned?(_material)
      @positioned
    end

    def texture_projected?(_material)
      @projected
    end
  end

  class FakeGroup < Sketchup::Group
    attr_reader :entityID

    def initialize(model, id)
      @model = model
      @entityID = id
    end

    def valid?
      true
    end

    def parent
      @model
    end

    def typename
      "Group"
    end

    def bounds
      BOUNDS
    end
  end

  class FakeDefinition
    attr_reader :entityID

    def initialize(model, id)
      @model = model
      @entityID = id
    end

    def valid?
      true
    end

    def parent
      @model
    end

    def typename
      "ComponentDefinition"
    end

    def bounds
      BOUNDS
    end
  end

  def setup
    @model = RecordingModel.new
    model = @model
    stub_singleton(EH, :active_model!) { model }
  end

  def face(id, material = nil)
    @model.register(FakeFace.new(@model, id, material))
  end

  # ---------- get_face_texture ----------

  def test_get_face_texture_returns_texture_info
    mat = @model.materials.seed("oak")
    mat.texture = "C:/tex/oak.png"
    f = face(11, mat)
    res = M.get_face_texture("id" => "11")
    assert_equal 11, res["id"]
    assert_equal "face", res["type"]
    assert_equal "oak", res["material"]
    assert_equal "C:/tex/oak.png", res["texture"]["filename"]
    assert_in_delta 50.8, res["texture"]["width_mm"], 1e-9
    assert_in_delta 50.8, res["texture"]["height_mm"], 1e-9
    assert_equal 64, res["texture"]["image_width"]
    assert_equal 64, res["texture"]["image_height"]
    assert_equal false, res["positioned"]
    assert_equal false, res["projected"]
  end

  def test_get_face_texture_without_material_returns_nils
    f = face(12)
    res = M.get_face_texture("id" => "12")
    assert_nil res["material"]
    assert_nil res["texture"]
    assert_equal false, res["positioned"]
  end

  def test_get_face_texture_rejects_non_face
    g = @model.register(FakeGroup.new(@model, 13))
    err = assert_raises(StructuredError) { M.get_face_texture("id" => g.entityID.to_s) }
    assert_equal(-32602, err.code)
    assert_equal "get_face_texture needs a face; entity 13 is a Group", err.message
  end

  # ---------- set_texture ----------

  def test_set_texture_creates_material_and_paints_face
    f = face(21)
    res = M.set_texture("id" => "21", "texture" => __FILE__, "material" => "oak",
                        "width_mm" => 100.0, "height_mm" => 50.0)
    assert_equal "oak", f.material.name
    assert_equal [[:start, "Set Texture (Oak)"]], @model.log.first(1)
    assert_equal :commit, @model.log.last
    tex = f.material.texture
    assert_equal [U.mm_to_inch(100.0), U.mm_to_inch(50.0)], tex.size_writes.first
    assert_equal __FILE__, tex.filename
    assert_equal 100.0, res["texture"]["width_mm"]
    assert_equal 50.0, res["texture"]["height_mm"]
    assert_equal "oak", res["material"]["name"]
    assert_equal({ "id" => 21, "name" => nil, "type" => "face", "bbox_mm" => BBOX_MM },
                 res["entity"])
  end

  def test_set_texture_keeps_aspect_with_only_width
    f = face(22)
    mat = @model.materials.seed("oak")
    M.set_texture("id" => "22", "texture" => __FILE__, "material" => "oak",
                  "width_mm" => 60.0)
    # FakeTexture is square 64x64, so height follows width.
    assert_equal [U.mm_to_inch(60.0), U.mm_to_inch(60.0)], mat.texture.size_writes.first
    assert_same mat, f.material
  end

  def test_set_texture_default_name_from_file_and_reuses_material
    f1 = face(23)
    f2 = face(24)
    M.set_texture("id" => "23", "texture" => __FILE__)
    M.set_texture("id" => "24", "texture" => __FILE__)
    expected = File.basename(__FILE__, File.extname(__FILE__))
    assert_equal expected, f1.material.name
    assert_same f1.material, f2.material
  end

  def test_set_texture_missing_file_is_refused_before_operation
    f = face(25)
    err = assert_raises(StructuredError) do
      M.set_texture("id" => "25", "texture" => "C:/no/such/file.png", "material" => "oak")
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "texture file not found"
    assert_empty @model.log
    assert_nil f.material
  end

  def test_set_texture_non_paintable_aborts
    d = @model.register(FakeDefinition.new(@model, 26))
    err = assert_raises(StructuredError) do
      M.set_texture("id" => "26", "texture" => __FILE__, "material" => "oak")
    end
    assert_equal(-32602, err.code)
    assert_equal [[:start, "Set Texture (Oak)"], :abort], @model.log
    refute_nil d
  end

  # ---------- position_texture ----------

  def test_position_texture_builds_mapping_from_face_plane
    mat = @model.materials.seed("oak")
    mat.texture = "C:/tex/oak.png"
    mat.texture.width = 2.0
    mat.texture.height = 1.0
    f = face(31, mat)
    res = M.position_texture("id" => "31")
    assert_equal true, res["positioned"]
    assert_equal 1, f.position_calls.size
    used_mat, mapping, front = f.position_calls.first
    assert_same mat, used_mat
    assert_equal true, front
    assert_equal 6, mapping.size
    assert_equal [0.0, 0.0, 0.0], mapping[0].to_a
    assert_equal [0.0, 0.0, 0.0], mapping[1].to_a
    assert_equal [2.0, 0.0, 0.0], mapping[2].to_a
    assert_equal [1.0, 0.0, 0.0], mapping[3].to_a
    assert_equal [0.0, 1.0, 0.0], mapping[4].to_a
    assert_equal [0.0, 1.0, 0.0], mapping[5].to_a
  end

  def test_position_texture_rotation_and_front_false
    mat = @model.materials.seed("oak")
    mat.texture = "C:/tex/oak.png"
    mat.texture.width = 2.0
    mat.texture.height = 1.0
    f = face(32, mat)
    M.position_texture("id" => "32", "rotation_deg" => 90.0, "front" => false)
    _mat, mapping, front = f.position_calls.first
    assert_equal false, front
    pu = mapping[2].to_a
    pv = mapping[4].to_a
    assert_in_delta 0.0, pu[0], 1e-9
    assert_in_delta 2.0, pu[1], 1e-9
    assert_in_delta(-1.0, pv[0], 1e-9)
    assert_in_delta 0.0, pv[1], 1e-9
  end

  def test_position_texture_origin_mm_is_converted_to_local_inches
    mat = @model.materials.seed("oak")
    mat.texture = "C:/tex/oak.png"
    f = face(33, mat)
    M.position_texture("id" => "33", "origin" => [25.4, 0.0, 0.0])
    _mat, mapping, _front = f.position_calls.first
    assert_in_delta 1.0, mapping[0].x, 1e-9
    assert_in_delta 0.0, mapping[0].y, 1e-9
  end

  def test_position_texture_errors
    g = @model.register(FakeGroup.new(@model, 34))
    err = assert_raises(StructuredError) { M.position_texture("id" => "34") }
    assert_equal(-32602, err.code)
    assert_equal "position_texture needs a face; entity 34 is a Group", err.message
    assert_equal [[:start, "Position Texture"], :abort], @model.log

    f = face(35)
    err = assert_raises(StructuredError) { M.position_texture("id" => "35") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "has no material"

    plain = @model.materials.seed("plain")
    f2 = face(36, plain)
    err = assert_raises(StructuredError) { M.position_texture("id" => "36") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "has no texture"
  end

  # ---------- rendering_options ----------

  def test_get_rendering_options_all_and_selected_keys
    all = Vw.get_rendering_options({})
    assert_equal({ "RenderMode" => 2, "Texture" => true, "DrawEdges" => true }, all["options"])
    part = Vw.get_rendering_options("keys" => ["RenderMode"])
    assert_equal({ "RenderMode" => 2 }, part["options"])
  end

  def test_get_rendering_options_rejects_unknown_key
    err = assert_raises(StructuredError) do
      Vw.get_rendering_options("keys" => ["NoSuchOption"])
    end
    assert_equal(-32602, err.code)
    assert_equal "unknown rendering_options key: NoSuchOption", err.message
  end

  def test_set_rendering_options_applies_values
    res = Vw.set_rendering_options("options" => { "RenderMode" => 3, "Texture" => false })
    assert_equal({ "ok" => true, "options" => { "RenderMode" => 3, "Texture" => false } }, res)
    assert_equal 3, @model.rendering_options["RenderMode"]
    assert_equal false, @model.rendering_options["Texture"]
  end

  def test_set_rendering_options_rolls_back_on_read_only_key
    err = assert_raises(StructuredError) do
      Vw.set_rendering_options("options" => { "RenderMode" => 3, "DrawEdges" => false })
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "rendering_options['DrawEdges'] cannot be set"
    assert_equal 2, @model.rendering_options["RenderMode"], "earlier key restored"
    assert_equal true, @model.rendering_options["DrawEdges"]
  end

  def test_set_rendering_options_rejects_bad_arguments
    err = assert_raises(StructuredError) { Vw.set_rendering_options("options" => {}) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "non-empty object"
    err = assert_raises(StructuredError) do
      Vw.set_rendering_options("options" => { "Nope" => 1 })
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "unknown rendering_options key: Nope"
  end

  # ---------- styles ----------

  def test_list_styles_returns_entries_and_selected
    res = Vw.list_styles({})
    assert_equal "Simple Style", res["selected"]
    assert_equal 2, res["styles"].size
    assert_equal({ "index" => 0, "name" => "Simple Style",
                   "description" => "desc Simple Style", "selected" => true },
                 res["styles"][0])
    assert_equal false, res["styles"][1]["selected"]
  end

  def test_set_style_by_name_case_insensitive
    res = Vw.set_style("name" => "architectural")
    assert_equal "Architectural", res["selected"]["name"]
    assert_equal 1, res["selected"]["index"]
    assert_equal "Architectural", @model.styles.selected_style.name
  end

  def test_set_style_by_index
    res = Vw.set_style("index" => 1)
    assert_equal "Architectural", res["selected"]["name"]
    assert_equal "Architectural", @model.styles.selected_style.name
  end

  def test_set_style_argument_errors
    err = assert_raises(StructuredError) { Vw.set_style({}) }
    assert_equal(-32602, err.code)
    assert_equal "pass either name or index", err.message
    err = assert_raises(StructuredError) { Vw.set_style("name" => "x", "index" => 0) }
    assert_equal(-32602, err.code)
    assert_equal "pass either name or index, not both", err.message
    err = assert_raises(StructuredError) { Vw.set_style("index" => 5) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "out of range"
    err = assert_raises(StructuredError) { Vw.set_style("name" => "Missing") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "not found"
  end
end
