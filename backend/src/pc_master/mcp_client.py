"""MCP Client Manager：通过 MCP 协议调用外部工具 Server。

统一管理所有 MCP Server 连接，提供同步调用接口供后端 Agent 使用。
支持动态工具发现：启动时自动调用 list_tools() 获取每个 Server 的工具列表，
转换为 OpenAI function calling 格式，供 BuildAgent ReAct 循环使用。

新增 MCP Server 只需在 .env 或 config 中配置，不改代码。

当前配置的 MCP Server：
  pc-spec — 查询本机硬件配置（mcp_server.pc_spec_server）

使用方式：
  from pc_master.mcp_client import mcp_manager
  result = mcp_manager.call_tool("pc-spec", "get_full_pc_config", {})

动态工具发现：
  tools = mcp_manager.to_openai_tools()       # OpenAI function calling 格式
  mcp_manager.call_prefixed_tool("pc-spec__get_cpu_info", {})
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai.types.chat import ChatCompletionToolParam

from pc_master.config import MILVUS_CONNECT_TIMEOUT

load_dotenv()

logger = logging.getLogger(__name__)

TOOL_PREFIX_SEP = "__"  # MCP 工具名前缀分隔符，如 "pc-spec__get_cpu_info"


@dataclass
class MCPToolInfo:
    """单个 MCP 工具的元数据，用于动态发现和 OpenAI 格式转换。"""

    server_name: str       # 所属 Server，如 "pc-spec"
    tool_name: str         # 原始工具名，如 "get_cpu_info"
    prefixed_name: str     # 前缀名，如 "pc-spec__get_cpu_info"
    description: str       # 工具描述
    input_schema: dict     # JSON Schema 参数定义

    def to_openai_tool(self) -> ChatCompletionToolParam:
        """转换为 OpenAI function calling 格式。"""
        return {
            "type": "function",
            "function": {
                "name": self.prefixed_name,
                "description": f"[MCP:{self.server_name}] {self.description}",
                "parameters": self.input_schema,
            },
        }


class MCPServerConfig:
    """单个 MCP Server 的连接配置。"""

    def __init__(self, name: str, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        self.name = name
        self.command = command
        self.args = args
        self.env = env or {}
        self.params = StdioServerParameters(command=command, args=args, env=env)


class MCPClientManager:
    """MCP Client 管理器，维护与各 MCP Server 的连接。

    提供同步 call_tool() 方法，内部用 asyncio 运行异步 MCP 协议。
    每次调用启动新的 Server 进程，调用完成后关闭，避免进程泄漏。

    动态工具发现：启动时调用 discover_all_tools()，获取每个 Server
    的工具列表并缓存，供 BuildAgent 动态使用。
    """

    def __init__(self) -> None:
        self._servers: dict[str, MCPServerConfig] = {}
        self._discovered_tools: dict[str, MCPToolInfo] = {}
        self._load_config()

    def _load_config(self) -> None:
        """从环境变量加载 MCP Server 配置，并自动发现工具。

        格式：MCP_SERVERS=json数组，每项包含 name/command args。
        也支持单独配置：MCP_PC_SPEC_COMMAND / MCP_PC_SPEC_ARGS 等。
        """
        # 方式 1：统一 JSON 配置
        servers_json = os.getenv("MCP_SERVERS", "")
        if servers_json:
            try:
                servers = json.loads(servers_json)
                for s in servers:
                    self.register_server(
                        name=s["name"],
                        command=s["command"],
                        args=s.get("args", []),
                        env=s.get("env"),
                    )
                logger.info("从 MCP_SERVERS 加载 %d 个 Server", len(servers))
            except (json.JSONDecodeError, KeyError) as exc:
                logger.warning("MCP_SERVERS 解析失败: %s", exc)

        # 方式 2：默认内置 pc-spec（仅在 JSON 配置未提供时）
        if not self._servers:
            python_cmd = os.getenv("MCP_PYTHON_COMMAND", "python")
            this_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.getenv("MCP_PROJECT_ROOT", os.path.normpath(
                os.path.join(this_dir, "..", "..", "..")
            ))
            python_path = os.getenv("PYTHONPATH", "")
            if project_root not in python_path:
                python_path = f"{project_root};{python_path}" if python_path else project_root
            self.register_server(
                name="pc-spec",
                command=python_cmd,
                args=["-m", "mcp_server.pc_spec_server"],
                env={"PYTHONPATH": python_path},
            )
            logger.info("使用默认 MCP 配置：pc-spec (command=%s)", python_cmd)

        # 自动发现工具
        try:
            self.discover_all_tools()
        except Exception as exc:
            logger.warning("MCP 工具自动发现失败，将在首次调用时重试: %s", exc)

    def register_server(self, name: str, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        self._servers[name] = MCPServerConfig(name=name, command=command, args=args, env=env)

    # ── 动态工具发现 ───────────────────────────────────────────────────────────

    def discover_all_tools(self) -> dict[str, MCPToolInfo]:
        """同步发现所有 MCP Server 的工具列表，缓存结果。

        对每个已注册 Server 启动子进程，调用 list_tools() 获取工具元数据。
        失败的 Server 跳过，不影响其他 Server 的发现。
        """
        all_tools: dict[str, MCPToolInfo] = {}
        for server_name, config in self._servers.items():
            try:
                tools = asyncio.run(self._async_discover_server_tools(server_name, config))
                for t in tools:
                    all_tools[t.prefixed_name] = t
                logger.info(
                    "MCP Server '%s' 发现 %d 个工具: %s",
                    server_name, len(tools),
                    ", ".join(t.prefixed_name for t in tools),
                )
            except Exception as exc:
                logger.warning("MCP Server '%s' 工具发现失败: %s", server_name, exc)

        self._discovered_tools = all_tools
        if all_tools:
            logger.info("MCP 工具发现完成，共 %d 个工具可用", len(all_tools))
        else:
            logger.warning("MCP 工具发现完成，但无工具可用（所有 Server 失败）")
        return all_tools

    async def _async_discover_server_tools(
        self,
        server_name: str,
        config: MCPServerConfig,
    ) -> list[MCPToolInfo]:
        """异步连接 MCP Server，调用 list_tools() 获取工具元数据。"""
        async with stdio_client(config.params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                result = await session.list_tools()

                tools: list[MCPToolInfo] = []
                for tool in result.tools:
                    prefixed = f"{server_name}{TOOL_PREFIX_SEP}{tool.name}"
                    tools.append(MCPToolInfo(
                        server_name=server_name,
                        tool_name=tool.name,
                        prefixed_name=prefixed,
                        description=tool.description or "",
                        input_schema=tool.inputSchema,
                    ))
                return tools

    def get_discovered_tools(self) -> dict[str, MCPToolInfo]:
        """返回缓存的工具发现结果，缓存为空时自动重新发现。"""
        if not self._discovered_tools:
            self.discover_all_tools()
        return self._discovered_tools

    def to_openai_tools(self) -> list[ChatCompletionToolParam]:
        """将所有发现的 MCP 工具转换为 OpenAI function calling 格式。

        供 BuildAgent 的 react_loop 使用。
        """
        tools = self.get_discovered_tools()
        return [t.to_openai_tool() for t in tools.values()]

    def format_tool_descriptions(self) -> str:
        """格式化 MCP 工具描述为可读文本，供 LLM system prompt 注入。"""
        tools = self.get_discovered_tools()
        if not tools:
            return ""
        lines = []
        for t in tools.values():
            desc = t.description or "无描述"
            lines.append(f"- {t.prefixed_name}: {desc}")
        return "\n".join(lines)

    # ── 工具调用 ───────────────────────────────────────────────────────────────

    def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """同步调用 MCP Server 的工具。

        Args:
            server_name: MCP Server 名称（如 "pc-spec"）
            tool_name:   工具名称（如 "get_full_pc_config"）
            arguments:   工具参数

        Returns:
            工具返回值（dict）。若 Server 不可用则返回 {"error": "..."}。
        """
        config = self._servers.get(server_name)
        if not config:
            return {"error": f"未注册的 MCP Server: {server_name}"}

        try:
            result = asyncio.run(self._async_call_tool(config, tool_name, arguments or {}))
            return result
        except Exception as exc:
            logger.warning("MCP call_tool 失败 (server=%s, tool=%s): %s", server_name, tool_name, exc)
            return {"error": str(exc)}

    def call_prefixed_tool(self, prefixed_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """通过前缀名调用 MCP 工具。

        从 prefixed_name 解析出 server_name 和原始 tool_name，
        例如 "pc-spec__get_cpu_info" → server="pc-spec", tool="get_cpu_info"。

        Args:
            prefixed_name: 前缀工具名，格式 "server__tool"
            arguments:     工具参数

        Returns:
            工具返回值（dict）。若名称无效则返回 {"error": "..."}。
        """
        if TOOL_PREFIX_SEP not in prefixed_name:
            return {"error": f"无效的前缀工具名（缺少 '{TOOL_PREFIX_SEP}'）：{prefixed_name}"}

        server_name, tool_name = prefixed_name.split(TOOL_PREFIX_SEP, 1)

        # 校验：是否在已发现工具中
        discovered = self.get_discovered_tools()
        if prefixed_name not in discovered:
            return {"error": f"未发现的 MCP 工具：{prefixed_name}"}

        return self.call_tool(server_name, tool_name, arguments)

    async def _async_call_tool(
        self,
        config: MCPServerConfig,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """异步调用 MCP Server 工具，完成初始化→调用→关闭的完整流程。"""
        async with stdio_client(config.params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                result = await session.call_tool(tool_name, arguments)

                # 提取文本内容
                texts = []
                for content in result.content:
                    if hasattr(content, "text"):
                        texts.append(content.text)
                    elif hasattr(content, "data"):
                        texts.append(str(content.data))

                combined = "\n".join(texts) if texts else ""

                # 尝试解析 JSON
                try:
                    return json.loads(combined)
                except (json.JSONDecodeError, ValueError):
                    pass

                # 多对象 JSON（如 list[dict] 被序列化为多个独立 JSON 对象）
                # 每个 {...} 是一个独立对象，可能跨多行
                import re
                json_blocks = re.findall(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', combined, re.DOTALL)
                if json_blocks:
                    items = [json.loads(block) for block in json_blocks]
                    return {"items": items}

                return {"raw_text": combined}

    def list_server_names(self) -> list[str]:
        return sorted(self._servers.keys())


# 全局单例
mcp_manager = MCPClientManager()