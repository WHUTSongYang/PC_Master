"""OutputAgent：将最终配置渲染为用户可读的 Markdown 报告。"""
from __future__ import annotations

import logging

from pc_master.agents.base import BaseAgent
from pc_master.memory.session_memory import get_trajectory
from pc_master.prompts.output import OUTPUT_PROMPT
from pc_master.state import BuildState

logger = logging.getLogger("pc_master.output")


class OutputAgent(BaseAgent):
    """将装机方案生成 Markdown 格式的最终推荐报告。"""

    def run(self, state: BuildState) -> BuildState:
        build        = state.get("candidate_build", [])
        price_report = state.get("price_report", {})
        retry_count  = state.get("retry_count", 0)
        logger.info("OutputAgent 开始: build数量=%d, retry=%d", len(build), retry_count)

        try:
            final_answer = self.llm.chat_text(
                OUTPUT_PROMPT,
                {
                    "parsed_intent":       state.get("parsed_intent", {}),
                    "plan":                state.get("plan", {}),
                    "build":               build,
                    "price_report":        price_report,
                    "compatibility_report": state.get("compatibility_report", {}),
                    "retry_count":         retry_count,
                    "execution_trajectory": get_trajectory(state),
                },
            )
            if "智能装机推荐" not in final_answer:
                final_answer = f"# 智能装机推荐方案\n\n{final_answer}"
            state["final_answer"] = final_answer
            self._log(state, "输出报告生成完成")
        except Exception as exc:
            self._record_llm_fallback(state, exc)
            state["final_answer"] = self._markdown_fallback(state, build, price_report)

        return state

    def _markdown_fallback(
        self,
        state: BuildState,
        build: list,
        price_report: dict,
    ) -> str:
        intent = state.get("parsed_intent", {})
        budget = intent.get("budget", "未提供")
        lines = [
            "# 智能装机推荐方案",
            "",
            f"## 配置清单（预算：{budget} 元）",
            "",
            "| 类别 | 型号 | 价格 |",
            "| --- | --- | ---: |",
        ]
        for part in build:
            lines.append(
                f"| {part.get('category', '-')} | {part.get('name', '-')} | "
                f"¥{float(part.get('price', 0)):,.0f} |"
            )
        total = float(price_report.get("total_price", 0))
        lines += [
            f"| **合计** | | **¥{total:,.0f}** |",
            "",
        ]
        # 合并兼容性 warnings
        compat = state.get("compatibility_report", {})
        if compat.get("warnings") or compat.get("issues"):
            lines.append("## 注意事项")
            for w in compat.get("warnings", []):
                lines.append(f"- {w}")
            # issues 即使已重试也展示，让用户知情
            for i in compat.get("issues", []):
                lines.append(f"- {i}")
            lines.append("")
        return "\n".join(lines)
