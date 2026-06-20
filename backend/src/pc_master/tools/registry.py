from __future__ import annotations

from collections.abc import Callable
from typing import Any


ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


class ToolRegistry:
    """Small function-calling registry for external tools and MCP adapters."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolHandler] = {}

    def register(self, name: str, handler: ToolHandler) -> None:
        if not name:
            raise ValueError("Tool name cannot be empty.")
        self._tools[name] = handler

    def call(self, name: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        handler = self._tools.get(name)
        if not handler:
            return None
        return handler(payload)

    def names(self) -> list[str]:
        return sorted(self._tools)
