# test/test_z_m5.rb
# M5 unit tests: export formats/scope, read_export_file, import/save/open.
require "minitest/autorun"
require "tmpdir"
require "fileutils"
require "base64"
require_relative "support/singleton_stubs"

module Sketchup
end unless defined?(Sketchup)

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/logger"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/export"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/files"

class TestZ_M5 < Minitest::Test
  include SingletonStubs

  X = MCPforSketchUp::Handlers::Export
  H = MCPforSketchUp::Handlers::Files
  EH = MCPforSketchUp::Helpers::Entities
  StructuredError = MCPforSketchUp::Core::StructuredError

  class OptionsCapture
    attr_reader :last_path, :last_options
    def initialize(result = true)
      @result = result
    end
    def export(path, options)
      @last_path = path
      @last_options = options
      @result
    end
  end

  class FakeModel
    attr_accessor :path, :modified, :save_ok, :import_ok
    attr_reader :log, :saves, :imports
    def initialize(path = nil)
      @path = path
      @modified = false
      @save_ok = true
      @import_ok = true
      @log = []
      @saves = []
      @imports = []
    end
    def modified?
      @modified
    end
    def save(*args)
      target = args.empty? ? :current : args[0]
      @saves << target
      @path = args[0] unless args.empty?
      @save_ok
    end
    def import(path, options)
      @imports << [path, options]
      @import_ok
    end
    def export(path, options)
      @log << [:export, path, options]
      true
    end
    def start_operation(name, _disable_ui = true)
      @log << [:start, name]
      true
    end
    def commit_operation
      @log << :commit
      true
    end
    def abort_operation
      @log << :abort
      true
    end
  end

  def setup
    @model = FakeModel.new("C:/tmp/current.skp")
    model = @model
    stub_singleton(EH, :active_model!) { model }
    @tmp = Dir.mktmpdir("mcp_m5")
  end

  def teardown
    FileUtils.remove_entry(@tmp) if @tmp && Dir.exist?(@tmp)
  end

  def tmp_file(name, content = "x")
    path = File.join(@tmp, name)
    File.binwrite(path, content)
    path
  end

  # ---------- export scope / formats ----------

  def test_export_obj_dae_stl_keep_default_options
    m = OptionsCapture.new
    X.export_obj(m, "/tmp/x.obj")
    assert_equal({ triangulated_faces: true, doublesided_faces: true,
                   edges: false, texture_maps: true }, m.last_options)
    X.export_dae(m, "/tmp/x.dae")
    assert_equal({ triangulated_faces: true }, m.last_options)
    X.export_stl(m, "/tmp/x.stl")
    assert_equal({ units: "model" }, m.last_options)
  end

  def test_export_selection_adds_selectionset_only
    m = OptionsCapture.new
    X.export_obj(m, "/tmp/x.obj", "selection")
    assert_equal true, m.last_options[:selectionset_only]
    X.export_dae(m, "/tmp/x.dae", "selection")
    assert_equal true, m.last_options[:selectionset_only]
    X.export_stl(m, "/tmp/x.stl", "selection")
    assert_equal true, m.last_options[:selectionset_only]
    X.export_dwg_dxf(m, "/tmp/x.dxf", "selection")
    assert_equal({ show_summary: false, selectionset_only: true }, m.last_options)
    X.export_pdf(m, "/tmp/x.pdf", "selection")
    assert_equal({ selectionset_only: true }, m.last_options)
  end

  def test_export_scope_selection_refused_for_images_and_skp
    %w[png jpg skp].each do |format|
      err = assert_raises(StructuredError) do
        X.export("format" => format, "scope" => "selection")
      end
      assert_equal(-32602, err.code)
      assert_includes err.message, "scope=selection"
    end
  end

  def test_export_dwg_uses_model_export
    out = File.join(@tmp, "out.dwg")
    stub_singleton(X, :build_export_path) { |_format| out }
    res = X.export("format" => "dwg", "scope" => "selection")
    assert_equal({ "path" => out, "format" => "dwg" }, res)
    assert_equal [[:export, out, { show_summary: false, selectionset_only: true }]],
                 @model.log
  end

  # ---------- read_export_file ----------

  def test_read_export_file_returns_base64
    path = tmp_file("model.obj", "v 0 0 0\n")
    res = X.read_export_file("path" => path)
    assert_equal "obj", res["format"]
    assert_equal File.size(path), res["size"]
    assert_equal "base64", res["encoding"]
    assert_equal "v 0 0 0\n", Base64.strict_decode64(res["base64"])
  end

  def test_read_export_file_refuses_bad_input
    err = assert_raises(StructuredError) do
      X.read_export_file("path" => File.join(@tmp, "missing.pdf"))
    end
    assert_equal(-32602, err.code)
    bad = tmp_file("notes.txt")
    err = assert_raises(StructuredError) { X.read_export_file("path" => bad) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "unsupported export file format"
    large = tmp_file("big.obj", "12345")
    err = assert_raises(StructuredError) do
      X.read_export_file("path" => large, "max_bytes" => 3)
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, "too large"
  end

  # ---------- import_scene ----------

  def test_import_scene_commits_and_symbolizes_options
    path = tmp_file("asset.obj", "v 0 0 0\n")
    res = H.import_scene("path" => path, "options" => { "triangulated_faces" => true })
    assert_equal true, res["ok"]
    assert_equal "obj", res["format"]
    assert_equal [[path, { triangulated_faces: true }]], @model.imports
    assert_equal [[:start, "Import Scene"], :commit], @model.log
  end

  def test_import_scene_aborts_on_failure
    path = tmp_file("asset.dae", "x")
    @model.import_ok = false
    err = assert_raises(StructuredError) { H.import_scene("path" => path) }
    assert_equal(-32603, err.code)
    assert_equal [[:start, "Import Scene"], :abort], @model.log
  end

  def test_import_scene_validates_before_operation
    err = assert_raises(StructuredError) do
      H.import_scene("path" => tmp_file("notes.txt"))
    end
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) do
      H.import_scene("path" => File.join(@tmp, "missing.obj"))
    end
    assert_equal(-32602, err.code)
    assert_empty @model.log
  end

  # ---------- save_model / save_as ----------

  def test_save_model_requires_existing_path
    @model.path = ""
    err = assert_raises(StructuredError) { H.save_model({}) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "save_as"
    @model.path = "C:/tmp/current.skp"
    res = H.save_model({})
    assert_equal true, res["ok"]
    assert_equal "C:/tmp/current.skp", res["path"]
    assert_equal [:current], @model.saves
  end

  def test_save_as_never_overwrites
    existing = tmp_file("exists.skp", "old")
    err = assert_raises(StructuredError) { H.save_as("path" => existing) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "never overwrites"
    assert_empty @model.saves
    missing_dir = File.join(@tmp, "no_such_dir", "model.skp")
    err = assert_raises(StructuredError) { H.save_as("path" => missing_dir) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "directory does not exist"
    target = File.join(@tmp, "new.skp")
    res = H.save_as("path" => target)
    assert_equal true, res["ok"]
    assert_equal [target], @model.saves
    assert_equal target, @model.path
  end

  def test_save_as_requires_skp_extension
    err = assert_raises(StructuredError) do
      H.save_as("path" => File.join(@tmp, "model.txt"))
    end
    assert_equal(-32602, err.code)
    assert_includes err.message, ".skp"
  end

  # ---------- open_model ----------

  def test_open_model_protects_unsaved_changes
    path = tmp_file("other.skp", "x")
    @model.modified = true
    calls = []
    stub_singleton(Sketchup, :open_file) { |p| calls << p; true }
    err = assert_raises(StructuredError) { H.open_model("path" => path) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "unsaved changes"
    assert_empty calls
    res = H.open_model("path" => path, "force" => true)
    assert_equal true, res["ok"]
    assert_equal [path], calls
    assert_includes res["note"], "Entity IDs changed"
  end

  def test_open_model_requires_existing_skp
    err = assert_raises(StructuredError) do
      H.open_model("path" => File.join(@tmp, "missing.skp"))
    end
    assert_equal(-32602, err.code)
    err = assert_raises(StructuredError) do
      H.open_model("path" => tmp_file("other.txt"))
    end
    assert_equal(-32602, err.code)
  end
end
