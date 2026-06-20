"""全局运行配置，所有可调参数从 .env 读取，提供默认值。"""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# ── Agent 流程控制 ──────────────────────────────────────────────────────────

# Check→Build 最大重试次数
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "2"))

# BuildAgent ReAct 循环最大步数
REACT_MAX_STEPS: int = int(os.getenv("REACT_MAX_STEPS", "8"))

# ── 数据检索参数 ────────────────────────────────────────────────────────────

# Milvus RAG 每个类别返回的候选数量
RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "5"))

# MySQL db_query 每次查询返回上限
DB_QUERY_LIMIT: int = int(os.getenv("DB_QUERY_LIMIT", "20"))

# ── LLM 参数 ────────────────────────────────────────────────────────────────

# chat_json / chat_with_tools 温度
LLM_TEMPERATURE_JSON: float = float(os.getenv("LLM_TEMPERATURE_JSON", "0.2"))

# chat_text 温度
LLM_TEMPERATURE_TEXT: float = float(os.getenv("LLM_TEMPERATURE_TEXT", "0.3"))

# ── 连接超时 ────────────────────────────────────────────────────────────────

# Milvus 连接超时（秒），失败后不再重试
MILVUS_CONNECT_TIMEOUT: int = int(os.getenv("MILVUS_CONNECT_TIMEOUT", "5"))

# MySQL 连接超时（秒）
MYSQL_CONNECT_TIMEOUT: int = int(os.getenv("MYSQL_CONNECT_TIMEOUT", "5"))