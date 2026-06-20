"""本机配置装机 Skill —— 查询用户真实硬件，按兼容性规则推荐升级/装机方案。"""
from __future__ import annotations

import logging
from typing import Any

from openai.types.chat import ChatCompletionToolParam

from pc_master.skills.base import AgentSkill
from pc_master.state import BuildState

logger = logging.getLogger(__name__)


class PCSpecBuildSkill(AgentSkill):
    """基于本机真实配置的装机推荐技能。

    触发条件：
        - 用户提到升级/更换/加装 + "我的电脑/本机/现有"
        - 输入上下文包含 [现有配置] 标记
        - 用户询问自己电脑配置或兼容性问题
    """

    name = "pc_spec_build"
    description = "基于本机真实硬件配置的装机/升级推荐"
    trigger_keywords = [
        "升级", "换显卡", "换CPU", "换cpu", "换gpu", "加装",
        "我的电脑", "本机", "现有配置", "现有电脑", "当前配置",
        "能不能换", "兼容", "能换什么", "我的配置",
        "查一下我的", "我电脑", "电脑配置", "配置是什么",
    ]
    priority = 10

    def get_prompt_snippet(self) -> str:
        return """## Skill — 本机配置装机

你现在拥有本机配置装机能力。当用户需求满足触发条件时，按以下步骤执行：

### Step 0 — 检查是否已提供配置
如果用户输入中已有 `[现有配置]` 段落，直接读取该数据，跳过 Step 1。

### Step 1 — 获取本机配置（仅在未提供时）
调用 pc-spec__get_full_pc_config（无参数）获取完整硬件信息。
若返回 error 或工具不可用，跳过此 Skill，按普通装机流程处理。

### Step 2 — 提取兼容性约束
从返回数据提取关键信息作为后续选配硬约束：
- CPU socket 类型（从 cpu.name 推断，如 Ryzen 7000/9000 → AM5）
- 主板芯片组（从 motherboard.product 推断，如 B650M → AM5 B650）
- 内存类型（memory.type → DDR4/DDR5，新内存必须同代）
- 内存频率（取 sticks 中最低 speed_mhz，新内存不低于此值）
- 电源功率估算（无直接数据，GPU 升级时保守选择）

### Step 3 — 判断升级范围
- 用户指定了具体部件 → 只换该部件，其余保留现有型号
- 用户说「全面升级」 → 预算内更换多个部件
- 用户只询问配置 → 不推荐，但后续自然引导到装机

### Step 4 — 兼容性约束选配
- 新 CPU 必须匹配现有主板 socket 和芯片组
- 新内存 DDR 版本必须与现有一致
- RTX 4070+ 显卡建议 750W+ 电源
- PCIe 4.0 SSD 需芯片组支持

### Step 5 — 输出
输出完整 8 类配置 JSON。未更换的部件保留现有型号名。"""

    def get_extra_tools(self) -> list[ChatCompletionToolParam]:
        return []  # pc-spec 工具由 MCP 动态发现提供

    def on_activate(self, state: BuildState) -> None:
        """激活时预查本机配置，写入 state.local_spec。"""
        if state.get("local_spec"):
            return  # 已有数据，不重复查询
        try:
            from pc_master.tools.local_spec import get_local_pc_config
            config = get_local_pc_config()
            if config:
                state["local_spec"] = config
                logger.info("pc_spec_build: 预查本机配置成功")
        except Exception as exc:
            logger.warning("pc_spec_build: 预查本机配置失败: %s", exc)