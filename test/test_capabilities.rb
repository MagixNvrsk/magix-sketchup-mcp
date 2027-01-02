# test/test_capabilities.rb
# Version-dependent capabilities: matrix for tested stands, conservative
# handling of unknown versions, and -32602 with a hint when absent.
require "minitest/autorun"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/capabilities"

class TestCapabilities < Minitest::Test
  C = MCPforSketchUp::Core::Capabilities
  E = MCPforSketchUp::Core::StructuredError

  def test_year_normalises_short_and_four_digit_versions
    assert_equal 2027, C.year("27.0.123")
    assert_equal 2026, C.year("2026.0.1")
    assert_equal 2027, C.year("2027")
    assert_nil C.year("unknown")
    assert_nil C.year("")
  end

  def test_feature_matrix_for_tested_stands
    assert_equal [], C.capabilities_for("26.0.1")
    assert_equal %w[hatching tag_folders], C.capabilities_for("27.0.1")
    assert_equal [], C.capabilities_for("25.0.0")
  end

  def test_unknown_future_version_is_conservative
    assert_equal [], C.capabilities_for("28.0.0")
    assert_equal [], C.capabilities_for("99.0.0")
    refute C.available?("hatching", "28.0.0")
    assert C.available?("hatching", "27.0.0")
  end

  def test_require_returns_true_when_available
    assert_equal true, C.require!("hatching", "27.0.0")
    assert_equal true, C.require!("tag_folders", "27.0.0")
  end

  def test_require_refuses_older_version_with_hint
    err = assert_raises(E) { C.require!("hatching", "26.0.0") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "requires SketchUp 2027+"
    assert_includes err.message, "detected: 2026"
    assert_includes err.data["hint"].to_s, "texture"
    assert_equal "hatching", err.data["capability"]
    assert_equal 2027, err.data["required_year"]
    assert_equal 2026, err.data["detected_year"]
  end

  def test_require_refuses_tag_folders_with_flat_tag_hint
    err = assert_raises(E) { C.require!("tag_folders", "26.0.0") }
    assert_equal(-32602, err.code)
    assert_includes err.message, "tag_folders"
    assert_includes err.data["hint"], "flat"
  end

  def test_info_payload
    info = C.info("27.0.1")
    assert_equal "27.0.1", info["sketchup_version"]
    assert_equal 2027, info["sketchup_year"]
    assert_equal %w[hatching tag_folders], info["capabilities"]
  end
end
