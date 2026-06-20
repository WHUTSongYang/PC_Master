"""MySQL 写入接口，仅供爬虫调用。

每次爬取某类别后，先删除该类别旧数据，再批量插入新数据（全量刷新策略）。
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import pymysql
import pymysql.cursors
from dotenv import load_dotenv

load_dotenv()


def get_connection() -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "pc_master"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
    )


def save_products(
    category: str,
    products: list[dict[str, Any]],
    source_url: str,
) -> int:
    """将爬取的商品列表写入 MySQL，先清空该类别旧数据再插入新数据。

    返回成功写入的条数。
    """
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM hardware_products WHERE category = %s",
                (category,),
            )
            if products:
                cursor.executemany(
                    """
                    INSERT INTO hardware_products (category, name, price, source_url, fetched_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    [
                        (category, p["name"], p["price"], source_url, fetched_at)
                        for p in products
                    ],
                )
        conn.commit()
    return len(products)


def ensure_table() -> None:
    """如果 hardware_products 表不存在则自动创建（幂等）。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS hardware_products (
                    id          INT            AUTO_INCREMENT PRIMARY KEY,
                    category    VARCHAR(50)    NOT NULL,
                    name        VARCHAR(500)   NOT NULL,
                    price       DECIMAL(10,2)  NOT NULL,
                    source_url  VARCHAR(1000)  DEFAULT '',
                    fetched_at  DATETIME       NOT NULL,
                    INDEX idx_category (category)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
        conn.commit()
