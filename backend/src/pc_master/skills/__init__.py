"""Agent Skill 系统 —— 技能注册 + 自动发现 + 按需激活。

新增技能：在 skills/ 目录创建模块，继承 AgentSkill 基类，
然后在下方 _auto_discover() 中导入即可。

使用方式：
    from pc_master.skills import skill_registry
    active_skills = skill_registry.detect(user_input)
"""
from pc_master.skills.base import AgentSkill
from pc_master.skills.registry import SkillRegistry, skill_registry


def _auto_discover() -> None:
    """自动导入并注册所有 Skill 模块。

    新增 Skill 时在此函数中添加 import 即可。
    """
    from pc_master.skills.pc_spec_build import PCSpecBuildSkill
    skill_registry.register(PCSpecBuildSkill())


_auto_discover()

__all__ = ["AgentSkill", "SkillRegistry", "skill_registry"]