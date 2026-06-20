"""集中管理所有 Agent 的 System Prompt。"""
from pc_master.prompts.planner import PLANNER_PROMPT
from pc_master.prompts.build import (
    BUILD_REACT_PROMPT,
    BUILTIN_TOOL_DEFINITIONS,
    build_react_system_prompt,
    format_mcp_tool_descriptions,
)
from pc_master.prompts.check import CHECK_PROMPT, CHECK_REFLECTION_PROMPT
from pc_master.prompts.output import OUTPUT_PROMPT

__all__ = [
    "PLANNER_PROMPT",
    "BUILD_REACT_PROMPT",
    "BUILTIN_TOOL_DEFINITIONS",
    "build_react_system_prompt",
    "format_mcp_tool_descriptions",
    "CHECK_PROMPT",
    "CHECK_REFLECTION_PROMPT",
    "OUTPUT_PROMPT",
]