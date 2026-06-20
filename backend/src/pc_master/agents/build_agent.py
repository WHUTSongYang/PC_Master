"""BuildAgent：使用 ReAct 模式，通过工具调用查询数据库和 RAG，选出最优装机配置。

内置工具（rag_search、db_query）始终可用。
MCP 工具通过 mcp_manager 动态发现并自动路由，无需硬编码。
Skill 通过 skill_registry 自动检测匹配并注入 prompt + 工具。
"""
from __future__ import annotations

import json
import logging
from typing import Any

from openai import OpenAI

from pc_master.agents.base import BaseAgent
from pc_master.config import REACT_MAX_STEPS, RAG_TOP_K, DB_QUERY_LIMIT
from pc_master.db import fetch_products_by_category
from pc_master.mcp_client import mcp_manager, TOOL_PREFIX_SEP
from pc_master.prompts.build import (
    BUILTIN_TOOL_DEFINITIONS,
    build_react_system_prompt,
    format_mcp_tool_descriptions,
)
from pc_master.rag.milvus_store import MilvusRAGStore
from pc_master.skills import skill_registry
from pc_master.state import BuildState, HardwarePart

logger = logging.getLogger("pc_master.build")

DEFAULT_BUILD_CATEGORIES = ("CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case")

_CATEGORY_MAP = {
    "cpu": "CPU", "gpu": "GPU", "motherboard": "Motherboard",
    "ram": "Memory", "memory": "Memory", "storage": "Storage",
    "psu": "PSU", "cooler": "Cooler", "case": "Case",
}


class BuildAgent(BaseAgent):
    """ReAct 模式装机配置 Agent。

    工具循环：
      1. rag_search(query, category) → Milvus 向量检索
      2. db_query(category, limit)   → MySQL 价格列表
      3. MCP 动态工具（如 pc-spec__get_full_pc_config）→ MCP Server 工具
    LLM 在多轮工具调用后输出最终 JSON 配置。
    """

    def __init__(
        self,
        rag_store: MilvusRAGStore | None = None,
        openai_client: OpenAI | None = None,
        model: str | None = None,
    ) -> None:
        super().__init__(openai_client=openai_client, model=model)
        self.rag_store = rag_store or MilvusRAGStore()
        # 运行时候选缓存：category → list of products
        self._candidate_cache: dict[str, list[dict[str, Any]]] = {}

    # ── 主入口 ────────────────────────────────────────────────────────────────

    def run(self, state: BuildState) -> BuildState:
        self._candidate_cache.clear()

        intent = state.get("parsed_intent", {})
        plan   = state.get("plan", {})
        budget = intent.get("budget") or 6000
        usage  = intent.get("usage", "general")
        feedback      = state.get("build_feedback", "")
        web_results   = state.get("web_search_results", [])
        retry_count   = state.get("retry_count", 0)
        user_input    = state.get("user_input", "")

        logger.info("BuildAgent 开始: budget=%s, usage=%s, retry=%d, feedback=%s", budget, usage, retry_count, bool(feedback))

        # ── Skill 检测与激活 ──────────────────────────────────────────────
        active_skills = skill_registry.detect(user_input)
        if active_skills:
            logger.info("激活 Skill: %s", [s.name for s in active_skills])
            skill_registry.activate_all(state, active_skills)

        local_spec = state.get("local_spec")
        initial_context = self._build_context(
            budget, usage, intent, plan, feedback, web_results, retry_count, local_spec
        )

        # 动态构建工具列表和 system prompt
        skill_prompts = skill_registry.get_combined_prompt(active_skills)
        tools = self._build_tool_list(active_skills)
        mcp_desc = format_mcp_tool_descriptions()
        system_prompt = build_react_system_prompt(skill_prompts, mcp_desc)

        try:
            final_text, history = self.react_loop(
                system_prompt=system_prompt,
                initial_message=initial_context,
                tools=tools,
                tool_executor=self._execute_tool,
                max_steps=REACT_MAX_STEPS,
            )

            config_json = self._parse_final_json(final_text)
            build = self._config_to_parts(config_json)
            state["candidate_build"] = build
            logger.info("BuildAgent ReAct完成: 选配 %d 件组件", len(build))
            state.setdefault("artifacts", {})["build_react_steps"] = len(history)
            self._log(state, f"ReAct 完成，选配 {len(build)} 件，重试轮={retry_count}")
        except Exception as exc:
            logger.warning("BuildAgent ReAct失败, 降级默认配置: %s", exc)
            self._record_llm_fallback(state, exc)
            state["candidate_build"] = self._simple_fallback(budget, usage)

        state["price_report"] = _make_price_report(state.get("candidate_build", []))
        return state

    # ── 动态工具列表 ───────────────────────────────────────────────────────────
    def _build_tool_list(self, active_skills: list[Any] | None = None) -> list[Any]:
        """合并内置工具 + Skill 工具 + MCP 动态发现工具。"""
        builtin = list(BUILTIN_TOOL_DEFINITIONS)
        skill_tools = skill_registry.get_combined_tools(active_skills or [])
        mcp_tools = mcp_manager.to_openai_tools()
        return builtin + skill_tools + mcp_tools


    # ── 工具执行器（传给 react_loop） ─────────────────────────────────────────
    def _execute_tool(self, tool_name: str, args: dict[str, Any]) -> Any:
        # 内置工具
        if tool_name == "rag_search":
            return self._tool_rag_search(
                query=args.get("query", ""),
                category=args.get("category", ""),
                top_k=int(args.get("top_k", RAG_TOP_K)),
            )
        if tool_name == "db_query":
            return self._tool_db_query(
                category=args.get("category", ""),
                limit=int(args.get("limit", DB_QUERY_LIMIT)),
            )
        # MCP 动态工具路由
        if TOOL_PREFIX_SEP in tool_name:
            return mcp_manager.call_prefixed_tool(tool_name, args)
        return {"error": f"未知工具：{tool_name}"}

    def _tool_rag_search(self, query: str, category: str, top_k: int) -> dict[str, Any]:
        """Milvus 向量检索，按类别过滤返回候选。"""
        try:
            parts = self.rag_store.search_parts(query=query, top_k=top_k)
            filtered = [p for p in parts if str(p.get("category", "")).lower() == category.lower()]
            # 缓存到本轮 candidate pool
            self._candidate_cache.setdefault(category, []).extend(filtered)
            return {
                "source": "milvus_rag",
                "category": category,
                "count": len(filtered),
                "candidates": filtered,
            }
        except Exception as exc:
            return {"source": "milvus_rag", "error": str(exc), "candidates": []}

    def _tool_db_query(self, category: str, limit: int) -> dict[str, Any]:
        """MySQL 数据库查询，返回价格列表。"""
        try:
            products = fetch_products_by_category(category)[:limit]
            enriched = [
                {
                    "category": category,
                    "name": p["name"],
                    "model": p["name"],
                    "price": p["price"],
                    "source_url": p.get("source_url", ""),
                    "reason": "来自 MySQL 价格数据库",
                }
                for p in products
            ]
            self._candidate_cache.setdefault(category, []).extend(enriched)
            return {
                "source": "mysql",
                "category": category,
                "count": len(enriched),
                "candidates": enriched,
            }
        except Exception as exc:
            return {"source": "mysql", "error": str(exc), "candidates": []}

    # ── 结果解析 ───────────────────────────────────────────────────────────────

    def _parse_final_json(self, text: str | None) -> dict[str, Any]:
        """从 LLM 最终输出中提取 JSON 配置。"""
        if not text:
            raise ValueError("LLM 返回了空内容")
        # 尝试直接解析
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        # 尝试提取 ```json ... ``` 块
        import re
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        # 尝试找到第一个 { ... }
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise ValueError(f"无法从 LLM 输出中提取 JSON：{text[:200]}")

    def _config_to_parts(self, config: dict[str, Any]) -> list[HardwarePart]:
        """将 LLM 选出的型号名映射回候选池中的完整记录（含真实价格）。"""
        # 合并所有候选，按 name 索引
        all_candidates: dict[str, dict[str, Any]] = {}
        for products in self._candidate_cache.values():
            for p in products:
                name = str(p.get("name", ""))
                if name:
                    all_candidates[name.lower()] = p

        parts: list[HardwarePart] = []
        for key, category in _CATEGORY_MAP.items():
            if key not in config:
                continue
            selected_name = str(config[key])
            # 精确匹配
            candidate = all_candidates.get(selected_name.lower())
            # 模糊匹配
            if not candidate:
                for cand_name, cand in all_candidates.items():
                    if selected_name.lower() in cand_name or cand_name in selected_name.lower():
                        candidate = cand
                        break
            if not candidate:
                # LLM 选了不在候选池中的型号，抛出异常触发 fallback
                raise ValueError(f"LLM 选择了候选池中不存在的型号（{key}）：{selected_name}")

            part: HardwarePart = {
                "category": category,
                "name": candidate.get("name", selected_name),
                "price": float(candidate.get("price", 0)),
                "reason": candidate.get("reason", "由 BuildAgent ReAct 选配"),
                "source_url": candidate.get("source_url", ""),
            }
            parts.append(part)

        if not parts:
            raise ValueError("未能从候选池中解析出任何组件")
        return parts

    # ── 上下文构建 ─────────────────────────────────────────────────────────────

    def _build_context(
        self,
        budget: int,
        usage: str,
        intent: dict[str, Any],
        plan: dict[str, Any],
        feedback: str,
        web_results: list[dict[str, Any]],
        retry_count: int,
        local_spec: dict[str, Any] | None = None,
    ) -> str:
        ctx: dict[str, Any] = {
            "budget": budget,
            "usage": usage,
            "preferences": intent.get("preferences", {}),
            "plan": {
                "strategy": plan.get("strategy", "balanced"),
                "budget_allocation": plan.get("budget_allocation", {}),
                "constraints": plan.get("constraints", []),
            },
            "retry_count": retry_count,
        }
        if feedback:
            ctx["build_feedback"] = feedback
            ctx["instruction"] = "本轮为修复重试，必须根据 build_feedback 的指令修正对应组件"
        if web_results:
            ctx["market_info"] = [
                {"title": r.get("title"), "content": r.get("content", "")[:200]}
                for r in web_results[:5]
            ]
        if local_spec:
            ctx["local_spec"] = local_spec
            ctx["instruction_override"] = (
                "升级场景：上面 local_spec 是用户当前的电脑配置。"
                "请基于该配置推荐升级方案，新组件必须与保留的现有组件兼容。"
                "未指定更换的部件沿用现有型号。"
            )
        return json.dumps(ctx, ensure_ascii=False)

    # ── 降级方案 ───────────────────────────────────────────────────────────────

    def _simple_fallback(self, budget: int, usage: str) -> list[HardwarePart]:
        gpu = "RTX 4060 8GB" if budget < 8000 else "RTX 4070 SUPER 12GB"
        cpu = "Ryzen 5 7600" if usage == "gaming" else "Core i5-13400F"
        return [
            {"category": "CPU",         "name": cpu,                        "price": 1299, "reason": "降级方案默认CPU"},
            {"category": "GPU",         "name": gpu,                        "price": 2499 if budget < 8000 else 4299, "reason": "降级方案默认显卡"},
            {"category": "Motherboard", "name": "微星 B760M MORTAR WIFI DDR5", "price": 899,  "reason": "降级方案默认主板"},
            {"category": "Memory",      "name": "金士顿 32GB DDR5 6000",   "price": 599,  "reason": "降级方案默认内存"},
            {"category": "Storage",     "name": "三星 1TB NVMe PCIe 4.0",  "price": 499,  "reason": "降级方案默认硬盘"},
            {"category": "PSU",         "name": "海韵 Focus GX-750 750W",   "price": 599,  "reason": "降级方案默认电源"},
            {"category": "Cooler",      "name": "利民 Frozen Edge 240 AIO", "price": 349,  "reason": "降级方案默认散热"},
            {"category": "Case",        "name": "爱国者 MATX 白色机箱",     "price": 299,  "reason": "降级方案默认机箱"},
        ]


def _make_price_report(build: list[HardwarePart]) -> dict[str, Any]:
    """根据 build 已有价格汇总 price_report。"""
    items = [
        {
            "category": part.get("category", ""),
            "name": str(part.get("name", "")),
            "price": float(part.get("price", 0)),
            "source_url": str(part.get("source_url", "")),
        }
        for part in build
    ]
    return {
        "total_price": sum(item["price"] for item in items),
        "currency": "CNY",
        "source": "candidate_build",
        "items": items,
        "warnings": [],
    }