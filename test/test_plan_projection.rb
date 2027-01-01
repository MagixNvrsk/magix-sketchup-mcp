# test/test_plan_projection.rb
#
# Behavioural tests for MCPforSketchUp::Handlers::Plan.export_plan_projection
# and for reading .json exports with Export.read_export_file.
#
# The model is a duck-typed fake: every coordinate is constructed in mm and
# converted to SketchUp inches, so JSON coordinates can be compared with the
# intended millimetres. No live SketchUp process is needed.
require "minitest/autorun"
require "json"
require "base64"
require "tmpdir"
require "fileutils"

require_relative "support/singleton_stubs"

# --- minimal SketchUp / Geom stubs (same shapes as test_view.rb) --------------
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
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/plan"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/export"

class TestPlanProjection < Minitest::Test
  include SingletonStubs

  Plan = MCPforSketchUp::Handlers::Plan
  Export = MCPforSketchUp::Handlers::Export
  Frames = MCPforSketchUp::Helpers::Frames
  SE = MCPforSketchUp::Core::StructuredError
  MM = 25.4

  # ----- fakes ---------------------------------------------------------------

  class Pos3
    attr_reader :x, :y, :z
    def initialize(x, y, z); @x, @y, @z = x, y, z; end
  end

  class FakeVertex
    attr_reader :position
    def initialize(p); @position = Pos3.new(p[0], p[1], p[2]); end
  end

  class FakeLoop
    attr_reader :vertices
    def initialize(points, outer)
      @vertices = points.map { |p| FakeVertex.new(p) }
      @outer = outer
    end
    def outer?; @outer; end
  end

  class FakeMaterial
    attr_reader :name
    def initialize(name); @name = name; end
  end

  class FakeFace < Sketchup::Face
    attr_accessor :entityID, :persistent_id, :layer, :normal, :material, :back_material,
                  :outer_loop, :loops, :hidden_flag
    def hidden?; !!@hidden_flag; end
  end

  class FakeEdge < Sketchup::Edge
    attr_accessor :entityID, :persistent_id, :layer, :material, :vertices,
                  :soft_flag, :smooth_flag, :hidden_flag
    def hidden?; !!@hidden_flag; end
    def soft?; !!@soft_flag; end
    def smooth?; !!@smooth_flag; end
  end

  class FakeDefinition
    attr_accessor :name, :entities, :instances
    def initialize(name, entities = [], instances = [])
      @name = name
      @entities = entities
      @instances = instances
    end
  end

  class FakeGroup < Sketchup::Group
    attr_accessor :name, :entityID, :persistent_id, :layer, :transformation, :entities,
                  :definition, :hidden_flag, :locked_flag
    def hidden?; !!@hidden_flag; end
    def locked?; !!@locked_flag; end
  end

  class FakeComponentInstance < Sketchup::ComponentInstance
    attr_accessor :name, :entityID, :persistent_id, :layer, :transformation, :definition,
                  :hidden_flag, :locked_flag
    def hidden?; !!@hidden_flag; end
    def locked?; !!@locked_flag; end
  end

  class FakeLayer
    attr_accessor :name, :visible_flag, :folder, :entityID
    def initialize(name, visible = true, id = nil)
      @name = name; @visible_flag = visible; @entityID = id
    end
    def visible?; !!@visible_flag; end
  end

  class FakeFolder
    attr_accessor :name, :visible_flag, :folder, :folders, :layers, :entityID
    def initialize(name, visible = true, id = nil)
      @name = name; @visible_flag = visible; @entityID = id
      @folders = []; @layers = []
    end
    def visible?; !!@visible_flag; end
  end

  class FakeLayers
    attr_reader :folders
    def initialize(layers, folders)
      @layers = layers
      @folders = folders
    end
    def to_a; @layers; end
    def each(&b); @layers.each(&b); end
  end

  class FakeSectionPlane < Sketchup::SectionPlane
    def active?; true; end
  end

  class FakeView
    attr_reader :camera_writes, :write_calls
    attr_accessor :write_ok
    def initialize(camera)
      @camera = camera
      @camera_writes = []
      @write_calls = []
      @write_ok = true
    end
    def camera; @camera; end
    def camera=(c)
      @camera = c
      @camera_writes << c
    end
    def write_image(filename:, width:, height:, antialias: true, transparent: false)
      @write_calls << { filename: filename, width: width, height: height }
      return false unless @write_ok
      data = "\x89PNG\r\n\x1A\n".b + [13].pack("N") + "IHDR".b +
             [width, height].pack("NN") + [8, 0, 0, 0, 0].pack("C5") + [0].pack("N")
      File.binwrite(filename, data)
      true
    end
    def camera_state
      c = @camera
      {
        eye: [c.eye.x, c.eye.y, c.eye.z],
        target: [c.target.x, c.target.y, c.target.z],
        up: [c.up.x, c.up.y, c.up.z],
        perspective: c.perspective?,
        fov: c.fov,
        height: c.height
      }
    end
  end

  class FakeModel
    attr_accessor :entities, :layers, :path, :title, :rendering_options, :active_view
    def initialize
      @entities = []
      @layers = FakeLayers.new([], [])
      @path = "C:/models/plan_test.skp"
      @title = "plan_test"
      @modified = false
      @rendering_options = { "RenderMode" => 2 }
    end
    def modified?; @modified; end
    def mutate_modified!; @modified = true; end
  end

  # ----- helpers -------------------------------------------------------------

  def setup
    @tmp = Dir.mktmpdir("plan_projection_test_")
    @stub_mark = stub_mark
    dir = @tmp
    stub_singleton(Plan, :export_dir) { dir }
    @model = build_house_model
    Sketchup.active_model = @model
  end

  def teardown
    Sketchup.active_model = nil
    restore_stubs(@stub_mark)
    FileUtils.remove_entry(@tmp) if @tmp && File.directory?(@tmp)
  end

  def inch(mm)
    mm / MM
  end

  def lpt(x_mm, y_mm, z_mm)
    [inch(x_mm), inch(y_mm), inch(z_mm)]
  end

  def trans_mm(dx, dy, dz)
    Frames.translation(inch(dx), inch(dy), inch(dz))
  end

  def rot_z(deg)
    Frames.rotation([0.0, 0.0, 0.0], 2, deg)
  end

  def scale_mat(sx, sy, sz)
    Frames.scaling([0.0, 0.0, 0.0], sx, sy, sz)
  end

  def make_face(id:, outer:, holes: [], layer:, normal: [0, 0, 1], hidden: false,
                material: nil, back_material: nil, z: 0.0, xy: :mm)
    f = FakeFace.new
    f.entityID = id
    f.persistent_id = id + 900_000
    f.layer = layer
    f.hidden_flag = hidden
    f.material = material ? FakeMaterial.new(material) : nil
    f.back_material = back_material ? FakeMaterial.new(back_material) : nil
    n = Geom::Vector3d.new(normal[0], normal[1], normal[2])
    f.normal = n
    conv = lambda do |pt|
      if xy == :mm
        lpt(pt[0], pt[1], pt[2] || z)
      else
        [pt[0], pt[1], pt[2] || z]
      end
    end
    outer_pts = outer.map { |p| conv.call(p) }
    f.outer_loop = FakeLoop.new(outer_pts, true)
    loops = [f.outer_loop]
    holes.each do |h|
      loops << FakeLoop.new(h.map { |p| conv.call(p) }, false)
    end
    f.loops = loops
    f
  end

  def make_edge(id:, p1:, p2:, layer:, hidden: false, soft: false, smooth: false)
    e = FakeEdge.new
    e.entityID = id
    e.persistent_id = id + 900_000
    e.layer = layer
    e.hidden_flag = hidden
    e.soft_flag = soft
    e.smooth_flag = smooth
    e.vertices = [FakeVertex.new(lpt(p1[0], p1[1], p1[2])),
                  FakeVertex.new(lpt(p2[0], p2[1], p2[2]))]
    e
  end

  def make_group(id:, name:, layer:, entities:, transform: Frames::IDENTITY,
                 hidden: false, locked: false)
    g = FakeGroup.new
    g.name = name
    g.entityID = id
    g.persistent_id = id + 700_000
    g.layer = layer
    g.transformation = FakeTransformation.new(transform)
    g.hidden_flag = hidden
    g.locked_flag = locked
    g.entities = entities
    g.definition = FakeDefinition.new("Group##{id}", entities, [g])
    g
  end

  class FakeTransformation
    def initialize(m); @m = m; end
    def to_a; @m; end
  end

  def make_component(id:, name:, layer:, definition:, transform:,
                     hidden: false, locked: false)
    c = FakeComponentInstance.new
    c.name = name
    c.entityID = id
    c.persistent_id = id + 700_000
    c.layer = layer
    c.transformation = FakeTransformation.new(transform)
    c.hidden_flag = hidden
    c.locked_flag = locked
    c.definition = definition
    definition.instances << c
    c
  end

  # Builds a multi-storey fake model with tag folders, hidden things, shared
  # components, rotations, mirroring, a face with a hole and degenerate items.
  def build_house_model
    model = FakeModel.new

    layer0 = FakeLayer.new("Layer0", true, 1)
    walls = FakeLayer.new("Walls", true, 2)
    partitions = FakeLayer.new("Partitions", true, 3)
    furniture = FakeLayer.new("Furniture", true, 4)
    hidden_tag = FakeLayer.new("HiddenTag", false, 5)

    structure = FakeFolder.new("Structure", true, 11)
    envelope = FakeFolder.new("Envelope", true, 12)
    hidden_folder = FakeFolder.new("HiddenFolder", false, 13)
    inner = FakeFolder.new("Inner", true, 14)

    envelope.folder = structure
    structure.folders << envelope
    walls.folder = envelope
    envelope.layers << walls

    inner.folder = hidden_folder
    hidden_folder.folders << inner
    partitions.folder = inner
    inner.layers << partitions

    model.layers = FakeLayers.new([layer0, walls, partitions, furniture, hidden_tag],
                                  [structure, hidden_folder])

    # Room (tag Walls) with a floor face that has a hole and a locked cabinet.
    floor = make_face(
      id: 110, layer: layer0, z: 0.0,
      outer: [[0, 0, 0], [0, 800, 0], [1000, 800, 0], [1000, 0, 0]],  # CW input
      holes: [[[200, 200, 0], [400, 200, 0], [400, 400, 0], [200, 400, 0]]], # CCW input
      normal: [0, 0, 1], material: "Oak", back_material: "BackOak"
    )
    cabinet_face = make_face(id: 111, layer: layer0, z: 0.0,
                             outer: [[0, 0, 0], [300, 0, 0], [300, 300, 0], [0, 300, 0]])
    cabinet = make_group(id: 103, name: "Cabinet", layer: furniture,
                         entities: [cabinet_face], transform: trans_mm(50, 50, 0),
                         locked: true)
    room = make_group(id: 101, name: "Room", layer: walls,
                      entities: [floor, cabinet], transform: trans_mm(1000, 2000, 0))
    model.entities << room

    # Rotated triangular gable: vertex-based bbox differs from a rotated AABB.
    triangle = make_face(id: 120, layer: walls, z: 0.0,
                         outer: [[0, 0, 0], [1000, 0, 0], [1000, 200, 0]])
    gable = make_group(id: 105, name: "RotatedGable", layer: walls,
                       entities: [triangle], transform: rot_z(45.0))
    model.entities << gable

    # Shared component definition placed twice (translation and 90 deg rotation).
    chair_def = FakeDefinition.new("Chair", [], [])
    chair_face = make_face(id: 130, layer: furniture, z: 0.0,
                           outer: [[0, 0, 0], [400, 0, 0], [400, 200, 0], [0, 200, 0]])
    chair_def.entities << chair_face
    chair_a = make_component(id: 201, name: "", layer: furniture, definition: chair_def,
                             transform: trans_mm(4000, 0, 0))
    chair_b = make_component(id: 202, name: "", layer: furniture, definition: chair_def,
                             transform: Frames.multiply(trans_mm(3000, 0, 0), rot_z(90.0)))
    model.entities << chair_a
    model.entities << chair_b

    # Mirrored component: local x 0..1000 becomes world x 5000-1000..5000.
    mirror_def = FakeDefinition.new("MirrorPanel", [], [])
    mirror_face = make_face(id: 140, layer: layer0, z: 0.0,
                            outer: [[0, 0, 0], [1000, 0, 0], [1000, 500, 0], [0, 500, 0]])
    mirror_def.entities << mirror_face
    mirror = make_component(
      id: 301, name: "MirrorPanel", layer: walls, definition: mirror_def,
      transform: Frames.multiply(trans_mm(5000, 3000, 0), scale_mat(-1.0, 1.0, 1.0))
    )
    model.entities << mirror

    # Hidden items: hidden entity, hidden tag, hidden ancestor tag folder.
    hidden_face = make_face(id: 150, layer: layer0, outer: [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]])
    hidden_box = make_group(id: 401, name: "HiddenBox", layer: walls,
                            entities: [hidden_face], transform: trans_mm(9000, 0, 0),
                            hidden: true)
    model.entities << hidden_box

    hidden_tag_face = make_face(id: 151, layer: layer0, outer: [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]])
    hidden_tagged = make_group(id: 402, name: "HiddenTagged", layer: hidden_tag,
                               entities: [hidden_tag_face], transform: trans_mm(9000, 2000, 0))
    model.entities << hidden_tagged

    partition_face = make_face(id: 152, layer: layer0, z: 0.0,
                               outer: [[0, 0, 0], [300, 0, 0], [300, 300, 0], [0, 300, 0]])
    partition = make_group(id: 403, name: "Partition", layer: partitions,
                           entities: [partition_face], transform: trans_mm(0, 0, 500))
    model.entities << partition

    # ZBox: faces at z = 0, 550, 1000; vertical faces and vertical edges are
    # degenerate in the top-view projection.
    z_ents = []
    z_ents << make_face(id: 160, layer: layer0, z: 0.0,
                        outer: [[0, 0, 0], [400, 0, 0], [400, 400, 0], [0, 400, 0]], normal: [0, 0, 1])
    z_ents << make_face(id: 161, layer: layer0, z: 1000.0,
                        outer: [[0, 0, 1000], [400, 0, 1000], [400, 400, 1000], [0, 400, 1000]],
                        normal: [0, 0, 1])
    z_ents << make_face(id: 162, layer: layer0, z: 550.0,
                        outer: [[100, 100, 550], [300, 100, 550], [300, 300, 550], [100, 300, 550]],
                        normal: [0, 0, 1])
    # four vertical side faces (zero projected area)
    [[0, 0, 400, 0], [400, 0, 400, 400], [400, 400, 0, 400], [0, 400, 0, 0]].each_with_index do |q, i|
      x1, y1, x2, y2 = q
      z_ents << make_face(
        id: 170 + i, layer: layer0, normal: [0, 1, 0],
        outer: [[x1, y1, 0], [x2, y2, 0], [x2, y2, 1000], [x1, y1, 1000]]
      )
    end
    # edges: bottom, top, shelf, four vertical (degenerate) edges
    z_ents << make_edge(id: 180, layer: layer0, p1: [0, 0, 0], p2: [400, 0, 0])
    z_ents << make_edge(id: 181, layer: layer0, p1: [0, 0, 1000], p2: [400, 0, 1000])
    z_ents << make_edge(id: 182, layer: layer0, p1: [100, 100, 550], p2: [300, 100, 550], soft: true)
    z_ents << make_edge(id: 183, layer: layer0, p1: [0, 0, 0], p2: [0, 0, 1000])
    z_ents << make_edge(id: 184, layer: layer0, p1: [400, 0, 0], p2: [400, 0, 1000])
    z_ents << make_edge(id: 185, layer: layer0, p1: [400, 400, 0], p2: [400, 400, 1000])
    z_ents << make_edge(id: 186, layer: layer0, p1: [0, 400, 0], p2: [0, 400, 1000])
    # sloped edge: non-degenerate in projection with a Z extent crossing the range
    z_ents << make_edge(id: 187, layer: layer0, p1: [0, 0, 0], p2: [200, 0, 1000])
    zbox = make_group(id: 501, name: "ZBox", layer: furniture,
                      entities: z_ents, transform: trans_mm(6000, 0, 0))
    model.entities << zbox

    model
  end

  def call_plan(params = {})
    Plan.export_plan_projection(params)
  end

  def json_of(res)
    entry = res["files"].find { |f| f["format"] == "json" }
    JSON.parse(File.read(entry["path"]))
  end

  def json_entry(res)
    res["files"].find { |f| f["format"] == "json" }
  end

  def container_by_id(doc, id)
    doc["containers"].find { |c| c["entityID"] == id }
  end

  # ----- structure, visibility and tags --------------------------------------

  def test_json_root_and_effective_visibility
    res = call_plan({})
    assert_equal true, res["ok"]
    assert_equal "json", res["format"]
    assert_equal "sketchup-plan-projection/1", res["schema"]
    entry = json_entry(res)
    assert_equal "json", entry["format"]
    assert_equal File.size(entry["path"]), entry["bytes"]
    assert_equal Digest::SHA256.hexdigest(File.binread(entry["path"])), entry["sha256"]
    assert_equal false, res["truncated"]

    doc = json_of(res)
    assert_equal "sketchup-plan-projection/1", doc["schema"]
    assert_equal "mm", doc["units"]
    assert_equal "top", doc["projection"]["view"]
    assert_equal [0.0, 0.0, -1.0], doc["projection"]["normal"]
    assert_equal [1.0, 0.0, 0.0], doc["projection"]["right"]
    assert_equal [0.0, 1.0, 0.0], doc["projection"]["up"]
    assert_equal "mm", doc["projection"]["units"]
    assert_equal "right-handed", doc["projection"]["handedness"]
    assert_equal "C:/models/plan_test.skp", doc["source"]["model_path"]
    assert_equal "27.0.test", doc["source"]["sketchup_version"]
    assert_equal false, doc["source"]["model_modified"]
    assert_includes doc["projection"]["loop_rule"], "counter-clockwise"
    refute_nil doc["filters"]["z_range_semantics"]

    # tags and folders: own and effective visibility, nested paths
    folders = doc["tags"]["folders"].each_with_object({}) { |f, h| h[f["path"]] = f }
    tags = doc["tags"]["tags"].each_with_object({}) { |t, h| h[t["name"]] = t }
    assert_equal({ "name" => "Structure", "path" => "Structure",
                   "own_visible" => true, "effective_visible" => true }, folders["Structure"])
    assert_equal true, folders["Structure/Envelope"]["effective_visible"]
    assert_equal false, folders["HiddenFolder"]["own_visible"]
    assert_equal false, folders["HiddenFolder"]["effective_visible"]
    assert_equal true, folders["HiddenFolder/Inner"]["own_visible"]
    assert_equal false, folders["HiddenFolder/Inner"]["effective_visible"]
    assert_equal "Structure/Envelope/Walls", tags["Walls"]["path"]
    assert_equal true, tags["Walls"]["own_visible"]
    assert_equal true, tags["Walls"]["effective_visible"]
    assert_equal true, tags["Partitions"]["own_visible"]
    assert_equal false, tags["Partitions"]["effective_visible"]
    assert_equal false, tags["HiddenTag"]["own_visible"]
    assert_equal false, tags["HiddenTag"]["effective_visible"]

    # only effectively visible containers: hidden, hidden-tag and hidden-folder
    # containers are absent
    ids = doc["containers"].map { |c| c["entityID"] }
    assert_equal [101, 103, 105, 201, 202, 301, 501], ids
    skipped = doc["containers"].map { |c| c["entityID"] }
    refute_includes skipped, 401
    refute_includes skipped, 402
    refute_includes skipped, 403

    assert_equal 7, doc["stats"]["containers"]
    assert_equal 3, doc["stats"]["containers_skipped_hidden"]
    assert_equal 9, doc["stats"]["faces"]
    assert_equal 4, doc["stats"]["edges"]
    assert_equal 4, doc["stats"]["degenerate_faces"]
    assert_equal 4, doc["stats"]["degenerate_edges"]
    assert_equal true, doc["stats"]["geometry_extracted"]

    room = container_by_id(doc, 101)
    assert_equal "Room", room["path"]
    assert_equal [101], room["path_ids"]
    assert_equal 1, room["depth"]
    assert_equal "group", room["type"]
    assert_equal "Walls", room["tag"]
    assert_equal "Structure/Envelope/Walls", room["tag_path"]
    assert_equal true, room["visible"]
    assert_equal false, room["hidden"]
    assert_empty room["hidden_reasons"]
    assert_equal false, room["locked"]
    assert_equal 700_101, room["persistent_id"]
    assert_equal [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0,
                  1000.0, 2000.0, 0.0, 1.0], room["world_matrix"]
    assert_equal({ "min" => [1000.0, 2000.0, 0.0], "max" => [2000.0, 2800.0, 0.0] },
                 room["world_bbox_mm"])
    assert_equal({ "min" => [1000.0, 2000.0], "max" => [2000.0, 2800.0] },
                 room["projected_bbox_mm"])

    cabinet = container_by_id(doc, 103)
    assert_equal "Room / Cabinet", cabinet["path"]
    assert_equal [101, 103], cabinet["path_ids"]
    assert_equal 2, cabinet["depth"]
    assert_equal true, cabinet["locked"]
    assert_equal true, cabinet["visible"]
    assert_equal({ "min" => [1050.0, 2050.0, 0.0], "max" => [1350.0, 2350.0, 0.0] },
                 cabinet["world_bbox_mm"])
  end

  def test_face_loops_orientation_normal_and_material
    doc = json_of(call_plan({}))
    room = container_by_id(doc, 101)
    floor = room["faces"].find { |f| f["entityID"] == 110 }
    refute_nil floor
    assert_equal "Layer0", floor["tag"]
    assert_equal "Oak", floor["material"]
    assert_equal "BackOak", floor["back_material"]
    assert_equal [0.0, 0.0, 1.0], floor["normal"]
    assert_equal "up", floor["facing"]
    assert_equal true, floor["visible"]
    assert_equal false, floor["hidden"]
    assert_empty floor["hidden_reasons"]

    # outer loop normalised CCW even though the input was clockwise
    assert_operator Plan.signed_area(floor["outer"]), :>, 0.0
    # hole loop normalised CW even though the input was CCW
    assert_equal 1, floor["holes"].length
    assert_operator Plan.signed_area(floor["holes"][0]), :<, 0.0

    # world loops keep the same order as projected loops and are in mm
    assert_equal floor["outer"].length, floor["outer_world"].length
    floor["outer_world"].zip(floor["outer"]).each do |w, p|
      assert_in_delta w[0], p[0], 0.001
      assert_in_delta w[1], p[1], 0.001
    end
    assert_equal [1000.0, 2000.0, 0.0], floor["outer_world"].min
    assert_equal [2000.0, 2800.0, 0.0], floor["outer_world"].max
    # world loop orientation matches the projected loop orientation
    world_xy = floor["outer_world"].map { |p| [p[0], p[1]] }
    assert_operator Plan.signed_area(world_xy), :>, 0.0
    hole_xy = floor["holes_world"][0].map { |p| [p[0], p[1]] }
    assert_operator Plan.signed_area(hole_xy), :<, 0.0

    # each face record only lists visible geometry; degenerate vertical faces
    # are absent from the faces list
    all_faces = doc["containers"].flat_map { |c| c["faces"] }
    assert_equal 9, all_faces.length
    assert_empty all_faces.select { |f| f["entityID"].to_i.between?(170, 173) }
  end

  def test_vertex_based_bbox_for_rotated_triangle_and_mirrored_component
    doc = json_of(call_plan({}))
    gable = container_by_id(doc, 105)
    # Rotated triangle vertices: (0,0), (707.107,707.107), (565.685,848.528).
    # A rotated AABB would wrongly report min x = -141.421.
    min = gable["projected_bbox_mm"]["min"]
    max = gable["projected_bbox_mm"]["max"]
    assert_in_delta 0.0, min[0], 0.01
    assert_in_delta 0.0, min[1], 0.01
    assert_in_delta 707.107, max[0], 0.01
    assert_in_delta 848.528, max[1], 0.01

    mirror = container_by_id(doc, 301)
    assert_equal({ "min" => [4000.0, 3000.0, 0.0], "max" => [5000.0, 3500.0, 0.0] },
                 mirror["world_bbox_mm"])
    # mirrored matrix: linear part has -1 on X
    m = mirror["world_matrix"]
    assert_equal(-1.0, m[0])
    assert_equal 1.0, m[5]
    face = mirror["faces"][0]
    # outer loop normalised CCW in projection despite the reflection
    assert_operator Plan.signed_area(face["outer"]), :>, 0.0
    assert_equal [0.0, 0.0, 1.0], face["normal"]
  end

  def test_shared_component_definition_is_emitted_per_instance
    doc = json_of(call_plan({}))
    a = container_by_id(doc, 201)
    b = container_by_id(doc, 202)
    refute_nil a
    refute_nil b
    refute_equal a.object_id, b.object_id
    assert_equal [201], a["path_ids"]
    assert_equal [202], b["path_ids"]
    assert_equal "Chair", a["name"]
    assert_equal "Chair", b["name"]
    assert_equal "component", a["type"]
    assert_equal true, a["shared"]
    assert_equal true, b["shared"]
    assert_equal({ "min" => [4000.0, 0.0, 0.0], "max" => [4400.0, 200.0, 0.0] },
                 a["world_bbox_mm"])
    # rotated 90 deg: local x 0..400 becomes world Y 0..400, local y 0..200 -> X -200..0
    assert_equal({ "min" => [2800.0, 0.0, 0.0], "max" => [3000.0, 400.0, 0.0] },
                 b["world_bbox_mm"])
    refute_equal a["world_matrix"], b["world_matrix"]
  end

  def test_include_hidden_adds_flags_and_reasons
    doc = json_of(call_plan("include_hidden" => true))
    hidden_box = container_by_id(doc, 401)
    refute_nil hidden_box
    assert_equal true, hidden_box["hidden"]
    assert_equal false, hidden_box["visible"]
    assert_equal ["entity"], hidden_box["hidden_reasons"]
    face = hidden_box["faces"][0]
    assert_equal false, face["visible"]
    assert_equal ["ancestor"], face["hidden_reasons"]
    assert_equal [9000.0, 0.0, 0.0], hidden_box["world_bbox_mm"]["min"]

    hidden_tagged = container_by_id(doc, 402)
    assert_equal false, hidden_tagged["hidden"]
    assert_equal false, hidden_tagged["visible"]
    assert_equal ["tag"], hidden_tagged["hidden_reasons"]

    partition = container_by_id(doc, 403)
    assert_equal false, partition["visible"]
    assert_equal ["tag_folder"], partition["hidden_reasons"]
    assert_equal "Partitions", partition["tag"]
    assert_equal true, doc["stats"]["containers"] >= 10
    assert_equal 0, doc["stats"]["containers_skipped_hidden"]
  end

  # ----- tag_filter ----------------------------------------------------------

  def test_tag_filter_by_folder_selects_descendant_tags_only
    doc = json_of(call_plan("tag_filter" => ["Structure"]))
    assert_equal [101, 103, 105, 301], doc["containers"].map { |c| c["entityID"] }
    assert_equal ["Structure"], doc["filters"]["tag_filter"]
    # whole visible subtree of a selected container comes along (Cabinet is Furniture)
    assert_equal "Furniture", container_by_id(doc, 103)["tag"]
    assert_equal 3, doc["stats"]["containers_skipped_tag_filter"]

    doc2 = json_of(call_plan("tag_filter" => ["Envelope"]))
    assert_equal [101, 103, 105, 301], doc2["containers"].map { |c| c["entityID"] }

    doc3 = json_of(call_plan("tag_filter" => ["Furniture"]))
    # Room (Walls) is not selected but Cabinet (Furniture) inside it is:
    # ancestor omitted, full path kept
    assert_equal [103, 201, 202, 501], doc3["containers"].map { |c| c["entityID"] }
    cab = container_by_id(doc3, 103)
    assert_equal "Room / Cabinet", cab["path"]
    assert_equal [101, 103], cab["path_ids"]
    refute container_by_id(doc3, 101)
    # geometry statistics cover only the included containers: ZBox contributes
    # its 4 vertical (degenerate) faces and 4 vertical edges, the filtered-out
    # containers contribute nothing
    assert_equal 4, doc3["stats"]["degenerate_faces"]
    assert_equal 4, doc3["stats"]["degenerate_edges"]
    assert_equal 0, doc["stats"]["degenerate_faces"]
    assert_equal 0, doc["stats"]["degenerate_edges"]
  end

  def test_tag_filter_never_revives_hidden_tags_or_entities
    # Walls matches HiddenBox too, but HiddenBox is hidden: not revived.
    doc = json_of(call_plan("tag_filter" => ["Walls"]))
    assert_equal [101, 103, 105, 301], doc["containers"].map { |c| c["entityID"] }
    refute container_by_id(doc, 401)

    # Inner is a tag folder whose parent HiddenFolder is invisible: the tag
    # Partitions is effectively hidden, so the filter yields nothing.
    inner_doc = json_of(call_plan("tag_filter" => ["Inner"]))
    assert_empty inner_doc["containers"]
    assert_equal 0, inner_doc["stats"]["containers"]

    # Same with include_hidden: selected, but flagged hidden by its tag folder.
    hidden_doc = json_of(call_plan("tag_filter" => ["Inner"], "include_hidden" => true))
    assert_equal [403], hidden_doc["containers"].map { |c| c["entityID"] }
    part = hidden_doc["containers"][0]
    assert_equal false, part["visible"]
    assert_equal ["tag_folder"], part["hidden_reasons"]
  end

  def test_tag_filter_validation
    err = assert_raises(SE) { call_plan("tag_filter" => ["NoSuchTag"]) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "NoSuchTag"
    err = assert_raises(SE) { call_plan("tag_filter" => []) }
    assert_equal(-32602, err.code)
    err = assert_raises(SE) { call_plan("tag_filter" => "Walls") }
    assert_equal(-32602, err.code)
  end

  # ----- z_range_mm, containers detail, max_entities, determinism -------------

  def test_z_range_filters_elements_by_intersection_without_clipping
    doc = json_of(call_plan("z_range_mm" => [500.0, 600.0]))
    assert_equal [500.0, 600.0], doc["filters"]["z_range_mm"]
    zbox = container_by_id(doc, 501)
    refute_nil zbox
    # shelf face at z=550 is kept whole; top (1000) and bottom (0) faces are out
    face_ids = zbox["faces"].map { |f| f["entityID"] }
    assert_equal [162], face_ids
    shelf = zbox["faces"][0]
    assert_equal [550.0, 550.0, 550.0, 550.0], shelf["outer_world"].map { |p| p[2] }
    # sloped edge z 0..1000 intersects [500,600] and is listed WHOLE (not clipped);
    # vertical edges (183..186) collapse in projection and count as degenerate.
    sloped = zbox["edges"].find { |e| e["entityID"] == 187 }
    refute_nil sloped
    assert_equal [0.0, 1000.0], sloped["world"].map { |p| p[2] }.sort
    assert_equal 1000.0, sloped["world"][1][2]
    assert_equal 0.0, sloped["world"][0][2]
    # shelf edge kept, bottom/top edges out
    assert_equal [182, 187], zbox["edges"].map { |e| e["entityID"] }
    # skipped counts: top+bottom faces for ZBox plus other faces below 500 mm
    assert_operator doc["stats"]["faces_skipped_z_range"], :>=, 2
    assert_operator doc["stats"]["edges_skipped_z_range"], :>=, 2
    # other groups without geometry in range are omitted by the filter
    refute container_by_id(doc, 201)
    refute container_by_id(doc, 101)
    assert_operator doc["stats"]["containers_skipped_z_range"], :>=, 1

    zbox_bbox = { "min" => [6000.0, 0.0, 0.0], "max" => [6400.0, 400.0, 1000.0] }
    assert_equal zbox_bbox, zbox["world_bbox_mm"]

    containers_doc = json_of(call_plan("detail" => "containers", "z_range_mm" => [500.0, 600.0]))
    cz = container_by_id(containers_doc, 501)
    refute_nil cz
    assert_equal zbox_bbox, cz["world_bbox_mm"]
    assert_equal [zbox["projected_bbox_mm"]], [cz["projected_bbox_mm"]]
    assert_equal [500.0, 600.0], containers_doc["filters"]["z_range_mm"]
  end

  def test_z_range_validation
    [[500], "x", [600.0, 500.0], [1.0, nil], [1.0, 2.0, 3.0]].each do |bad|
      err = assert_raises(SE) { call_plan("z_range_mm" => bad) }
      assert_equal(-32602, err.code, "bad z_range #{bad.inspect}")
    end
  end

  def test_detail_containers_has_no_polygons
    doc = json_of(call_plan("detail" => "containers"))
    assert_equal "containers", doc["filters"]["detail"]
    assert_equal false, doc["stats"]["geometry_extracted"]
    assert_equal 0, doc["stats"]["faces"]
    assert_equal 0, doc["stats"]["edges"]
    doc["containers"].each do |c|
      refute c.key?("faces"), "containers detail must not include faces"
      refute c.key?("edges"), "containers detail must not include edges"
      refute_nil c["world_bbox_mm"]
      refute_nil c["projected_bbox_mm"]
    end
    assert_equal 7, doc["containers"].length
  end

  def test_max_entities_truncates_and_marks_partial_json
    full = json_of(call_plan({}))
    res = call_plan("max_entities" => 3)
    doc = json_of(res)
    assert_equal true, res["truncated"]
    assert_equal true, doc["truncated"]
    assert_equal 3, doc["containers"].length
    assert_equal full["containers"].first(3).map { |c| c["entityID"] },
                 doc["containers"].map { |c| c["entityID"] }
    assert_equal full["containers"].length - 3, doc["stats"]["containers_omitted"]
    assert_equal 3, doc["stats"]["containers"]
    assert_equal true, json_entry(res)["truncated"]
    assert res["warnings"].any? { |w| w.include?("max_entities") }
    assert doc["warnings"].any? { |w| w.include?("truncated") }

    # invalid values
    [0, -1, 1.5, "3"].each do |bad|
      err = assert_raises(SE) { call_plan("max_entities" => bad) }
      assert_equal(-32602, err.code)
    end
  end

  def test_deterministic_order_and_identical_output
    res1 = call_plan({})
    res2 = call_plan({})
    doc1 = json_of(res1)
    doc2 = json_of(res2)
    assert_equal doc1["containers"].map { |c| c["entityID"] },
                 doc2["containers"].map { |c| c["entityID"] }
    ids = doc1["containers"].map { |c| c["entityID"] }
    assert_equal ids.sort, ids, "containers are ordered by entityID (deterministic walk)"

    # same model, same arguments: the JSON file content is byte-identical
    bytes1 = File.binread(json_entry(res1)["path"])
    bytes2 = File.binread(json_entry(res2)["path"])
    assert_equal bytes1, bytes2
    refute_equal json_entry(res1)["path"], json_entry(res2)["path"],
                 "each call writes its own timestamped file"
  end

  def test_parameter_validation
    [
      { "format" => "svg" },
      { "detail" => "faces" },
      { "include_hidden" => "yes" },
      { "width" => 15 },
      { "width" => 16385 },
      { "height" => 0 },
      { "width" => 100.5 },
    ].each do |bad|
      err = assert_raises(SE) { call_plan(bad) }
      assert_equal(-32602, err.code, "params #{bad.inspect}")
    end
  end

  # ----- read-only model state and JSON reading ------------------------------

  def test_json_call_does_not_change_model_tags_camera_or_modified
    state_before = model_state
    assert_equal false, @model.modified?
    res = call_plan({})
    assert_equal "json", res["format"]
    assert_equal state_before, model_state
    assert_equal false, @model.modified?
    assert_nil @model.active_view
  end

  def model_state
    layers = @model.layers.to_a.map { |l| [l.name, l.visible?] }
    folders = []
    walk = lambda do |fs|
      fs.each do |f|
        folders << [f.name, f.visible?]
        walk.call(f.folders)
      end
    end
    walk.call(@model.layers.folders)
    [layers, folders]
  end

  def test_json_file_reads_back_through_read_export_file
    res = call_plan({})
    path = json_entry(res)["path"]
    read = Export.read_export_file("path" => path)
    assert_equal "json", read["format"]
    assert_equal File.size(path), read["size"]
    assert_equal "base64", read["encoding"]
    decoded = Base64.strict_decode64(read["base64"])
    assert_equal File.binread(path), decoded
    parsed = JSON.parse(decoded)
    assert_equal "sketchup-plan-projection/1", parsed["schema"]

    # limits and extension checks still apply to .json
    large = File.join(@tmp, "large.json")
    File.write(large, "x" * 100)
    err = assert_raises(SE) { Export.read_export_file("path" => large, "max_bytes" => 10) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "too large"
    tricky = File.join(@tmp, "plan.json.exe")
    File.write(tricky, "x")
    err = assert_raises(SE) { Export.read_export_file("path" => tricky) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "unsupported export file format"
    txt = File.join(@tmp, "plan.txt")
    File.write(txt, "{}")
    err = assert_raises(SE) { Export.read_export_file("path" => txt) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "unsupported export file format"
    directory = File.join(@tmp, "dir.json")
    Dir.mkdir(directory)
    err = assert_raises(SE) { Export.read_export_file("path" => directory) }
    assert_equal(-32602, err.code)
    # uppercase extension is accepted, export() itself still rejects json
    upper = File.join(@tmp, "plan.JSON")
    File.write(upper, '{"ok":true}')
    read_upper = Export.read_export_file("path" => upper)
    assert_equal "json", read_upper["format"]
    err = assert_raises(SE) { Export.export("format" => "json") }
    assert_equal(-32602, err.code)
  end

  # ----- PNG mode ------------------------------------------------------------

  def build_png_model
    model = FakeModel.new
    layer0 = FakeLayer.new("Layer0", true, 1)
    hidden_tag = FakeLayer.new("HiddenTag", false, 2)
    model.layers = FakeLayers.new([layer0, hidden_tag], [])

    face = make_face(id: 10, layer: layer0, z: 0.0,
                     outer: [[0, 0, 0], [1000, 0, 0], [1000, 800, 0], [0, 800, 0]])
    room = make_group(id: 100, name: "Room", layer: layer0, entities: [face],
                      transform: trans_mm(1000, 2000, 0))
    hidden_face = make_face(id: 11, layer: layer0, z: 0.0,
                            outer: [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]])
    hidden = make_group(id: 101, name: "Hidden", layer: layer0, entities: [hidden_face],
                        transform: trans_mm(9000, 0, 0), hidden: true)
    model.entities << room
    model.entities << hidden

    cam = Sketchup::Camera.new(Geom::Point3d.new(inch(10), inch(20), inch(30)),
                               Geom::Point3d.new(0, 0, 0),
                               Geom::Vector3d.new(0, 0, 1))
    cam.perspective = false
    cam.height = inch(777)
    model.active_view = FakeView.new(cam)
    model
  end

  def test_png_orthographic_top_view_and_camera_restore
    model = build_png_model
    Sketchup.active_model = model
    before = model.active_view.camera_state
    res = call_plan("format" => "png", "width" => 320, "height" => 240)
    assert_equal "png", res["format"]
    assert_equal 1, res["files"].length
    png = res["files"][0]
    assert_equal "png", png["format"]
    assert_equal 320, png["width"]
    assert_equal 240, png["height"]
    assert_equal "orthographic_top", png["projection"]
    assert_equal false, png["camera"]["perspective"]
    assert_equal [0.0, 1.0, 0.0], png["camera"]["up"]
    assert_equal 880.0, png["camera"]["height_mm"]
    # bbox only of the effectively visible Room: 1000..2000 x 2000..2800 mm
    assert_equal({ "min" => [1000.0, 2000.0], "max" => [2000.0, 2800.0] },
                 png["frame"]["visible_bbox_mm"])
    assert_equal 40.0, png["frame"]["margin_mm"]
    assert_in_delta 1173.333, png["frame"]["view_width_mm"], 0.01
    assert_in_delta 240.0 / 880.0, png["frame"]["pixels_per_mm"], 0.0001
    assert_equal({ "containers" => 1, "faces" => 1, "edges" => 0 }, png["visible_counts"])
    assert_equal 2, png["render_mode"]
    assert_equal false, png["section_cuts_active"]
    data = File.binread(png["path"])
    assert_equal "\x89PNG\r\n\x1A\n".b, data[0, 8]
    assert_equal "IHDR".b, data[12, 4]
    assert_equal 320, data[16, 4].unpack1("N")
    assert_equal 240, data[20, 4].unpack1("N")
    assert_equal data.bytesize, png["bytes"]
    assert_equal Digest::SHA256.hexdigest(data), png["sha256"]

    # camera restored to the exact initial state (2 assignments: set + restore)
    assert_equal 2, model.active_view.camera_writes.length
    assert_equal before, model.active_view.camera_state
    assert_equal false, model.modified?
    assert_equal [["Layer0", true], ["HiddenTag", false]],
                 model.layers.to_a.map { |l| [l.name, l.visible?] }
  end

  def test_png_restores_perspective_camera_height
    model = build_png_model
    cam = Sketchup::Camera.new(Geom::Point3d.new(inch(10), inch(20), inch(30)),
                               Geom::Point3d.new(0, 0, 0),
                               Geom::Vector3d.new(0, 0, 1))
    cam.perspective = true
    cam.fov = 35.0
    cam.height = inch(133)
    model.active_view = FakeView.new(cam)
    Sketchup.active_model = model
    before = model.active_view.camera_state
    res = call_plan("format" => "png", "width" => 320, "height" => 240)
    assert_equal "png", res["files"][0]["format"]
    assert_equal true, model.active_view.camera.perspective?
    assert_equal inch(133), model.active_view.camera.height
    assert_equal before, model.active_view.camera_state
    assert_equal 2, model.active_view.camera_writes.length
  end

  def test_png_reads_render_mode_and_warns_about_active_section_plane
    model = build_png_model
    model.entities << FakeSectionPlane.new
    model.rendering_options = { "RenderMode" => 1 }
    Sketchup.active_model = model
    res = call_plan("format" => "png", "width" => 320, "height" => 240)
    png = res["files"][0]
    assert_equal 1, png["render_mode"]
    assert_equal true, png["section_cuts_active"]
    assert png["warnings"].any? { |w| w.include?("section plane") }
    assert res["warnings"].any? { |w| w.include?("section-clipped") }
  end

  def test_png_refuses_2d_camera_without_touching_view
    model = build_png_model
    cam = model.active_view.camera
    def cam.is_2d?; true; end
    Sketchup.active_model = model
    err = assert_raises(SE) { call_plan("format" => "png") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "2D"
    assert_empty model.active_view.camera_writes
  end

  def test_png_write_failure_restores_camera_and_removes_file
    model = build_png_model
    Sketchup.active_model = model
    before = model.active_view.camera_state
    model.active_view.write_ok = false
    err = assert_raises(SE) { call_plan("format" => "png") }
    assert_equal(-32603, err.code)
    assert_equal 2, model.active_view.camera_writes.length
    assert_equal before, model.active_view.camera_state
    leftovers = Dir[File.join(@tmp, "sketchup_plan_*.png")]
    assert_empty leftovers
  end

  def test_png_requires_visible_geometry
    model = FakeModel.new
    layer = FakeLayer.new("Layer0", true, 1)
    model.layers = FakeLayers.new([layer], [])
    cam = Sketchup::Camera.new(Geom::Point3d.new(0, 0, inch(1000)),
                               Geom::Point3d.new(0, 0, 0), Geom::Vector3d.new(0, 0, 1))
    model.active_view = FakeView.new(cam)
    Sketchup.active_model = model
    err = assert_raises(SE) { call_plan("format" => "png") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "nothing is visible"
  end

  def test_both_validates_before_writing_any_file
    model = build_png_model
    Sketchup.active_model = model
    err = assert_raises(SE) { call_plan("format" => "both", "tag_filter" => ["Nope"]) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "Nope"
    assert_empty Dir[File.join(@tmp, "sketchup_plan_*")]
    assert_empty model.active_view.camera_writes
  end

  def test_both_produces_json_and_png_and_warns_filters_affect_json_only
    model = build_png_model
    Sketchup.active_model = model
    res = call_plan("format" => "both", "tag_filter" => ["Layer0"], "z_range_mm" => [-1000.0, 1000.0],
                    "width" => 64, "height" => 48)
    assert_equal 2, res["files"].length
    json_file = res["files"].find { |f| f["format"] == "json" }
    png_file = res["files"].find { |f| f["format"] == "png" }
    refute_nil json_file
    refute_nil png_file
    assert_equal false, json_file["truncated"]
    assert res["warnings"].any? { |w| w.include?("tag_filter narrows the JSON only") }
    assert res["warnings"].any? { |w| w.include?("z_range_mm narrows the JSON only") }
    assert png_file["warnings"].length >= 2
    # PNG still frames the whole visible model (tags/visibility not changed)
    assert_equal({ "min" => [1000.0, 2000.0], "max" => [2000.0, 2800.0] },
                 png_file["frame"]["visible_bbox_mm"])
    # both files share the same timestamp stamp
    base_json = File.basename(json_file["path"]).sub(".json", "")
    base_png = File.basename(png_file["path"]).sub(".png", "")
    assert_equal base_json, base_png
  end
end
