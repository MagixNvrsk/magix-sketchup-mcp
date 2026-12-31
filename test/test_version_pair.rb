# test/test_version_pair.rb
# T-21: у релиза плагина три Ruby-литерала версии, правящихся вручную, —
# package.rb VERSION, ext.version в загрузчике mcp_for_sketchup.rb и
# Core::Compat::SERVER_VERSION (docs/release.md §1). Разъезд любой пары даёт
# .rbz с противоречивой самоидентификацией, и все три замкнуты на тестовом
# прогоне: здесь сверяются package.rb VERSION и SERVER_VERSION; загрузчик —
# транзитивно, через post-build-проверку внутри package.rb, которую запускает
# тест сборки. Python-сторона закрыта зеркальным
# tests/test_compat.py::test_python_version_matches_installed_metadata.
require "minitest/autorun"

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/compat"

class TestVersionPair < Minitest::Test
  ROOT = File.expand_path("..", __dir__)

  def server_version
    MCPforSketchUp::Core::Compat::SERVER_VERSION
  end

  def test_package_rb_version_matches_server_version
    version_file = File.join(ROOT, "VERSION")
    assert File.file?(version_file), "repo-root VERSION file missing: #{version_file}"
    version = File.read(version_file, encoding: "UTF-8").strip
    assert_equal server_version, version,
      "VERSION (#{version}) != Compat::SERVER_VERSION (#{server_version})"

    src = File.read(File.join(ROOT, "mcp_for_sketchup", "package.rb"), encoding: "UTF-8")
    assert_includes src, "VERSION_FILE",
      "package.rb must read the repo-root VERSION file instead of hard-coding a copy"
    assert_nil src[/^VERSION\s*=\s*['"]/, 0],
      "package.rb must not keep its own VERSION literal"
  end
end
