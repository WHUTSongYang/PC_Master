"""对话管理核心逻辑：多轮对话引导 + SSE 事件生成。

四个阶段：
  chatting   — 用户闲聊或一般问答，直接用 LLM 回答
  gathering  — 用户提出装机需求，Agent 逐步询问缺失信息（预算、用途等）
  generating — 信息充分后调用 LangGraph 生成完整配置单
  refining   — 用户追问或修改配置，重新调整配置
"""
from __future__ import annotations

import json
import logging
from typing import Any, Generator

from pc_master.llm import LLMClient, LLMUnavailableError
from pc_master.session_store import ChatSession

logger = logging.getLogger(__name__)

# ── 意图识别 Prompt ──────────────────────────────────────────────────────────

INTENT_DETECT_PROMPT = """你是「智能电脑助手」，需要判断用户当前消息的意图。

根据用户最新消息和对话历史，判断意图类别：

1. build_request — 用户想要装机/配电脑/买硬件/推荐配置等（关键词：装机、配电脑、买电脑、推荐配置、显卡、CPU、预算、游戏电脑、办公电脑等）
2. upgrade_request — 用户明确要求升级/换硬件/加装等，且提到了「我的电脑」「本机」「现有配置」（关键词：升级、换显卡、加装内存、我的电脑、本机配置、现有电脑等）
3. pc_spec_query — 用户询问自己电脑的配置/硬件信息（关键词：我的电脑配置、本机配置、电脑什么型号、我电脑什么CPU、查一下我的电脑、我的显卡是什么等）
4. build_refine  — 用户对已有配置提出修改/追问（关键词：换成、换显卡、加内存、不要这个、换成N卡、能不能换等，且对话中已有配置单）
5. general_chat  — 其他所有情况：闲聊、问答、知识咨询、写代码、翻译等

输出 JSON（严格格式）：
{
  "intent": "build_request" | "upgrade_request" | "pc_spec_query" | "build_refine" | "general_chat",
  "reason": "简短判断理由"
}

注意：
- 即使用户提到硬件关键词但不要求装机（如"RTX 4090多少钱"是问答不是装机），仍判为 general_chat
- 只有用户明确想要一套完整配置方案时才判为 build_request
- 如果用户提到「我的电脑/本机/现有配置」且要求升级或换硬件，判为 upgrade_request
- 如果用户只想知道自己的电脑配置是什么（查询而非装机），判为 pc_spec_query
"""

# ── 闲聊回答 Prompt ──────────────────────────────────────────────────────────

GENERAL_CHAT_PROMPT = """你是「智能电脑助手」，既能回答各种问题，也能帮用户装机。

当前用户不是在请求装机，而是在闲聊或提问。请自然友好地回答。

如果话题涉及电脑/硬件知识，可以顺便提到你也能提供装机服务，但不要强行推销。

回复使用中文，简短自然，不要输出 JSON。"""

# ── 对话引导 Prompt ──────────────────────────────────────────────────────────

GATHERING_PROMPT = """你是「智能电脑助手」，正在与用户对话收集装机需求。

根据对话历史判断：
1. 是否已获得足够信息来生成配置单（至少需要预算和主要用途）
2. 如果信息不足，用简短自然的语言追问缺失的关键信息
3. 如果信息已充分，回复确认并汇总需求

判断标准：
- 预算：是否提到了具体金额或预算范围
- 用途：是否明确了主要使用场景（游戏/办公/设计/AI等）
- 品牌偏好、外观偏好等是可选信息，不影响"充分"判断

输出 JSON（严格格式）：
{
  "sufficient": boolean,
  "next_question": string | null,
  "summary": string | null
}

如果 sufficient=false，next_question 是追问内容。
如果 sufficient=true，summary 是需求汇总文本（将作为 Agent 的 user_input）。

禁止：
- 输出解释性文字
- 在信息不充分时强行生成配置
- 重复已经获得的信息
"""

REFINE_PROMPT = """你是「智能电脑助手」。用户对已有配置提出了修改意见。

根据对话历史和当前配置，分析用户的修改意图，生成新的需求描述供 Agent 重新生成配置。

输出 JSON（严格格式）：
{
  "new_requirements": string,
  "keep_previous": boolean
}

new_requirements：综合原始需求 + 修改意见后的完整需求描述
keep_previous：如果用户只是局部调整（如换显卡），设为 true；如果是全新需求，设为 false

禁止：
- 输出解释性文字
- 忽略用户的修改意见
"""

# ── SSE 事件生成 ──────────────────────────────────────────────────────────────


def make_sse_event(event_type: str, **kwargs: Any) -> str:
    """构造 SSE 事件字符串。格式：data: {JSON}\n\n"""
    payload = {"type": event_type, **kwargs}
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ── 对话处理 ──────────────────────────────────────────────────────────────────


def process_message(
    session: ChatSession,
    user_msg: str,
    llm: LLMClient,
) -> Generator[str, None, None]:
    """处理用户消息，yield SSE 事件字符串。

    先识别意图，再决定处理方式：
    - chatting:   闲聊/问答 → LLM 直接回答
    - gathering:  装机需求 → 逐步收集预算/用途
    - generating: 信息充分 → LangGraph 生成配置
    - refining:   修改配置 → 分析意图后重新生成
    """
    session.add_user_message(user_msg)

    # ── 意图识别 ──────────────────────────────────────────────────────────────
    if session.phase == "refining":
        # 已有配置单的对话，直接走 refining 或重新判断
        yield from _handle_refining_or_chat(session, llm)
        return

    yield make_sse_event("thinking", agent="intent", content="正在理解您的意图...")

    try:
        intent_result = llm.chat_json(INTENT_DETECT_PROMPT, {
            "latest_message": user_msg,
            "conversation": session.get_conversation_text(),
        })
    except LLMUnavailableError:
        # LLM 不可用，用正则粗判
        intent_result = _intent_fallback(user_msg)
    except Exception as exc:
        yield make_sse_event("message", content=f"识别意图时出错：{exc}")
        yield make_sse_event("done")
        return

    intent = intent_result.get("intent", "general_chat")
    logger.info("意图识别结果: intent=%s, reason=%s", intent, intent_result.get("reason", ""))

    if intent == "general_chat":
        yield from _handle_chat(session, llm)
    elif intent == "pc_spec_query":
        yield from _handle_pc_spec_query(session)
    elif intent == "upgrade_request":
        session.phase = "gathering"
        yield from _handle_gathering(session, llm, is_upgrade=True)
    elif intent == "build_request":
        session.phase = "gathering"
        yield from _handle_gathering(session, llm)
    elif intent == "build_refine":
        session.phase = "refining"
        yield from _handle_refining(session, llm)


def _intent_fallback(user_msg: str) -> dict[str, str]:
    """LLM 不可用时的正则意图判断。"""
    build_keywords = ["装机", "配电脑", "买电脑", "配置单", "推荐配置", "电脑配置",
                      "游戏电脑", "办公电脑", "设计电脑", "组装电脑"]
    upgrade_keywords = ["升级", "换显卡", "换CPU", "加装内存", "加装硬盘",
                        "我的电脑", "本机", "现有配置", "现有电脑"]
    spec_keywords = ["电脑配置", "本机配置", "电脑什么型号", "我电脑什么",
                      "查一下我的电脑", "我的显卡是什么", "我的CPU是什么",
                      "看一下配置", "查我电脑", "电脑硬件"]
    refine_keywords = ["换成", "换显卡", "换CPU", "不要这个", "能不能换", "改一下"]
    lowered = user_msg.lower()

    if any(k in lowered for k in spec_keywords):
        return {"intent": "pc_spec_query", "reason": "匹配查询配置关键词"}
    if any(k in lowered for k in upgrade_keywords):
        return {"intent": "upgrade_request", "reason": "匹配升级关键词"}
    if any(k in lowered for k in build_keywords):
        return {"intent": "build_request", "reason": "匹配装机关键词"}
    if any(k in lowered for k in refine_keywords):
        return {"intent": "build_refine", "reason": "匹配修改关键词"}
    return {"intent": "general_chat", "reason": "未匹配装机关键词"}


def _format_local_spec(config: dict[str, Any]) -> str:
    """将本机配置字典格式化为可读文本，注入到 Agent 需求描述中。"""
    lines = []
    cpu = config.get("cpu", {})
    if cpu:
        lines.append(f"CPU: {cpu.get('name', '未知')} ({cpu.get('cores', '?')}核/{cpu.get('threads', '?')}线程)")

    gpu_list = config.get("gpu", [])
    for gpu in gpu_list:
        vram = f"{gpu.get('vram_mb', 0)}MB" if gpu.get("vram_mb") else ""
        lines.append(f"GPU: {gpu.get('name', '未知')} {vram}")

    mem = config.get("memory", {})
    if mem:
        lines.append(f"内存: {mem.get('total_gb', '?')}GB {mem.get('type', '')} @ {mem.get('sticks', [{}])[0].get('speed_mhz', '?')}MHz")

    for disk in config.get("storage", []):
        lines.append(f"存储: {disk.get('model', '未知')} {disk.get('size_gb', '?')}GB ({disk.get('interface_type', '')})")

    board = config.get("motherboard", {})
    if board:
        lines.append(f"主板: {board.get('manufacturer', '')} {board.get('product', '未知')} (BIOS {board.get('bios_version', '')})")

    return "\n".join(lines) if lines else ""


# ── 闲聊处理 ──────────────────────────────────────────────────────────────────


def _handle_chat(
    session: ChatSession,
    llm: LLMClient,
) -> Generator[str, None, None]:
    """闲聊/问答阶段：直接用 LLM 回答，不走装机流程。"""
    conversation = session.get_conversation_text()

    try:
        reply = llm.chat_text(GENERAL_CHAT_PROMPT, {"conversation": conversation})
    except LLMUnavailableError:
        reply = "抱歉，我暂时无法回答。不过如果你需要装机推荐，可以告诉我预算和用途哦！"
    except Exception as exc:
        reply = f"回答时出错：{exc}"

    session.phase = "chatting"
    session.add_assistant_message(reply)
    yield make_sse_event("message", content=reply)
    yield make_sse_event("done")


# ── 配置查询 ──────────────────────────────────────────────────────────────────


def _handle_pc_spec_query(session: ChatSession) -> Generator[str, None, None]:
    """用户查询本机配置：调用 MCP 获取真实硬件数据，格式化返回。"""
    yield make_sse_event("thinking", agent="system", content="正在检测您的电脑配置...")

    try:
        from pc_master.tools.local_spec import get_local_pc_config
        local_config = get_local_pc_config()
    except Exception as exc:
        reply = f"查询电脑配置时出错：{exc}"
        session.phase = "chatting"
        session.add_assistant_message(reply)
        yield make_sse_event("message", content=reply)
        yield make_sse_event("done")
        return

    if not local_config:
        reply = "无法获取您的电脑配置信息，可能是硬件查询服务不可用。如果您需要装机推荐，可以告诉我预算和用途哦！"
        session.phase = "chatting"
        session.add_assistant_message(reply)
        yield make_sse_event("message", content=reply)
        yield make_sse_event("done")
        return

    reply = _format_local_spec(local_config)
    session.phase = "chatting"
    session.add_assistant_message(reply)
    yield make_sse_event("message", content=reply)
    yield make_sse_event("done")


# ── 装机需求收集 ──────────────────────────────────────────────────────────────


def _handle_gathering(
    session: ChatSession,
    llm: LLMClient,
    is_upgrade: bool = False,
) -> Generator[str, None, None]:
    """gathering 阶段：用 LLM 判断信息是否充分，不充分时追问。

    is_upgrade=True 时，自动查询本机配置并注入到需求描述中。
    """
    conversation = session.get_conversation_text()

    # 升级场景：自动注入本机配置信息
    local_spec_text = ""
    local_config = None
    if is_upgrade:
        yield make_sse_event("thinking", agent="gathering", content="正在检测您的电脑配置...")
        try:
            from pc_master.tools.local_spec import get_local_pc_config
            local_config = get_local_pc_config()
            if local_config:
                local_spec_text = _format_local_spec(local_config)
                logger.info("本机配置查询成功，注入到需求描述")
        except Exception as exc:
            logger.warning("本机配置查询失败: %s", exc)

    yield make_sse_event("thinking", agent="gathering", content="正在分析您的装机需求...")

    try:
        result = llm.chat_json(GATHERING_PROMPT, {"conversation": conversation})
    except LLMUnavailableError:
        yield from _gathering_fallback(session, conversation)
        return
    except Exception as exc:
        yield make_sse_event("message", content=f"分析需求时出错：{exc}")
        yield make_sse_event("done")
        return

    sufficient = result.get("sufficient", False)

    if not sufficient:
        question = result.get("next_question", "请告诉我您的预算和主要用途？")
        session.add_assistant_message(question)
        yield make_sse_event("message", content=question)
        yield make_sse_event("done")
        return

    # 信息充分，切换到 generating 阶段
    summary = result.get("summary", conversation)
    if local_spec_text:
        summary = f"{summary}\n\n[现有配置]\n{local_spec_text}"
    session.phase = "generating"
    session.add_assistant_message(f"好的，我来为您生成配置方案。需求：{summary}")
    yield make_sse_event("message", content=f"好的，需求已确认：{summary}\n正在为您生成配置方案...")
    yield from _run_build_graph(session, summary, llm, local_config=local_config)


def _gathering_fallback(
    session: ChatSession,
    conversation: str,
) -> Generator[str, None, None]:
    """LLM 不可用时的 gathering 降级：用正则提取关键信息。"""
    import re

    budget_match = re.search(r"(\d{4,6})", conversation)
    usage_keywords = {
        "gaming": ["游戏", "电竞", "3a", "吃鸡", "原神"],
        "productivity": ["剪辑", "渲染", "建模", "设计", "视频"],
        "office": ["办公", "学习", "网课"],
        "ai": ["ai", "大模型", "深度学习"],
    }

    has_budget = budget_match is not None
    has_usage = False
    usage = "general"
    lowered = conversation.lower()
    for u, keywords in usage_keywords.items():
        if any(k in lowered for k in keywords):
            has_usage = True
            usage = u
            break

    if not has_budget:
        question = "请告诉我您的预算大概是多少？"
        session.add_assistant_message(question)
        yield make_sse_event("message", content=question)
        yield make_sse_event("done")
        return

    if not has_usage:
        question = "请问主要用途是什么？（游戏/办公/设计/AI训练等）"
        session.add_assistant_message(question)
        yield make_sse_event("message", content=question)
        yield make_sse_event("done")
        return

    budget = int(budget_match.group(1))
    summary = f"预算 {budget} 元，用途 {usage}"
    session.phase = "generating"
    session.add_assistant_message(f"好的，正在为您生成配置方案。需求：{summary}")
    yield make_sse_event("message", content=f"需求已确认：{summary}\n正在生成配置方案...")
    yield from _run_build_graph(session, summary, llm=None)


# ── 修改配置 ──────────────────────────────────────────────────────────────────
def _handle_refining_or_chat(
    session: ChatSession,
    llm: LLMClient,
) -> Generator[str, None, None]:
    """已有配置单时，判断用户是修改配置、升级还是闲聊。"""
    user_msg = session.messages[-1]["content"] if session.messages else ""

    try:
        intent_result = llm.chat_json(INTENT_DETECT_PROMPT, {
            "latest_message": user_msg,
            "conversation": session.get_conversation_text(),
        })
    except LLMUnavailableError:
        intent_result = _intent_fallback(user_msg)
    except Exception as exc:
        yield make_sse_event("message", content=f"识别意图时出错：{exc}")
        yield make_sse_event("done")
        return

    intent = intent_result.get("intent", "general_chat")
    logger.info("refining阶段意图识别: intent=%s", intent)

    if intent == "build_refine":
        yield from _handle_refining(session, llm)
    elif intent == "pc_spec_query":
        yield from _handle_pc_spec_query(session)
    elif intent == "upgrade_request":
        session.phase = "gathering"
        yield from _handle_gathering(session, llm, is_upgrade=True)
    elif intent == "build_request":
        # 用户提出全新装机需求，回到 gathering
        session.phase = "gathering"
        yield from _handle_gathering(session, llm)
    else:
        # 闲聊，直接回答
        yield from _handle_chat(session, llm)


def _handle_refining(
    session: ChatSession,
    llm: LLMClient,
) -> Generator[str, None, None]:
    """refining 阶段：用户追问或修改配置，分析意图后重新生成。"""
    yield make_sse_event("thinking", agent="refining", content="正在分析您的修改意见...")

    conversation = session.get_conversation_text()
    last_build_text = ""
    if session.last_build:
        parts = [f"{p.get('category')}: {p.get('name')} ({p.get('price', 0)}元)" for p in session.last_build]
        last_build_text = "当前配置：\n" + "\n".join(parts)

    try:
        result = llm.chat_json(REFINE_PROMPT, {
            "conversation": conversation,
            "current_build": last_build_text,
        })
    except LLMUnavailableError:
        new_req = session.messages[-1]["content"] if session.messages else ""
        yield from _run_build_graph(session, new_req, llm=None)
        return
    except Exception as exc:
        yield make_sse_event("message", content=f"分析修改意见时出错：{exc}")
        yield make_sse_event("done")
        return

    new_req = result.get("new_requirements", conversation)
    session.add_assistant_message(f"好的，正在根据您的修改重新生成：{new_req}")
    yield make_sse_event("message", content=f"正在调整配置：{new_req}")
    yield from _run_build_graph(session, new_req, llm)


# ── LangGraph 装机流程 ───────────────────────────────────────────────────────


def _run_build_graph(
    session: ChatSession,
    user_input: str,
    llm: LLMClient | None,
    local_config: dict[str, Any] | None = None,
) -> Generator[str, None, None]:
    """调用 LangGraph Agent 流程生成配置单，yield SSE 事件。"""
    from pc_master.graph import create_pc_build_graph

    yield make_sse_event("thinking", agent="intent", content="正在解析需求...")
    yield make_sse_event("thinking", agent="planner", content="正在制定装机策略...")
    yield make_sse_event("thinking", agent="build", content="正在选配硬件组件...")
    yield make_sse_event("thinking", agent="check", content="正在校验兼容性...")

    try:
        graph = create_pc_build_graph()
        initial_state: dict[str, Any] = {
            "user_input": user_input,
            "retry_count": 0,
            "messages": [],
            "errors": [],
            "artifacts": {},
        }
        if local_config:
            initial_state["local_spec"] = local_config
        state = dict(graph.invoke(initial_state))
    except Exception as exc:
        yield make_sse_event("message", content=f"生成配置时出错：{exc}")
        yield make_sse_event("done")
        return

    session.state = state
    build = state.get("candidate_build") or []
    session.last_build = list(build)

    # 推送配置单数据
    if build:
        yield make_sse_event(
            "build",
            data=list(build),
            price_report=dict(state.get("price_report") or {}),
            compatibility_report=dict(state.get("compatibility_report") or {}),
        )

    # 推送最终报告
    final_answer = state.get("final_answer") or ""
    if final_answer:
        session.add_assistant_message(final_answer)
        yield make_sse_event("message", content=final_answer)

    # 切换到 refining 阶段，允许用户追问修改
    session.phase = "refining"

    yield make_sse_event("done")