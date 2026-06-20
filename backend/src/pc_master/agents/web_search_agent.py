"""WebSearchAgent：调用 Tavily 搜索市场行情，为 BuildAgent 提供参考。"""
from __future__ import annotations

import logging

from pc_master.agents.base import BaseAgent
from pc_master.state import BuildState
from pc_master.tools.web_search import get_search_tool

logger = logging.getLogger("pc_master.web_search")


class WebSearchAgent(BaseAgent):
    """根据 plan["search_keywords"] 调用 Tavily 搜索市场行情。

    搜索结果写入 state["web_search_results"]，供 BuildAgent ReAct 循环参考。
    若 Tavily API Key 未配置或搜索失败，静默跳过，不影响主流程。
    """

    def run(self, state: BuildState) -> BuildState:
        plan = state.get("plan", {})
        keywords: list[str] = plan.get("search_keywords", [])

        if not keywords:
            logger.info("WebSearchAgent: 无搜索关键词，跳过")
            self._log(state, "无搜索关键词，跳过网络搜索")
            state["web_search_results"] = []
            return state

        tool = get_search_tool()
        if not tool.available:
            logger.info("WebSearchAgent: TAVILY_API_KEY 未配置，跳过")
            self._log(state, "TAVILY_API_KEY 未配置，跳过网络搜索")
            state["web_search_results"] = []
            return state

        try:
            results = tool.search_batch(keywords)
            state["web_search_results"] = results
            logger.info("WebSearchAgent: 搜索 %d 个关键词，获取 %d 条结果", len(keywords), len(results))
            self._log(
                state,
                f"搜索 {len(keywords)} 个关键词，获取 {len(results)} 条结果",
            )
        except Exception as exc:
            self._record_llm_fallback(state, exc)
            state["web_search_results"] = []

        return state
