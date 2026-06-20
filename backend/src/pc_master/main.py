from __future__ import annotations

import argparse
import io
import logging
import sys

# 修复 Windows 控制台 GBK 编码问题：强制 stdout/stderr 使用 utf-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from pc_master.graph import run_pc_build_assistant


def setup_logging(level: str = "INFO") -> None:
    """配置统一的日志格式，输出到 stderr（与最终结果分离）。"""
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="智能装机助手多 Agent 系统")
    parser.add_argument("request", nargs="?", default="预算 8000 元，主要玩 3A 游戏，优先 NVIDIA 显卡")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="日志级别")
    args = parser.parse_args()

    setup_logging(args.log_level)

    result = run_pc_build_assistant(args.request)

    # 打印最终结果到 stdout（与日志分离）
    final = result.get("final_answer", "未生成推荐结果。")
    print(final)

    # 如果没有生成结果，打印 errors 供排查
    errors = result.get("errors", [])
    if errors:
        print("\n--- 执行过程中的警告/降级记录 ---")
        for err in errors:
            print(f"  - {err}")


if __name__ == "__main__":
    main()
