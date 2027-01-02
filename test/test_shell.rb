# test/test_shell.rb
# Pure geometry and validation tests for shell_entities v2 (no SketchUp).
require "minitest/autorun"

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/loft"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/shell"

class TestShell < Minitest::Test
  S = MCPforSketchUp::Handlers::Shell
  SE = MCPforSketchUp::Core::StructuredError

  def cube_faces_data(x0, y0, z0, w, d, h)
    x1 = x0 + w; y1 = y0 + d; z1 = z0 + h
    corners = {
      [x0, y0, z0] => true, [x1, y0, z0] => true, [x1, y1, z0] => true, [x0, y1, z0] => true,
      [x0, y0, z1] => true, [x1, y0, z1] => true, [x1, y1, z1] => true, [x0, y1, z1] => true
    }
    loops = [
      [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]],
      [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
      [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]],
      [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],
      [[x1, y1, z0], [x0, y1, z0], [x0, y1, z1], [x1, y1, z1]],
      [[x0, y1, z0], [x0, y0, z0], [x0, y0, z1], [x0, y1, z1]]
    ]
    loops.each_with_index.map do |loop, idx|
      normal = if idx == 0 then [0, 0, -1]
               elsif idx == 1 then [0, 0, 1]
               elsif idx == 2 then [0, -1, 0]
               elsif idx == 3 then [1, 0, 0]
               elsif idx == 4 then [0, 1, 0]
               else [-1, 0, 0]
               end
      { loops: [loop], normal: normal }
    end
  end

  def test_parse_caps_defaults_and_top_ring
    assert_equal({ "top" => "closed", "bottom" => "closed" }, S.parse_caps({}))
    assert_equal({ "top" => "ring", "bottom" => "closed" },
                 S.parse_caps({ "caps" => { "top" => "ring" } }))
    err = assert_raises(SE) { S.parse_caps({ "caps" => { "top" => "bogus" } }) }
    assert_equal(-32602, err.code)
  end

  def test_parse_wall_aliases_and_conflict
    assert_in_delta 10.0, S.parse_wall({ "thickness_mm" => 10 }), 1e-9
    assert_in_delta 8.0, S.parse_wall({ "wall_mm" => 8 }), 1e-9
    assert_in_delta 5.0, S.parse_wall({ "thickness_mm" => 5, "wall_mm" => 5 }), 1e-9
    err = assert_raises(SE) { S.parse_wall({ "thickness_mm" => 5, "wall_mm" => 6 }) }
    assert_equal(-32602, err.code)
    err = assert_raises(SE) { S.parse_wall({}) }
    assert_equal(-32602, err.code)
    err = assert_raises(SE) { S.parse_wall({ "thickness_mm" => 0 }) }
    assert_equal(-32602, err.code)
  end

  def test_resolve_algorithm_modes
    assert_equal "extrusion", S.resolve_algorithm("auto", { rings: [] })
    assert_equal "sections", S.resolve_algorithm("auto", nil)
    assert_equal "sections", S.resolve_algorithm("sections", { rings: [] })
    assert_equal "extrusion", S.resolve_algorithm("extrusion", { rings: [] })
    assert_raises(SE) { S.resolve_algorithm("extrusion", nil) }
  end

  def test_section_cube_center_and_convex_polygon
    faces = cube_faces_data(0, 0, 0, 200, 100, 100)
    contours = S.section_contours_at(faces, 50.0)
    assert_equal 1, contours.length
    ring = S.clean_polygon_2d(contours.first, 50.0)
    assert_equal 4, ring.length
    assert_in_delta 20_000.0, S.signed_area_2d(ring).abs, 1e-6
    assert ring.all? { |p| (p[2] - 50.0).abs < 1e-9 }
  end

  def test_section_rejects_multiple_contours
    faces = cube_faces_data(0, 0, 0, 100, 100, 100) +
            cube_faces_data(300, 0, 0, 100, 100, 100)
    err = assert_raises(SE) { S.section_contours_at(faces, 50.0) }
    assert_equal(-32602, err.code)
    assert_match(/multiple contours/, err.message)
  end

  def test_non_convex_and_offset_collapse_are_refused
    l_shape = [[0, 0, 0], [200, 0, 0], [200, 100, 0], [100, 100, 0],
               [100, 200, 0], [0, 200, 0]]
    err = assert_raises(SE) { S.clean_polygon_2d(l_shape, 0.0) }
    assert_equal(-32602, err.code)
    assert_match(/not convex/, err.message)
    square = [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]]
    err = assert_raises(SE) { S.offset_ring(square, 60) }
    assert_equal(-32602, err.code)
  end

  def test_ends_preset_and_caps_conflict_and_genus
    base = { "top" => "closed", "bottom" => "closed" }
    caps, label = S.resolve_ends({}, base, false)
    assert_equal base, caps
    assert_equal "caps", label
    caps, label = S.resolve_ends({ "ends" => "rings" }, base, false)
    assert_equal({ "top" => "ring", "bottom" => "ring" }, caps)
    assert_equal "rings", label
    caps, label = S.resolve_ends({ "ends" => "open" }, base, false)
    assert_equal({ "top" => "open", "bottom" => "open" }, caps)
    assert_equal "open", label
    err = assert_raises(SE) do
      S.resolve_ends({ "ends" => "rings", "caps" => { "top" => "ring" } }, { "top" => "ring", "bottom" => "closed" }, true)
    end
    assert_equal(-32602, err.code)
    assert_raises(SE) { S.resolve_ends({ "ends" => "tube" }, base, false) }
    assert_raises(SE) { S.resolve_ends({ "ends" => nil }, base, false) }
    assert_nil S.genus_for(false, 0)
    assert_equal 0, S.genus_for(true, 0)
    assert_equal 0, S.genus_for(true, 1)
    assert_equal 1, S.genus_for(true, 2)
  end

  def test_ring_wall_volumes_for_box_and_cylinder
    outer = [[0, 0, 0], [200, 0, 0], [200, 100, 0], [0, 100, 0]]
    inner = [[10, 10, 0], [190, 10, 0], [190, 90, 0], [10, 90, 0]]
    vol = (S.signed_area_2d(outer).abs - S.signed_area_2d(inner).abs) * 100
    assert_in_delta 560_000.0, vol, 1e-6
    n = 32
    wall_r = 50 - 5.0 / Math.cos(Math::PI / n)
    poly = (n / 2.0) * Math.sin(2.0 * Math::PI / n)
    cyl_vol = poly * (50**2 - wall_r**2) * 200
    analytic = Math::PI * (50**2 - 45**2) * 200
    assert_operator ((cyl_vol - analytic).abs / analytic), :<=, 0.005
  end

  def test_cavity_frustum_volume_and_stepped_flag
    a = [[0, 0, 10], [180, 0, 10], [180, 80, 10], [0, 80, 10]]
    b = [[0, 0, 100], [180, 0, 100], [180, 80, 100], [0, 80, 100]]
    assert_in_delta 1_296_000.0, S.cavity_volume_analytic([a, b]), 1e-3
    assert_equal false, S.stepped_inner_rings?([a, b], 10)
    c = [[10, 10, 50], [170, 10, 50], [170, 70, 50], [10, 70, 50]]
    assert_equal true, S.stepped_inner_rings?([a, c, b], 10)
  end
end
