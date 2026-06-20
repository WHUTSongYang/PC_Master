"""SkillRegistry —— 技能注册 + 自动发现 + 按需激活。

BuildAgent 通过 skill_registry.detect(user_input) 匹配活跃技能，
自动注入 prompt 和工具，无需硬编码。
"""
from __future__ import annotations

import logging
from typing import Any

from pc_master.skills.base import AgentSkill
from pc_master.state import BuildState

logger = logging.getLogger(__name__)


class SkillRegistry:
    """技能注册表：管理所有已注册的 AgentSkill。

    使用方式：
        from pc_master.skills import skill_registry
        active = skill_registry.detect(user_input)
    """

    def __init__(self) -> None:
        self._skills: dict[str, AgentSkill] = {}

    # ── 注册 ──────────────────────────────────────────────────────────────────

    def register(self, skill: AgentSkill) -> None:
        """注册一个技能实例。"""
        if skill.name in self._skills:
            logger.warning("技能 '%s' 已注册，将被覆盖", skill.name)
        self._skills[skill.name] = skill
        logger.info("注册技能: %s (触发词: %s)", skill.name, skill.trigger_keywords[:5])

    def unregister(self, name: str) -> None:
        self._skills.pop(name, None)

    @property
    def registered_skills(self) -> dict[str, AgentSkill]:
        return dict(self._skills)

    # ── 检测 ──────────────────────────────────────────────────────────────────

    def detect(self, user_input: str) -> list[AgentSkill]:
        """根据用户输入匹配所有激活的技能，按优先级降序返回。

        Args:
            user_input: 用户原始输入文本

        Returns:
            匹配的技能列表，按 priority 降序
        """
        if not user_input:
            return []
        matched = [s for s in self._skills.values() if s.match(user_input)]
        matched.sort(key=lambda s: s.priority, reverse=True)
        if matched:
            logger.info(
                "Skill 匹配: input='%s' → %s",
                user_input[:60],
                [(s.name, s.priority) for s in matched],
            )
        return matched

    # ── 组合输出 ──────────────────────────────────────────────────────────────

    def get_combined_prompt(self, skills: list[AgentSkill] | None = None) -> str:
        """合并所有给定 Skill 的 prompt snippet。"""
        if skills is None:
            skills = list(self._skills.values())
        if not skills:
            return ""
        snippets = [s.get_prompt_snippet() for s in skills]
        return "\n\n".join(f"## Skill: {s.name}\n{snip}" for s, snip in zip(skills, snippets) if snip)

    def get_combined_tools(self, skills: list[AgentSkill] | None = None) -> list[Any]:
        """合并所有给定 Skill 的额外工具。"""
        if skills is None:
            skills = list(self._skills.values())
        tools: list[Any] = []
        for s in skills:
            tools.extend(s.get_extra_tools())
        return tools

    def activate_all(self, state: BuildState, skills: list[AgentSkill] | None = None) -> None:
        """执行所有给定 Skill 的 on_activate 钩子。"""
        if skills is None:
            skills = list(self._skills.values())
        for s in skills:
            try:
                s.on_activate(state)
            except Exception as exc:
                logger.warning("Skill '%s' on_activate 失败: %s", s.name, exc)


# ── 全局单例 ─────────────────────────────────────────────────────────────────

skill_registry = SkillRegistry()