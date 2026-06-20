"""MySQL 数据库只读接口，供 Agent 工具函数调用。

连接参数从环境变量读取（见 .env）：
  MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD / MYSQL_DATABASE
"""
from __future__ import annotations

import logging
import os
from typing import Any

import pymysql
import pymysql.cursors
from dotenv import load_dotenv

from pc_master.config import MYSQL_CONNECT_TIMEOUT

load_dotenv()

logger = logging.getLogger("pc_master.db")


def get_connection() -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "pc_master"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=MYSQL_CONNECT_TIMEOUT,
    )


def fetch_products_by_category(category: str) -> list[dict[str, Any]]:
    """查询指定类别的全部硬件商品，按价格升序返回。

    返回每行：{"name": str, "price": float, "source_url": str}
    若数据库不可用或无数据，返回空列表。
    """
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT name, CAST(price AS DECIMAL(10,2)) AS price, source_url
                    FROM hardware_products
                    WHERE category = %s
                    ORDER BY price ASC
                    """,
                    (category,),
                )
                rows = cursor.fetchall()
        logger.info("MySQL 查询 category=%s: 返回 %d 行", category, len(rows))
    except Exception as exc:
        logger.warning("MySQL 查询失败 category=%s: %s", category, exc)
        return []

    return [
        {
            "name": str(row["name"]),
            "price": float(row["price"]),
            "source_url": str(row.get("source_url") or ""),
        }
        for row in rows
    ]
