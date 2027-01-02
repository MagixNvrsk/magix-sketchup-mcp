# test/test_lathe.rb
require "minitest/autorun"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/loft"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/lathe"

class TestLathe < Minitest::Test
  La = MCPforSketchUp::Handlers::Lathe
  SE = MCPforSketchUp::Core::StructuredError

  def test_cylinder_and_cone_plan_and_face_counts
    cyl = La.plan_lathe({ "profile" => { "points" => [[50, 0], [50, 200]] } })
    assert_equal true, cyl[:closed]
    assert_equal 32, cyl[:segments]
    assert_equal 25, cyl[:stations].length
    assert_equal 2, cyl[:caps]
    assert_equal 24 * 32 + 2, cyl[:logical_faces]
    cone = La.plan_lathe({ "profile" => { "points" => [[0, 0], [50, 200]] } })
    assert_equal true, cone[:closed]
    assert_equal 1, cone[:caps]
    assert_equal 24 * 32 + 1, cone[:logical_faces]
  end

  def test_vase_poles_have_no_caps_and_closed_torus_has_none
    vase = { "profile" => { "points" => [[0, 0], [20, 20], [30, 50], [15, 80], [0, 100]] } }
    plan = La.plan_lathe(vase)
    assert_equal true, plan[:closed]
    assert_equal 0, plan[:caps]
    assert_equal 24 * 32, plan[:logical_faces]
    closed = La.plan_lathe({ "profile" => { "points" => [[30, 0], [40, 0], [40, 10], [30, 10], [30, 0]] } })
    assert_equal true, closed[:closed_profile]
    assert_equal 0, closed[:caps]
    assert_equal 24 * 32, closed[:logical_faces]
  end

  def test_clamps_partial_arc_and_twist_order
    plan = La.plan_lathe({ "profile" => { "points" => [[10, 0], [10, 100], [10, 200]] },
                           "arc_deg" => 180, "segments" => 32, "twist_deg" => 90 })
    assert_in_delta 180.0, plan[:arc_deg], 1e-9
    assert_equal 16, plan[:segments]
    assert_equal false, plan[:closed]
    assert_nil plan[:volume_mm3]
    assert_in_delta 45.0 * Math::PI / 180.0, plan[:profile_twist][12], 1e-6
    clamped = La.plan_lathe({ "profile" => { "points" => [[10, 0], [10, 10]] },
                              "arc_deg" => 999, "segments" => 500, "prof_segments" => 2,
                              "twist_deg" => -999 })
    assert_in_delta 360.0, clamped[:arc_deg], 1e-9
    assert_equal 128, clamped[:segments]
    assert_equal 4, clamped[:prof_segments]
    assert_in_delta(-300.0, clamped[:twist_deg], 1e-9)
    assert clamped[:warnings].any? { |w| w.include?("clamped") }
  end

  def test_open_mode_and_invalid_inputs
    plan = La.plan_lathe({ "profile" => { "points" => [[10, 0], [10, 10]] }, "close_to_axis" => "open" })
    assert_equal false, plan[:closed]
    assert_nil plan[:volume_mm3]
    assert_nil plan[:self_intersection_risk]
    assert_includes plan[:warnings], "open shell excluded from solid policy"
    closed_bad = { "profile" => { "points" => [[30, 0], [40, 0], [40, 10], [30, 10], [30, 0]] },
                   "close_to_axis" => "fan" }
    assert_raises(SE) { La.plan_lathe(closed_bad) }
    assert_raises(SE) { La.plan_lathe({ "profile" => { "points" => [[-1, 0], [10, 10]] } }) }
    assert_raises(SE) { La.plan_lathe({ "profile" => { "points" => [[0, 0], [0, 10]] } }) }
    assert_raises(SE) { La.plan_lathe({ "profile" => { "points3d" => [[10, 0, 0], [10, 0, 10]] } }) }
    fan = La.plan_lathe({ "profile" => { "points" => [[10, 0], [10, 10]] }, "close_to_axis" => "fan" })
    assert_equal true, fan[:closed]
    assert_equal 2, fan[:caps]
  end
end
