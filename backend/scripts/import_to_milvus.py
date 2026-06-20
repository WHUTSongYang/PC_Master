"""从 MySQL 读取硬件价格数据，生成向量后写入 Milvus。

每次运行会全量刷新指定类别（先删除旧向量，再插入新向量）。
需在运行爬虫（python -m crawler）之后执行。

用法：
  cd backend
  python -m scripts.import_to_milvus                     # 导入所有默认类别
  python -m scripts.import_to_milvus --categories CPU GPU  # 指定类别
  python -m scripts.import_to_milvus --dry-run              # 只统计数量，不写入
"""
from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()

BUILD_CATEGORIES = ("CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="将 MySQL 硬件价格数据导入 Milvus 向量数据库。"
    )
    parser.add_argument(
        "--categories",
        nargs="+",
        default=list(BUILD_CATEGORIES),
        metavar="CATEGORY",
        help=f"要导入的硬件类别（默认：{' '.join(BUILD_CATEGORIES)}）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只显示各类别数量，不实际写入 Milvus",
    )
    args = parser.parse_args()

    _check_env()

    import pc_master.db as db
    from pc_master.rag.milvus_store import MilvusRAGStore

    store = MilvusRAGStore()

    if not args.dry_run:
        print("[init] 确认 Milvus collection 结构...")
        store.ensure_collection()

    total = 0
    for category in args.categories:
        products = db.fetch_products_by_category(category)
        count = len(products)
        total += count

        if count == 0:
            print(f"[skip] {category}：MySQL 中无数据，请先运行爬虫")
            continue

        if args.dry_run:
            print(f"[dry]  {category}：{count} 条商品（未写入）")
            continue

        source_url = products[0].get("source_url", "") if products else ""

        print(f"[embed] {category}：生成 {count} 条向量（调用 OpenAI Embeddings）...")
        store.drop_category(category)
        written = store.embed_and_insert(category, products, source_url)
        print(f"[done]  {category}：写入 {written} 条")

    if args.dry_run:
        print(f"\n共 {total} 条商品待导入（dry-run，未实际写入）")
    else:
        print(f"\n全部导入完成，共处理 {total} 条商品")


def _check_env() -> None:
    missing: list[str] = []
    if not os.getenv("OPENAI_API_KEY"):
        missing.append("OPENAI_API_KEY（生成嵌入向量需要）")
    if not os.getenv("MYSQL_PASSWORD") and not os.getenv("MYSQL_HOST"):
        pass  # 允许本地无密码连接
    if missing:
        print("[error] 以下环境变量未配置：")
        for item in missing:
            print(f"  - {item}")
        sys.exit(1)


if __name__ == "__main__":
    main()
