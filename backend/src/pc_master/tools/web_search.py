"""Tavily 网络搜索工具封装。

使用前需在 .env 中配置：
  TAVILY_API_KEY=tvly-xxxxxxxxxxxxxxxxxxxx
"""
from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()


class TavilySearchTool:
    """Tavily Search API 封装，返回结构化搜索结果。"""

    def __init__(self, api_key: str | None = None, max_results: int = 5) -> None:
        self.api_key = api_key or os.getenv("TAVILY_API_KEY", "")
        self.max_results = max_results
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise RuntimeError(
                    "未配置 TAVILY_API_KEY，无法调用网络搜索。"
                    "请在 .env 中添加：TAVILY_API_KEY=tvly-xxx"
                )
            from tavily import TavilyClient  # type: ignore[import]
            self._client = TavilyClient(api_key=self.api_key)
        return self._client

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, *, search_depth: str = "basic") -> list[dict[str, Any]]:
        """执行单次搜索，返回结果列表。

        Args:
            query: 搜索关键词
            search_depth: "basic"（快速）或 "advanced"（深度，消耗更多额度）

        Returns:
            list of {"title": str, "url": str, "content": str, "score": float}
        """
        try:
            client = self._get_client()
            response = client.search(
                query=query,
                search_depth=search_depth,
                max_results=self.max_results,
                include_answer=False,
            )
            results = response.get("results", [])
            return [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "content": r.get("content", "")[:500],  # 截断避免 token 过多
                    "score": float(r.get("score", 0.0)),
                }
                for r in results
            ]
        except Exception as exc:
            return [{"title": "搜索失败", "url": "", "content": str(exc), "score": 0.0}]

    def search_batch(self, queries: list[str]) -> list[dict[str, Any]]:
        """批量搜索多个关键词，合并去重后返回。"""
        seen_urls: set[str] = set()
        all_results: list[dict[str, Any]] = []
        for query in queries:
            for result in self.search(query):
                url = result.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    result["query"] = query
                    all_results.append(result)
        # 按相关度降序
        all_results.sort(key=lambda r: r.get("score", 0.0), reverse=True)
        return all_results


# 模块级单例，供 Agent 直接 import 使用
_default_tool: TavilySearchTool | None = None


def get_search_tool() -> TavilySearchTool:
    global _default_tool
    if _default_tool is None:
        _default_tool = TavilySearchTool()
    return _default_tool
