"""PlannerAgent：根据解析后的用户意图制定装机策略计划。"""
from __future__ import annotations

import logging
from typing import Any

from pc_master.agents.base import BaseAgent
from pc_master.prompts.planner import PLANNER_PROMPT
from pc_master.state import BuildState

logger = logging.getLogger("pc_master.planner")

# 各场景默认预算分配比例（GPU 优先 gaming，CPU 优先 productivity）
_DEFAULT_ALLOCATIONS: dict[str, dict[str, float]] = {
    "gaming": {
        "GPU": 0.40, "CPU": 0.18, "Motherboard": 0.10,
        "Memory": 0.08, "Storage": 0.07, "PSU": 0.07, "Cooler": 0.04, "Case": 0.06,
    },
    "productivity": {
        "GPU": 0.20, "CPU": 0.30, "Motherboard": 0.12,
        "Memory": 0.12, "Storage": 0.10, "PSU": 0.07, "Cooler": 0.05, "Case": 0.04,
    },
    "office": {
        "GPU": 0.10, "CPU": 0.25, "Motherboard": 0.15,
        "Memory": 0.15, "Storage": 0.12, "PSU": 0.10, "Cooler": 0.05, "Case": 0.08,
    },
    "balanced": {
        "GPU": 0.30, "CPU": 0.22, "Motherboard": 0.11,
        "Memory": 0.10, "Storage": 0.08, "PSU": 0.08, "Cooler": 0.05, "Case": 0.06,
    },
}


class PlannerAgent(BaseAgent):
    """根据 parsed_intent 制定装机策略，输出 plan 写入 State。"""

    def run(self, state: BuildState) -> BuildState:
        intent = state.get("parsed_intent", {})
        logger.info("PlannerAgent 输入: budget=%s, usage=%s", intent.get("budget"), intent.get("usage"))
        try:
            plan = self.llm.chat_json(PLANNER_PROMPT, {"parsed_intent": intent})
            plan = self._normalize_plan(plan, intent)
        except Exception as exc:
            logger.warning("PlannerAgent LLM失败, 降级默认策略: %s", exc)
            self._record_llm_fallback(state, exc)
            plan = self._fallback_plan(intent)

        state["plan"] = plan
        self._log(state, f"策略={plan.get('strategy')}，搜索词={plan.get('search_keywords')}")
        return state

    def _normalize_plan(self, plan: dict[str, Any], intent: dict[str, Any]) -> dict[str, Any]:
        strategy = plan.get("strategy", "balanced")
        if strategy not in _DEFAULT_ALLOCATIONS:
            strategy = "balanced"

        allocation = plan.get("budget_allocation") or _DEFAULT_ALLOCATIONS[strategy]
        keywords = plan.get("search_keywords") or self._default_keywords(intent)
        constraints = plan.get("constraints") or []

        # 从 intent 中补充约束
        prefs = intent.get("preferences", {})
        if isinstance(prefs, dict):
            if prefs.get("prefer_nvidia") and "N卡（NVIDIA）" not in constraints:
                constraints.append("显卡必须为 NVIDIA（RTX 系列）")
            if prefs.get("prefer_amd") and "AMD CPU" not in constraints:
                constraints.append("CPU 优先选择 AMD Ryzen 系列")
            if prefs.get("prefer_intel") and "Intel CPU" not in constraints:
                constraints.append("CPU 优先选择 Intel Core 系列")
            if prefs.get("prefer_small_case"):
                constraints.append("机箱规格：MATX 或 ITX")

        return {
            "strategy": strategy,
            "priority_components": plan.get("priority_components", ["GPU", "CPU"]),
            "budget_allocation": allocation,
            "search_keywords": keywords[:4],
            "constraints": constraints,
            "notes": plan.get("notes", ""),
        }

    def _fallback_plan(self, intent: dict[str, Any]) -> dict[str, Any]:
        usage = intent.get("usage", "balanced")
        if usage not in _DEFAULT_ALLOCATIONS:
            usage = "balanced"
        strategy = "gaming" if usage == "gaming" else usage
        return {
            "strategy": strategy,
            "priority_components": ["GPU", "CPU"] if strategy == "gaming" else ["CPU", "GPU"],
            "budget_allocation": _DEFAULT_ALLOCATIONS.get(strategy, _DEFAULT_ALLOCATIONS["balanced"]),
            "search_keywords": self._default_keywords(intent),
            "constraints": [],
            "notes": "规划降级：使用默认策略模板",
        }

    def _default_keywords(self, intent: dict[str, Any]) -> list[str]:
        budget = intent.get("budget", 6000)
        usage = intent.get("usage", "gaming")
        prefs = intent.get("preferences", {})
        brand = ""
        if isinstance(prefs, dict) and prefs.get("prefer_nvidia"):
            brand = "RTX"
        elif isinstance(prefs, dict) and prefs.get("prefer_amd"):
            brand = "RX"
        else:
            brand = "RTX"

        gpu_budget = int(budget * 0.38)
        return [
            f"{brand} 显卡 {gpu_budget}元 推荐 2026",
            f"{'游戏' if usage == 'gaming' else '办公'} 装机 {budget}元 配置单 2026",
            "主板 DDR5 推荐 2026",
        ]
