"""手动运行 ZOL 爬虫的命令行入口。

用法：
  cd backend
  python -m crawler                        # 抓取所有默认类别
  python -m crawler --categories CPU GPU   # 只抓 CPU 和 GPU
  python -m crawler --pages 5              # 每个类别抓 5 页
"""
from __future__ import annotations

import argparse

from crawler.zol import DEFAULT_CRAWL_CATEGORIES, run_crawl


def main() -> None:
    parser = argparse.ArgumentParser(
        description="抓取中关村在线硬件价格并写入 MySQL 数据库，供智能电脑助手 Agent 应用读取。"
    )
    parser.add_argument(
        "--categories",
        nargs="+",
        default=list(DEFAULT_CRAWL_CATEGORIES),
        metavar="CATEGORY",
        help=f"要抓取的硬件类别（默认：{' '.join(DEFAULT_CRAWL_CATEGORIES)}）",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=None,
        metavar="N",
        help="每个类别抓取的页数（默认读取 .env ZOL_CRAWL_PAGES，再次回退为 3）",
    )
    args = parser.parse_args()

    run_crawl(
        categories=tuple(args.categories),
        pages=args.pages,
    )


if __name__ == "__main__":
    main()
