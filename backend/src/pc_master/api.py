"""FastAPI HTTP 接口。

提供健康检查、选项列表和多轮对话 SSE 流式接口。
"""
from __future__ import annotations

import logging
import os
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from pc_master.chat import process_message
from pc_master.llm import LLMClient
from pc_master.session_store import create_session, get_session

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ── Pydantic 模型 ─────────────────────────────────────────────────────────────


class HealthResponse(BaseModel):
    status: str
    api_key_configured: bool
    model: str
    base_url: str




class ChatStartResponse(BaseModel):
    session_id: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


# ── FastAPI App ───────────────────────────────────────────────────────────────

from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="智能电脑助手 API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:5173").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── 健康检查 & 选项（保留原有接口） ─────────────────────────────────────────
@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        api_key_configured=bool(os.getenv("OPENAI_API_KEY")),
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
    )




# ── 对话 SSE 接口 ────────────────────────────────────────────────────────────
@app.post("/api/chat/start", response_model=ChatStartResponse)
def chat_start() -> ChatStartResponse:
    """创建新的对话会话，返回 session_id。"""
    session = create_session()
    return ChatStartResponse(session_id=session.session_id)


@app.post("/api/chat/{session_id}")
def chat_message(session_id: str, request: ChatRequest) -> StreamingResponse:
    """接收用户消息，返回 SSE 流式响应。

    SSE 事件格式：
      data: {"type": "thinking", "agent": "...", "content": "..."}
      data: {"type": "message", "content": "..."}
      data: {"type": "build", "data": [...], "price_report": {}, "compatibility_report": {}}
      data: {"type": "done"}
    """
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在或已过期，请重新创建")

    llm = LLMClient()

    def event_stream():
        yield from process_message(session, request.message, llm)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # nginx 代理时不缓冲
        },
    )