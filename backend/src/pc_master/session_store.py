"""内存 session 存储，管理多轮对话会话状态。

session_id → ChatSession，存储在进程内存中，
服务重启后丢失，适合单实例部署场景。
"""
from __future__ import annotations

import uuid
from typing import Any


class ChatSession:
    """单次对话会话的状态容器。"""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.messages: list[dict[str, str]] = []  # [{role, content}]
        self.state: dict[str, Any] | None = None  # LangGraph BuildState
        self.phase: str = "gathering"  # gathering / generating / refining
        self.last_build: list[dict[str, Any]] = []  # 上次生成的配置单

    def add_user_message(self, content: str) -> None:
        self.messages.append({"role": "user", "content": content})

    def add_assistant_message(self, content: str) -> None:
        self.messages.append({"role": "assistant", "content": content})

    def get_conversation_text(self) -> str:
        """将对话历史拼接为单段文本，供 LLM 分析。"""
        lines = []
        for msg in self.messages:
            prefix = "用户" if msg["role"] == "user" else "助手"
            lines.append(f"{prefix}：{msg['content']}")
        return "\n".join(lines)


_sessions: dict[str, ChatSession] = {}


def create_session() -> ChatSession:
    session_id = uuid.uuid4().hex[:12]
    session = ChatSession(session_id)
    _sessions[session_id] = session
    return session


def get_session(session_id: str) -> ChatSession | None:
    return _sessions.get(session_id)


def delete_session(session_id: str) -> None:
    _sessions.pop(session_id, None)