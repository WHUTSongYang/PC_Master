"""结构化硬件兼容性规则表。

规则完全基于确定性数据（不依赖 LLM），CheckAgent 用于第一阶段校验。
数据来源：Intel ARK、AMD 官网、主板厂商规格说明。
"""
from __future__ import annotations

from typing import Any

# ── CPU Socket → 支持的主板芯片组 ─────────────────────────────────────────────
# key: socket 关键词（小写，部分匹配）
# value: 该 socket 兼容的芯片组关键词列表（小写）
CPU_SOCKET_TO_CHIPSETS: dict[str, list[str]] = {
    # Intel LGA1700 平台（第 12/13/14 代）
    "lga1700": ["z790", "z690", "b760", "b660", "h770", "h670", "h610"],
    # Intel LGA1851 平台（第 Core Ultra 200 系）
    "lga1851": ["z890", "b860", "h870"],
    # AMD AM5 平台（Ryzen 7000/8000/9000 系）
    "am5": ["x670e", "x670", "b650e", "b650", "a620"],
    # AMD AM4 平台（Ryzen 1000-5000 系）
    "am4": ["x570", "b550", "b450", "x470", "b350", "a520"],
}

# CPU 型号关键词 → socket（用于自动识别 CPU 所属平台）
CPU_MODEL_TO_SOCKET: dict[str, str] = {
    # Intel 第 12/13/14 代
    "i9-14": "lga1700", "i7-14": "lga1700", "i5-14": "lga1700", "i3-14": "lga1700",
    "i9-13": "lga1700", "i7-13": "lga1700", "i5-13": "lga1700", "i3-13": "lga1700",
    "i9-12": "lga1700", "i7-12": "lga1700", "i5-12": "lga1700", "i3-12": "lga1700",
    # Intel Core Ultra 200 系
    "ultra 9 2": "lga1851", "ultra 7 2": "lga1851", "ultra 5 2": "lga1851",
    # AMD Ryzen 7000/9000
    "ryzen 9 7": "am5", "ryzen 7 7": "am5", "ryzen 5 7": "am5", "ryzen 3 7": "am5",
    "ryzen 9 9": "am5", "ryzen 7 9": "am5", "ryzen 5 9": "am5",
    # AMD Ryzen 5000
    "ryzen 9 5": "am4", "ryzen 7 5": "am4", "ryzen 5 5": "am4", "ryzen 3 5": "am4",
    # 常见简写
    "7500f": "am5", "7600": "am5", "7700": "am5", "7800x": "am5", "7900": "am5",
    "7950x": "am5", "9600": "am5", "9700": "am5", "9900": "am5",
    "5600": "am4", "5700": "am4", "5800": "am4", "5900": "am4", "5950": "am4",
    "13400": "lga1700", "13600": "lga1700", "13700": "lga1700", "13900": "lga1700",
    "14400": "lga1700", "14600": "lga1700", "14700": "lga1700", "14900": "lga1700",
}

# ── 平台 → 支持的内存类型 ──────────────────────────────────────────────────────
SOCKET_TO_MEMORY_TYPE: dict[str, list[str]] = {
    "lga1700": ["ddr4", "ddr5"],   # 部分主板支持双代，取决于主板型号
    "lga1851": ["ddr5"],
    "am5": ["ddr5"],
    "am4": ["ddr4"],
}

# 芯片组关键词 → 支持的内存类型（更精确，覆盖 lga1700 分歧）
CHIPSET_TO_MEMORY_TYPE: dict[str, list[str]] = {
    "z790": ["ddr4", "ddr5"], "z690": ["ddr4", "ddr5"],
    "b760": ["ddr4", "ddr5"], "b660": ["ddr4", "ddr5"],
    "h770": ["ddr4", "ddr5"], "h670": ["ddr4", "ddr5"], "h610": ["ddr4", "ddr5"],
    "z890": ["ddr5"], "b860": ["ddr5"], "h870": ["ddr5"],
    "x670e": ["ddr5"], "x670": ["ddr5"], "b650e": ["ddr5"], "b650": ["ddr5"], "a620": ["ddr5"],
    "x570": ["ddr4"], "b550": ["ddr4"], "b450": ["ddr4"], "x470": ["ddr4"],
    "b350": ["ddr4"], "a520": ["ddr4"],
}

# ── TDP（功耗）→ 散热器最低建议散热能力（W） ──────────────────────────────────
# CPU TDP 范围 → 推荐散热器 TDP 容量下限
TDP_COOLER_REQUIREMENT: list[tuple[int, int, int]] = [
    # (cpu_tdp_min, cpu_tdp_max, min_cooler_tdp)
    (0,   65,  65),
    (65,  105, 120),
    (105, 125, 150),
    (125, 170, 200),
    (170, 253, 280),
    (253, 999, 360),
]

# CPU 型号关键词 → 典型 TDP（W）
CPU_MODEL_TO_TDP: dict[str, int] = {
    # Intel
    "i9-14900k": 125, "i9-14900": 65, "i9-14900kf": 125,
    "i7-14700k": 125, "i7-14700": 65, "i7-14700kf": 125,
    "i5-14600k": 125, "i5-14600": 65, "i5-14400": 65,
    "i9-13900k": 125, "i9-13900": 65,
    "i7-13700k": 125, "i7-13700": 65,
    "i5-13600k": 125, "i5-13600": 65, "i5-13400": 65, "i5-13400f": 65,
    # AMD
    "ryzen 9 7950x": 170, "ryzen 9 7900x": 170, "ryzen 9 7900": 65,
    "ryzen 7 7700x": 105, "ryzen 7 7700": 65,
    "ryzen 5 7600x": 105, "ryzen 5 7600": 65, "ryzen 5 7500f": 65,
    "ryzen 9 5950x": 105, "ryzen 9 5900x": 105,
    "ryzen 7 5800x": 105, "ryzen 7 5800x3d": 105,
    "ryzen 5 5600x": 65,  "ryzen 5 5600": 65,
}

# 散热器型号关键词 → 额定散热能力（W）
COOLER_MODEL_TO_TDP: dict[str, int] = {
    # 风冷
    "id-cooling se-224": 150, "id-cooling se-226": 200,
    "thermalright assassin": 250, "thermalright peerless": 220,
    "noctua nh-d15": 250, "noctua nh-d12l": 220, "noctua nh-u12s": 158,
    "be quiet dark rock pro": 250, "be quiet dark rock 4": 200,
    "deepcool ak620": 260, "deepcool ak500": 240, "deepcool ak400": 220,
    "cooler master hyper 212": 150,
    # 一体式水冷
    "aio 120": 150, "aio 240": 220, "aio 280": 260, "aio 360": 350,
    "360 aio": 350, "240 aio": 220, "280 aio": 260,
    # 通用关键词
    "120mm tower": 130, "120mm aio": 150,
    "240mm aio": 220, "240mm water": 220,
    "360mm aio": 350, "360mm water": 350,
    "65w": 65, "95w": 95, "125w": 125, "150w": 150,
    "200w": 200, "250w": 250, "360w": 360,
}

# ── 机箱类型 → 支持的显卡最大长度（mm） ──────────────────────────────────────
CASE_TYPE_TO_MAX_GPU_LENGTH: dict[str, int] = {
    "itx": 280,
    "matx": 320,
    "atx": 380,
    "e-atx": 450,
    "full tower": 450,
    "mid tower": 380,
    "mini tower": 300,
}

# 显卡型号 → 典型卡长（mm）
GPU_MODEL_TO_LENGTH: dict[str, int] = {
    "rtx 4090": 336,
    "rtx 4080 super": 310, "rtx 4080": 310,
    "rtx 4070 ti super": 285, "rtx 4070 ti": 285,
    "rtx 4070 super": 267, "rtx 4070": 240,
    "rtx 4060 ti": 240, "rtx 4060": 240,
    "rtx 3090": 336, "rtx 3080": 320, "rtx 3070": 285, "rtx 3060": 242,
    "rx 7900 xtx": 287, "rx 7900 xt": 287,
    "rx 7800 xt": 267, "rx 7700 xt": 267,
    "rx 7600": 218,
    "rx 6800 xt": 267, "rx 6700 xt": 267,
}


# ── 规则检查函数 ───────────────────────────────────────────────────────────────
def detect_socket(cpu_name: str) -> str | None:
    """根据 CPU 名称推断 socket 类型，返回 socket 字符串或 None。"""
    name_lower = cpu_name.lower()
    for keyword, socket in CPU_MODEL_TO_SOCKET.items():
        if keyword in name_lower:
            return socket
    return None


def detect_chipset(mb_name: str) -> str | None:
    """根据主板名称推断芯片组，返回芯片组字符串或 None。"""
    name_lower = mb_name.lower()
    # 从最长的芯片组名开始匹配，避免 "b650" 匹配到 "b6500" 这类问题
    for chipset in sorted(CHIPSET_TO_MEMORY_TYPE, key=len, reverse=True):
        if chipset in name_lower:
            return chipset
    return None


def detect_memory_type(ram_name: str) -> str | None:
    """识别内存条类型（ddr4 / ddr5）。"""
    name_lower = ram_name.lower()
    if "ddr5" in name_lower:
        return "ddr5"
    if "ddr4" in name_lower:
        return "ddr4"
    return None


def get_cpu_tdp(cpu_name: str) -> int | None:
    """查找 CPU 典型 TDP，返回 W 值或 None。"""
    name_lower = cpu_name.lower()
    for keyword, tdp in CPU_MODEL_TO_TDP.items():
        if keyword in name_lower:
            return tdp
    return None


def get_cooler_tdp(cooler_name: str) -> int | None:
    """查找散热器额定 TDP，返回 W 值或 None。"""
    name_lower = cooler_name.lower()
    for keyword, tdp in sorted(COOLER_MODEL_TO_TDP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if keyword in name_lower:
            return tdp
    return None


def get_gpu_length(gpu_name: str) -> int | None:
    """查找显卡典型卡长（mm），返回值或 None。"""
    name_lower = gpu_name.lower()
    for keyword, length in sorted(GPU_MODEL_TO_LENGTH.items(), key=lambda kv: len(kv[0]), reverse=True):
        if keyword in name_lower:
            return length
    return None


def get_case_max_gpu_length(case_name: str) -> int | None:
    """根据机箱名称推断最大支持显卡长度（mm）。"""
    name_lower = case_name.lower()
    for case_type, max_len in sorted(CASE_TYPE_TO_MAX_GPU_LENGTH.items(), key=lambda kv: len(kv[0]), reverse=True):
        if case_type in name_lower:
            return max_len
    return None


def check_compatibility(build: list[dict[str, Any]], budget: float | None = None) -> dict[str, Any]:
    """对装机配置列表执行结构化兼容性检查 + 预算校验。

    Args:
        build: 硬件配置列表
        budget: 用户总预算（元），若提供则校验总价是否超预算

    返回：
        {
            "passed": bool,
            "issues": list[str],   # 严重问题（会导致无法开机或超预算）
            "warnings": list[str], # 提示（影响性能但不致命）
        }
    """
    parts: dict[str, str] = {}
    for part in build:
        cat = str(part.get("category", "")).lower()
        name = str(part.get("name", ""))
        if cat and name:
            parts[cat] = name

    cpu_name = parts.get("cpu", "")
    mb_name  = parts.get("motherboard", "")
    ram_name = parts.get("memory", parts.get("ram", ""))
    gpu_name = parts.get("gpu", "")
    cooler_name = parts.get("cooler", "")
    case_name = parts.get("case", "")

    issues: list[str] = []
    warnings: list[str] = []

    # ── 1. CPU Socket ↔ 主板芯片组 ─────────────────────────────────────────
    if cpu_name and mb_name:
        socket = detect_socket(cpu_name)
        chipset = detect_chipset(mb_name)
        if socket and chipset:
            compatible_chipsets = CPU_SOCKET_TO_CHIPSETS.get(socket, [])
            if not any(c in chipset for c in compatible_chipsets):
                issues.append(
                    f"CPU ({cpu_name}) socket={socket} 与主板 ({mb_name}) 芯片组={chipset} 不兼容，"
                    f"该 socket 需要以下芯片组之一：{compatible_chipsets}"
                )

    # ── 2. 主板 ↔ 内存类型 ──────────────────────────────────────────────────
    if mb_name and ram_name:
        chipset = detect_chipset(mb_name)
        mem_type = detect_memory_type(ram_name)
        if chipset and mem_type:
            supported = CHIPSET_TO_MEMORY_TYPE.get(chipset, [])
            if supported and mem_type not in supported:
                issues.append(
                    f"主板 ({mb_name}) 芯片组={chipset} 支持 {supported}，"
                    f"但内存 ({ram_name}) 为 {mem_type.upper()}，不兼容。"
                )

    # ── 3. CPU TDP ↔ 散热器额定 TDP ─────────────────────────────────────────
    if cpu_name and cooler_name:
        cpu_tdp = get_cpu_tdp(cpu_name)
        cooler_tdp = get_cooler_tdp(cooler_name)
        if cpu_tdp and cooler_tdp:
            # 查找该 CPU TDP 段所需最低散热能力
            required_cooler = next(
                (req for lo, hi, req in TDP_COOLER_REQUIREMENT if lo <= cpu_tdp < hi),
                None,
            )
            if required_cooler and cooler_tdp < required_cooler:
                issues.append(
                    f"CPU ({cpu_name}) TDP={cpu_tdp}W，需要散热能力 >={required_cooler}W 的散热器，"
                    f"但 ({cooler_name}) 额定仅 {cooler_tdp}W。"
                )

    # ── 4. 显卡卡长 ↔ 机箱支持 ──────────────────────────────────────────────
    if gpu_name and case_name:
        gpu_len = get_gpu_length(gpu_name)
        case_max = get_case_max_gpu_length(case_name)
        if gpu_len and case_max and gpu_len > case_max:
            issues.append(
                f"显卡 ({gpu_name}) 长度约 {gpu_len}mm，超过机箱 ({case_name}) 最大支持 {case_max}mm。"
            )

    # ── 6. 预算校验 ──────────────────────────────────────────────────────────────
    total_price = sum(float(part.get("price", 0)) for part in build)
    if budget and total_price > budget:
        issues.append(
            f"配置总价 {total_price:.0f} 元超出预算 {budget:.0f} 元，"
            f"超出 {total_price - budget:.0f} 元。"
        )

    # ── 7. 关键组件完整性 ────────────────────────────────────────────────────
    required_categories = {"cpu", "gpu", "motherboard", "memory", "storage", "psu", "cooler", "case"}
    present = {str(p.get("category", "")).lower() for p in build}
    # 处理别名
    if "ram" in present:
        present.add("memory")
    missing = sorted(required_categories - present)
    if missing:
        issues.append(f"配置缺少以下必要组件：{', '.join(missing)}")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
    }
