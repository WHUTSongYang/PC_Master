"""测试 default_tools 中的只读工具函数（mock MySQL 层，不需要真实数据库）。"""
import pc_master.db as db_module
from pc_master.tools.default_tools import (
    _match_product,
    load_zol_candidate_parts,
    price_lookup,
)

_MOCK_CPU_PRODUCTS = [
    {"name": "AMD Ryzen 5 7500F", "price": 999.0, "source_url": "https://detail.zol.com.cn/cpu/"},
    {"name": "Intel Core i5-13400F", "price": 1099.0, "source_url": "https://detail.zol.com.cn/cpu/"},
]

_MOCK_MB_PRODUCTS = [
    {"name": "技嘉B650M GAMING WIFI", "price": 749.0, "source_url": "https://detail.zol.com.cn/motherboard/"},
    {"name": "华硕TUF GAMING B760M-PLUS D4重炮手", "price": 1249.0, "source_url": "https://detail.zol.com.cn/motherboard/"},
]


def test_match_product_ignores_model_digits_as_prices() -> None:
    products = [{"name": "华硕TUF GAMING B760M-PLUS D4重炮手", "price": 1249.0}]
    matched = _match_product("华硕 TUF B760M D4 主板", products)
    assert matched == products[0]


def test_price_lookup_reads_from_mysql(monkeypatch) -> None:
    def fake_fetch(category: str):
        return _MOCK_MB_PRODUCTS if category == "Motherboard" else []

    monkeypatch.setattr(db_module, "fetch_products_by_category", fake_fetch)

    result = price_lookup({"build": [{"category": "Motherboard", "name": "技嘉 B650M GAMING WIFI"}]})

    assert result["total_price"] == 749.0
    assert result["items"][0]["matched_name"] == "技嘉B650M GAMING WIFI"
    assert result["source"] == "mysql_db"


def test_price_lookup_warns_when_category_empty(monkeypatch) -> None:
    monkeypatch.setattr(db_module, "fetch_products_by_category", lambda _: [])

    result = price_lookup({"build": [{"category": "CPU", "name": "AMD Ryzen 5 7500F"}]})

    assert result["total_price"] == 0
    assert any("python -m crawler" in w for w in result["warnings"])


def test_price_lookup_warns_when_db_unavailable(monkeypatch) -> None:
    def raise_error(category: str):
        raise RuntimeError("Can't connect to MySQL server")

    monkeypatch.setattr(db_module, "fetch_products_by_category", raise_error)

    result = price_lookup({"build": [{"category": "GPU", "name": "RTX 4060"}]})

    assert result["total_price"] == 0
    assert any("MySQL" in w for w in result["warnings"])


def test_price_lookup_warns_when_no_match(monkeypatch) -> None:
    monkeypatch.setattr(db_module, "fetch_products_by_category", lambda _: _MOCK_CPU_PRODUCTS)

    result = price_lookup({"build": [{"category": "CPU", "name": "完全不存在的型号XXXX9999"}]})

    assert result["total_price"] == 0
    assert any("未找到匹配" in w for w in result["warnings"])


def test_load_zol_candidate_parts_reads_from_mysql(monkeypatch) -> None:
    def fake_fetch(category: str):
        return _MOCK_CPU_PRODUCTS if category == "CPU" else []

    monkeypatch.setattr(db_module, "fetch_products_by_category", fake_fetch)

    candidates = load_zol_candidate_parts(("CPU",))

    assert len(candidates) == 2
    assert candidates[0]["category"] == "CPU"
    assert candidates[0]["name"] == "AMD Ryzen 5 7500F"
    assert candidates[0]["price"] == 999.0
    assert "MySQL" in candidates[0]["reason"]


def test_load_zol_candidate_parts_returns_empty_when_db_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(db_module, "fetch_products_by_category", lambda _: (_ for _ in ()).throw(RuntimeError("no db")))

    candidates = load_zol_candidate_parts(("CPU", "GPU"))
    assert candidates == []


def test_load_zol_candidate_parts_respects_limit(monkeypatch) -> None:
    many_products = [{"name": f"商品{i}", "price": float(i * 100), "source_url": ""} for i in range(50)]
    monkeypatch.setattr(db_module, "fetch_products_by_category", lambda _: many_products)
    monkeypatch.setenv("ZOL_CANDIDATES_PER_CATEGORY", "5")

    candidates = load_zol_candidate_parts(("CPU",))
    assert len(candidates) == 5
