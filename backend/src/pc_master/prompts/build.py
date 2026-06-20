"""BuildAgent ReAct System Prompt 与内置 Tool Definitions。

MCP 工具通过 mcp_manager 动态发现注入。
Skill 通过 skill_registry 动态匹配注入。
"""
from __future__ import annotations

from openai.types.chat import ChatCompletionToolParam

# ── 基础 Prompt（不含 Skill 逻辑，Skill 通过 skill_registry 动态注入）─────────

BUILD_REACT_PROMPT = """你是一个专业 DIY 装机专家，使用 ReAct 模式工作。

## 基本流程

1. Thought → 分析需求，决定下一步查什么
2. Action → 调用工具（rag_search / db_query / MCP工具）
3. Observation → 分析工具返回结果
4. 重复直到收集齐全所有必需组件的候选
5. Final → 选出最优配置，输出 JSON

## 约束

- 所有型号必须来自工具返回的候选数据（禁止编造）
- 必须覆盖 8 类：CPU、GPU、Motherboard、Memory、Storage、PSU、Cooler、Case
- 总价不得超过 budget
- 有 build_feedback 时优先满足修改指令
- 复制候选数据中的 name 字段，不得改写
- Skill 说明中如有特殊规则，优先于本段通用约束

## 输出

```json
{
  "cpu": "完整型号名",
  "gpu": "完整型号名",
  "motherboard": "完整型号名",
  "ram": "完整型号名",
  "storage": "完整型号名",
  "psu": "完整型号名",
  "cooler": "完整型号名",
  "case": "完整型号名"
}
```

禁止输出 JSON 之外的文字。
"""

# ── Skill prompt 注入模板 ──────────────────────────────────────────────────────

SKILL_INJECTION_TEMPLATE = """
## 激活的技能

以下技能已根据用户需求自动激活，请优先遵循其中的规则：

{skill_prompts}
"""

# ── MCP 工具注入模板 ───────────────────────────────────────────────────────────

MCP_TOOLS_INJECTION_TEMPLATE = """
## 可用 MCP 工具

以下工具可查询用户本机真实硬件数据：

{mcp_tool_descriptions}

使用规则：
- 格式：服务器名__工具名（如 pc-spec__get_full_pc_config）
- 返回 error 则静默跳过，不阻塞后续流程
"""

# ── 内置工具（不含 MCP 动态工具）───────────────────────────────────────────────

BUILTIN_TOOL_DEFINITIONS: list[ChatCompletionToolParam] = [
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": "从 Milvus 向量知识库中语义搜索相关硬件候选，返回匹配度最高的结果。适合根据用途/预算模糊搜索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索查询，描述需求，如'预算2000元游戏显卡 RTX 系列'",
                    },
                    "category": {
                        "type": "string",
                        "description": "硬件类别：CPU/GPU/Motherboard/Memory/Storage/PSU/Cooler/Case",
                        "enum": ["CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case"],
                    },
                    "top_k": {"type": "integer", "description": "返回候选数量，默认 5", "default": 5},
                },
                "required": ["query", "category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "db_query",
            "description": "从 MySQL 查询指定类别全部硬件，按价格升序返回。适合需要完整价格列表时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "硬件类别",
                        "enum": ["CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case"],
                    },
                    "limit": {"type": "integer", "description": "返回条数上限，默认 20", "default": 20},
                },
                "required": ["category"],
            },
        },
    },
]


def build_react_system_prompt(
    skill_prompts: str = "",
    mcp_tool_descriptions: str = "",
) -> str:
    """构建 BuildAgent 的 system prompt，动态注入 Skill 和 MCP 工具说明。

    Args:
        skill_prompts: 已激活 Skill 的 prompt 合并文本（由
            skill_registry.get_combined_prompt() 生成）。
        mcp_tool_descriptions: MCP 工具的可读描述（由
            mcp_manager.format_tool_descriptions() 生成）。

    Returns:
        完整的 system prompt 字符串。
    """
    prompt = BUILD_REACT_PROMPT
    if skill_prompts:
        prompt += SKILL_INJECTION_TEMPLATE.format(skill_prompts=skill_prompts)
    if mcp_tool_descriptions:
        prompt += MCP_TOOLS_INJECTION_TEMPLATE.format(
            mcp_tool_descriptions=mcp_tool_descriptions,
        )
    return prompt


def format_mcp_tool_descriptions() -> str:
    """从 MCP Client Manager 获取已发现工具的可读描述。"""
    from pc_master.mcp_client import mcp_manager
    return mcp_manager.format_tool_descriptions()