# mcp_for_sketchup/mcp_for_sketchup/core/safe_mode.rb
#
# R5 (docs/blender-mcp-adoption-roadmap.md): opt-in static check of the Ruby
# code sent through eval_ruby. The Python wrapper turns it on with
# SKETCHUP_MCP_SAFE_MODE=1 (it then sends safe_mode=true). When the embedded
# Ripper is available the code is parsed and the AST is walked; otherwise a
# deny-list token scan is used and the refusal says it is a heuristic.
#
# Threat model: prompt-injected code arriving over the MCP path. This is NOT a
# sandbox — determined Ruby can still reach the filesystem/network through
# constructs the check does not model (dynamic dispatch, eval-free tricks).
# Ordinary SketchUp API code passes.
module MCPforSketchUp
  module Core
    module SafeMode
      # Method names refused wherever they are called (bare or on a receiver).
      FORBIDDEN_METHODS = %w[
        eval instance_eval class_eval module_eval
        system exec spawn popen fork syscall
        require require_relative load autoload
        exit exit! abort at_exit
      ].freeze

      # Constants refused anywhere (whole namespaces).
      FORBIDDEN_CONSTANTS = %w[
        Socket TCPSocket UDPSocket ObjectSpace FileUtils Net OpenURI
      ].freeze

      # Constants that expose file I/O; only their write/delete methods are
      # refused (reads such as File.read stay allowed).
      FILE_CONSTANTS = %w[File IO Dir Pathname].freeze
      FILE_WRITE_METHODS = %w[
        write binwrite open new delete unlink rename truncate
        mkdir rmdir symlink link chmod chown
      ].freeze

      # Raised as JSON-RPC -32602: the arguments (the Ruby code) are refused.
      REFUSED_CODE = -32602

      def self.check!(code)
        return nil unless code.is_a?(String)
        if ripper_available?
          violation = ast_violation(code)
          raise refused(violation, "Ripper AST") if violation
        else
          violation = heuristic_violation(code)
          raise refused(violation, "token deny-list heuristic") if violation
        end
        nil
      end

      def self.refused(violation, how)
        Core::StructuredError.new(
          REFUSED_CODE,
          "safe mode refused: #{violation} (#{how}). Rewrite the code without it, " \
          "using the typed tools or plain SketchUp API. Safe mode guards the MCP " \
          "eval_ruby path against prompt-injected code; it is not a sandbox."
        )
      end

      def self.ripper_available?
        return @ripper_available unless @ripper_available.nil?
        @ripper_available =
          begin
            require "ripper"
            defined?(::Ripper) ? true : false
          rescue LoadError
            false
          end
      end

      # ===== AST path (Ripper) ================================================

      # Returns a violation description or nil. A syntax error (nil sexp) is
      # left to eval, which reports it with the usual SyntaxError diagnosis.
      def self.ast_violation(code)
        sexp = ::Ripper.sexp(code)
        return nil if sexp.nil?
        walk(sexp)
      end

      def self.walk(node)
        return nil unless node.is_a?(Array)
        head = node[0]
        if head.is_a?(Symbol)
          violation = node_violation(head, node)
          return violation if violation
        end
        node.each do |child|
          next unless child.is_a?(Array)
          violation = walk(child)
          return violation if violation
        end
        nil
      end

      def self.node_violation(head, node)
        case head
        when :@const
          name = node[1]
          return "forbidden constant '#{name}'" if FORBIDDEN_CONSTANTS.include?(name)
          nil
        when :xstring_literal
          "backtick / %x command execution"
        when :fcall, :vcall
          tok = node[1]
          tok.is_a?(Array) && tok[0] == :@ident ? method_violation(nil, tok[1]) : nil
        when :command
          tok = node[1]
          tok.is_a?(Array) && tok[0] == :@ident ? method_violation(nil, tok[1]) : nil
        when :call
          # [:call, receiver, op_token, [:@ident, name, pos]]
          tok = node[3]
          return nil unless tok.is_a?(Array) && tok[0] == :@ident
          method_violation(const_name(node[1]), tok[1])
        when :command_call
          # [:command_call, receiver, op_token, [:@ident, name, pos], args]
          tok = node[3]
          return nil unless tok.is_a?(Array) && tok[0] == :@ident
          method_violation(const_name(node[1]), tok[1])
        else
          nil
        end
      end

      def self.method_violation(receiver, name)
        return "call to forbidden method '#{name}'" if FORBIDDEN_METHODS.include?(name)
        if receiver
          root = receiver.split("::").first
          if FILE_CONSTANTS.include?(root) && FILE_WRITE_METHODS.include?(name)
            return "file write/delete via #{receiver}.#{name}"
          end
        end
        nil
      end

      # Constant path of a receiver node ("File", "Net::HTTP"), or nil when the
      # receiver is not a constant.
      def self.const_name(node)
        return nil unless node.is_a?(Array)
        case node[0]
        when :var_ref, :top_const_ref
          tok = node[1]
          tok.is_a?(Array) && tok[0] == :@const ? tok[1] : nil
        when :const_path_ref
          left = const_name(node[1])
          right = node[2]
          right = right[1] if right.is_a?(Array) && right[0] == :@const
          left && right ? "#{left}::#{right}" : nil
        else
          nil
        end
      end

      # ===== Fallback deny-list (no Ripper) ===================================

      # Heuristic token scan: strips quoted strings and comments, then looks
      # for the forbidden names. Documented as a heuristic in the refusal.
      def self.heuristic_violation(code)
        return "backtick / %x command execution" if code =~ /`|%x[\(\[\{<|\/!]/
        stripped = strip_strings_and_comments(code)
        if (match = stripped.match(
          /\b(eval|instance_eval|class_eval|module_eval|system|exec|spawn|popen|fork|syscall|require|require_relative|load|autoload|exit!?|abort|at_exit)\b/
        ))
          return "call to forbidden method '#{match[1]}'"
        end
        if (match = stripped.match(/\b(Socket|TCPSocket|UDPSocket|ObjectSpace|FileUtils|OpenURI)\b/))
          return "forbidden constant '#{match[1]}'"
        end
        return "forbidden constant 'Net'" if stripped =~ /\bNet\s*::/
        if (match = stripped.match(
          /\b(File|IO|Dir|Pathname)\.(write|binwrite|open|new|delete|unlink|rename|truncate|mkdir|rmdir|symlink|link|chmod|chown)\b/
        ))
          return "file write/delete via #{match[1]}.#{match[2]}"
        end
        nil
      end

      def self.strip_strings_and_comments(code)
        code.gsub(/"(?:\\.|[^"\\])*"/, '""')
            .gsub(/'(?:\\.|[^'\\])*'/, "''")
            .gsub(/#[^\n]*/, "")
      end
    end
  end
end
