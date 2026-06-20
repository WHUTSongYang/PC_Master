from __future__ import annotations

import json
import logging
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from pc_master.config import LLM_TEMPERATURE_JSON, LLM_TEMPERATURE_TEXT

load_dotenv()

logger = logging.getLogger("pc_master.llm")


class LLMUnavailableError(RuntimeError):
    """Raised when no model API key is configured."""


class LLMClient:
    """OpenAI-compatible client configured from environment variables."""

    def __init__(
        self,
        openai_client: OpenAI | None = None,
        model: str | None = None,
    ) -> None:
        api_key = os.getenv("OPENAI_API_KEY")
        base_url = os.getenv("OPENAI_BASE_URL") or None

        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.client = openai_client or (OpenAI(api_key=api_key, base_url=base_url) if api_key else None)
        logger.info("LLMClient 初始化: model=%s, base_url=%s, available=%s", self.model, base_url, self.available)

    #@property把类的方法伪装成属性调用，不用加 ()，同时可以控制属性的读取、修改、删除，替代传统 getter/setter，代码更优雅、安全。
    @property
    def available(self) -> bool:
        return self.client is not None

    def chat_json(
        self,
        system_prompt: str,
        payload: dict[str, Any],
        *,
        temperature: float = LLM_TEMPERATURE_JSON,
    ) -> dict[str, Any]:
        if not self.client:
            raise LLMUnavailableError("未配置 OPENAI_API_KEY，无法调用大模型。")

        logger.info("chat_json 调用: model=%s, payload_keys=%s", self.model, list(payload.keys()))
        response = self.client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            temperature=temperature,
        )
        content = response.choices[0].message.content
        if not content:
            logger.warning("chat_json 返回空内容")
            raise ValueError("大模型返回了空内容。")
        logger.info("chat_json 响应长度: %d 字符", len(content))
        return json.loads(content)

    def chat_text(
        self,
        system_prompt: str,
        payload: dict[str, Any],
        *,
        temperature: float = LLM_TEMPERATURE_TEXT,
    ) -> str:
        if not self.client:
            raise LLMUnavailableError("未配置 OPENAI_API_KEY，无法调用大模型。")

        logger.info("chat_text 调用: model=%s", self.model)
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            temperature=temperature,
        )
        content = response.choices[0].message.content
        if not content:
            logger.warning("chat_text 返回空内容")
            raise ValueError("大模型返回了空内容。")
        logger.info("chat_text 响应长度: %d 字符", len(content))
        return content

    def chat_with_tools(
        self,
        system_prompt: str,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam],
        *,
        temperature: float = LLM_TEMPERATURE_JSON,
    ) -> Any:
        """支持 Function Calling 的对话接口，返回原始 Choice 对象供调用方处理。

        调用方需检查 choice.finish_reason：
        - "tool_calls": 需要执行工具，工具列表在 choice.message.tool_calls
        - "stop": LLM 已得出最终结论
        """
        if not self.client:
            raise LLMUnavailableError("未配置 OPENAI_API_KEY，无法调用大模型。")

        full_messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": system_prompt},
            *messages,
        ]
        logger.info("chat_with_tools 调用: model=%s, messages=%d, tools=%d", self.model, len(full_messages), len(tools))
        response = self.client.chat.completions.create(
            model=self.model,
            messages=full_messages,
            tools=tools,
            tool_choice="auto",
            temperature=temperature,
        )
        choice = response.choices[0]
        logger.info("chat_with_tools 响应: finish_reason=%s, tool_calls=%d", choice.finish_reason, len(choice.message.tool_calls or []))
        return choice
