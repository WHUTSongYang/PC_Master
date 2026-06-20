"""短期会话记忆辅助函数。

记忆以 State["messages"] 列表形式存储在 LangGraph State 中，
随 State 在节点间传递，生命周期与单次请求相同（无持久化）。
"""
from __future__ import annotations

from typing import Any

from pc_master.state import BuildState, Message


class SessionMemory:
    """对 State 中的 messages 列表进行封装操作的工具类。"""

    def __init__(self, state: BuildState) -> None:
        self._state = state
        if "messages" not in self._state:
            self._state["messages"] = []

    def add(self, role: str, content: str) -> None:
        """追加一条消息到记忆轨迹。"""
        self._state["messages"].append(Message(role=role, content=content))

    def get_all(self) -> list[Message]:
        return list(self._state.get("messages", []))

    def get_by_role(self, role: str) -> list[Message]:
        return [m for m in self._state.get("messages", []) if m["role"] == role]

    def format_trajectory(self) -> str:
        """将记忆轨迹格式化为可读字符串，供 OutputAgent 参考。"""
        lines = []
        for msg in self._state.get("messages", []):
            role = msg["role"].upper()
            content = msg["content"]
            lines.append(f"[{role}] {content}")
        return "\n".join(lines)

    def summary(self) -> dict[str, Any]:
        """返回记忆摘要统计。"""
        messages = self._state.get("messages", [])
        roles = [m["role"] for m in messages]
        return {
            "total_messages": len(messages),
            "roles": list(set(roles)),
            "retry_count": self._state.get("retry_count", 0),
        }


def append_message(state: BuildState, role: str, content: str) -> None:
    """直接向 State 追加消息的便捷函数，无需实例化 SessionMemory。"""
    if "messages" not in state:
        state["messages"] = []
    state["messages"].append(Message(role=role, content=content))


def get_trajectory(state: BuildState) -> str:
    """获取格式化的执行轨迹字符串。"""
    return SessionMemory(state).format_trajectory()
