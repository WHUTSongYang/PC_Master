"""本机硬件配置查询工具，通过 MCP 协议调用 pc-spec Server。

后端 Agent 不直接调用 WMI，而是统一通过 MCP Client 调用外部 MCP Server，
便于未来接入更多 MCP Server（如 filesystem、web search 等）。

MCP Server 不可用时返回空字典，Agent 正常降级运行。
"""
from __future__ import annotations

import logging
from typing import Any

from pc_master.mcp_client import mcp_manager

logger = logging.getLogger(__name__)


def get_local_pc_config() -> dict[str, Any]:
    """通过 MCP 协议查询本机完整硬件配置。

    调用 pc-spec MCP Server 的 get_full_pc_config 工具。
    MCP Server 不可用时返回空字典，Agent 正常降级运行。
    """
    try:
        result = mcp_manager.call_tool("pc-spec", "get_full_pc_config", {})
        if "error" in result:
            logger.warning("MCP 查询本机配置失败: %s", result["error"])
            return {}
        return result
    except Exception as exc:
        logger.warning("MCP 查询本机配置异常: %s", exc)
        return {}