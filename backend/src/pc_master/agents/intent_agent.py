from __future__ import annotations

import logging
import re
from typing import Any

from pc_master.agents.base import BaseAgent
from pc_master.state import BuildState

logger = logging.getLogger("pc_master.intent")


INTENT_AGENT_PROMPT = """
你是一个需求解析专家，你的任务是将用户的自然语言需求转换为结构化数据。

要求：
1. 提取关键信息：
   - 预算（budget）
   - 使用场景（gaming / office / design / streaming）
   - CPU品牌偏好（Intel / AMD / 无）
   - GPU需求等级（low / mid / high）
   - 是否需要显示器/外设
   - 其他偏好（性价比 / 静音 / 小机箱 / RGB 等）

2. 如果信息缺失：
   - 使用合理默认值（不要询问用户）

输出JSON（严格格式）：
{
  "budget": number,
  "usage": [],
  "cpu_brand": "",
  "gpu_level": "",
  "preferences": [],
  "constraints": []
}

禁止：
- 输出解释
- 输出多余文本
"""

class IntentAgent(BaseAgent):
    """Extract budget, usage, and preferences from the user's request."""

    def run(self, state: BuildState) -> BuildState:
        user_input = state["user_input"]
        logger.info("IntentAgent 输入: %s", user_input)
        try:
            intent = self.llm.chat_json(
                INTENT_AGENT_PROMPT,
                {"user_input": user_input},
            )
            state["parsed_intent"] = self._normalize_intent(intent, user_input)
            logger.info("IntentAgent LLM解析: budget=%s, usage=%s", state["parsed_intent"].get("budget"), state["parsed_intent"].get("usage"))
            return state
        except Exception as exc:
            logger.warning("IntentAgent LLM失败, 降级正则提取: %s", exc)
            self._record_llm_fallback(state, exc)

        budget = self._extract_budget(user_input)
        usage = self._extract_usage(user_input)
        preferences = self._extract_preferences(user_input)

        state["parsed_intent"] = {
            "budget": budget,
            "usage": usage,
            "preferences": preferences,
            "raw_text": user_input,
        }
        return state

    def _normalize_intent(self, intent: dict[str, Any], raw_text: str) -> dict[str, Any]:
        usage = intent.get("usage") or "general"
        if isinstance(usage, list):
            usage = usage[0] if usage else "general"

        preferences = intent.get("preferences") or {}
        if isinstance(preferences, list):
            preferences = {"items": preferences}

        return {
            "budget": intent.get("budget"),
            "usage": usage,
            "cpu_brand": intent.get("cpu_brand", ""),
            "gpu_level": intent.get("gpu_level", ""),
            "preferences": preferences,
            "constraints": intent.get("constraints", []),
            "raw_text": raw_text,
        }

    def _extract_budget(self, text: str) -> int | None:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:万|w|W)", text)
        if match:
            return int(float(match.group(1)) * 10000)

        match = re.search(r"(\d{4,6})\s*(?:元|块|预算)?", text)
        if match:
            return int(match.group(1))

        return None

    def _extract_usage(self, text: str) -> str:
        usage_keywords: dict[str, list[str]] = {
            "gaming": ["游戏", "电竞", "3a", "吃鸡", "原神", "永劫"],
            "productivity": ["剪辑", "渲染", "建模", "生产力", "设计", "视频"],
            "office": ["办公", "学习", "网课", "文档"],
            "ai": ["ai", "大模型", "深度学习", "训练", "推理"],
        }

        lowered = text.lower()
        for usage, keywords in usage_keywords.items():
            if any(keyword in lowered for keyword in keywords):
                return usage
        return "general"

    def _extract_preferences(self, text: str) -> dict[str, Any]:
        lowered = text.lower()
        return {
            "prefer_amd": "amd" in lowered or "锐龙" in lowered,
            "prefer_intel": "intel" in lowered or "英特尔" in lowered or "酷睿" in lowered,
            "prefer_nvidia": "nvidia" in lowered or "英伟达" in lowered or "rtx" in lowered,
            "prefer_small_case": "小机箱" in text or "itx" in lowered,
            "avoid_rgb": "不要光污染" in text or "无光" in text,
        }
