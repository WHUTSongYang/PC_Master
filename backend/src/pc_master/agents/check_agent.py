"""CheckAgent：两阶段兼容性校验 + LLM Reflection 生成修复反馈。

阶段 1：结构化规则引擎（deterministic，不依赖 LLM）
阶段 2：LLM 综合评估 + 生成 build_feedback（当规则发现问题时）
"""
from __future__ import annotations

import logging

from pc_master.agents.base import BaseAgent
from pc_master.prompts.check import CHECK_PROMPT, CHECK_REFLECTION_PROMPT
from pc_master.state import BuildState
from pc_master.tools.compatibility_rules import check_compatibility

logger = logging.getLogger("pc_master.check")


class CheckAgent(BaseAgent):
    """兼容性校验 Agent，通过 Reflection 将修复指令传回 BuildAgent。"""

    def run(self, state: BuildState) -> BuildState:
        build = state.get("candidate_build", [])
        budget = state.get("parsed_intent", {}).get("budget")
        logger.info("CheckAgent 开始: build数量=%d, budget=%s", len(build), budget)

        # ── 阶段 1：确定性规则检查（含预算校验） ─────────────────────────────
        rule_result = check_compatibility(build, budget=budget)
        logger.info("规则校验结果: passed=%s, issues=%d, warnings=%d", rule_result['passed'], len(rule_result['issues']), len(rule_result['warnings']))
        self._log(
            state,
            f"规则校验：passed={rule_result['passed']}，"
            f"issues={len(rule_result['issues'])}，warnings={len(rule_result['warnings'])}",
        )

        # ── 阶段 2：LLM 综合评估 ─────────────────────────────────────────────
        try:
            llm_result = self.llm.chat_json(
                CHECK_PROMPT,
                {
                    "build": build,
                    "rule_check_result": rule_result,
                    "web_context": state.get("web_search_results", [])[:3],
                },
            )
            report = self._merge_reports(rule_result, llm_result)
        except Exception as exc:
            self._record_llm_fallback(state, exc)
            report = {
                "passed": rule_result["passed"],
                "issues": rule_result["issues"],
                "warnings": rule_result["warnings"],
                "summary": "规则引擎校验（LLM 不可用）",
                "source": "rules_only",
            }

        state["compatibility_report"] = report

        # ── Reflection：若有问题，生成修复反馈给 BuildAgent ──────────────────
        if not report["passed"] and report.get("issues"):
            state["build_feedback"] = self._generate_feedback(build, report["issues"])
            self._log(state, f"Reflection 生成修复指令：{state['build_feedback'][:100]}")

        return state

    # ── 报告合并 ───────────────────────────────────────────────────────────────

    def _merge_reports(
        self,
        rule_result: dict,
        llm_result: dict,
    ) -> dict:
        """合并规则引擎和 LLM 的结果，规则引擎的 issues 必须保留。"""
        rule_issues   = rule_result.get("issues", [])
        llm_issues    = llm_result.get("issues", [])
        rule_warnings = rule_result.get("warnings", [])
        llm_warnings  = llm_result.get("warnings", [])

        # 规则引擎 issues 是确定性的，必须全部保留
        all_issues   = list(rule_issues)
        # LLM issues 去重后追加
        for issue in llm_issues:
            if issue not in all_issues:
                all_issues.append(issue)

        all_warnings = list(rule_warnings)
        for w in llm_warnings:
            if w not in all_warnings:
                all_warnings.append(w)

        # passed 由 issues 决定，不信任 LLM 的 passed 字段
        passed = len(all_issues) == 0

        return {
            "passed": passed,
            "issues": all_issues,
            "warnings": all_warnings,
            "summary": llm_result.get("summary", ""),
            "source": "rules+llm",
        }

    # ── Reflection：生成 build_feedback ────────────────────────────────────────

    def _generate_feedback(self, build: list, issues: list[str]) -> str:
        """调用 LLM Reflection 生成具体的修复指令字符串。"""
        try:
            reflection = self.llm.chat_json(
                CHECK_REFLECTION_PROMPT,
                {"build": build, "issues": issues},
            )
            instructions = reflection.get("fix_instructions", "")
            constraints  = reflection.get("constraints_to_add", [])
            components   = reflection.get("components_to_replace", [])

            parts = []
            if instructions:
                parts.append(instructions)
            if components:
                parts.append(f"需要替换的组件：{', '.join(components)}")
            if constraints:
                parts.append("新增约束：" + "；".join(constraints))
            return " | ".join(parts) if parts else self._rule_based_feedback(issues)
        except Exception:
            return self._rule_based_feedback(issues)

    def _rule_based_feedback(self, issues: list[str]) -> str:
        """当 LLM Reflection 不可用时，基于规则关键词生成简单反馈。"""
        feedback_parts: list[str] = []
        for issue in issues:
            issue_lower = issue.lower()
            if "socket" in issue_lower or "芯片组" in issue_lower:
                feedback_parts.append("请更换与 CPU socket 兼容的主板芯片组")
            elif "ddr" in issue_lower or "内存" in issue_lower:
                feedback_parts.append("请更换与主板芯片组匹配的内存类型（DDR4/DDR5）")
            elif "散热" in issue_lower or "tdp" in issue_lower or "cooler" in issue_lower:
                feedback_parts.append("请更换额定 TDP 更高的散热器")
            elif "显卡" in issue_lower or "gpu" in issue_lower or "机箱" in issue_lower:
                feedback_parts.append("请更换支持更长显卡的机箱，或更换更短的显卡")
            elif "缺少" in issue_lower or "missing" in issue_lower:
                feedback_parts.append("配置不完整，请确保所有 8 类组件都已选配")
            else:
                feedback_parts.append(f"修复：{issue}")
        return " | ".join(feedback_parts) if feedback_parts else "请重新选配所有组件"
