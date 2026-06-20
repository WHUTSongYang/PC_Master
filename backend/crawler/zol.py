"""中关村在线（ZOL）硬件价格爬虫。

此模块仅供手动执行，不应被 Agent 应用在运行时调用。
抓取完成后数据写入 MySQL，pc_master 应用只需查询数据库即可。
"""
from __future__ import annotations

import os
import re
from typing import Any

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

import crawler.db as db

load_dotenv()

DEFAULT_TIMEOUT_SECONDS = 15
PRICE_REFERENCE_KEYWORD = "参考价"
ZOL_CRAWL_PAGES_ENV = "ZOL_CRAWL_PAGES"

ZOL_URL_ENV_BY_CATEGORY: dict[str, str] = {
    "CPU": "ZOL_URL_CPU",
    "GPU": "ZOL_URL_VGA",
    "Motherboard": "ZOL_URL_MOTHERBOARD",
    "Memory": "ZOL_URL_MEMORY",
    "Storage": "ZOL_URL_HARD_DRIVES",
    "PSU": "ZOL_URL_POWER",
    "Case": "ZOL_URL_CASE",
    "Cooler": "ZOL_URL_COOLER",
    "SoundCard": "ZOL_URL_SOUND_CARD",
    "OpticalDrive": "ZOL_URL_DVDRW",
}

DEFAULT_CRAWL_CATEGORIES = ("CPU", "GPU", "Motherboard", "Memory", "Storage", "PSU", "Cooler", "Case")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_crawl(
    categories: tuple[str, ...] = DEFAULT_CRAWL_CATEGORIES,
    pages: int | None = None,
) -> None:
    """抓取各硬件类别的 ZOL 价格数据，写入 MySQL 数据库。"""
    page_count = pages or _env_int(ZOL_CRAWL_PAGES_ENV, 3)

    print("[init] 确认数据库表结构...")
    db.ensure_table()

    for category in categories:
        url_env = ZOL_URL_ENV_BY_CATEGORY.get(category)
        if not url_env:
            print(f"[skip] {category}：未在 ZOL_URL_ENV_BY_CATEGORY 中定义")
            continue

        price_url = os.getenv(url_env)
        if not price_url:
            print(f"[skip] {category}：未在 .env 中配置 {url_env}")
            continue

        print(f"[crawl] {category} <- {price_url}（{page_count} 页）")
        try:
            products = fetch_products(price_url, page_count)
        except Exception as exc:
            print(f"[error] {category} 抓取失败：{exc}")
            continue

        try:
            count = db.save_products(category, products, price_url)
            print(f"[done]  {category}：共写入 {count} 条商品")
        except Exception as exc:
            print(f"[error] {category} 写入数据库失败：{exc}")


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------


def fetch_products(price_url: str, page_count: int | None = None) -> list[dict[str, Any]]:
    """抓取指定 URL（含翻页）的所有商品，去重后返回。"""
    pages = page_count or _env_int(ZOL_CRAWL_PAGES_ENV, 3)
    products: list[dict[str, Any]] = []
    for url in page_urls(price_url, pages):
        products.extend(_fetch_page_products(url))
    return _dedupe(products)


def _fetch_page_products(page_url: str) -> list[dict[str, Any]]:
    response = requests.get(
        page_url,
        timeout=DEFAULT_TIMEOUT_SECONDS,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        },
    )
    response.raise_for_status()
    response.encoding = response.apparent_encoding or response.encoding
    return parse_products(response.text)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def page_urls(price_url: str, page_count: int) -> list[str]:
    """根据起始 URL 和页数生成分页 URL 列表。"""
    page_count = max(1, page_count)
    urls = [price_url]
    base = price_url.rstrip("/")
    if base.endswith(".html"):
        base = re.sub(r"/\d+\.html$", "", base).removesuffix(".html")
    for page in range(2, page_count + 1):
        urls.append(f"{base}/{page}.html")
    return urls


def parse_products(html: str) -> list[dict[str, Any]]:
    """从 ZOL 商品列表页 HTML 中提取商品名和参考价。"""
    soup = BeautifulSoup(html, "html.parser")
    tokens = [t.strip() for t in soup.stripped_strings if t.strip()]
    products: list[dict[str, Any]] = []

    for index, token in enumerate(tokens):
        if PRICE_REFERENCE_KEYWORD not in token:
            continue
        price = _extract_price(" ".join(tokens[index : index + 4]))
        name = _find_product_name(tokens, index)
        if name and price:
            products.append({"name": name, "price": price})

    return products


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_price(text: str) -> float | None:
    normalized = text.replace(",", "")
    match = re.search(r"(?:￥|¥)\s*(\d+(?:\.\d+)?)", normalized)
    if not match and PRICE_REFERENCE_KEYWORD in normalized:
        match = re.search(rf"{PRICE_REFERENCE_KEYWORD}\D*(\d+(?:\.\d+)?)", normalized)
    if not match and re.fullmatch(r"\d+(?:\.\d+)?", normalized.strip()):
        match = re.search(r"\d+(?:\.\d+)?", normalized)
    if not match:
        return None
    return float(match.group(1) if match.groups() else match.group(0))


def _find_product_name(tokens: list[str], price_index: int) -> str:
    ignored = {"去看看>>", "对比", "点评留下，奖品抱走", "参考价：", "参考价"}
    for token in reversed(tokens[max(0, price_index - 8) : price_index]):
        if token in ignored:
            continue
        if re.search(r"^\d+(?:\.\d+)?\s*(?:_|/|人点评|\|)", token):
            continue
        if _extract_price(token):
            continue
        if len(token) >= 4:
            return token
    return ""


def _dedupe(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for product in products:
        key = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(product.get("name", ""))).lower()
        if key and key not in seen:
            seen.add(key)
            result.append(product)
    return result


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default
