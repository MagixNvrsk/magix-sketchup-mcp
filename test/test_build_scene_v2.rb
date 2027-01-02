# test/test_build_scene_v2.rb
# Pure helpers for build_scene v2: canonical hashing, spec hash (no transform
# deltas), node attributes constants and node_map pagination.
require "minitest/autorun"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/marker"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/build_scene"

class TestBuildSceneV2 < Minitest::Test
  B = MCPforSketchUp::Handlers::Build_scene

  def node(extra = {})
    {
      "id" => "b1", "type" => "box", "parent" => "root",
      "params" => { "width_mm" => 100, "depth_mm" => 50, "height_mm" => 20, "material" => "m" }
    }.merge(extra)
  end

  def test_modes_and_node_attribute_names
    assert_includes B::MODES, "increment"
    assert_equal %w[spec_node_id spec_name spec_type build_seq], B::NODE_ATTRS
  end

  def test_structural_hash_ignores_transform_and_material_but_tracks_params
    a = B.structural_hash(node)
    with_transform = B.structural_hash(node("position" => [1, 2, 3], "rotation" => [0, 0, 45]))
    with_material = B.structural_hash(node("params" => { "width_mm" => 100, "depth_mm" => 50,
                                                         "height_mm" => 20, "material" => "other" }))
    assert_equal a, with_transform
    assert_equal a, with_material
    changed = B.structural_hash(node("params" => { "width_mm" => 200, "depth_mm" => 50, "height_mm" => 20 }))
    refute_equal a, changed
  end

  def test_appearance_signature_tracks_transform_material_tag
    base = B.appearance_signature(node)
    assert_equal base, B.appearance_signature(node("params" => { "width_mm" => 100, "material" => "m" }))
    refute_equal base, B.appearance_signature(node("position" => [10, 0, 0]))
    refute_equal base, B.appearance_signature(node("params" => { "material" => "n" }))
    refute_equal base, B.appearance_signature(node("tag" => "Other"))
  end

  def test_spec_hash_ignores_transform_keys_only
    spec = {
      "spec_version" => 1,
      "scene" => { "name" => "S", "units" => "mm" },
      "nodes" => [node, node("id" => "b2", "parent" => "b1", "position" => [1, 0, 0])]
    }
    moved = JSON.parse(JSON.generate(spec))
    moved["nodes"][0]["position"] = [99, 0, 0]
    assert_equal B.compute_spec_hash(spec), B.compute_spec_hash(moved)
    changed = JSON.parse(JSON.generate(spec))
    changed["nodes"][1]["params"]["width_mm"] = 999
    refute_equal B.compute_spec_hash(spec), B.compute_spec_hash(changed)
  end

  def test_pack_node_map_limits_to_5000
    map = (1..5003).each_with_object({}) { |i, h| h["n#{i}"] = i }
    packed = B.pack_node_map(map)
    assert_equal 5000, packed[:node_map].length
    assert_equal 5003, packed[:total]
    assert_equal true, packed[:truncated]
    assert_equal 2, packed[:pages]
    assert_equal 0, B.pack_node_map({})[:pages]
  end

  def test_canonical_json_orders_keys
    assert_equal '{"a":1,"b":2}', B.canonical_json({ "b" => 2, "a" => 1 })
    assert_equal "[1,2]", B.canonical_json([1, 2])
  end
end
