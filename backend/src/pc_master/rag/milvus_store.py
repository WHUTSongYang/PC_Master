"""Milvus 向量数据库 RAG 检索接口。

Collection 结构（pc_hardware_parts）：
  id         INT64 AUTO_ID  主键
  category   VARCHAR(100)   硬件类别，用于过滤
  name       VARCHAR(1000)  商品名称
  price      FLOAT          参考价（元）
  source_url VARCHAR(2000)  来源 URL
  embedding  FLOAT_VECTOR(1536)  text-embedding-3-small 向量

检索策略：对每个硬件类别单独做向量检索，取各类别 top_k 条，
共返回约 top_k × 8 = 40 条候选，远少于 MySQL 全量的 240 条，
大幅减少 LLM 输入 token。
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv
from pymilvus import DataType, MilvusClient

logger = logging.getLogger(__name__)

from pc_master.config import RAG_TOP_K, MILVUS_CONNECT_TIMEOUT
from pc_master.rag.embeddings import (
    EMBEDDING_DIM,
    EmbeddingModel,
    OpenAIEmbeddingModel,
    build_hardware_text,
)
from pc_master.state import HardwarePart

load_dotenv()

COLLECTION_NAME = "pc_hardware_parts"
BUILD_CATEGORIES = ("CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case")


@dataclass
class MilvusConfig:
    uri: str = "http://localhost:19530"
    collection_name: str = COLLECTION_NAME
    token: str | None = None


class MilvusRAGStore:
    """Milvus 向量检索接口。

    - 当 OPENAI_API_KEY 已配置时自动启用，无需额外初始化。
    - Milvus 不可用时 search_parts() 返回空列表，BuildAgent 自动回退到 MySQL。
    """

    def __init__(
        self,
        config: MilvusConfig | None = None,
        embedding_model: EmbeddingModel | None = None,
    ) -> None:
        self.config = config or MilvusConfig(
            uri=os.getenv("MILVUS_URI", "http://localhost:19530"),
            token=os.getenv("MILVUS_TOKEN") or None,
        )
        self._embedding_model = embedding_model
        self._client: MilvusClient | None = None

    # ------------------------------------------------------------------
    # Client & embedding model（懒加载）
    # ------------------------------------------------------------------

    @property
    def client(self) -> MilvusClient:
        if self._client is None:
            kwargs: dict[str, Any] = {"uri": self.config.uri, "timeout": MILVUS_CONNECT_TIMEOUT}
            if self.config.token:
                kwargs["token"] = self.config.token
            self._client = MilvusClient(**kwargs)
            logger.info("Milvus 连接成功：%s（collection=%s）", self.config.uri, self.config.collection_name)
        return self._client

    def _get_embedding_model(self) -> EmbeddingModel | None:
        if self._embedding_model is not None:
            return self._embedding_model
        if os.getenv("OPENAI_API_KEY"):
            self._embedding_model = OpenAIEmbeddingModel()
            return self._embedding_model
        return None

    # ------------------------------------------------------------------
    # 对外检索接口
    # ------------------------------------------------------------------

    def search_parts(self, query: str, top_k: int = RAG_TOP_K) -> list[HardwarePart]:
        """对每个硬件类别分别做向量检索，返回各类别 top_k 条最相关候选。

        Args:
            query:  用户需求描述（预算 + 用途 + 偏好）
            top_k:  每个类别返回的候选数量，总计 top_k × 8 条

        Returns:
            HardwarePart 列表；若 Milvus 不可用则返回空列表，
            BuildAgent 会自动回退到 MySQL 全量查询。
        """
        model = self._get_embedding_model()
        if not model:
            return []

        try:
            if not self.client.has_collection(self.config.collection_name):
                return []

            query_vector = model.embed_query(query)
            results: list[HardwarePart] = []

            for category in BUILD_CATEGORIES:
                hits = self.client.search(
                    collection_name=self.config.collection_name,
                    data=[query_vector],
                    filter=f'category == "{category}"',
                    limit=top_k,
                    output_fields=["category", "name", "price", "source_url"],
                )
                for hit in hits[0]:
                    entity = hit["entity"]
                    results.append(
                        {
                            "category": str(entity["category"]),
                            "name": str(entity["name"]),
                            "model": str(entity["name"]),
                            "price": float(entity.get("price", 0)),
                            "reason": f"向量检索（相似度 {hit.get('distance', 0):.3f}）",
                            "source_url": str(entity.get("source_url", "")),
                        }
                    )

            return results

        except Exception as exc:
            logger.warning("Milvus 检索失败，回退到 MySQL：%s", exc)
            return []

    # ------------------------------------------------------------------
    # Collection 管理（供导入脚本调用）
    # ------------------------------------------------------------------

    def ensure_collection(self, dim: int | None = None) -> None:
        """创建 Milvus collection（幂等）。

        Args:
            dim: 向量维度，不传则使用 EMBEDDING_DIM 常量。
                 若 collection 已存在且维度不同，会自动删除并重建。
        """
        actual_dim = dim or EMBEDDING_DIM
        if self.client.has_collection(self.config.collection_name):
            existing_dim = self._get_collection_dim()
            if existing_dim and existing_dim != actual_dim:
                logger.warning(
                    "Collection 维度不匹配（现有=%d，期望=%d），删除并重建。",
                    existing_dim, actual_dim,
                )
                self.client.drop_collection(self.config.collection_name)
            else:
                return

        self._create_collection(actual_dim)

    def _create_collection(self, dim: int) -> None:
        """创建指定维度的 collection。"""
        schema = MilvusClient.create_schema(auto_id=True, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("category", DataType.VARCHAR, max_length=100)
        schema.add_field("name", DataType.VARCHAR, max_length=1000)
        schema.add_field("price", DataType.FLOAT)
        schema.add_field("source_url", DataType.VARCHAR, max_length=2000)
        schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=dim)

        index_params = MilvusClient.prepare_index_params()
        index_params.add_index(
            field_name="embedding",
            metric_type="COSINE",
            index_type="HNSW",
            params={"M": 16, "efConstruction": 200},
        )

        self.client.create_collection(
            collection_name=self.config.collection_name,
            schema=schema,
            index_params=index_params,
        )
        logger.info("已创建 Milvus collection：%s（dim=%d）", self.config.collection_name, dim)

    def _get_collection_dim(self) -> int | None:
        """读取现有 collection 的向量维度，返回 None 表示无法获取。"""
        try:
            desc = self.client.describe_collection(self.config.collection_name)
            for field in desc.get("fields", []):
                if field.get("name") == "embedding":
                    return int(field.get("params", {}).get("dim", 0)) or None
        except Exception:
            pass
        return None

    def drop_category(self, category: str) -> None:
        """删除指定类别全部向量（全量刷新时先调用）。"""
        self.client.delete(
            collection_name=self.config.collection_name,
            filter=f'category == "{category}"',
        )

    def insert_parts(self, rows: list[dict[str, Any]]) -> int:
        """批量插入已附带 embedding 的硬件行，返回写入条数。"""
        if not rows:
            return 0
        self.client.insert(
            collection_name=self.config.collection_name,
            data=rows,
        )
        return len(rows)

    def embed_and_insert(
        self,
        category: str,
        products: list[dict[str, Any]],
        source_url: str,
    ) -> int:
        """为指定类别的商品生成向量后写入 Milvus，返回写入条数。

        自动检测 API 实际返回的向量维度，若与 collection 不符则自动重建。
        """
        model = self._get_embedding_model()
        if not model:
            raise RuntimeError("未配置 OPENAI_API_KEY，无法生成嵌入向量。")

        texts = [build_hardware_text(category, p["name"], float(p["price"])) for p in products]
        vectors = model.embed_batch(texts)

        if not vectors:
            return 0

        # 检测实际维度，与 collection 不一致时自动重建
        actual_dim = len(vectors[0])
        if actual_dim != EMBEDDING_DIM:
            logger.warning(
                "API 返回向量维度 %d 与配置值 %d 不符，自动重建 collection。",
                actual_dim, EMBEDDING_DIM,
            )
        self.ensure_collection(dim=actual_dim)

        rows = [
            {
                "category": category,
                "name": p["name"],
                "price": float(p["price"]),
                "source_url": source_url,
                "embedding": vec,
            }
            for p, vec in zip(products, vectors)
        ]
        return self.insert_parts(rows)
