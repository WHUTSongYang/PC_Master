"""Agent 工具函数：从 MySQL 数据库查询硬件价格，不做任何网络请求。

价格数据由独立爬虫模块 backend/crawler/ 维护，手动运行后写入数据库：
  cd backend && python -m crawler
"""
from __future__ import annotations

import os
import re
from difflib import SequenceMatcher
from typing import Any

from dotenv import load_dotenv

import pc_master.db as db
from pc_master.tools.registry import ToolRegistry

load_dotenv()

ZOL_CANDIDATES_PER_CATEGORY_ENV = "ZOL_CANDIDATES_PER_CATEGORY"

DEFAULT_BUILD_CATEGORIES = ("CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case")


def build_default_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("compatibility_check", compatibility_check)
    registry.register("price_lookup", price_lookup)
    return registry


def compatibility_check(payload: dict[str, Any]) -> dict[str, Any]:
    build = payload.get("build", [])
    categories = {part.get("category") for part in build}
    required = {"CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case"}
    missing = sorted(required - categories)
    return {
        "passed": not missing,
        "warnings": [f"缺少必要硬件类别：{', '.join(missing)}"] if missing else [],
    }


def load_zol_candidate_parts(
    categories: tuple[str, ...] = DEFAULT_BUILD_CATEGORIES,
) -> list[dict[str, Any]]:
    """从 MySQL 数据库加载指定类别的候选硬件列表（只读）。

    如果数据库不可用或某类别无数据，对应类别返回空，不报错。
    请先运行爬虫写入数据：cd backend && python -m crawler
    """
    limit = _env_int(ZOL_CANDIDATES_PER_CATEGORY_ENV, 30)
    candidates: list[dict[str, Any]] = []

    for category in categories:
        try:
            products = db.fetch_products_by_category(category)
        except Exception as exc:
            # 数据库连接失败时跳过该类别，不中断整体流程
            candidates  # 保持已有结果
            print(f"[db] {category} 查询失败：{exc}")
            continue

        for product in products[:limit]:
            candidates.append(
                {
                    "category": category,
                    "name": product["name"],
                    "model": product["name"],
                    "price": product["price"],
                    "reason": "来自中关村在线 MySQL 价格数据库",
                    "source_url": product.get("source_url", ""),
                }
            )

    return candidates


def price_lookup(payload: dict[str, Any]) -> dict[str, Any]:
    """从 MySQL 数据库查询配置清单各部件的价格（只读）。"""
    build = payload.get("build", [])
    items: list[dict[str, Any]] = []
    warnings: list[str] = []

    for part in build:
        part_name = str(part.get("name") or part.get("model") or "")
        category = str(part.get("category", ""))

        try:
            products = db.fetch_products_by_category(category)
        except Exception as exc:
            items.append(_unmatched_price_item(part, part_name, ""))
            warnings.append(f"MySQL 查询失败（{category}）：{exc}")
            continue

        if not products:
            items.append(_unmatched_price_item(part, part_name, ""))
            warnings.append(
                f"数据库中暂无 {category} 数据，请先运行爬虫：cd backend && python -m crawler"
            )
            continue

        source_url = products[0].get("source_url", "")
        matched = _match_product(part_name, products)

        if not matched:
            items.append(_unmatched_price_item(part, part_name, source_url))
            warnings.append(f"数据库中未找到匹配商品：{part_name}")
            continue

        items.append(
            {
                "category": category,
                "name": part_name,
                "price": matched["price"],
                "matched_name": matched["name"],
                "source_url": source_url,
            }
        )

    return {
        "total_price": sum(float(item.get("price", 0)) for item in items),
        "currency": "CNY",
        "source": "mysql_db",
        "items": items,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _unmatched_price_item(part: dict[str, Any], part_name: str, source_url: str) -> dict[str, Any]:
    return {
        "category": part.get("category", ""),
        "name": part_name,
        "price": 0,
        "matched_name": "",
        "source_url": source_url,
    }


def _match_product(part_name: str, products: list[dict[str, Any]]) -> dict[str, Any] | None:
    normalized_part = _normalize(part_name)
    if not normalized_part:
        return None

    best: dict[str, Any] | None = None
    best_score = 0.0
    for product in products:
        normalized_product = _normalize(str(product["name"]))
        if not normalized_product:
            continue
        if normalized_part in normalized_product or normalized_product in normalized_part:
            score = 1.0
        else:
            score = SequenceMatcher(None, normalized_part, normalized_product).ratio()
        if score > best_score:
            best_score = score
            best = product

    return best if best_score >= 0.55 else None


def _normalize(name: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", name).lower()


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default
