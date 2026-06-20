from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from pc_master.llm import LLMClient
from pc_master.config import REACT_MAX_STEPS
from pc_master.memory.session_memory import append_message
from pc_master.state import BuildState

logger = logging.getLogger("pc_master.agent")


class BaseAgent(ABC):
    """所有 Agent 的基类，提供 LLM 客户端和通用 ReAct 循环。"""

    name: str

    def __init__(
        self,
        name: str | None = None,
        openai_client: OpenAI | None = None,
        model: str | None = None,
    ) -> None:
        self.name = name or self.__class__.__name__
        self.llm = LLMClient(openai_client=openai_client, model=model)

    @abstractmethod
    def run(self, state: BuildState) -> BuildState:
        """读取并更新共享的 LangGraph State。"""

    def _record_llm_fallback(self, state: BuildState, reason: Exception) -> None:
        msg = f"{self.name} 未使用大模型，已降级本地逻辑：{reason}"
        state.setdefault("errors", []).append(msg)
        append_message(state, "system", msg)

    def _log(self, state: BuildState, content: str) -> None:
        """向会话记忆追加本 Agent 的执行日志。"""
        append_message(state, self.name.lower().replace("agent", "").strip("_"), content)

    # ── ReAct 工具调用循环 ─────────────────────────────────────────────────────

    def react_loop(
        self,
        system_prompt: str,
        initial_message: str,
        tools: list[ChatCompletionToolParam],
        tool_executor: Callable[[str, dict[str, Any]], Any],
        *,
        max_steps: int = REACT_MAX_STEPS,
    ) -> tuple[str | None, list[ChatCompletionMessageParam]]:
        """通用 ReAct 执行循环。

        Args:
            system_prompt: Agent 的 System Prompt
            initial_message: 用户侧初始消息（JSON 字符串或自然语言）
            tools: OpenAI function calling tool definitions
            tool_executor: 接收 (tool_name, args_dict) 并返回结果的可调用对象
            max_steps: 最大工具调用轮次（防止死循环）

        Returns:
            (final_text_content, full_message_history)
            - final_text_content: LLM 最终 stop 时的文本内容（可为 None）
            - full_message_history: 完整消息列表，含所有 tool 调用记录
        """
        messages: list[ChatCompletionMessageParam] = [
            {"role": "user", "content": initial_message}
        ]

        for step in range(max_steps):
            logger.info("[%s] ReAct step %d/%d", self.name, step + 1, max_steps)
            choice = self.llm.chat_with_tools(system_prompt, messages, tools)

            assistant_msg = choice.message
            # 将 assistant 消息加入历史
            messages.append(assistant_msg.model_dump(exclude_unset=True))  # type: ignore[arg-type]

            if choice.finish_reason == "stop" or not assistant_msg.tool_calls:
                # LLM 已得出结论，返回最终文本
                logger.info("[%s] ReAct 结束: finish_reason=%s, content长度=%d", self.name, choice.finish_reason, len(assistant_msg.content or ""))
                return assistant_msg.content, messages

            # 执行所有工具调用
            for tool_call in assistant_msg.tool_calls:
                fn_name = tool_call.function.name
                try:
                    fn_args = json.loads(tool_call.function.arguments)
                except json.JSONDecodeError:
                    fn_args = {}

                logger.info("[%s] 工具调用: %s, args=%s", self.name, fn_name, json.dumps(fn_args, ensure_ascii=False)[:200])
                tool_result = tool_executor(fn_name, fn_args)
                result_str = json.dumps(tool_result, ensure_ascii=False)
                logger.info("[%s] 工具返回: 长度=%d 字符", self.name, len(result_str))

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result_str,
                })

        # 超过最大步数，返回最后一条助手消息内容
        last_assistant = next(
            (m for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "assistant"),
            None,
        )
        final_content = last_assistant.get("content") if isinstance(last_assistant, dict) else None
        return final_content, messages
