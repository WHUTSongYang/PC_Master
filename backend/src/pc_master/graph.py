"""LangGraph Agentic System 主图。

执行流程：
  intent_agent → planner_agent → web_search_agent → build_agent
      ↓
  check_agent
      ├── passed=True  → output_agent → END
      └── passed=False & retry < MAX_RETRIES → build_agent（带 feedback）
      └── passed=False & retry >= MAX_RETRIES → output_agent（带警告继续）

特性：
- 动态路由：check→build 反馈回路
- retry_count 防止死循环
- 短期记忆：messages 随 State 全程传递
- 所有 Agent 降级安全：LLM 不可用时走本地规则
"""
from __future__ import annotations

import logging

from openai import OpenAI

from langgraph.graph import END, START, StateGraph

from pc_master.agents.intent_agent import IntentAgent
from pc_master.agents.planner_agent import PlannerAgent
from pc_master.agents.web_search_agent import WebSearchAgent
from pc_master.agents.build_agent import BuildAgent
from pc_master.agents.check_agent import CheckAgent
from pc_master.agents.output_agent import OutputAgent
from pc_master.config import MAX_RETRIES
from pc_master.state import BuildState

logger = logging.getLogger("pc_master.graph")


# ── 路由函数 ────────────────────────────────────────────────────────────────

def route_after_check(state: BuildState) -> str:
    """check_agent 完成后的动态路由。

    - 兼容性通过 → output_agent
    - 兼容性不通过 & 未超重试上限 → build_agent（重试，携带 feedback）
    - 兼容性不通过 & 已超重试上限 → output_agent（带兼容性警告继续）
    """
    report = state.get("compatibility_report", {})
    retry  = state.get("retry_count", 0)

    passed = report.get("passed", True)
    logger.info("路由决策: compatibility_passed=%s, retry_count=%d", passed, retry)

    if passed:
        logger.info("→ 路由到 output_agent（兼容性通过）")
        return "output_agent"
    if retry < MAX_RETRIES:
        logger.info("→ 路由到 build_agent（重试 #%d）", retry + 1)
        return "build_agent"
    logger.info("→ 路由到 output_agent（已达最大重试，带警告继续）")
    return "output_agent"


# ── 节点包装函数（负责递增 retry_count） ─────────────────────────────────────
def _build_node(agent: BuildAgent):
    """包装 BuildAgent.run，在每次被 check 路由回来时递增 retry_count。"""
    def _run(state: BuildState) -> BuildState:
        # 只有在有 compatibility_report（即已经过 check）且未通过时才递增
        report = state.get("compatibility_report", {})
        if report and not report.get("passed", True):
            state["retry_count"] = state.get("retry_count", 0) + 1
            logger.info("BuildAgent 重试: retry_count 递增为 %d", state["retry_count"])
        logger.info("── BuildAgent 开始执行 ──")
        result = agent.run(state)
        logger.info("── BuildAgent 执行完成 ──")
        return result
    return _run


# ── 图构建 ─────────────────────────────────────────────────────────────────

# ── 节点日志包装 ────────────────────────────────────────────────────────────
def _wrap_node(name: str, fn):
    """为每个节点添加进入/退出日志。"""
    def _run(state: BuildState) -> BuildState:
        logger.info("▶▶ 进入节点: %s", name)
        result = fn(state)
        logger.info("◀◀ 退出节点: %s", name)
        return result
    return _run


def create_pc_build_graph(openai_client: OpenAI | None = None, model: str | None = None):
    """创建并编译完整的 Agentic PC Build 图。

    Args:
        openai_client: 可选的 OpenAI 客户端（测试时注入 mock）
        model: 可选的模型名称覆盖
    """
    kwargs = {"openai_client": openai_client, "model": model}

    intent_agent     = IntentAgent(**kwargs)
    planner_agent    = PlannerAgent(**kwargs)
    web_search_agent = WebSearchAgent(**kwargs)
    build_agent      = BuildAgent(**kwargs)
    check_agent      = CheckAgent(**kwargs)
    output_agent     = OutputAgent(**kwargs)

    graph = StateGraph(BuildState)

    # 注册节点 node action（所有节点加日志包装）
    graph.add_node("intent_agent",     _wrap_node("intent_agent", intent_agent.run))
    graph.add_node("planner_agent",    _wrap_node("planner_agent", planner_agent.run))
    graph.add_node("web_search_agent", _wrap_node("web_search_agent", web_search_agent.run))
    graph.add_node("build_agent",      _build_node(build_agent))
    graph.add_node("check_agent",      _wrap_node("check_agent", check_agent.run))
    graph.add_node("output_agent",     _wrap_node("output_agent", output_agent.run))

    # 固定边：线性前向流
    graph.add_edge(START,              "intent_agent")
    graph.add_edge("intent_agent",     "planner_agent")
    graph.add_edge("planner_agent",    "web_search_agent")
    graph.add_edge("web_search_agent", "build_agent")
    graph.add_edge("build_agent",      "check_agent")

    # 动态边：check → build（重试）或 check → output（通过/放弃重试）
    graph.add_conditional_edges(
        "check_agent",
        route_after_check,
        {
            "build_agent":    "build_agent",
            "output_agent":   "output_agent",
        },
    )

    # 固定边：输出 → 结束
    graph.add_edge("output_agent", END)

    return graph.compile()


def run_pc_build_assistant(user_input: str) -> BuildState:
    """运行完整的 Agentic 装机助手，返回最终 State。"""
    logger.info("===== 开始运行装机助手 =====")
    logger.info("用户输入: %s", user_input)

    graph = create_pc_build_graph()
    initial_state: BuildState = {
        "user_input":  user_input,
        "retry_count": 0,
        "messages":    [],
        "errors":      [],
        "artifacts":   {},
    }

    result = graph.invoke(initial_state)

    logger.info("===== 装机助手运行完成 =====")
    logger.info("最终 State 字段: %s", list(result.keys()))
    logger.info("errors: %s", result.get("errors", []))
    logger.info("retry_count: %d", result.get("retry_count", 0))

    final_answer = result.get("final_answer")
    if final_answer:
        logger.info("final_answer 长度: %d 字符", len(final_answer))
    else:
        logger.warning("final_answer 为空！")

    candidate_build = result.get("candidate_build") or []
    logger.info("candidate_build 数量: %d", len(candidate_build))

    return result
