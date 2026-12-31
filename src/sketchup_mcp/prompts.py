"""MCP prompts for the MCP Server for SketchUp.

Imported for its side effect (FastMCP decorator registration). See
``app.py`` — the import sits next to ``import sketchup_mcp.tools``.
"""
from sketchup_mcp.app import mcp
from sketchup_mcp.strategy_prompt import STRATEGY_TEXT as _STRATEGY_TEXT


@mcp.prompt(
    name="sketchup_modeling_strategy",
    description=(
        "How to use SketchUp MCP tools effectively: pre-flight checks, "
        "typed-tools-vs-eval_ruby priority, units/angles conventions, "
        "verification after mutations, error recovery, known traps."
    ),
)
def sketchup_modeling_strategy() -> str:
    return _STRATEGY_TEXT
