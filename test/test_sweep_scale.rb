# test/test_sweep_scale.rb
require "minitest/autorun"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/sweep"

class TestSweepScale < Minitest::Test
  Sw = MCPforSketchUp::Handlers::Sweep
  SE = MCPforSketchUp::Core::StructuredError

  def test_scalar_default_and_warning
    info = Sw.parse_scale({}, false)
    assert_in_delta 1.0, info[:echo], 1e-9
    assert_empty info[:warnings]
    info = Sw.parse_scale({ "scale" => 0.5 }, false)
    assert_in_delta 0.5, info[:echo], 1e-9
    assert_empty info[:warnings]
    assert_equal [[0.0, 1.0], [1.0, 0.5]], info[:nodes]
    warn_info = Sw.parse_scale({ "scale" => 0.4 }, false)
    assert warn_info[:warnings].any? { |w| w.include?("more than 2x") }
    assert_raises(SE) { Sw.parse_scale({ "scale" => 15 }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => 0.001 }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => nil }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => "0.5" }, false) }
  end

  def test_array_validation_and_closed_path
    nodes = [{ "t" => 0, "scale" => 1.0 }, { "t" => 0.5, "scale" => 0.5 },
             { "t" => 1, "scale" => 0.25 }]
    info = Sw.parse_scale({ "scale" => nodes }, false)
    assert_empty info[:warnings]
    assert_equal 3, info[:echo].length
    assert_in_delta 0.75, Sw.scale_at_nodes(info[:nodes], 0.25), 1e-9
    assert_in_delta 0.375, Sw.scale_at_nodes(info[:nodes], 0.75), 1e-9
    assert_raises(SE) { Sw.parse_scale({ "scale" => [{ "t" => 0, "scale" => 1.0 }] }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => [{ "t" => 0, "scale" => 1.0 }, { "t" => 0.5, "scale" => 1.0 }] }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => [{ "t" => 0, "scale" => 1.0 }, { "t" => 1, "scale" => 1.0 }, { "t" => 0.5, "scale" => 1.0 }] }, false) }
    assert_raises(SE) { Sw.parse_scale({ "scale" => 0.5 }, true) }
    equal = [{ "t" => 0, "scale" => 0.5 }, { "t" => 1, "scale" => 0.5 }]
    ok = Sw.parse_scale({ "scale" => equal }, true)
    assert_equal 2, ok[:nodes].length
    wrong = [{ "t" => 0, "scale" => 0.5 }, { "t" => 1, "scale" => 1.0 }]
    assert_raises(SE) { Sw.parse_scale({ "scale" => wrong }, true) }
  end

  def test_station_insertion_midpoint_and_closed
    pts = [[0.0, 0.0, 0.0], [500.0, 0.0, 0.0]]
    nodes = [[0.0, 1.0], [0.5, 0.5], [1.0, 0.25]]
    out, ts = Sw.insert_scale_stations(pts, false, nodes)
    assert_equal 3, out.length
    assert_equal [0.0, 0.5, 1.0], ts
    assert_in_delta 250.0, out[1][0], 1e-9
    assert_in_delta 0.5, Sw.scale_at_nodes(nodes, ts[1]), 1e-9
    raw = Sw.parse_scale({ "scale" => 0.5 }, false)
    out2, ts2 = Sw.insert_scale_stations(pts, false, raw[:nodes])
    assert_equal 2, out2.length
    assert_equal [0.0, 1.0], ts2
  end
end
