# test/test_z_m4.rb
# M4 unit tests: camera, scenes, section planes and shadow info.
require "minitest/autorun"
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
  end unless const_defined?(:Vector3d)
end

module Sketchup
  class Camera
    attr_accessor :eye, :target, :up
    attr_writer :perspective, :fov, :height
    def initialize(eye = Geom::Point3d.new(0, 0, 0),
                   target = Geom::Point3d.new(0, 0, 0),
                   up = Geom::Vector3d.new(0, 0, 1))
      @eye, @target, @up = eye, target, up
      @perspective = true
      @fov = 35.0
      @height = 100.0
    end
    def perspective?
      @perspective
    end
    def fov
      @fov
    end
    def height
      @height
    end
  end unless const_defined?(:Camera)

  class SectionPlane; end unless const_defined?(:SectionPlane)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/logger"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/scene"

class TestZ_M4 < Minitest::Test
  include SingletonStubs

  H = MCPforSketchUp::Handlers::Scene
  EH = MCPforSketchUp::Helpers::Entities
  U = MCPforSketchUp::Helpers::Units
  StructuredError = MCPforSketchUp::Core::StructuredError

  FakeVec = Struct.new(:x, :y, :z)

  class FakeCamera
    attr_accessor :eye, :target, :up
    attr_writer :perspective, :fov, :height
    def initialize(eye, target, up, perspective = true, fov = 35.0, height = 100.0)
      @eye, @target, @up = eye, target, up
      @perspective = perspective
      @fov = fov
      @height = height
    end
    def perspective?
      @perspective
    end
    def fov
      @fov
    end
    def height
      @height
    end
  end

  class FakeView
    attr_reader :camera, :zoom_calls, :camera_writes
    def initialize(camera, selection = nil)
      @camera = camera
      @camera_writes = []
      @selection = selection
      @zoom_calls = []
      @zoom_selection_calls = 0
      @zoom_extents_calls = 0
    end
    attr_reader :zoom_selection_calls, :zoom_extents_calls
    def camera=(cam)
      @camera_writes << cam
      @camera = cam
    end
    def zoom(entities)
      @zoom_calls << entities
      true
    end
    def zoom_selection
      @zoom_selection_calls += 1
      true
    end
    def zoom_extents
      @zoom_extents_calls += 1
      true
    end
    def selection
      @selection
    end
  end

  class FakePage
    attr_accessor :name, :description
    attr_reader :update_calls
    def initialize(name, description = "")
      @name = name
      @description = description
      @update_calls = 0
    end
    def update
      @update_calls += 1
      true
    end
  end

  class FakePages
    include Enumerable
    attr_accessor :selected_page
    def initialize(pages = [])
      @pages = pages
      @selected_page = nil
    end
    def each(&block)
      @pages.each(&block)
    end
    def add(name)
      page = FakePage.new(name)
      @pages << page
      page
    end
  end

  class FakeSectionPlane < Sketchup::SectionPlane
    attr_reader :entityID
    attr_accessor :name, :active
    def initialize(id, plane)
      @entityID = id
      @plane = plane
      @name = ""
      @active = false
    end
    def active?
      @active
    end
    def activate
      @active = true
    end
    def get_plane
      @plane
    end
    def set_plane(plane)
      @plane = plane
    end
    def valid?
      true
    end
    def typename
      "SectionPlane"
    end
  end

  class FakeGroup
    attr_reader :entityID
    def initialize(id)
      @entityID = id
    end
    def valid?
      true
    end
    def typename
      "Group"
    end
  end

  class FakeEntities
    include Enumerable
    attr_accessor :active_section_plane
    def initialize(model)
      @model = model
      @items = []
      @active_section_plane = nil
    end
    def each(&block)
      @items.each(&block)
    end
    def add_section_plane(plane)
      sp = @model.register_section_plane(plane)
      @items << sp
      sp
    end
    def <<(item)
      @items << item
    end
  end

  class FakeShadowInfo
    def initialize
      @data = {
        "DisplayShadows" => false,
        "ShadowTime" => Time.utc(2026, 1, 1, 12, 0, 0),
        "Latitude" => 55.0,
        "Bad" => 0
      }
    end
    def keys
      @data.keys
    end
    def [](key)
      @data[key]
    end
    def []=(key, value)
      raise ArgumentError, "cannot write Bad" if key == "Bad"
      @data[key] = value
    end
  end

  class FakeModel
    attr_reader :entities, :pages, :shadow_info, :log
    attr_accessor :active_view, :selection
    def initialize
      @log = []
      @entities = FakeEntities.new(self)
      @pages = FakePages.new
      @shadow_info = FakeShadowInfo.new
      @by_id = {}
      @selection = []
    end
    attr_writer :active_view
    def active_view
      @active_view
    end
    def register_section_plane(plane)
      sp = FakeSectionPlane.new(1000 + @by_id.length, plane)
      @by_id[sp.entityID] = sp
      sp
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
    cam = FakeCamera.new(Geom::Point3d.new(1.0, 2.0, 3.0),
                         Geom::Point3d.new(0.0, 0.0, 0.0),
                         Geom::Vector3d.new(0.0, 0.0, 1.0))
    @view = FakeView.new(cam)
    @model.active_view = @view
    model = @model
    stub_singleton(EH, :active_model!) { model }
  end

  # ---------- camera ----------

  def test_get_camera_converts_inches_to_mm
    res = H.get_camera({})
    cam = res["camera"]
    assert_in_delta 25.4, cam["eye"][0], 1e-9
    assert_in_delta 50.8, cam["eye"][1], 1e-9
    assert_in_delta 76.2, cam["eye"][2], 1e-9
    assert_equal [0.0, 0.0, 0.0], cam["target"]
    assert_equal [0.0, 0.0, 1.0], cam["up"]
    assert_equal true, cam["perspective"]
    assert_in_delta 35.0, cam["fov"], 1e-9
    assert_nil cam["height_mm"]
  end

  def test_set_camera_converts_mm_and_updates_perspective
    res = H.set_camera("eye" => [1000.0, 0.0, 1000.0],
                       "target" => [0.0, 0.0, 0.0],
                       "up" => [0.0, 0.0, 1.0],
                       "perspective" => true, "fov" => 60.0)
    cam = res["camera"]
    assert_equal true, res["ok"]
    assert_in_delta U.mm_to_inch(1000.0), @view.camera.eye.x, 1e-9
    assert_in_delta U.mm_to_inch(1000.0), @view.camera.eye.z, 1e-9
    assert_in_delta 60.0, cam["fov"], 1e-9
    assert_equal [1000.0, 0.0, 1000.0], cam["eye"]
  end

  def test_set_camera_orthographic_height
    res = H.set_camera("perspective" => false, "height_mm" => 2500.0)
    cam = res["camera"]
    assert_equal false, cam["perspective"]
    assert_nil cam["fov"]
    assert_in_delta 2500.0, cam["height_mm"], 1e-9
    assert_in_delta U.mm_to_inch(2500.0), @view.camera.height, 1e-9
  end

  def test_set_camera_validates_inputs
    err = assert_raises(StructuredError) { H.set_camera({}) }
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) do
      H.set_camera("eye" => [0.0, 0.0, 0.0], "target" => [0.0, 0.0, 0.0])
    end
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) do
      H.set_camera("eye" => [0.0, 0.0, 1000.0],
                   "target" => [0.0, 0.0, 0.0], "up" => [0.0, 0.0, 1.0])
    end
    assert_equal(-32602, err.code)
  end

  # ---------- zoom_to ----------

  def test_zoom_to_entities_by_ids
    g = @model.register(FakeGroup.new(7))
    res = H.zoom_to("ids" => ["7"])
    assert_equal "entities", res["mode"]
    assert_equal 1, res["count"]
    assert_equal [[g]], @view.zoom_calls
  end

  def test_zoom_to_selection_and_extents
    g = @model.register(FakeGroup.new(8))
    @model.selection = [g]
    res = H.zoom_to({})
    assert_equal "selection", res["mode"]
    assert_equal 1, res["count"]
    assert_equal 1, @view.zoom_selection_calls
    @model.selection = []
    res = H.zoom_to({})
    assert_equal "extents", res["mode"]
    assert_equal 1, @view.zoom_extents_calls
  end

  def test_zoom_to_rejects_empty_ids
    err = assert_raises(StructuredError) { H.zoom_to("ids" => []) }
    assert_equal(-32602, err.code)
  end

  # ---------- scenes ----------

  def test_list_scenes_reports_selected
    p = FakePage.new("Overview", "Main view")
    @model.pages.add("Overview").description = "Main view"
    @model.pages.selected_page = p
    res = H.list_scenes({})
    assert_equal 1, res["scenes"].length
    assert_equal "Overview", res["scenes"][0]["name"]
    assert_equal true, res["scenes"][0]["selected"]
    assert_equal "Overview", res["selected"]
  end

  def test_create_scene_captures_and_selects
    res = H.create_scene("name" => "Plan", "description" => "Top view")
    assert_equal true, res["ok"]
    assert_equal "Plan", res["scene"]["name"]
    assert_equal true, res["scene"]["selected"]
    assert_equal "Plan", @model.pages.selected_page.name
    assert_equal [[:start, "Create Scene (Plan)"], :commit], @model.log
  end

  def test_create_scene_rejects_duplicate
    @model.pages.add("Plan")
    err = assert_raises(StructuredError) { H.create_scene("name" => "plan") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "already exists"
  end

  def test_update_scene_renames_and_recaptures
    @model.pages.add("Old")
    res = H.update_scene("index" => 0, "new_name" => "New",
                         "description" => "Updated", "recapture" => true)
    assert_equal "New", res["scene"]["name"]
    assert_equal "Updated", res["scene"]["description"]
    assert_equal 1, @model.pages.to_a[0].update_calls
  end

  def test_select_scene_by_name_and_errors
    @model.pages.add("First")
    @model.pages.add("Second")
    res = H.select_scene("name" => "second")
    assert_equal "Second", res["scene"]["name"]
    assert_equal "Second", @model.pages.selected_page.name
    err = assert_raises(StructuredError) { H.select_scene("name" => "missing") }
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) { H.select_scene("index" => 0, "name" => "First") }
    assert_equal(-32602, err.code)
  end

  # ---------- section planes ----------

  def test_create_list_and_set_section_plane
    res = H.create_section_plane(
      "origin" => [1000.0, 0.0, 0.0], "normal" => [1.0, 0.0, 0.0],
      "name" => "Cut", "activate" => true)
    sp = res["section_plane"]
    assert_equal true, res["ok"]
    assert_equal "Cut", sp["name"]
    assert_equal true, sp["active"]
    plane = @model.entities.to_a.first.get_plane
    assert_in_delta 1.0, plane[0], 1e-9
    assert_in_delta(-U.mm_to_inch(1000.0), plane[3], 1e-9)

    listed = H.list_section_planes({})
    assert_equal 1, listed["section_planes"].length
    assert_equal sp["id"], listed["active_id"]

    updated = H.set_section_plane(
      "id" => sp["id"].to_s, "origin" => [0.0, 0.0, 0.0],
      "normal" => [0.0, 0.0, 2.0], "name" => "Plan", "active" => false)
    usp = updated["section_plane"]
    assert_equal "Plan", usp["name"]
    assert_equal [0.0, 0.0, 1.0], usp["normal"]
    assert_equal [0.0, 0.0, 0.0], usp["origin"]
  end

  def test_set_section_plane_rejects_non_section_entity
    g = @model.register(FakeGroup.new(55))
    err = assert_raises(StructuredError) do
      H.set_section_plane("id" => g.entityID.to_s, "name" => "X")
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "needs a section plane"
    assert_equal [[:start, "Set Section Plane"], :abort], @model.log
  end

  def test_create_section_plane_rejects_zero_normal
    err = assert_raises(StructuredError) do
      H.create_section_plane("origin" => [0.0, 0.0, 0.0], "normal" => [0.0, 0.0, 0.0])
    end
    assert_equal(-32602, err.code)
    assert_empty @model.log
  end

  # ---------- shadow info ----------

  def test_shadow_info_read_serializes_time
    res = H.shadow_info({})
    assert_equal false, res["options"]["DisplayShadows"]
    assert_equal "2026-01-01T12:00:00Z", res["options"]["ShadowTime"]
    assert_equal 55.0, res["options"]["Latitude"]
  end

  def test_shadow_info_write_and_rollback
    res = H.shadow_info("options" => { "DisplayShadows" => true, "Latitude" => 60.0 })
    assert_equal true, res["ok"]
    assert_equal true, res["options"]["DisplayShadows"]
    assert_equal 60.0, res["options"]["Latitude"]
    assert_equal true, @model.shadow_info["DisplayShadows"]

    err = assert_raises(StructuredError) do
      H.shadow_info("options" => { "DisplayShadows" => false, "Bad" => 1 })
    end
    assert_equal(-32602, err.code)
    assert_equal true, @model.shadow_info["DisplayShadows"]

    err = assert_raises(StructuredError) do
      H.shadow_info("options" => { "NoSuchKey" => 1 })
    end
    assert_equal(-32602, err.code)
  end
end
