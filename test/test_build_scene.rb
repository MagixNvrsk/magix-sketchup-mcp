# test/test_build_scene.rb
require "minitest/autorun"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/build_scene"

class TestBuildScene < Minitest::Test
  B = MCPforSketchUp::Handlers::Build_scene

  def valid_spec
    {
      "spec_version" => 1,
      "scene" => { "name" => "Demo", "units" => "mm", "seed" => 1 },
      "materials" => [{ "name" => "plaster", "color" => [230, 225, 215] }],
      "nodes" => [
        { "id" => "root", "type" => "group", "tag" => "Demo", "position" => [0, 0, 0] },
        { "id" => "box1", "type" => "box", "parent" => "root", "tag" => "Layer0",
          "params" => { "width_mm" => 1000, "depth_mm" => 500, "height_mm" => 300 } }
      ]
    }
  end

  def test_valid_spec_and_expansion
    errors, warnings, expanded = B.validate_spec(valid_spec)
    assert_empty errors
    assert_empty warnings
    assert_equal 2, expanded
  end

  def test_invalid_specs_are_rejected
    bad = valid_spec
    bad["spec_version"] = 2
    refute_empty B.validate_spec(bad)[0]
    bad = valid_spec
    bad["nodes"] << { "id" => "box1", "type" => "box", "parent" => "root", "tag" => "Layer0" }
    refute B.validate_spec(bad)[0].any? { |e| e.include?("duplicate") } == false
    bad = valid_spec
    bad["nodes"][1]["parent"] = "root"
    bad["nodes"][1]["tag"] = "WrongChildTag"
    refute_empty B.validate_spec(bad)[0]
    bad = valid_spec
    bad["nodes"] << { "id" => "arr", "type" => "array", "parent" => "root",
                      "tag" => "Layer0", "params" => { "archetype" => "nope", "count" => 3 } }
    refute_empty B.validate_spec(bad)[0]
    bad = valid_spec
    bad["nodes"] << { "id" => "orphan", "type" => "group", "tag" => "Other" }
    refute_empty B.validate_spec(bad)[0]
  end

  def test_cycle_detection_and_depth
    spec = valid_spec
    spec["nodes"] << { "id" => "a", "type" => "group", "parent" => "b", "tag" => "Layer0" }
    spec["nodes"] << { "id" => "b", "type" => "group", "parent" => "a", "tag" => "Layer0" }
    errors, = B.validate_spec(spec)
    refute_empty errors
  end
end
