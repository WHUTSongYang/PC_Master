"""测试爬虫逻辑（mock 网络请求和 MySQL 写入，不依赖真实外部服务）。"""
import crawler.db as crawler_db_module
import crawler.zol as zol_module
from crawler.zol import fetch_products, page_urls, parse_products, run_crawl


def test_parse_zol_products_extracts_reference_prices() -> None:
    html = """
    <html>
      <body>
        <h3>华硕TUF GAMING B760M-PLUS D4重炮手</h3>
        <span>参考价：</span><span>￥</span><strong>1249</strong>
        <h3>技嘉B650M GAMING WIFI</h3>
        <span>参考价：</span><span>￥</span><strong>749</strong>
      </body>
    </html>
    """
    products = parse_products(html)
    assert products == [
        {"name": "华硕TUF GAMING B760M-PLUS D4重炮手", "price": 1249.0},
        {"name": "技嘉B650M GAMING WIFI", "price": 749.0},
    ]


def test_page_urls_generate_paginated_category_urls() -> None:
    assert page_urls("https://detail.zol.com.cn/motherboard/", 3) == [
        "https://detail.zol.com.cn/motherboard/",
        "https://detail.zol.com.cn/motherboard/2.html",
        "https://detail.zol.com.cn/motherboard/3.html",
    ]


def test_fetch_products_crawls_multiple_pages(monkeypatch) -> None:
    visited: list[str] = []

    def fake_fetch_page(page_url: str) -> list[dict]:
        visited.append(page_url)
        return [{"name": f"商品{len(visited)}", "price": float(len(visited) * 100)}]

    monkeypatch.setattr(zol_module, "_fetch_page_products", fake_fetch_page)

    products = fetch_products("https://detail.zol.com.cn/cpu/", page_count=3)

    assert visited == [
        "https://detail.zol.com.cn/cpu/",
        "https://detail.zol.com.cn/cpu/2.html",
        "https://detail.zol.com.cn/cpu/3.html",
    ]
    assert products == [
        {"name": "商品1", "price": 100.0},
        {"name": "商品2", "price": 200.0},
        {"name": "商品3", "price": 300.0},
    ]


def test_run_crawl_writes_to_mysql_and_skips_missing_env(monkeypatch) -> None:
    saved: dict[str, list] = {}

    def fake_save(category, products, source_url):
        saved[category] = products
        return len(products)

    def fake_fetch_page(page_url: str) -> list[dict]:
        return [{"name": "AMD Ryzen 5 7500F", "price": 999.0}]

    monkeypatch.setattr(crawler_db_module, "ensure_table", lambda: None)
    monkeypatch.setattr(crawler_db_module, "save_products", fake_save)
    monkeypatch.setattr(zol_module, "_fetch_page_products", fake_fetch_page)
    monkeypatch.setenv("ZOL_URL_CPU", "https://detail.zol.com.cn/cpu/")
    monkeypatch.delenv("ZOL_URL_VGA", raising=False)

    run_crawl(categories=("CPU", "GPU"), pages=1)

    assert "CPU" in saved
    assert saved["CPU"] == [{"name": "AMD Ryzen 5 7500F", "price": 999.0}]
    assert "GPU" not in saved  # 未配置 URL，应被跳过


def test_run_crawl_handles_fetch_error_gracefully(monkeypatch) -> None:
    saved: dict[str, list] = {}

    def fake_save(category, products, source_url):
        saved[category] = products
        return len(products)

    def error_fetch(page_url: str) -> list[dict]:
        raise RuntimeError("connection timeout")

    monkeypatch.setattr(crawler_db_module, "ensure_table", lambda: None)
    monkeypatch.setattr(crawler_db_module, "save_products", fake_save)
    monkeypatch.setattr(zol_module, "_fetch_page_products", error_fetch)
    monkeypatch.setenv("ZOL_URL_CPU", "https://detail.zol.com.cn/cpu/")

    run_crawl(categories=("CPU",), pages=1)  # 不应抛出异常

    assert "CPU" not in saved  # 抓取失败，不写入
