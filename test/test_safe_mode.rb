# test/test_safe_mode.rb
#
# R5: opt-in static check of eval_ruby code (SKETCHUP_MCP_SAFE_MODE=1).
# Dangerous constructs are refused with -32602, ordinary SketchUp API code
# passes, the Ripper AST path and the token deny-list fallback are both
# exercised, and eval_ruby defaults to no check (safe mode off).
require "minitest/autorun"

require_relative "support/singleton_stubs"

begin
  require "ripper"
rescue LoadError
  nil
end

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/config"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/safe_mode"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/eval"

class TestSafeMode < Minitest::Test
  include SingletonStubs

  SM = MCPforSketchUp::Core::SafeMode
  SE = MCPforSketchUp::Core::StructuredError
  Config = MCPforSketchUp::Core::Config
  Eval = MCPforSketchUp::Handlers::Eval

  DANGEROUS = {
    "system" => 'system("dir")',
    "eval" => 'eval("1 + 1")',
    "instance_eval" => 'obj.instance_eval { 1 }',
    "class_eval" => 'String.class_eval { 1 }',
    "module_eval" => 'Kernel.module_eval { 1 }',
    "exec" => 'exec("dir")',
    "spawn" => 'spawn("dir")',
    "backtick" => '`dir`',
    "percent_x" => '%x(dir)',
    "io_popen" => 'IO.popen("dir").read',
    "require" => 'require "json"',
    "require_relative" => 'require_relative "x"',
    "load" => 'load "x.rb"',
    "file_write" => 'File.write("a.txt", "x")',
    "file_open" => 'File.open("a.txt", "w") { |f| f.write("x") }',
    "file_delete" => 'File.delete("a.txt")',
    "dir_mkdir" => 'Dir.mkdir("d")',
    "socket" => 'Socket.tcp("h", 80)',
    "net_http" => 'Net::HTTP.get(URI("http://x"))',
    "exit" => "exit",
    "exit_bang" => "exit!",
    "abort" => 'abort("no")',
    "at_exit" => "at_exit { puts 1 }",
    "objectspace" => "ObjectSpace.each_object(String) { |s| }"
  }.freeze

  ALLOWED = {
    "geometry" => 'm = Sketchup.active_model; m.start_operation("x", true); ' \
                  'g = m.entities.add_group; f = g.entities.add_face([0,0,0],[1,0,0],[0,1,0]); ' \
                  'f.pushpull(1.0); m.commit_operation',
    "materials" => 'm = Sketchup.active_model; mat = m.materials.add("Oak"); ' \
                   'mat.color = Sketchup::Color.new(160, 110, 60); ' \
                   'm.entities.first.material = mat',
    "camera" => 'v = Sketchup.active_model.active_view; c = v.camera; c.fov = 40; ' \
                'v.camera = c; v.write_image(filename: "a.png", width: 800, height: 600)',
    "read_file" => 'txt = File.read("notes.txt"); txt.length',
    "json" => 'h = { ok: true, n: [1, 2, 3] }; h.to_json',
    "loops" => 'm = Sketchup.active_model; ' \
               'm.entities.grep(Sketchup::Group).each { |g| g.name = g.name.to_s + "_x" }',
    "strings" => '"system exit eval require"'
  }.freeze

  def test_ripper_is_available_in_this_ruby
    assert SM.ripper_available?, "local Ruby should ship Ripper for the AST tests"
  end

  def test_ast_mode_refuses_dangerous_snippets
    DANGEROUS.each do |name, code|
      err = assert_raises(SE, "AST: #{name} was not refused") { SM.check!(code) }
      assert_equal(-32602, err.code, "AST: #{name}")
      assert_includes err.message, "safe mode refused", "AST: #{name}"
      assert_includes err.message, "Ripper AST", "AST: #{name}"
      assert_includes err.message, "not a sandbox", "AST: #{name}"
    end
  end

  def test_ast_mode_allows_ordinary_sketchup_code
    ALLOWED.each do |name, code|
      assert_nil SM.check!(code), "AST: #{name} was wrongly refused"
    end
  end

  def test_heuristic_mode_refuses_the_common_dangerous_patterns
    stub_singleton(SM, :ripper_available?) { false }
    DANGEROUS.each do |name, code|
      err = assert_raises(SE, "heuristic: #{name} was not refused") { SM.check!(code) }
      assert_equal(-32602, err.code, "heuristic: #{name}")
      assert_includes err.message, "safe mode refused", "heuristic: #{name}"
      assert_includes err.message, "token deny-list heuristic", "heuristic: #{name}"
    end
  end

  def test_heuristic_mode_allows_ordinary_sketchup_code
    stub_singleton(SM, :ripper_available?) { false }
    ALLOWED.each do |name, code|
      assert_nil SM.check!(code), "heuristic: #{name} was wrongly refused"
    end
  end

  def test_syntax_error_is_left_for_eval_to_report
    assert_nil SM.check!("def broken(")
  end

  def with_eval_enabled
    saved = Config.eval_enabled
    Config.eval_enabled = true
    $mcp_safe_probe = nil
    yield
  ensure
    Config.eval_enabled = saved
    $mcp_safe_probe = nil
  end

  def test_eval_handler_refuses_dangerous_code_when_safe_mode_is_on
    with_eval_enabled do
      err = assert_raises(SE) do
        Eval.eval_ruby("code" => "$mcp_safe_probe = :ran; exit", "safe_mode" => true)
      end
      assert_equal(-32602, err.code)
      assert_includes err.message, "safe mode refused"
      assert_nil $mcp_safe_probe, "refused eval_ruby code must not run"
    end
  end

  def test_eval_handler_allows_safe_code_when_safe_mode_is_on
    with_eval_enabled do
      out = Eval.eval_ruby("code" => "1 + 1", "safe_mode" => true)
      assert_equal "2", out
    end
  end

  def test_eval_handler_default_has_no_safe_mode_check
    with_eval_enabled do
      Eval.eval_ruby("code" => "$mcp_safe_probe = :ran")
      assert_equal :ran, $mcp_safe_probe
    end
  end
end
