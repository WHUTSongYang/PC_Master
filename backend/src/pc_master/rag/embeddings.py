"""嵌入向量模型，将硬件描述文本转换为向量供 Milvus 检索。

Embedding 接口与聊天接口可以使用不同的 base_url / model，
通过以下环境变量独立控制（未设置时回退到 OPENAI_* 通用配置）：

  EMBEDDING_BASE_URL  — Embedding 专用 base_url
                        （不填则用 OPENAI_BASE_URL；仍空则用官方 OpenAI）
  EMBEDDING_MODEL     — Embedding 模型名
                        （不填则用 text-embedding-3-small）
  EMBEDDING_API_KEY   — Embedding 专用 API Key
                        （不填则用 OPENAI_API_KEY）

典型场景：聊天走第三方代理、Embedding 走官方 OpenAI：
  OPENAI_BASE_URL=https://api.openai-proxy.org/v1
  EMBEDDING_BASE_URL=https://api.openai.com/v1
"""
from __future__ import annotations

import os
from typing import Protocol

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536
# 官方 OpenAI 支持 100，部分代理限制更低（如 10）
# 可通过环境变量 EMBEDDING_BATCH_SIZE 覆盖
EMBED_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "10"))


class EmbeddingModel(Protocol):
    def embed_query(self, text: str) -> list[float]: ...
    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbeddingModel:
    """使用 OpenAI Embedding API 生成嵌入向量。

    优先读取 EMBEDDING_* 环境变量；未配置时回退到 OPENAI_* 通用配置。
    这样 Embedding 和聊天模型可以分别走不同的 API 端点（解决代理不支持 Embedding 的问题）。
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        model: str | None = None,
    ) -> None:
        api_key  = os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY")
        # EMBEDDING_BASE_URL 优先；若未设置则不传 base_url（走官方 OpenAI）
        # 注意：不自动继承 OPENAI_BASE_URL，避免第三方代理不支持 Embedding
        base_url = os.getenv("EMBEDDING_BASE_URL") or None
        self.client = client or OpenAI(api_key=api_key, base_url=base_url)
        self.model  = model or os.getenv("EMBEDDING_MODEL", EMBEDDING_MODEL)

    def embed_query(self, text: str) -> list[float]:
        response = self.client.embeddings.create(input=text, model=self.model)
        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量生成向量，自动分批避免超出 API 限制。"""
        if not texts:
            return []
        vectors: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[i : i + EMBED_BATCH_SIZE]
            response = self.client.embeddings.create(input=batch, model=self.model)
            batch_vectors = [item.embedding for item in sorted(response.data, key=lambda x: x.index)]
            vectors.extend(batch_vectors)
        return vectors


def build_hardware_text(category: str, name: str, price: float) -> str:
    """将硬件信息拼为适合嵌入的描述文本。"""
    return f"{category}: {name}，参考价 {price:.0f} 元"
