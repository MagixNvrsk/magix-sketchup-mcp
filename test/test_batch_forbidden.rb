# test/test_batch_forbidden.rb
# Batch must refuse tools that escape its one undo transaction or change the
# editing context between steps: eval_ruby, open_context, close_context.
require "minitest/autorun"

require_relative "support/singleton_stubs"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/validation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/units"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/entities"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/geometry"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/frames"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/handlers/model"

class TestBatchForbidden < Minitest::Test
  include SingletonStubs

  H  = MCPforSketchUp::Handlers
  EH = MCPforSketchUp::Helpers::Entities
  SE = MCPforSketchUp::Core::StructuredError

  class RecordingModel
    attr_reader :log

    def initialize
      @log = []
    end

    def start_operation(*args)
      @log << [:start, *args]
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
    @model = RecordingModel.new
    model = @model
    stub_singleton(EH, :active_model!) { model }
  end

  def assert_batch_forbidden(tool, arguments)
    params = { "calls" => [{ "tool" => tool, "arguments" => arguments }] }
    err = assert_raises(SE) { H::Model.batch(params) }
    assert_equal(-32602, err.code)
    assert_includes err.message, "#{tool} cannot be run inside batch"
    assert_empty @model.log, "the model must not be changed for #{tool}"
  end

  def test_batch_refuses_eval_ruby
    assert_batch_forbidden("eval_ruby", { "code" => "1 + 1" })
  end

  def test_batch_refuses_open_context
    assert_batch_forbidden("open_context", { "id" => "1" })
  end

  def test_batch_refuses_close_context
    assert_batch_forbidden("close_context", {})
  end
end
