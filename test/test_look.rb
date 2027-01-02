# test/test_look.rb
#
# Unit tests for MCPforSketchUp::Handlers::Look.look (R1: one visual call,
# several views). Stubs only the SketchUp API surface the handler touches.
# Stub shapes match test_plan_projection.rb / test_view.rb (guarded so the
# files coexist under run_all).

require "minitest/autorun"
require "base64"
require "tmpdir"

require_relative "support/singleton_stubs"

LOOK_PNG_BYTES = Base64.strict_decode64(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9Q" \
  "DwADhgGAWjR9awAAAABJRU5ErkJggg=="
)

module Geom
  class Point3d
    attr_reader :x, :y, :z
    def initialize(x = 0, y = 0, z = 0); @x, @y, @z = x, y, z; end
    def to_a; [@x, @y, @z]; end
    def ==(o); o.is_a?(Point3d) && x == o.x && y == o.y && z == o.z; end
    def +(v); Point3d.new(@x + v.x, @y + v.y, @z + v.z); end
  end
  class Vector3d
    attr_accessor :x, :y, :z
    def initialize(x = 0, y = 0, z = 0); @x, @y, @z = x, y, z; end
    def length
      Math.sqrt(@x * @x + @y * @y + @z * @z)
    end
    def length=(l)
      cur = length
      return if cur == 0
      f = l.to_f / cur
      @x *= f; @y *= f; @z *= f
    end
  end
end unless defined?(Geom::Vector3d)

module Sketchup
  def self.active_model; @active_model; end unless respond_to?(:active_model)
  def self.active_model=(m); @active_model = m; end unless respond_to?(:active_model=)
  def self.version; "27.0.test"; end unless respond_to?(:version)

  class Group; end unless const_defined?(:Group, false)
  class ComponentInstance; end unless const_defined?(:ComponentInstance, false)
  class Face; end unless const_defined?(:Face, false)
  class Edge; end unless const_defined?(:Edge, false)
  class SectionPlane; end unless const_defined?(:SectionPlane, false)

  unless const_defined?(:Camera, false)
    class Camera
      attr_accessor :eye, :target, :up
      attr_writer :perspective, :fov, :height
      def initialize(eye = nil, target = nil, up = nil)
        @eye, @target, @up = eye, target, up
        @perspective = true
        @fov = 35.0
        @height = 100.0
      end
      def perspective?; @perspective; end
      def fov; @fov; end
      def height; @height; end
      def set(eye, target, up); @eye, @target, @up = eye, target, up; end
      def is_2d?; false; end
    end
  end
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/look"

class TestLook < Minitest::Test
  include SingletonStubs

  Look = MCPforSketchUp::Handlers::Look
  EH = MCPforSketchUp::Helpers::Entities
  GE = MCPforSketchUp::Helpers::Geometry
  F  = MCPforSketchUp::Helpers::Frames
  SE = MCPforSketchUp::Core::StructuredError
  MM = 25.4

  FakeBox = Struct.new(:min, :max)

  class FakeView
    attr_reader :camera, :camera_writes, :write_calls, :rendering_modes_at_write
    attr_accessor :vpwidth, :vpheight, :write_ok
    def initialize(camera, ro)
      @vpwidth = 1920
      @vpheight = 1080
      @camera = camera
      @ro = ro
      @camera_writes = []
      @write_calls = []
      @rendering_modes_at_write = []
      @write_ok = true
    end
    def camera=(c)
      @camera_writes << c
      @camera = c
    end
    def write_image(filename:, width:, height:, antialias: nil, compression: nil, transparent: nil)
      @write_calls << { filename: filename, width: width, height: height }
      @rendering_modes_at_write << (@ro ? @ro["RenderMode"] : nil)
      return false unless @write_ok
      File.binwrite(filename, LOOK_PNG_BYTES)
      true
    end
  end

  class FakeModel
    attr_accessor :entities
    attr_reader :rendering_options
    def initialize(view)
      @view = view
      @entities = []
      @rendering_options = { "RenderMode" => 2 }
    end
    def active_view; @view; end
  end

  def setup
    @ro = { "RenderMode" => 2 }
    @camera = Sketchup::Camera.new(Geom::Point3d.new(10.0, 20.0, 30.0),
                                   Geom::Point3d.new(0.0, 0.0, 0.0),
                                   Geom::Vector3d.new(0.0, 0.0, 1.0))
    @view = FakeView.new(@camera, @ro)
    @model = FakeModel.new(@view)
    @model.instance_variable_set(:@rendering_options, @ro)
    Sketchup.active_model = @model
  end

  def teardown
    Sketchup.active_model = nil
  end

  def box(min_in, max_in)
    FakeBox.new(Geom::Point3d.new(*min_in), Geom::Point3d.new(*max_in))
  end

  def stub_visible(b)
    stub_singleton(GE, :visible_bounds) { |_model| b }
  end

  def camera_state(c)
    {
      eye: [c.eye.x, c.eye.y, c.eye.z],
      target: [c.target.x, c.target.y, c.target.z],
      up: [c.up.x, c.up.y, c.up.z],
      perspective: c.perspective?,
      fov: c.fov,
      height: c.height,
    }
  end

  def assert_code(code, params)
    err = assert_raises(SE) { Look.look(params) }
    assert_equal code, err.code, err.message
    err
  end

  # --- validation -----------------------------------------------------------

  def test_unknown_mode_is_refused
    err = assert_code(-32602, { "mode" => "diagonal" })
    assert_includes err.message, "mode"
  end

  def test_unknown_shading_is_refused
    err = assert_code(-32602, { "shading" => "cartoon" })
    assert_includes err.message, "shading"
  end

  def test_max_size_out_of_range_is_refused
    assert_code(-32602, { "max_size" => 199 })
    assert_code(-32602, { "max_size" => 2001 })
    assert_code(-32602, { "max_size" => "800" })
  end

  def test_views_only_valid_with_angles
    err = assert_code(-32602, { "mode" => "viewport", "views" => ["front"] })
    assert_includes err.message, "views"
    assert_code(-32602, { "mode" => "plan", "views" => ["front"] })
  end

  def test_unknown_view_name_is_refused
    err = assert_code(-32602, { "mode" => "angles", "views" => ["diagonal"] })
    assert_includes err.message, "views[0]"
  end

  def test_views_must_be_non_empty_and_at_most_six
    assert_code(-32602, { "mode" => "angles", "views" => [] })
    assert_code(-32602, { "mode" => "angles",
                          "views" => %w[front back left right top bottom three_quarter] })
  end

  def test_distance_only_valid_with_angles_and_positive
    assert_code(-32602, { "mode" => "plan", "distance" => 1000 })
    assert_code(-32602, { "mode" => "angles", "distance" => 0 })
    assert_code(-32602, { "mode" => "angles", "distance" => "far" })
  end

  def test_target_ids_only_valid_with_angles_or_plan
    assert_code(-32602, { "mode" => "viewport", "target_ids" => [1] })
    assert_code(-32602, { "mode" => "angles", "target_ids" => [] })
    assert_code(-32602, { "mode" => "angles", "target_ids" => ["abc"] })
  end

  def test_nothing_visible_is_refused
    stub_visible(box([1.0, 1.0, 1.0], [0.0, 0.0, 0.0])) # inverted = empty
    err = assert_code(-32602, { "mode" => "angles" })
    assert_includes err.message, "nothing to frame"
  end

  def test_2d_camera_refused_for_angles_and_plan_but_allowed_for_viewport
    @camera.define_singleton_method(:is_2d?) { true }
    stub_visible(box([0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
    assert_code(-32602, { "mode" => "angles" })
    assert_code(-32602, { "mode" => "plan" })
    res = Look.look({ "mode" => "viewport" })
    assert_equal 1, res["views"].length
  end

  # --- viewport mode ---------------------------------------------------------

  def test_viewport_defaults_to_one_image_without_touching_camera
    res = Look.look({})
    assert_equal "viewport", res["mode"]
    assert_equal "default", res["shading_used"]
    assert_nil res["bounds_mm"]
    assert_equal 1, res["views"].length
    img = res["views"][0]
    assert_equal "viewport", img["view"]
    assert_equal 768, img["width"]
    assert_equal 432, img["height"]
    assert_equal LOOK_PNG_BYTES, Base64.strict_decode64(img["png_base64"])
    assert_equal 768, @view.write_calls[0][:width]
    assert_empty @view.camera_writes
  end

  def test_viewport_applies_shading_temporarily_and_restores_it
    res = Look.look({ "shading" => "xray" })
    assert_equal "xray", res["shading_used"]
    assert_equal [6], @view.rendering_modes_at_write
    assert_equal 2, @ro["RenderMode"]
    assert_equal({ "RenderMode" => 6 }, Look::SHADING_RO["xray"])
  end

  # --- angles mode -----------------------------------------------------------

  def test_angles_default_views_return_four_images_and_restore_camera
    stub_visible(box([0.0, 0.0, 0.0], [100.0, 200.0, 50.0]))
    before = camera_state(@camera)
    res = Look.look({ "mode" => "angles" })
    assert_equal %w[front right top three_quarter], res["views"].map { |v| v["view"] }
    assert_equal 4, res["views"].length
    # 4 temporary cameras + one restore assignment
    assert_equal 5, @view.camera_writes.length
    assert_equal before, camera_state(@view.camera)
    assert_equal({ "min" => [0.0, 0.0, 0.0], "max" => [2540.0, 5080.0, 1270.0] },
                 { "min" => res["bounds_mm"]["min"].map { |v| v.round(9) },
                   "max" => res["bounds_mm"]["max"].map { |v| v.round(9) } })
  end

  def test_angles_custom_views_direction_and_distance
    stub_visible(box([0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
    res = Look.look({ "mode" => "angles", "views" => ["top", [0, -1, 0.25]],
                      "distance" => 2000.0 })
    names = res["views"].map { |v| v["view"] }
    assert_equal "top", names[0]
    assert_equal "dir[0.0, -1.0, 0.25]", names[1]
    # The second camera sits 2000 mm from the bounds centre (5,5,5 in).
    temp_cam = @view.camera_writes[1]
    dx = temp_cam.eye.x - 5.0
    dy = temp_cam.eye.y - 5.0
    dz = temp_cam.eye.z - 5.0
    assert_in_delta 2000.0 / MM, Math.sqrt(dx * dx + dy * dy + dz * dz), 0.001
  end

  def test_angles_do_not_change_camera_when_write_fails
    stub_visible(box([0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
    before = camera_state(@camera)
    @view.write_ok = false
    err = assert_code(-32000, { "mode" => "angles", "views" => ["front"], "shading" => "shaded" })
    assert_includes err.message, "write_image failed"
    assert_equal before, camera_state(@view.camera)
    assert_equal 2, @ro["RenderMode"]
  end

  def test_angles_restore_rendering_options_after_shading
    stub_visible(box([0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
    Look.look({ "mode" => "angles", "views" => ["front"], "shading" => "wireframe" })
    assert_equal [0], @view.rendering_modes_at_write
    assert_equal 2, @ro["RenderMode"]
  end

  # --- plan mode -------------------------------------------------------------

  def test_plan_returns_orthographic_top_view_and_restores_camera
    stub_visible(box([0.0, 0.0, 0.0], [100.0, 50.0, 20.0]))
    before = camera_state(@camera)
    res = Look.look({ "mode" => "plan" })
    assert_equal ["plan"], res["views"].map { |v| v["view"] }
    plan_cam = @view.camera_writes[0]
    assert_equal false, plan_cam.perspective?
    assert_equal [0.0, 1.0, 0.0], [plan_cam.up.x, plan_cam.up.y, plan_cam.up.z]
    assert_equal before, camera_state(@view.camera)
    assert_equal 2, @view.camera_writes.length
  end

  # --- scene_views mode ------------------------------------------------------

  def test_scene_views_returns_three_angles_plus_plan_and_restores_camera
    stub_visible(box([0.0, 0.0, 0.0], [100.0, 50.0, 20.0]))
    before = camera_state(@camera)
    res = Look.look({ "mode" => "scene_views" })
    assert_equal %w[iso front right plan], res["views"].map { |v| v["view"] }
    assert_equal 4, res["views"].length
    # 3 angle cameras + 1 plan camera + one restore assignment
    assert_equal 5, @view.camera_writes.length
    assert_equal before, camera_state(@view.camera)
  end

  def test_scene_views_accepts_distance_and_target_ids
    stub_visible(box([0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
    res = Look.look({ "mode" => "scene_views", "distance" => 2000.0 })
    assert_equal %w[iso front right plan], res["views"].map { |v| v["view"] }
    temp_cam = @view.camera_writes[0]
    dx = temp_cam.eye.x - 5.0
    dy = temp_cam.eye.y - 5.0
    dz = temp_cam.eye.z - 5.0
    assert_in_delta 2000.0 / MM, Math.sqrt(dx * dx + dy * dy + dz * dz), 0.001
    assert_code(-32602, { "mode" => "scene_views", "views" => ["front"] })
  end

  # --- target_ids ------------------------------------------------------------

  def test_target_ids_union_world_boxes_frames_the_union
    e1 = Object.new
    e2 = Object.new
    stub_singleton(EH, :find_deep!) { |id| id == 1 ? e1 : e2 }
    stub_singleton(F, :world_bbox_mm) do |entity|
      if entity.equal?(e1)
        { "min" => [0.0, 0.0, 0.0], "max" => [1000.0, 1000.0, 500.0] }
      else
        { "min" => [500.0, -500.0, 0.0], "max" => [1500.0, 500.0, 1000.0] }
      end
    end
    res = Look.look({ "mode" => "plan", "target_ids" => [1, 2] })
    assert_equal [0.0, -500.0, 0.0], res["bounds_mm"]["min"]
    assert_equal [1500.0, 1000.0, 1000.0], res["bounds_mm"]["max"]
    assert_equal ["plan"], res["views"].map { |v| v["view"] }
  end

  def test_target_ids_without_geometry_are_refused
    stub_singleton(EH, :find_deep!) { |_id| Object.new }
    stub_singleton(F, :world_bbox_mm) { |_entity| nil }
    err = assert_code(-32602, { "mode" => "angles", "target_ids" => [1] })
    assert_includes err.message, "no geometry"
  end
end
