from __future__ import annotations

from typing import Any

from typing_extensions import NotRequired, TypedDict


class HardwarePart(TypedDict, total=False):
    category: str
    name: str
    brand: str
    model: str
    price: float
    reason: str
    source_url: str


class Message(TypedDict):
    """单条会话消息，构成短期记忆轨迹。"""
    role: str     # "planner" | "build" | "check" | "optimize" | "output" | "tool" | "system"
    content: str


class BuildState(TypedDict):
    # ── 输入 ──────────────────────────────────────────────────────────────────
    user_input: str

    # ── 短期记忆 ───────────────────────────────────────────────────────────────
    messages: NotRequired[list[Message]]          # 本次会话完整执行轨迹

    # ── 规划阶段 ───────────────────────────────────────────────────────────────
    parsed_intent: NotRequired[dict[str, Any]]    # IntentAgent 解析结果
    plan: NotRequired[dict[str, Any]]             # PlannerAgent 输出的装机策略

    # ── 市场调研 ───────────────────────────────────────────────────────────────
    web_search_results: NotRequired[list[dict[str, Any]]]  # Tavily 搜索结果

    # ── 构建阶段 ───────────────────────────────────────────────────────────────
    candidate_build: NotRequired[list[HardwarePart]]
    build_feedback: NotRequired[str]              # CheckAgent → BuildAgent 的修改指令
    local_spec: NotRequired[dict[str, Any]]       # 本机硬件配置（升级场景参考）

    # ── 校验阶段 ───────────────────────────────────────────────────────────────
    compatibility_report: NotRequired[dict[str, Any]]

    # ── 价格 ───────────────────────────────────────────────────────────────────
    price_report: NotRequired[dict[str, Any]]

    # ── 输出 ───────────────────────────────────────────────────────────────────
    final_answer: NotRequired[str]

    # ── 循环控制 ───────────────────────────────────────────────────────────────
    retry_count: NotRequired[int]                 # check→build 回路次数，防止死循环

    # ── 元数据 ─────────────────────────────────────────────────────────────────
    errors: NotRequired[list[str]]
    artifacts: NotRequired[dict[str, Any]]
