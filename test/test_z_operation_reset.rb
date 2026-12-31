# test/test_z_operation_reset.rb
# Regression for Operation.run depth leak when start_operation raises
# "Undo operation already open".
require "minitest/autorun"

require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/errors"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/core/logger"
require_relative "../mcp_for_sketchup/mcp_for_sketchup/helpers/operation"

class TestZOperationReset < Minitest::Test
  O = MCPforSketchUp::Helpers::Operation

  class FakeModel
    attr_reader :log
    attr_accessor :fail_start
    def initialize
      @log = []
      @fail_start = false
    end
    def start_operation(name, _disable_ui = true)
      @log << [:start, name]
      raise "Undo operation already open" if @fail_start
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

  def test_start_failure_does_not_leave_depth_stuck
    model = FakeModel.new
    model.fail_start = true
    err = assert_raises(RuntimeError) { O.run(model, "first") { 1 } }
    assert_equal "Undo operation already open", err.message
    model.fail_start = false
    model.log.clear
    result = O.run(model, "second") { 42 }
    assert_equal 42, result
    assert_equal [[:start, "second"], :commit], model.log
  end
end
