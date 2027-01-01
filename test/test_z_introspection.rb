# test/test_z_introspection.rb
# R7: ruby_api_lookup and describe_sketchup_type over a reflection index.
# Loaded late (test_z_*) so the Sketchup/Geom stubs of other files exist; only
# methods/classes not defined elsewhere are added here.
require "minitest/autorun"

module Sketchup
  class Face
    def pushpull(distance); end unless method_defined?(:pushpull)
  end

  class ShadowInfo
    SHADOW_MODE = 1
    def add_shadow(distance); end
    def display_shadows=(flag); end
  end unless const_defined?(:ShadowInfo, false)
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/introspection"

class TestIntrospection < Minitest::Test
  I = MCPforSketchUp::Handlers::Introspection
  SE = MCPforSketchUp::Core::StructuredError

  def test_index_covers_at_least_30_classes
    assert_operator I::API_CLASS_NAMES.length, :>=, 30
    assert_includes I::API_CLASS_NAMES, "Sketchup::Face"
    assert_includes I::API_CLASS_NAMES, "Sketchup::ShadowInfo"
  end

  def test_lookup_finds_method_signature
    res = I.ruby_api_lookup({ "query" => "pushpull" })
    hit = res["results"].find { |r| r["kind"] == "method" && r["name"] == "pushpull" }
    refute_nil hit
    assert_equal "Sketchup::Face", hit["class"]
    assert_equal 1, hit["arity"]
    assert_equal [["req", "distance"]], hit["parameters"]
    assert_equal true, hit["own"]
    assert_operator res["indexed_classes"], :>=, 30
  end

  def test_lookup_finds_class_name_first
    res = I.ruby_api_lookup({ "query" => "ShadowInfo" })
    first = res["results"].first
    assert_equal "class", first["kind"]
    assert_equal "Sketchup::ShadowInfo", first["name"]
  end

  def test_lookup_unknown_returns_suggestions_and_no_error
    res = I.ruby_api_lookup({ "query" => "add_shadw" })
    assert_equal 0, res["total"]
    assert_empty res["results"]
    refute_empty res["suggestions"]
    assert_includes res["suggestions"], "Sketchup::ShadowInfo#add_shadow"
  end

  def test_lookup_limit_truncates
    res = I.ruby_api_lookup({ "query" => "shadow", "limit" => 1 })
    assert_equal 1, res["returned"]
    assert_equal true, res["truncated"]
    assert_operator res["total"], :>, 1
  end

  def test_lookup_rejects_blank_query
    err = assert_raises(SE) { I.ruby_api_lookup({ "query" => "   " }) }
    assert_equal(-32602, err.code)
  end

  def test_describe_type_returns_methods_constants_superclass
    res = I.describe_sketchup_type({ "type" => "Sketchup::ShadowInfo" })
    assert_equal true, res["found"]
    assert_equal "Sketchup::ShadowInfo", res["type"]
    assert_equal "class", res["kind"]
    assert_equal "Object", res["superclass"]
    add = res["methods"].find { |m| m["name"] == "add_shadow" }
    refute_nil add
    assert_equal 1, add["arity"]
    assert_equal [["req", "distance"]], add["parameters"]
    assert_includes res["constants"], "SHADOW_MODE"
  end

  def test_describe_accepts_short_case_insensitive_name
    res = I.describe_sketchup_type({ "type" => "shadowinfo" })
    assert_equal true, res["found"]
    assert_equal "Sketchup::ShadowInfo", res["type"]
  end

  def test_describe_unknown_returns_suggestions
    res = I.describe_sketchup_type({ "type" => "Sketchup::ShadowInf" })
    assert_equal false, res["found"]
    refute_empty res["suggestions"]
    assert_includes res["suggestions"], "Sketchup::ShadowInfo"
  end

  def test_describe_rejects_blank_type
    err = assert_raises(SE) { I.describe_sketchup_type({ "type" => "" }) }
    assert_equal(-32602, err.code)
  end
end
