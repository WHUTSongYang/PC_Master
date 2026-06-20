"""AgentSkill 基类 —— 定义技能的标准接口。

新增技能：继承 AgentSkill，实现 get_prompt_snippet()，
放到 skills/ 目录即可被自动发现，无需改 Agent 代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from openai.types.chat import ChatCompletionToolParam

from pc_master.state import BuildState


class AgentSkill(ABC):
    """技能基类。子类只需定义类属性 + 实现 get_prompt_snippet()。

    新增技能的步骤：
        1. 在 skills/ 目录创建模块文件
        2. 继承 AgentSkill，设置类属性
        3. 实现 get_prompt_snippet() 返回 prompt 片段
        4. 可选实现 get_extra_tools()、on_activate()
        5. 在 skills/__init__.py 中导入新模块
    """

    # ── 子类必须设置 ──────────────────────────────────────────────────────────

    name: str = ""                # 技能名称，如 "pc_spec_build"
    description: str = ""         # 简短描述
    trigger_keywords: list[str] = []  # 触发关键词（匹配任一即激活）
    priority: int = 0             # 优先级，数值越大越靠前

    # ── 子类可选覆盖 ──────────────────────────────────────────────────────────

    def match(self, user_input: str) -> bool:
        """基于关键词匹配判断是否触发此技能。"""
        lowered = user_input.lower()
        return any(k.lower() in lowered for k in self.trigger_keywords)

    @abstractmethod
    def get_prompt_snippet(self) -> str:
        """返回要注入到 system prompt 中的技能说明文本。

        BuildAgent 会将所有激活 Skill 的 prompt_snippet 拼接到
        system prompt 中。该文本应包含：
        - 技能触发条件
        - 执行步骤
        - 关键规则/约束
        """
        ...

    def get_extra_tools(self) -> list[ChatCompletionToolParam]:
        """返回技能需要的额外 OpenAI 工具定义。

        MCP 工具由 mcp_manager 统一管理，不需要在这里返回。
        只用于技能独有的非 MCP 工具。
        """
        return []

    def on_activate(self, state: BuildState) -> None:
        """技能激活时的钩子。可在 ReAct 循环前修改 state（如预查数据）。"""
        pass